"""Šaltinio identifikavimo (saltiniai.py) testai su sintetiniais duomenimis."""
import math
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import saltiniai  # noqa: E402


def _ivykis(kritimai, dt=30.0, telefonas=False, agc=False, pradzia_i=None, pabaiga_i=None):
    """kritimai: L1 juostos (arba AGC) kritimas dB kiekvienoje epochoje (teigiamas = stipresnis trukdis)."""
    t0 = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
    laikai = [(t0 + timedelta(seconds=dt * i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(len(kritimai))]
    if agc:
        serija = [(l, {"1": 0.0}, {"G5": -v, "E5": -v, "G1": 0.0}) for l, v in zip(laikai, kritimai)]
    else:
        serija = [(l, {"1": -v, "5": 0.0}, {}) for l, v in zip(laikai, kritimai)]
    on = [i for i, v in enumerate(kritimai) if v >= 2.5]
    return {"serija": serija, "intervalas_s": dt, "telefonas": telefonas, "agc_juostos": ["5"] if agc else [],
            "taisykles": [], "pradzia": laikai[pradzia_i if pradzia_i is not None else on[0]],
            "pabaiga": laikai[pabaiga_i if pabaiga_i is not None else on[-1]]}


def test_stovintis_ijungiamas():
    lk = saltiniai.laiko_pedsakas(_ivykis([0, 0, 0, 0, 8, 8.2, 7.9, 8.1, 8, 0, 0, 0, 0]))
    assert lk["forma"] == "stovintis, įjungiamas"


def test_praeinantis_saltinis():
    # Telefonas stovi, automobilis pravažiuoja: galia ~ 1 / atstumas²
    s = [max(0.0, 14 - 10 * math.log10(1 + ((t - 40) / 8) ** 2)) for t in range(80)]
    lk = saltiniai.laiko_pedsakas(_ivykis(s, dt=1.0, telefonas=True))
    assert lk["forma"] == "praeinantis šaltinis"
    assert 5 <= lk["tau_s"] <= 12
    assert lk["artimiausias_km"][0] < lk["artimiausias_km"][1]


def test_reguliarus_ciklas():
    s = []
    for _ in range(6):
        s += [8, 8, 8] + [0] * 7          # 3 s įjungta kas 10 s (pvz. besisukantis radaras)
    lk = saltiniai.laiko_pedsakas(_ivykis([0] * 5 + s + [0] * 5, dt=1.0, telefonas=True, agc=True))
    assert lk["forma"] == "reguliarus ciklas"
    assert abs(lk["periodas_s"] - 10) < 1


def test_histereze_nekuria_netikru_impulsu():
    # Signalas svyruoja apie 2,5 dB ribą – tai vienas ilgas įvykis, ne daug impulsų
    lk = saltiniai.laiko_pedsakas(_ivykis([0, 0, 0, 3.4, 2.1, 3.5, 2.3, 2.5, 2.6, 2.1, 1.6, 0, 0, 0]))
    assert lk["impulsai"] == 1


def test_pakopinis():
    lk = saltiniai.laiko_pedsakas(_ivykis([0, 0, 0, 5.5, 8.3, 8.1, 8.4, 2.5, 2.7, 0, 0, 0]))
    assert lk["forma"] == "pakopinis"


def test_radijo_horizontas_ir_aukstis():
    assert 18 < saltiniai.radijo_horizontas_km(2, 10) < 20
    # 439 km tarp stočių – vienas šaltinis turi būti kelių km aukštyje (orlaivis)
    assert 2000 < saltiniai.min_saltinio_aukstis_m(439) < 3000
    assert saltiniai.min_saltinio_aukstis_m(20) == 0


def _trukdys(stotis, profilis, pradzia="2026-11-24T12:00:00Z", lat=54.0, lon=23.0):
    return {"stotis": stotis, "lat": lat, "lon": lon, "pradzia": pradzia, "pabaiga": pradzia, "intervalas_s": 30.0,
            "telefonas": False, "klase": "L1 trukdytuvas šalia stoties", "pedsakas": {},
            "spektras": saltiniai.spektro_pedsakas(profilis), "laikas": {"forma": ""}}


PLATUS = {1176.45: (0.0, 8), 1207.14: (0.1, 8), 1227.6: (0.0, 8), 1278.75: (-0.2, 6),
          1561.098: (-7.0, 5), 1575.42: (-8.0, 20), 1600.0: (-7.5, 4), 1604.0: (-7.0, 4)}
SIAURAS = {1176.45: (0.0, 8), 1207.14: (0.1, 8), 1227.6: (0.0, 8), 1278.75: (-0.2, 6),
           1561.098: (0.0, 5), 1575.42: (-8.0, 20), 1600.0: (0.0, 4), 1604.0: (0.0, 4)}


def test_tas_pats_tipas_nepriklauso_nuo_atstumo():
    # Tas pats prietaisas toliau – silpnesnis, bet tos pačios spektro formos
    toli = {m: (d / 2, n) for m, (d, n) in PLATUS.items()}
    a, b, c = _trukdys("SWKI", PLATUS), _trukdys("RIGA", toli), _trukdys("RIGA", SIAURAS)
    tipai = saltiniai.grupuoti([a, b, c])
    assert a["prietaisas"] == b["prietaisas"] != c["prietaisas"]
    assert len(tipai) == 2


def test_judantis_saltinis_tarp_stociu():
    # Tas pats tipas: LAMA, po 2 h – SWKI (~150 km): suderinama su automobiliu
    a = _trukdys("LAMA", PLATUS, "2026-11-24T10:00:00Z", 53.89, 20.67)
    b = _trukdys("SWKI", PLATUS, "2026-11-24T12:00:00Z", 54.10, 22.93)
    tipai = saltiniai.grupuoti([a, b])
    rusys = [r["rusis"] for r in saltiniai.rysiai([a, b], tipai)]
    assert "galimai judantis šaltinis" in rusys
    assert "vienas tipas, kelios vietos" in rusys


def _pal(krito, az, el=40, sistema="G", juosta="1"):
    return [{"sistema": sistema, "nr": i + 1, "juosta": juosta, "az": a, "el": el, "krito_db": d}
            for i, (d, a) in enumerate(zip(krito, az))]


def test_krypties_testas_visomis_kryptimis():
    # Trukdys pakelia triukšmo lygį: visi palydovai krenta panašiai, kad ir kur jie danguje
    az = [0, 45, 90, 135, 180, 225, 270, 315]
    k = saltiniai.krypties_testas({"palydovai": _pal([-7, -8, -7.5, -6, -8, None, -7, -6.5], az)})
    assert k["kryptis"] == "visomis kryptimis"


def test_krypties_testas_sektorius():
    # Pastatas pietvakariuose: krito tik palydovai 200–260°
    az = [0, 45, 90, 135, 200, 230, 260, 315]
    k = saltiniai.krypties_testas({"palydovai": _pal([0, 0.2, -0.3, 0.1, -8, -9, -7, 0], az)})
    assert k["kryptis"] == "vienas sektorius"
    assert 200 <= k["azimutas"] <= 260


def test_krypties_testas_keli_palydovai():
    az = [0, 45, 90, 135, 180, 225, 270, 315]
    k = saltiniai.krypties_testas({"palydovai": _pal([0, 0.2, -9, 0.1, 0, -0.3, 0.2, 0], az)})
    assert k["kryptis"] == "keli palydovai"
    assert k["krite_palydovai"] == ["G03"]


def test_saules_aukstis():
    # Kaunas, lapkričio 11 d.: vidurdienį (~10:30 UTC) Saulė ~17° virš horizonto, vidurnaktį – po horizontu
    assert 10 < saltiniai.saules_aukstis(54.9, 23.9, "2025-11-11T10:30:00Z") < 22
    assert saltiniai.saules_aukstis(54.9, 23.9, "2025-11-11T22:30:00Z") < -30


def test_regioninis_saules_pliupsnis():
    # 4 stotys per ~600 km dieną vienu metu krito keliose juostose -> Saulės radijo pliūpsnis, ne prietaisas
    koord = {"REDZ": (54.47, 17.12), "LAMA": (53.89, 20.67), "RIGA": (56.95, 24.06), "DLKS": (55.87, 26.62)}
    eilutes = {s: {"lat": la, "lon": lo, "pokyciai": {"2025-11-11T10:03:30Z": {"1": -1.0, "2": -4.0, "5": -3.0, "7": -2.5}}}
               for s, (la, lo) in koord.items()}
    iv = _trukdys("LAMA", PLATUS, "2025-11-11T10:03:30Z", *koord["LAMA"])
    iv.update(klase="žemųjų L juostų trukdis: radaras", tikimybe="vidutinė", kodel="", profilis={}, palydovai=[])
    saltiniai.analizuoti([iv], eilutes)
    assert iv["klase"] == saltiniai.SAULES_KLASE
    assert iv["prietaisas"] == ""
