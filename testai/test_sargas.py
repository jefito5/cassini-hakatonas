"""Paprasti testai. Paleidimas iš projekto aplanko:  python -m pytest testai -q"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aptikimas import Stotis  # noqa: E402
from bendra import juosta_is_rinex, pasirasyti, patikrinti  # noqa: E402
from sargas import rasti_saltini, rasti_tempimo_taska  # noqa: E402


def epocha(l1, l5, k=0, n=10):
    pal = []
    for i in range(n):
        pal.append({"sistema": "E", "nr": i + 1, "juosta": "1", "stiprumas": l1 + i})
        pal.append({"sistema": "E", "nr": i + 1, "juosta": "5", "stiprumas": l5 + i})
    return {"laikas": f"2026-11-24T12:{k // 2:02d}:{(k % 2) * 30:02d}Z", "palydovai": pal,
            "padetis": None, "laikrodis": None, "stiprinimas_db": None}


def paruosta_stotis():
    st = Stotis("TEST", 54.0, 21.0, 30.0)
    for k in range(10):
        st.analizuoti(epocha(40, 42, k))
    return st


def test_parasas_ir_klastote():
    eil = pasirasyti({"bokstas": "A", "x": 1})
    assert patikrinti(eil) == {"bokstas": "A", "x": 1}
    assert patikrinti(eil.replace('"x": 1', '"x": 2')) is None     # pakeistas turinys -> atmesta


def test_beidou_b1i_yra_l1_grupe():
    assert juosta_is_rinex("C", "S2I") == "1"
    assert juosta_is_rinex("G", "S2W") == "2"


def test_trukdymas_tik_l1():
    st = paruosta_stotis()
    r = st.analizuoti(epocha(33, 42))
    assert "R8" in r["taisykles"] and r["priezastis"] == "trukdymas"


def test_sniegas_visos_juostos():
    st = paruosta_stotis()
    r = st.analizuoti(epocha(36.5, 38.5))
    assert "R8" not in r["taisykles"] and r["priezastis"] != "trukdymas"


def test_klastojimas_vienodi_stiprus():
    st = paruosta_stotis()
    e = epocha(40, 42)
    for p in e["palydovai"]:
        if p["juosta"] == "1":
            p["stiprumas"] = 52.0
    r = st.analizuoti(e)
    assert r["priezastis"] == "klastojimas" and "R2" in r["taisykles"]


def test_baze_neuznuodijama():
    st = paruosta_stotis()
    for _ in range(20):
        st.analizuoti(epocha(33, 42))                  # ilga ataka
    r = st.analizuoti(epocha(33, 42))
    assert r["priezastis"] == "trukdymas"              # vis dar matoma, bazė neprisitaikė


def test_saltinio_paieska():
    # Trys stotys aplink tašką (54.7, 20.5); kritimas pagal 52 - 20*log10(d)
    import math
    from bendra import atstumas_km
    st = [(53.89, 20.67), (54.10, 22.93), (56.42, 21.84), (54.47, 17.12), (54.65, 25.30)]
    m = [(a, b, max(52 - 20 * math.log10(atstumas_km(a, b, 54.7, 20.5)), 0)) for a, b in st]
    v = rasti_saltini(m)
    assert atstumas_km(v["lat"], v["lon"], 54.7, 20.5) < 30


def test_tempimo_taskas():
    tikslas = (54.89, 20.59)
    stotys = []
    for lat, lon in [(53.89, 20.67), (56.42, 21.84), (54.47, 17.12)]:
        stotys.append((lat, lon, {"lat": lat + (tikslas[0] - lat) * 0.1, "lon": lon + (tikslas[1] - lon) * 0.1}))
    t = rasti_tempimo_taska(stotys)
    assert abs(t["lat"] - tikslas[0]) < 0.05 and abs(t["lon"] - tikslas[1]) < 0.05


def _ivykis(profilis, kartu=(), trukme=30):
    from pedsakas import apibudinti
    return {"profilis": profilis, "pedsakas": apibudinti(profilis), "taisykles": ["R8"], "kartu_stotys": list(kartu),
            "trukme_s": trukme, "staigi": True, "prarasta": 0, "priezastys": ["trukdymas"]}


def test_pedsakas_l1_trukdytuvas():
    from pedsakas import klasifikuoti
    prof = {1176.45: (0.1, 10), 1207.14: (0.0, 8), 1227.6: (-0.2, 6), 1561.098: (-6, 5), 1575.42: (-7, 20), 1602.0: (-4, 3), 1603.1: (-5, 2)}
    klase, _, kodel = klasifikuoti(_ivykis(prof))
    assert klase.startswith("L1 trukdytuvas") and "platus" in klase and "1561" in kodel


def test_pedsakas_zemosios_juostos():
    from pedsakas import klasifikuoti
    prof = {1176.45: (-4.6, 10), 1207.14: (-4.8, 8), 1268.52: (-3.3, 5), 1278.75: (-3.4, 6), 1575.42: (0.1, 20)}
    klase, _, _ = klasifikuoti(_ivykis(prof))
    assert klase.startswith("žemųjų L juostų")


def test_pedsakas_gretima_juosta():
    from pedsakas import klasifikuoti
    prof = {1176.45: (0.0, 10), 1561.098: (0.1, 5), 1575.42: (-0.8, 20), 1600.3: (-6, 2), 1603.7: (-7, 2), 1605.4: (-6, 1)}
    klase, _, _ = klasifikuoti(_ivykis(prof))
    assert klase.startswith("gretimos juostos")


def test_dangaus_kauke():
    from dangaus_kauke import uzstota
    kauke = [{"az_nuo": 200, "az_iki": 320, "aukstis_iki": 35}]
    assert uzstota(kauke, 250, 20) and not uzstota(kauke, 250, 60) and not uzstota(kauke, 90, 20)
    assert uzstota([{"az_nuo": 330, "az_iki": 30, "aukstis_iki": 20}], 10, 15)     # per šiaurę
    assert uzstota([], 100, 5)                                                       # žemas palydovas


def test_uzstojimas_ne_ataka():
    kauke = [{"az_nuo": 200, "az_iki": 320, "aukstis_iki": 40}]
    st = Stotis("TEL", 54.9, 23.9, 1.0, kauke)

    def ep(krit):
        pal = []
        for i in range(10):
            az, el = (250, 25) if i < 4 else (90, 60)          # 4 palydovai už pastato
            for j, b in (("1", 40), ("5", 42)):
                pal.append({"sistema": "E", "nr": i + 1, "juosta": j, "stiprumas": b + i - (krit if i < 4 else 0),
                            "azimutas": az, "aukstis": el})
        return {"laikas": "2026-11-24T12:00:00Z", "palydovai": pal}
    for _ in range(10):
        st.analizuoti(ep(0))
    r = st.analizuoti(ep(10))
    assert r["priezastis"] == "uzstojimas_pagal_kauke"


# ---------------------------------------------------------------- telefonas (GnssLogger, 1 s)

def tel_epocha(l1, l5, k, agc_l1=30.0, agc_l5=28.0):
    pal = []
    for i in range(10):
        pal.append({"sistema": "G", "nr": i + 1, "juosta": "1", "stiprumas": l1 + i})
        pal.append({"sistema": "G", "nr": i + 1, "juosta": "5", "stiprumas": l5 + i})
    return {"laikas": f"2026-11-28T09:{k // 60:02d}:{k % 60:02d}Z", "palydovai": pal, "padetis": None,
            "laikrodis": None, "stiprinimas_db": {"G1": agc_l1, "E1": agc_l1, "G5": agc_l5, "E5": agc_l5}}


def paruostas_telefonas():
    st = Stotis("TEL", None, None, 1.0)
    for k in range(30):
        st.analizuoti(tel_epocha(35, 25, k))
    return st


def test_telefonas_l5_trukdis_pagal_agc():
    st = paruostas_telefonas()
    ivykiai = []
    for k in range(30, 40):
        r = st.analizuoti(tel_epocha(35, 20, k, agc_l5=13.0))     # L5 AGC krito 15 dB, L1 nepakito
        iv = st.patvirtinti(r)
        if iv:
            ivykiai.append(iv["nauja"])
    assert r["rodikliai"]["agc_juostos"] == ["5"]
    assert ivykiai == ["trukdymas"]


def test_telefonas_l1_sustiprejimas_nera_klastojimas():
    st = paruostas_telefonas()
    r = st.analizuoti(tel_epocha(41, 26, 30))                    # telefoną pasukus L1 pagerėja labiau nei L5
    assert "L1_sustiprejo" in r["taisykles"] and r["priezastis"] != "klastojimas"


def test_telefonas_pertraukiamas_trukdis_vienas_ivykis():
    st = paruostas_telefonas()
    pokyciai = []
    for k in range(30, 70):
        agc = 13.0 if k % 3 else 28.0                              # įsijungia ir išsijungia
        iv = st.patvirtinti(st.analizuoti(tel_epocha(35, 22 if k % 3 else 25, k, agc_l5=agc)))
        if iv:
            pokyciai.append(iv["nauja"])
    assert pokyciai == ["trukdymas"]                               # be "mirksėjimo" tarp trukdymo ir normalu


def test_gnsslogger_skaitytuvas(tmp_path):
    from skaitytuvai import skaityti_faila, telefono_pavadinimas
    raw = ("# Raw,utcTimeMillis,TimeNanos,FullBiasNanos,BiasNanos,DriftNanosPerSecond,"
           "HardwareClockDiscontinuityCount,Svid,Cn0DbHz,CarrierFrequencyHz,ConstellationType,AgcDb\n"
           "# Status,UnixTimeMillis,SignalCount,SignalIndex,ConstellationType,Svid,CarrierFrequencyHz,"
           "Cn0DbHz,AzimuthDegrees,ElevationDegrees,UsedInFix,HasAlmanacData,HasEphemerisData,BasebandCn0DbHz\n")
    eil = []
    for s in range(3):
        t = 1795857068000 + s * 1000
        eil.append(f"Raw,{t},{s * 10**9},-1479892263175576796,0.0,0.1,196,5,40.5,1575420000,1,32.5")
        eil.append(f"Raw,{t},{s * 10**9},-1479892263175576796,0.0,0.1,196,5,30.1,1176450000,1,28.0")
        eil.append("Status,,2,0,1,5,1575420000,40.5,152.0,62.0,1,1,1,38.9")
    f = tmp_path / "prie_ktu_gnss_log_2026_11_28_11_11_10.txt"
    f.write_text(raw + "\n".join(eil) + "\n", encoding="utf-8")
    info, ep = skaityti_faila(str(f))
    assert info["kodas"] == "prie_ktu" and info["intervalas_s"] == 1.0
    assert {p["juosta"] for p in ep[-1]["palydovai"]} == {"1", "5"}
    assert ep[-1]["palydovai"][0]["aukstis"] == 62.0
    assert telefono_pavadinimas("gnss_log_2021_12_30_15_32_49.txt") == "TEL-15:32:49"
