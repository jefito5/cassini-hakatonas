"""Naujų taisyklių (R12–R19, pasitikėjimo balas, įvykių sujungimas, orbitos) testai.

Paleidimas iš projekto aplanko:  python -m pytest testai -q
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aptikimas import MS_M, Stotis, palydovu_gedimai  # noqa: E402

SISTEMOS = ("G", "E", "R", "C")


def stoties_epocha(k, l1=0.0, l5=0.0, sistemu_l1=None, lli1=0, papildomai=None):
    """Stoties epocha: 4 sistemos po 5 palydovus, L1 ir (GPS, Galileo) L5.
    sistemu_l1 – atskiras L1 pokytis sistemai; lli1 – kiek palydovų L1 praneša sekimo praradimą."""
    pal, n = [], 0
    for s in SISTEMOS:
        for i in range(5):
            d1 = (sistemu_l1 or {}).get(s, l1)
            p1 = {"sistema": s, "nr": i + 1, "juosta": "1", "stiprumas": 40 + i + d1}
            if s in "GE":
                p1.update(faze=1e8 + k * 1000.0, lli=n < lli1)
                n += 1
                pal.append({"sistema": s, "nr": i + 1, "juosta": "5", "stiprumas": 42 + i + l5,
                            "faze": 0.75e8 + k * 750.0, "lli": False})
            pal.append(p1)
    if papildomai:
        papildomai(pal)
    return {"laikas": f"2026-11-24T12:{k // 2:02d}:{(k % 2) * 30:02d}Z", "palydovai": pal,
            "padetis": None, "laikrodis": None, "stiprinimas_db": None}


def paruosta_stotis(**kw):
    st = Stotis("TEST", 54.0, 21.0, 30.0, **kw)
    for k in range(10):
        st.analizuoti(stoties_epocha(k))
    return st


# ---------------------------------------------------------------- R15, R16, balas

def test_r15_kelios_sistemos_patvirtinama_per_viena_epocha():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, l1=-3.5))          # visos 4 sistemos L1 krito, L5 sveika
    assert "R15" in r["taisykles"] and r["priezastis"] == "trukdymas"
    assert r["stiprus"] and r["pasitikejimas"] >= 60
    assert st.patvirtinti(r)["nauja"] == "trukdymas"        # 30 s trukdis nepraleidžiamas


def test_r16_tik_gps_ne_radijo_trukdys():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, sistemu_l1={"G": -6.0}))    # Galileo tame pačiame dažnyje sveikas
    assert "R16" in r["taisykles"] and r["priezastis"] == "sistemos_anomalija"


def test_visu_juostu_kritimas_ne_trukdymas():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, l1=-6, l5=-5))
    assert r["priezastis"] != "trukdymas"


def test_r8_reikia_sveikos_kitos_juostos():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, l1=-7, l5=-3))     # L5 irgi krito 3 dB – kliūtis, ne siauras trukdis
    assert "R8" not in r["taisykles"]


def test_r1_uodega_neduoda_trukdymo():
    st = paruosta_stotis()
    st.analizuoti(stoties_epocha(10, l1=-6, l5=-6))         # visų juostų kritimas
    r = st.analizuoti(stoties_epocha(11, l1=-2.6, l5=-0.5)) # atsistatant L1 atsilieka
    assert r["priezastis"] != "trukdymas"


# ---------------------------------------------------------------- R12 sekimo praradimas

def test_r12_l1_sekimo_praradimas():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, lli1=5))           # 5 iš 10 GPS/Galileo palydovų L1 praranda sekimą
    assert "R12" in r["taisykles"]
    assert r["rodikliai"]["sekimo_praradimas"]["1"] >= 0.3


# ---------------------------------------------------------------- R13 jonosfera (ROTI)

def _jonosferos_epocha(k, svyravimas_m):
    """L1 ir L5 fazės su geometrijos nepriklausomu skirtumu, kuris kas epochą šokinėja ±svyravimas_m."""
    f1, f5, c = 1575.42e6, 1176.45e6, 299792458.0
    pal = []
    for s in ("G", "E"):
        for i in range(6):
            r = 2.2e7 + k * 100.0 + i * 1000
            d = svyravimas_m * (1 if (k + i) % 2 else -1)
            for j, f, papild in (("1", f1, 0.0), ("5", f5, d)):
                pal.append({"sistema": s, "nr": i + 1, "juosta": j, "stiprumas": 45.0, "aukstis": 50.0,
                            "faze": (r + papild) * f / c, "lli": False})
    return {"laikas": f"2026-11-24T12:{k // 2:02d}:{(k % 2) * 30:02d}Z", "palydovai": pal}


def test_r13_jonosferos_scintiliacija():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(15):
        r = st.analizuoti(_jonosferos_epocha(k, 0.15))
    assert "R13" in r["taisykles"] and r["rodikliai"]["roti"] >= 0.4


def test_r13_ramu():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(15):
        r = st.analizuoti(_jonosferos_epocha(k, 0.0))
    assert "R13" not in r["taisykles"]


# ---------------------------------------------------------------- R6 stočiai iš pseudoatstumų

def _laikrodzio_epocha(k, laikrodis_m):
    pal = []
    for i in range(8):
        atstumas = 2.2e7 + i * 1e5 + k * 300.0
        pal.append({"sistema": "G", "nr": i + 1, "juosta": "1", "stiprumas": 45.0, "aukstis": 45.0,
                    "pseudo": atstumas + laikrodis_m, "atstumas": atstumas})
    return {"laikas": f"2026-11-24T12:{k // 2:02d}:{(k % 2) * 30:02d}Z", "palydovai": pal}


def test_r6_stoties_laikrodzio_suoliai():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_laikrodzio_epocha(k, k * 2.0))       # įprastas dreifas 2 m per epochą
    taisykles = []
    for k in range(10, 16):                                 # laikas stumiamas +5 µs šuoliais kas 2 epochas
        taisykles += st.analizuoti(_laikrodzio_epocha(k, k * 2.0 + 1500 * ((k - 8) // 2)))["taisykles"]
    assert "R6" in taisykles


def test_r6_pavienis_perstatymas_ne_klastojimas():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_laikrodzio_epocha(k, k * 2.0))
    taisykles = []
    for k in range(10, 16):                                 # imtuvas vieną kartą perstatė laikrodį +12 µs
        taisykles += st.analizuoti(_laikrodzio_epocha(k, k * 2.0 + 3715))["taisykles"]
    assert "R6" not in taisykles


def test_r6_vienos_epochos_klaida_ignoruojama():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_laikrodzio_epocha(k, k * 2.0))
    taisykles = []
    for k in range(10, 14):                                 # viena epocha su +75 km klaida, paskui vėl gerai
        taisykles += st.analizuoti(_laikrodzio_epocha(k, k * 2.0 + (74841 if k == 10 else 0)))["taisykles"]
    assert "R6" not in taisykles


def test_r6_ms_suolis_normalus():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_laikrodzio_epocha(k, k * 2.0))
    r = st.analizuoti(_laikrodzio_epocha(10, 20.0 + MS_M))  # imtuvo 1 ms korekcija – normalu
    assert "R6" not in r["taisykles"]


def test_r6_letas_tempimas():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_laikrodzio_epocha(k, k * 2.0))
    taisykles = []
    for k in range(10, 14):                                 # laiko eiga pakeista: +100 m kas epochą
        taisykles += st.analizuoti(_laikrodzio_epocha(k, 18 + (k - 9) * 102.0))["taisykles"]
    assert "R6" in taisykles


# ---------------------------------------------------------------- R14 siderinė bazė

def test_r14_atspindziai_kartojasi_kaip_vakar():
    def krenta(pal):
        for p in pal:
            if p["nr"] <= 2 and p["sistema"] in "GE":       # 4 palydovai svyruoja abiejose juostose
                p["stiprumas"] -= 6
    vakar_ep = stoties_epocha(10, papildomai=krenta)
    sek = 12 * 3600 + 5 * 60
    vakar = {(p["sistema"], p["nr"], p["juosta"]): {sek - 240: p["stiprumas"]} for p in vakar_ep["palydovai"]}
    st = paruosta_stotis(vakar=vakar)
    r = st.analizuoti(stoties_epocha(10, papildomai=krenta))
    assert "R14" in r["taisykles"] and r["priezastis"] == "atspindys_kartojasi"


# ---------------------------------------------------------------- įvykių sujungimas

def test_vienas_naturalus_ivykis_vienas_pranesimas():
    st = paruosta_stotis()
    pranesimai = []
    seka = [(-7, -6)] * 3 + [(0, 0)] * 0
    for k, (a, b) in enumerate(seka, start=10):
        iv = st.patvirtinti(st.analizuoti(stoties_epocha(k, l1=a, l5=b)))
        if iv:
            pranesimai.append(iv["nauja"])
    # gedimas pereina į atspindžius (dalis palydovų) ir atgal – naujų pranešimų nėra
    def dalis(pal):
        for p in pal:
            if p["nr"] <= 2:
                p["stiprumas"] -= 6
    for k in range(13, 16):
        iv = st.patvirtinti(st.analizuoti(stoties_epocha(k, papildomai=dalis)))
        if iv:
            pranesimai.append(iv["nauja"])
    assert len(pranesimai) == 1 and pranesimai[0] in ("irangos_gedimas", "sniegas_ar_apledejimas")


# ---------------------------------------------------------------- telefonas: R18, R19

def _telefono_epocha(k, lat, lon, greitis, netikra=False):
    pal = [{"sistema": "G", "nr": i + 1, "juosta": "1", "stiprumas": 35.0 + i} for i in range(8)]
    return {"laikas": f"2026-11-26T12:{k // 60:02d}:{k % 60:02d}Z", "palydovai": pal,
            "padetis": {"lat": lat, "lon": lon, "greitis": greitis, "netikra": netikra},
            "laikrodis": None, "stiprinimas_db": None}


def test_r18_einantis_telefonas_ne_klastojimas():
    st = Stotis("TEL", None, None, 1.0)
    for k in range(120):                                    # 2 min einama 1,5 m/s į šiaurę
        r = st.analizuoti(_telefono_epocha(k, 54.9 + k * 1.5 / 111320, 23.9, 1.5))
        assert r["priezastis"] != "klastojimas"
    assert "R18" in r["taisykles"]


def test_r3_neimanomas_suolis_judant():
    st = Stotis("TEL", None, None, 1.0)
    for k in range(10):
        st.analizuoti(_telefono_epocha(k, 54.9 + k * 1.5 / 111320, 23.9, 1.5))
    r = st.analizuoti(_telefono_epocha(10, 54.95, 23.9, 1.5))      # +5 km per sekundę
    assert "R3" in r["taisykles"] and r["priezastis"] == "klastojimas"


def test_r19_programine_padetis():
    st = Stotis("TEL", None, None, 1.0)
    r = st.analizuoti(_telefono_epocha(0, 54.9, 23.9, 0.0, netikra=True))
    assert "R19" in r["taisykles"] and r["priezastis"] == "klastojimas"


# ---------------------------------------------------------------- kelių stočių: palydovo gedimas

def test_palydovo_gedimas_keliose_stotyse():
    rez = [{"stotis": s, "rodikliai": {"stipriai_krite_palydovai": ["G07"]}} for s in ("A", "B", "C")]
    rez.append({"stotis": "D", "rodikliai": {"stipriai_krite_palydovai": ["G01", "G02", "G03", "G07"]}})
    assert palydovu_gedimai(rez) == {"G07": ["A", "B", "C"]}     # D – daug palydovų, tai stoties įvykis


# ---------------------------------------------------------------- orbitos ir skaitytuvas

def test_orbita_ir_kryptis():
    from orbitos import kryptis, palydovo_padetis
    e = {"Crs": 0, "dn": 0, "M0": 0, "Cuc": 0, "e": 0.0, "Cus": 0, "sqrtA": 5153.6, "toe": 0, "Cic": 0, "W0": 0,
         "Cis": 0, "i0": 0.0, "Crc": 0, "w": 0, "Wdot": 0, "idot": 0, "savaite": 2000}
    x, y, z = palydovo_padetis(e, "G", 2000, 0)
    assert abs(math.sqrt(x * x + y * y + z * z) - 5153.6 ** 2) < 1          # orbitos spindulys ~26 560 km
    az, el, d = kryptis((6378137.0, 0, 0), (26560e3, 0, 0), 0.0, 0.0)       # palydovas tiesiai virš galvos
    assert el > 89.9 and abs(d - (26560e3 - 6378137.0)) < 1


def test_skaitytuvas_atmeta_pusiau_be_kodo_l2(tmp_path):
    from skaitytuvai import skaityti_rinex

    def h(turinys, zyme):
        return f"{turinys:<60}{zyme}"
    eil = [h("     3.04           OBSERVATION DATA    M", "RINEX VERSION / TYPE"),
           h("TEST", "MARKER NAME"),
           h("G    4 S1C S2W S2L L1C", "SYS / # / OBS TYPES"),
           h("    30.000", "INTERVAL"),
           h("", "END OF HEADER"),
           "> 2026 11 24 12 00  0.0000000  0  2"]

    def v(x):
        return f"{x:14.3f}  " if x is not None else " " * 16
    eil.append("G01" + v(45.0) + v(30.0) + v(40.0) + v(1e8))
    eil.append("G02" + v(44.0) + v(31.0) + v(None) + v(1e8))       # tik S2W – L2 juostos nebus
    f = tmp_path / "TEST00LTU_R_20263280000_01D_30S_MO.rnx"
    f.write_text("\n".join(eil) + "\n", encoding="utf-8")
    _, ep = skaityti_rinex(str(f), kryptys=False)
    juostos = {(p["nr"], p["juosta"]): p["stiprumas"] for p in ep[0]["palydovai"]}
    assert juostos[(1, "2")] == 40.0 and (2, "2") not in juostos
    assert ep[0]["palydovai"][0]["faze"] == 1e8


# ---------------------------------------------------------------- R20–R23

def _aukscio_epocha(k, klastote=False, prideti=0.0):
    """GPS ir Galileo L1 + L5 su palydovų aukščiais; tikri signalai stipresni aukštesniems palydovams."""
    pal = []
    for s in ("G", "E"):
        for i in range(6):
            el = 15 + i * 12
            cn0 = (52 - el * 0.15 + prideti) if klastote else (32 + el * 0.2)   # klastotė: priklausomybė atvirkščia
            pal.append({"sistema": s, "nr": i + 1, "juosta": "1", "stiprumas": round(cn0, 2), "aukstis": el, "azimutas": i * 60})
            pal.append({"sistema": s, "nr": i + 1, "juosta": "5", "stiprumas": 35 + el * 0.2, "aukstis": el, "azimutas": i * 60})
    return {"laikas": f"2026-11-24T12:{k // 2:02d}:{(k % 2) * 30:02d}Z", "palydovai": pal}


def test_r20_stiprumas_nepriklauso_nuo_aukscio():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_aukscio_epocha(k))
    taisykles = []
    for k in range(10, 13):
        r = st.analizuoti(_aukscio_epocha(k, klastote=True))
        taisykles += r["taisykles"]
    assert "R20" in taisykles and r["priezastis"] == "klastojimas"


def test_r20_vien_koreliacijos_nepakanka():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(_aukscio_epocha(k))
    for k in range(10, 13):                                 # koreliacija dingo, bet signalai nesustiprėjo ir nevienodi
        e = _aukscio_epocha(k, klastote=True, prideti=-14)
        r = st.analizuoti(e)
    assert "R20" not in r["taisykles"]


def test_r21_tolygus_silpnas_l1_kritimas():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, l1=-2.0))          # 2 dB: per mažai R8/R15, bet krito VISI L1 palydovai
    assert "R21" in r["taisykles"] and r["priezastis"] == "trukdymas"


def test_r22_siauras_1575():
    st = paruosta_stotis()
    r = st.analizuoti(stoties_epocha(10, sistemu_l1={"G": -5.0, "E": -5.0}))   # GLONASS ir BeiDou sveiki
    assert "R22" in r["taisykles"] and "R16" not in r["taisykles"] and r["priezastis"] == "trukdymas"


def test_r22_be_galileo():
    def ep(k, g):
        pal = []
        for s, d in (("G", g), ("R", 0.0)):
            for i in range(6):
                pal.append({"sistema": s, "nr": i + 1, "juosta": "1", "stiprumas": 42 + i + d})
                pal.append({"sistema": s, "nr": i + 1, "juosta": "2", "stiprumas": 38 + i})
        return {"laikas": f"2026-11-24T12:{k // 2:02d}:{(k % 2) * 30:02d}Z", "palydovai": pal}
    st = Stotis("VLNS", 54.0, 25.0, 30.0)
    for k in range(10):
        st.analizuoti(ep(k, 0.0))
    r = st.analizuoti(ep(10, -5.5))
    assert "R22" in r["taisykles"] and r["priezastis"] == "trukdymas"


def test_r23_zemosios_juostos():
    def zemos(pal):
        for s in pal:
            if s["juosta"] == "5":
                s["stiprumas"] -= 7
        pal += [dict(s, juosta="7", stiprumas=s["stiprumas"]) for s in pal if s["juosta"] == "5"]
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    def bazine(pal):
        pal += [dict(s, juosta="7") for s in pal if s["juosta"] == "5"]
    for k in range(10):
        st.analizuoti(stoties_epocha(k, papildomai=bazine))
    r = st.analizuoti(stoties_epocha(10, papildomai=zemos))
    assert "R23" in r["taisykles"] and r["priezastis"] == "trukdymas" and r["stiprus"]


def test_pasikartojantis_trukdymas_nebekelia_aliarmo():
    st = paruosta_stotis()
    pranesimai = []
    for k in range(10, 50):
        l1 = -6.0 if k in (12, 20, 28, 36) else 0.0          # tas pats trukdys 4 kartus per 12 min
        iv = st.patvirtinti(st.analizuoti(stoties_epocha(k, l1=l1)))
        if iv and iv["nauja"] != "normalu":
            pranesimai.append(iv["nauja"])
    assert pranesimai[:3] == ["trukdymas"] * 3 and pranesimai[3] == "pasikartojantis_trukdymas"
