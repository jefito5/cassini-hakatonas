"""Ar užtenka stočių šaltiniui rasti? Imituoti trukdytuvai atsitiktinėse vietose, lyginami stočių tinklai.

Paleidimas (iš projekto aplanko):
    python analize/saltinio_testas.py duomenys/*_2026328*MO.crx.gz
    python analize/saltinio_testas.py duomenys/*_2026328*MO.crx.gz --kiekis 100 --sekla 3

Stočių koordinatės imamos iš RINEX failų antraščių. Lyginami tinklai:
  - 7 projekto stotys (konfig/stotys.csv);
  - visos pateiktos stotys (pvz. visos EUREF stotys Baltijos regione).

Kiekvienam trukdytuvui apskaičiuojama, kiek kiekvienoje stotyje krito signalas
(kritimas = P − 20·log10(atstumas), tik radijo horizonto ribose, + 1 dB triukšmas, aptikimo riba 2 dB),
tada lokalizacija.rasti_saltinio_sriti() ieško šaltinio. Matuojama:
  - kiek trukdytuvų pastebėjo bent viena stotis / bent 3 stotys;
  - klaida: atstumas nuo rasto taško iki tikro;
  - srities dydis (spindulys) ir ar tikra vieta pateko į sritį.
Modelis supaprastintas (be reljefo, pastatų, antenų kryptingumo) – tai palyginimas, ne tiksli prognozė.
"""
import argparse
import gzip
import math
import os
import random
import sys
from statistics import median

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bendra import atstumas_km, ecef_i_geo, skaityti_stotis  # noqa: E402
from lokalizacija import rasti_saltinio_sriti  # noqa: E402

TIPAI = {
    # pavadinimas: (aukštis m, veikimo nuotolis km nuo–iki)
    "Automobilis (2 m, 1–15 km)": (2, 1, 15),
    "Bokštas (100 m, 20–80 km)": (100, 20, 80),
    "Orlaivis (8 km, 100–350 km)": (8000, 100, 350),
}
STOTIES_ANTENA_M = 10
SRITIS = (53.8, 57.2, 19.5, 27.0)          # kur dedami trukdytuvai: Lietuva, Latvija, Karaliaučius, ŠR Lenkija
TINKLELIS = (52.5, 59.5, 15.5, 30.5)


def antraste(kelias):
    """Stoties kodas ir koordinatės iš RINEX (ir Hatanaka) antraštės, neišpakuojant viso failo."""
    atidaryti = gzip.open if kelias.endswith(".gz") else open
    kodas = xyz = None
    with atidaryti(kelias, "rt", errors="replace") as f:
        for eil in f:
            zyme = eil[60:].strip()
            if zyme == "MARKER NAME":
                kodas = eil[:4].strip()
            elif zyme == "APPROX POSITION XYZ":
                xyz = tuple(map(float, eil[:42].split()))
            elif zyme == "END OF HEADER":
                break
    if not (kodas and xyz):
        return None
    lat, lon, _ = ecef_i_geo(*xyz)
    return kodas, lat, lon


def tolygus_tinklas(km):
    """Hipotetinis tinklas: jutikliai kas `km` kilometrų visoje trukdytuvų srityje (plius 40 km aplink)."""
    tinklas = []
    lat = SRITIS[0] - 0.4
    while lat <= SRITIS[1] + 0.4:
        lon = SRITIS[2] - 0.6
        while lon <= SRITIS[3] + 0.6:
            tinklas.append((f"H{len(tinklas)}", lat, lon))
            lon += km / (111.32 * math.cos(math.radians(lat)))
        lat += km / 110.57
    return tinklas


def horizontas_km(h1, h2):
    return 4.12 * (math.sqrt(h1) + math.sqrt(h2))


def imituoti(stotys, saltinis, aukstis, nuotolis, rng):
    """Kiek kiekvienoje stotyje krito signalas (dB). nuotolis – kur kritimas pasiekia 2 dB."""
    P = 2.0 + 20 * math.log10(nuotolis)
    hor = horizontas_km(aukstis, STOTIES_ANTENA_M)
    rez = []
    for kodas, lat, lon in stotys:
        d = max(atstumas_km(lat, lon, *saltinis), 0.05)
        kritimas = P - 20 * math.log10(d) + rng.gauss(0, 1.0) if d < hor else 0.0
        rez.append((lat, lon, round(kritimas, 1) if kritimas >= 2.0 else 0.0))
    return rez


def main():
    a = argparse.ArgumentParser()
    a.add_argument("failai", nargs="+")
    a.add_argument("--kiekis", type=int, default=60, help="kiek trukdytuvų kiekvienam tipui")
    a.add_argument("--sekla", type=int, default=1)
    a.add_argument("--tankiai", type=float, nargs="*", default=[],
                   help="papildomi hipotetiniai tinklai: jutiklis kas N km visoje srityje (pvz. 40 15)")
    arg = a.parse_args()
    rng = random.Random(arg.sekla)

    visos = {}
    for f in arg.failai:
        if "_MN.rnx" in f:
            continue
        x = antraste(f)
        if x:
            visos[x[0]] = x
    projekto = set(skaityti_stotis(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                "konfig", "stotys.csv")))
    tinklai = {
        f"7 projekto stotys": [v for k, v in visos.items() if k in projekto],
        f"Visas regionas ({len(visos)} st.)": list(visos.values()),
    }
    for km in arg.tankiai:
        tinklai[f"Hipotetinis kas {km:g} km"] = tolygus_tinklas(km)
    print(f"Stotys: {len(visos)}; trukdytuvai dedami {SRITIS[0]}–{SRITIS[1]}° pl., {SRITIS[2]}–{SRITIS[3]}° ilg.\n")
    print(f"{'Trukdytuvas':<30}{'Tinklas':<24}{'Pastebėta':>10}{'≥3 stotys':>11}{'Klaida (med.)':>15}"
          f"{'Sritis (med.)':>15}{'Tikra vieta srityje':>21}")
    for tipas, (aukstis, nuo, iki) in TIPAI.items():
        scenarijai = [((rng.uniform(SRITIS[0], SRITIS[1]), rng.uniform(SRITIS[2], SRITIS[3])), rng.uniform(nuo, iki),
                       rng.randint(0, 10 ** 9)) for _ in range(arg.kiekis)]
        for vardas, stotys in tinklai.items():
            pastebeta = trys = viduje = 0
            klaidos, spinduliai = [], []
            for saltinis, nuotolis, sekla in scenarijai:
                m = imituoti(stotys, saltinis, aukstis, nuotolis, random.Random(sekla))   # tas pats triukšmas abiem tinklams
                rez = rasti_saltinio_sriti(m, ribos=TINKLELIS, zingsnis=0.05)
                if not rez:
                    continue
                pastebeta += 1
                trys += rez["paveikta"] >= 3
                klaidos.append(atstumas_km(rez["lat"], rez["lon"], *saltinis))
                spinduliai.append(rez["spindulys_km"])
                if any(atstumas_km(la, lo, *saltinis) < 6 for la, lo in rez["sritis"]):
                    viduje += 1
            n = len(scenarijai)
            print(f"{tipas:<30}{vardas:<24}{pastebeta / n:>9.0%}{trys / n:>10.0%}"
                  f"{(f'{median(klaidos):.0f} km' if klaidos else '—'):>15}"
                  f"{(f'{median(spinduliai):.0f} km' if spinduliai else '—'):>15}"
                  f"{(f'{viduje / pastebeta:.0%}' if pastebeta else '—'):>21}")
        print()


if __name__ == "__main__":
    main()
