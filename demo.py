"""Visos grandinės demonstracija vienu paleidimu.

    python demo.py                     # visos stotys iš duomenys/*.crx, 1 epocha per sekundę (~3 min)
    python demo.py --greitis 0.5       # dvigubai greičiau
    python demo.py --telefonas duomenys/gnss_log_2021_12_30_15_32_49.txt   # konkretus telefono įrašas
    python demo.py --be-telefono       # tik stotys
    python demo.py --skydelis          # kartu atidaro skydelį naršyklėje (http://127.0.0.1:8080)

Telefono įrašai (GnssLogger .txt) duomenys/ aplanke randami automatiškai: visi failai, kurių pavadinime
yra "gnss_log" (pvz. gnss_log_2021_12_30_15_32_49.txt arba prie_ktu_gnss_log_....txt).
Pirmas tampa KAUNAS-TEL ("Kauno bokštas", jam galioja dangaus kaukė), kiti KAUNAS-TEL2, KAUNAS-TEL3 ...

Ką daro:
  1. Paleidžia Sargą (sargas.py).
  2. Paleidžia po imitatorių kiekvienai stočiai, visi groja sinchroniškai nuo 12:30:00 UTC.
  3. Kosminių orų metu į konfig/kp.json įrašo Kp=7 (imituoja NOAA duomenis).
  4. Pabaigoje palygina įspėjimus su tikrais įvykiais ir parodo aptikimo laiką.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import threading
import time

SCENARIJUS = "konfig/scenarijus_demo.json"
KP_FAILAS = "konfig/kp.json"
ISPEJIMAI = "ispejimai.jsonl"
TIESA = "tiesa.jsonl"
TELEFONO_KELIAS = "duomenys/*gnss_log*.txt"     # GnssLogger įrašai, pvz. gnss_log_2021_12_30_15_32_49.txt


def rasyti_kp(kp):
    with open(KP_FAILAS, "w") as f:
        json.dump({"kp": kp}, f)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--greitis", type=float, default=1.0)
    a.add_argument("--telefonas", default=None, help="konkretus GnssLogger .txt failas (kitaip imami visi " + TELEFONO_KELIAS + ")")
    a.add_argument("--be-telefono", action="store_true", help="nejungti telefono įrašų")
    a.add_argument("--epochu", type=int, default=None)
    a.add_argument("--skydelis", action="store_true", help="paleisti skydelį naršyklėje (skydelis.py)")
    a.add_argument("--telefonu-scenarijus", action="store_true",
                   help="imituotus įvykius taikyti ir telefonams (pagal nutylėjimą telefonai grojami be jų – tik tikri įrašai)")
    a.add_argument("--prievadas", type=int, default=8080, help="skydelio prievadas")
    arg = a.parse_args()

    sc = json.load(open(SCENARIJUS, encoding="utf-8"))
    epochu = arg.epochu or sc["epochu"]
    for f in (ISPEJIMAI, TIESA):
        if os.path.exists(f):
            os.remove(f)
    rasyti_kp(2)

    py = sys.executable
    procesai = [subprocess.Popen([py, "sargas.py", "--kp-failas", KP_FAILAS, "--isvestis", ISPEJIMAI])]
    skydelis = None
    if arg.skydelis:
        skydelis = subprocess.Popen([py, "skydelis.py", "--ispejimai", ISPEJIMAI, "--prievadas", str(arg.prievadas), "--atidaryti"])
        time.sleep(2)                                      # kad naršyklė spėtų atsidaryti iki pirmų įvykių
    time.sleep(1.5)
    t0 = time.time() + 4                                   # bendras startas visiems imitatoriams
    diena = sc.get("diena", "2026328")          # tik scenarijaus dienos failai (gali būti ir kitų dienų)
    failai = sorted(f for f in glob.glob(f"duomenys/*_{diena}*_MO.*") if f.endswith((".crx", ".crx.gz", ".rnx")))
    for f in failai:
        procesai.append(subprocess.Popen(
            [py, "imitatorius.py", f, "--nuo", sc["pradzios_laikas"], "--epochu", str(epochu),
             "--greitis", str(arg.greitis), "--pradzia-unix", str(t0),
             "--scenarijus", SCENARIJUS, "--tiesa", TIESA]))
    if arg.be_telefono:
        telefonai = []
    elif arg.telefonas:
        telefonai = [arg.telefonas]
    else:
        telefonai = sorted(glob.glob(TELEFONO_KELIAS))
    for i, f in enumerate(telefonai, start=1):
        stotis = "KAUNAS-TEL" if i == 1 else f"KAUNAS-TEL{i}"
        print(f"Telefono įrašas: {f} -> {stotis}")
        # Scenarijus kurtas stotims (30 s epochos): telefone (1 s) imituota ataka "įvyktų" po 2 min nuo įrašo
        # pradžios, ir tikri telefono duomenys atrodytų kaip ataka. Todėl telefonai pagal nutylėjimą – be imitacijų.
        scenarijus = ["--scenarijus", SCENARIJUS, "--tiesa", TIESA] if arg.telefonu_scenarijus else []
        procesai.append(subprocess.Popen(
            [py, "imitatorius.py", f, "--stotis", stotis, "--epochu", str(epochu),
             "--greitis", str(arg.greitis), "--pradzia-unix", str(t0)] + scenarijus))
    if not failai and not telefonai:
        procesai[0].terminate()
        sys.exit("duomenys/ aplanke nerasta nei stočių RINEX failų, nei GnssLogger .txt įrašų.")

    # Kp keičiamas kosminių orų įvykio metu (imituoja NOAA duomenų srautą)
    def kp_valdymas():
        for iv in sc["ivykiai"]:
            if iv["tipas"] == "kosminiai_orai":
                time.sleep(max(0, t0 + (iv["nuo_epochos"] - 2) * arg.greitis - time.time()))
                rasyti_kp(iv.get("kp", 7))
                time.sleep(max(0, t0 + (iv["nuo_epochos"] + iv["trukme_epochu"] + 4) * arg.greitis - time.time()))
                rasyti_kp(2)
    threading.Thread(target=kp_valdymas, daemon=True).start()

    try:
        for p in procesai[1:]:
            p.wait()
        time.sleep(1.5)
    finally:
        procesai[0].terminate()

    ataskaita(sc, t0, arg.greitis)
    if skydelis:
        print(f"\nSkydelis vis dar veikia: http://127.0.0.1:{arg.prievadas}  (baigti – Ctrl+C)")
        try:
            skydelis.wait()
        except KeyboardInterrupt:
            skydelis.terminate()


def ataskaita(sc, t0, greitis):
    """Kiekvienam įvykiui: ką nusprendė Sargas ir per kiek epochų."""
    ispejimai = [json.loads(l) for l in open(ISPEJIMAI, encoding="utf-8")] if os.path.exists(ISPEJIMAI) else []

    def epocha(ip):
        # duomenų laikas -> epochos numeris nuo 12:30:00
        hh, mm, ss = map(int, ip.get("duomenu_laikas", "T00:00:00Z")[11:19].split(":"))
        h0, m0, s0 = map(int, sc["pradzios_laikas"].split(":"))
        return ((hh - h0) * 3600 + (mm - m0) * 60 + (ss - s0)) // 30

    def intervalas(ip):
        # epochos ilgis sekundėmis: stotims 30 s, telefonui 1 s (senesniuose įspėjimuose lauko nėra)
        if ip.get("intervalas_s"):
            return float(ip["intervalas_s"])
        return 1.0 if str(ip.get("stotis", "")).upper().startswith("KAUNAS-TEL") else 30.0

    stoties = [ip for ip in ispejimai if intervalas(ip) >= 10]
    telefono = [ip for ip in ispejimai if intervalas(ip) < 10]

    print("\n" + "=" * 100)
    print(f"{'Įvykis':<62} {'Tikėtina':<24} {'Sargo išvada':<24} Aptikta per")
    print("-" * 100)
    visi = [dict(iv, tikras=False) for iv in sc["ivykiai"]] + [dict(iv, tikras=True) for iv in sc.get("tikri_ivykiai", [])]
    for iv in sorted(visi, key=lambda x: x["nuo_epochos"]):
        nuo, iki = iv["nuo_epochos"], iv["nuo_epochos"] + iv["trukme_epochu"] + 2
        tinkami = []
        for ip in stoties:          # scenarijaus epochos yra 30 s stočių epochos; telefono epochos – sekundės
            if ip["tipas"] in ("atsistatė", "regioninė_ataka_baigėsi"):
                continue
            if ip["stotis"] not in ("REGIONAS", "TINKLAS") and iv.get("stotis") and ip["stotis"] != iv["stotis"]:
                continue
            e = ip.get("epocha")
            if e is None:
                continue
            if nuo <= e <= iki:
                tinkami.append((e, ip))
        if tinkami:
            e, ip = min(tinkami, key=lambda x: (x[0], -x[1]["lygis"]))
            isvada = max((x[1] for x in tinkami), key=lambda x: x["lygis"])["tipas"]
            n = e - nuo + 1
            kada = f"{n} ep. ({n * intervalas(ip):.0f} s duomenų)"
        else:
            isvada, kada = "—", "neaptikta"
        zyme = "★ " if iv["tikras"] else ""
        print(f"{zyme + iv['pavadinimas'][:60]:<62} {iv['tiketina']:<24} {isvada:<24} {kada}")
    if telefono:
        print("-" * 100)
        print("Telefono įrašai (1 s epochos, laikas nuo įrašo pradžios):")
        for ip in telefono:
            if ip["tipas"] == "atsistatė" or ip.get("epocha") is None:
                continue
            s = ip["epocha"] * intervalas(ip)
            print(f"  {ip['stotis']:<14} {ip['tipas']:<24} lygis {ip['lygis']:<3} po {s:.0f} s "
                  f"({ip.get('duomenu_laikas', '')[11:19]} UTC)")
    aukšti = [ip for ip in ispejimai if ip["lygis"] >= 10]
    print("-" * 100)
    print(f"Iš viso įspėjimų: {len(ispejimai)}, iš jų aliarmų (lygis ≥ 10): {len(aukšti)}. ★ = tikras įvykis tikruose duomenyse.")


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    main()
