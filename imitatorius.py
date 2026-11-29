"""Stoties (bokšto) imitatorius.

Groja tikrus stoties (RINEX) arba telefono (GnssLogger) įrašus taip, lyg duomenys ateitų gyvai,
ir kas epochą siunčia pasirašytą JSON eilutę Sargui per TCP.
Pagal scenarijaus failą gali įterpti simuliuotas atakas ir natūralius trikdžius.

Pavyzdžiai:
    python imitatorius.py duomenys/SWKI00POL_S_20263280000_01D_30S_MO.crx --nuo 12:30:00
    python imitatorius.py duomenys/LAMA00POL_R_20263280000_01D_30S_MO.crx --scenarijus konfig/scenarijus_demo.json
    python imitatorius.py duomenys/gnss_log_2026_11_28_11_11_10.txt --stotis KAUNAS-TEL   # GnssLogger failas
    adb shell 'tail -n +1 -f ...' | python imitatorius.py - --stotis Kaunas-gyvas   # gyvas telefonas

Svarbu: jokio tikro radijo siuntimo. Atakos yra tik skaičių pakeitimai duomenyse.
"""
import argparse
import copy
import json
import math
import random
import socket
import sys
import time
import zlib
from datetime import datetime, timezone

from bendra import atstumas_km, pasirasyti, skaityti_stotis
from skaitytuvai import gnsslogger_epochos, skaityti_faila


# ------------------------------------------------------------------ įvykių modeliai

def _pasirinktas(nr, dalis, sekla):
    """Deterministiškai parenka dalį palydovų (kad tas pats palydovas būtų paveiktas visą laiką)."""
    return (zlib.crc32(f"{nr}-{sekla}".encode()) % 1000) / 1000 < dalis


def taikyti_ivykius(epocha, k, ivykiai, stotis, lat, lon, rng):
    """Pakeičia epochą pagal aktyvius scenarijaus įvykius. Grąžina aktyvių įvykių sąrašą (tiesai)."""
    aktyvus = []
    for iv in ivykiai:
        nuo, trukme = iv["nuo_epochos"], iv["trukme_epochu"]
        if not (nuo <= k < nuo + trukme):
            continue
        n = k - nuo                                 # kelinta įvykio epocha
        tipas = iv["tipas"]
        if iv.get("stotis") and iv["stotis"] != stotis:
            continue
        paveikta = False

        if tipas == "trukdymas":
            # Trukdymo stiprumas silpnėja su atstumu: poveikis = galia - 20*log10(atstumas)
            s = iv["saltinis"]
            if "kelias" in iv:                      # judantis trukdytuvas (automobilyje)
                taskai = iv["kelias"]
                s = taskai[min(int(n * len(taskai) / trukme), len(taskai) - 1)]
            d = max(atstumas_km(lat, lon, s["lat"], s["lon"]), 0.05)
            poveikis = iv.get("galia_db", 52) - 20 * math.log10(d)
            if poveikis > 0.5:
                juostos = set(iv.get("juostos", ["1", "2"]))
                liko = []
                for p in epocha["palydovai"]:
                    if p["juosta"] in juostos:
                        p["stiprumas"] = round(p["stiprumas"] - poveikis + rng.gauss(0, 0.3), 2)
                        if p["stiprumas"] < 20:     # per silpnas -> imtuvas palydovą praranda
                            continue
                    liko.append(p)
                epocha["palydovai"] = liko
                if epocha.get("stiprinimas_db"):
                    # AGC seka visą galią juostoje (triukšmas + trukdis). Signalo ir triukšmo santykis krenta
                    # tiek pat, kiek pakyla bendra galia, todėl AGC sumažėja maždaug tiek pat dB.
                    for raktas in epocha["stiprinimas_db"]:
                        if raktas[-1] in juostos:          # raktas pvz. "G1": paskutinis simbolis – juosta
                            epocha["stiprinimas_db"][raktas] = round(epocha["stiprinimas_db"][raktas] - poveikis, 2)
                paveikta = True

        elif tipas == "klastojimas":
            # Netikri L1 signalai: visi vienodai stiprūs, padėtis tempiama į tikslą, laikas stumiamas
            c = iv["centras"]
            if atstumas_km(lat, lon, c["lat"], c["lon"]) <= iv.get("spindulys_km", 200):
                juostos = set(iv.get("juostos", ["1"]))
                for p in epocha["palydovai"]:
                    if p["juosta"] in juostos:
                        p["stiprumas"] = round(iv.get("stiprumas_dbhz", 50) + rng.gauss(0, 0.4), 2)
                tikslas = iv.get("tikslas", c)
                dalis = min(1.0, (n + 1) * iv.get("greitis_km_epochai", 3) /
                            max(atstumas_km(lat, lon, tikslas["lat"], tikslas["lon"]), 0.001))
                epocha["padetis"] = {"lat": lat + (tikslas["lat"] - lat) * dalis,
                                     "lon": lon + (tikslas["lon"] - lon) * dalis}
                if epocha.get("laikrodis"):
                    poslinkis = min((n + 1) * iv.get("laiko_stumimas_ns_epochai", 50_000), 300e9)  # iki 5 min
                    epocha["laikrodis"]["poslinkis_ns"] += poslinkis
                if epocha.get("stiprinimas_db"):
                    for raktas in epocha["stiprinimas_db"]:
                        if raktas[-1] in juostos:
                            epocha["stiprinimas_db"][raktas] -= 5
                paveikta = True

        elif tipas == "sniegas":
            # Sniegas ant antenos: visos juostos silpnėja palaipsniui
            gylis = iv.get("gylis_db", 6) * min(1.0, (n + 1) / iv.get("rampa_epochu", 8))
            for p in epocha["palydovai"]:
                p["stiprumas"] = round(p["stiprumas"] - gylis + rng.gauss(0, 0.2), 2)
            paveikta = True

        elif tipas == "atspindys":
            # Dalis palydovų (pvz. už pastato) svyruoja visose juostose
            for p in epocha["palydovai"]:
                if _pasirinktas(p["nr"] * 10 + ord(p["sistema"]), iv.get("dalis", 0.3), stotis):
                    p["stiprumas"] = round(p["stiprumas"] + 6 * math.sin(n * 1.7 + p["nr"]), 2)
            paveikta = True

        elif tipas == "irangos_gedimas":
            # Staigus visų juostų kritimas ir dalies palydovų praradimas
            liko = []
            for p in epocha["palydovai"]:
                if _pasirinktas(p["nr"] * 10 + ord(p["sistema"]), iv.get("prarasta_dalis", 0.4), stotis + "g"):
                    continue
                p["stiprumas"] = round(p["stiprumas"] - iv.get("gylis_db", 8), 2)
                liko.append(p)
            epocha["palydovai"] = liko
            paveikta = True

        elif tipas == "kosminiai_orai":
            # Jonosferos audra: visur, visos juostos; žemesni dažniai (L5, L2) nukenčia kiek labiau
            pagr = iv.get("gylis_db", 4) + rng.gauss(0, 0.3)
            for p in epocha["palydovai"]:
                koef = 1.0 if p["juosta"] == "1" else 1.25
                p["stiprumas"] = round(p["stiprumas"] - pagr * koef + rng.gauss(0, 0.8), 2)
            paveikta = True

        if paveikta:
            aktyvus.append(tipas)
    return aktyvus


# ------------------------------------------------------------------ pagrindinė dalis

def prisijungti(adresas, prievadas):
    for _ in range(30):
        try:
            return socket.create_connection((adresas, prievadas))
        except OSError:
            time.sleep(0.5)
    sys.exit(f"Nepavyko prisijungti prie Sargo {adresas}:{prievadas}")


def main():
    a = argparse.ArgumentParser(description="GNSS stoties / bokšto imitatorius")
    a.add_argument("failas", help="RINEX (.crx/.rnx), GnssLogger (.txt) arba '-' gyvam srautui")
    a.add_argument("--stotis", help="stoties pavadinimas (numatytas – iš failo)")
    a.add_argument("--nuo", default=None, help="nuo kurio laiko groti, pvz. 12:30:00 (UTC)")
    a.add_argument("--greitis", type=float, default=1.0, help="kiek realių sekundžių trunka viena epocha")
    a.add_argument("--pradzia-unix", type=float, default=None, help="bendras startas (kad stotys būtų sinchroniškos)")
    a.add_argument("--epochu", type=int, default=None, help="kiek epochų siųsti")
    a.add_argument("--scenarijus", default=None, help="JSON failas su įvykiais")
    a.add_argument("--tiesa", default=None, help="kur rašyti tikrų įvykių žurnalą (aptikimo laikui matuoti)")
    a.add_argument("--adresas", default="127.0.0.1")
    a.add_argument("--prievadas", type=int, default=7000)
    a.add_argument("--be-tinklo", action="store_true", help="spausdinti JSON į ekraną, ne siųsti")
    arg = a.parse_args()

    stotys = skaityti_stotis()
    gyvai = arg.failas == "-"
    if gyvai:
        info, epochos = {"kodas": arg.stotis or "telefonas", "intervalas_s": 1.0}, gnsslogger_epochos(sys.stdin)
    else:
        info, epochos = skaityti_faila(arg.failas)     # RINEX (.crx/.rnx/.gz) arba GnssLogger (.txt)
    kodas = arg.stotis or info["kodas"]
    lat = info.get("platuma") or stotys.get(kodas, {}).get("platuma")
    lon = info.get("ilguma") or stotys.get(kodas, {}).get("ilguma")
    if not gyvai and arg.nuo:
        epochos = [e for e in epochos if e["laikas"][11:19] >= arg.nuo]
    if not gyvai and arg.epochu:
        epochos = epochos[:arg.epochu]

    ivykiai = json.load(open(arg.scenarijus, encoding="utf-8"))["ivykiai"] if arg.scenarijus else []
    rng = random.Random(zlib.crc32(kodas.encode()))
    rysys = None if arg.be_tinklo else prisijungti(arg.adresas, arg.prievadas)
    tiesa = open(arg.tiesa, "a", encoding="utf-8") if arg.tiesa else None
    pradzia = arg.pradzia_unix or time.time()
    print(f"[{kodas}] groju {'gyvai' if gyvai else len(epochos)} epochų, intervalas {info['intervalas_s']} s", file=sys.stderr)

    for k, e in enumerate(epochos):
        if not gyvai:                                   # laukiame savo eilės (sinchronizacija)
            laukti = pradzia + k * arg.greitis - time.time()
            if laukti > 0:
                time.sleep(laukti)
        e = copy.deepcopy(e)
        # Stotys RINEX faile neturi padėties ir laikrodžio sprendinio, todėl juos imituojame:
        # tikra stoties vieta + mažas triukšmas, laikrodis be nuokrypio. Signalų stiprumai – tikri.
        if e["padetis"] is None and lat is not None:
            e["padetis"] = {"lat": lat + rng.gauss(0, 3e-6), "lon": lon + rng.gauss(0, 5e-6)}
        if e["laikrodis"] is None:
            e["laikrodis"] = {"poslinkis_ns": rng.gauss(0, 5), "drift_ns_s": 0.0,
                              "laikas_ns": k * info["intervalas_s"] * 1e9}
        aktyvus = taikyti_ivykius(e, k, ivykiai, kodas, lat, lon, rng) if ivykiai and lat is not None else []
        zinute = {"bokstas": kodas, "laikas": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "duomenu_laikas": e["laikas"], "epocha": k, "intervalas_s": info["intervalas_s"],
                  "palydovai": e["palydovai"], "padetis": e["padetis"], "laikrodis": e["laikrodis"],
                  "stiprinimas_db": e["stiprinimas_db"]}
        if aktyvus:
            zinute["imituota"] = aktyvus        # skydelis ir Wazuh turi žinoti, kad tai ne tikri duomenys
        if lat is not None and info["intervalas_s"] >= 10:
            # Stoties vieta (iš RINEX antraštės): Sargas ją naudoja, kai stoties nėra konfig/stotys.csv
            zinute["stoties_vieta"] = {"lat": round(lat, 5), "lon": round(lon, 5)}
        if tiesa and aktyvus:
            tiesa.write(json.dumps({"stotis": kodas, "epocha": k, "tipai": aktyvus, "unix": time.time()}) + "\n")
            tiesa.flush()
        eilute = pasirasyti(zinute)
        if rysys:
            try:
                rysys.sendall((eilute + "\n").encode())
            except OSError:
                sys.exit(f"[{kodas}] ryšys su Sargu nutrūko")
        else:
            print(eilute)
    if rysys:
        rysys.close()


if __name__ == "__main__":
    main()
