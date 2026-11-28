"""Parsisiunčia stočių RINEX paros failus iš EUREF archyvo (epncb.oma.be) į duomenys/ aplanką.

Pavyzdžiai:
    python atsisiusti.py --rinkinys visi              # visos paruoštos dienos ir stotys
    python atsisiusti.py --rinkinys audra             # tik geomagnetinių audrų dienos
    python atsisiusti.py --metai 2026 --dienos 329 330 --stotys VLNS SWKI
    python atsisiusti.py --metai 2026 --dienos 329 --sarasas    # parodyti, kokios Baltijos stotys yra tą dieną
    python atsisiusti.py --metai 2026 --dienos 325 326 --visos  # VISOS Lietuvos, Latvijos, Estijos, Lenkijos stotys
    python atsisiusti.py --metai 2026 --dienos 325 --visos --salys LTU LVA EST POL FIN

Dienos numeris = metų diena (1–366). Failų varde jis po metų: ..._2026329... = 2026-11-25.
"""
import argparse
import os
import re
import sys
import urllib.request
from datetime import date, timedelta

ARCHYVAS = "https://epncb.oma.be/pub/RINEX/{metai}/{diena:03d}/"
NAV_ARCHYVAS = "https://epncb.oma.be/pub/RINEX/BRDC/{metai}/"
NAVIGACIJA = "BRDC00GOP_R_{metai}{diena:03d}0000_01D_MN.rnx.gz"     # visų sistemų efemeridės parai
STOTYS = ["VLNS", "VAIN", "SWKI", "DLKS", "LAMA", "REDZ", "RIGA"]
SALYS = ("LTU", "LVA", "EST", "POL", "FIN")

# Paruošti rinkiniai: (metai, diena, kodėl)
RINKINIAI = {
    "ramu": [(2026, 325, "ramios dienos bazė"), (2026, 326, "ramios dienos bazė"), (2026, 327, "ramios dienos bazė")],
    "audra": [(2026, 19, "G4 audra 2026-01-19 (nuo 19:38 UTC)"), (2026, 20, "G4 audra 2026-01-20"),
              (2025, 315, "G4 audra 2025-11-11"), (2025, 316, "G4 audra 2025-11-12")],
    "zmogus": [(2026, 328, "ta pati diena kaip turimi failai"), (2026, 329, "kelios eilinės dienos"),
               (2026, 330, "kelios eilinės dienos")],
}
RINKINIAI["visi"] = RINKINIAI["ramu"] + RINKINIAI["audra"] + RINKINIAI["zmogus"]

FAILO_SABLONAS = re.compile(r'([A-Z0-9]{9}_[RSU]_\d{11}_01D_30S_MO\.crx(?:\.gz)?)')


def data_is_dienos(metai, diena):
    return date(metai, 1, 1) + timedelta(days=diena - 1)


def failu_sarasas(metai, diena):
    url = ARCHYVAS.format(metai=metai, diena=diena)
    uzklausa = urllib.request.Request(url, headers={"User-Agent": "gnss-sargas-hakatonas/1.0"})
    html = urllib.request.urlopen(uzklausa, timeout=30).read().decode(errors="replace")
    return url, sorted(set(FAILO_SABLONAS.findall(html)))


def parsisiusti(url, kelias):
    if os.path.exists(kelias):
        print(f"   jau yra: {os.path.basename(kelias)}")
        return
    uzklausa = urllib.request.Request(url, headers={"User-Agent": "gnss-sargas-hakatonas/1.0"})
    with urllib.request.urlopen(uzklausa, timeout=120) as r, open(kelias + ".dalis", "wb") as f:
        f.write(r.read())
    os.replace(kelias + ".dalis", kelias)
    print(f"   parsiųsta: {os.path.basename(kelias)} ({os.path.getsize(kelias) / 1e6:.1f} MB)")


def main():
    a = argparse.ArgumentParser(description="EUREF RINEX failų parsisiuntimas")
    a.add_argument("--rinkinys", choices=sorted(RINKINIAI))
    a.add_argument("--metai", type=int)
    a.add_argument("--dienos", type=int, nargs="+")
    a.add_argument("--stotys", nargs="+", default=STOTYS)
    a.add_argument("--sarasas", action="store_true", help="tik parodyti Baltijos šalių stotis tą dieną")
    a.add_argument("--visos", action="store_true", help="parsisiųsti visas nurodytų šalių stotis")
    a.add_argument("--salys", nargs="+", default=["LTU", "LVA", "EST", "POL"], help="šalių kodai (su --visos)")
    a.add_argument("--aplankas", default="duomenys")
    arg = a.parse_args()

    if arg.rinkinys:
        darbai = RINKINIAI[arg.rinkinys]
    elif arg.metai and arg.dienos:
        darbai = [(arg.metai, d, "") for d in arg.dienos]
    else:
        a.error("nurodyk --rinkinys arba --metai ir --dienos")

    os.makedirs(arg.aplankas, exist_ok=True)
    norimos = {s.upper() for s in arg.stotys}
    for metai, diena, kodel in darbai:
        print(f"\n{metai}-{diena:03d} ({data_is_dienos(metai, diena)}) {kodel}")
        try:
            url, failai = failu_sarasas(metai, diena)
        except Exception as klaida:
            print(f"   nepavyko gauti sąrašo: {klaida}")
            continue
        if arg.sarasas:
            baltijos = [f for f in failai if f[6:9] in SALYS]
            print(f"   rasta {len(baltijos)} stočių")
            print("   " + "\n   ".join(baltijos) if baltijos else "   Baltijos šalių stočių nerasta")
            continue
        rasta = set()
        for f in failai:
            if (arg.visos and f[6:9] in arg.salys) or (not arg.visos and f[:4] in norimos):
                rasta.add(f[:4])
                try:
                    parsisiusti(url + f, os.path.join(arg.aplankas, f))
                except Exception as klaida:
                    print(f"   klaida {f}: {klaida}")
        if not arg.visos and norimos - rasta:
            print("   nėra šią dieną:", ", ".join(sorted(norimos - rasta)))
        # Navigacijos (efemeridžių) failas: iš jo skaičiuojamos palydovų kryptys (azimutas, aukštis)
        nav = NAVIGACIJA.format(metai=metai, diena=diena)
        try:
            parsisiusti(NAV_ARCHYVAS.format(metai=metai) + nav, os.path.join(arg.aplankas, nav))
        except Exception as klaida:
            print(f"   navigacijos failo nepavyko gauti ({klaida}) – palydovų kryptys nebus skaičiuojamos")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(1)
