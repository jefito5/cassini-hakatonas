"""Visų taisyklių (R1–R19) patikra stočių RINEX ir telefonų GnssLogger failams – ta pati logika kaip Sarge,
tik be tinklo. Parodo, kas būtų nusiųsta į Wazuh.

Paleidimas (iš projekto aplanko):
    python analize/stociu_taisykles.py duomenys/*.crx.gz
    python analize/stociu_taisykles.py duomenys/*2026328* --isvestis analize/taisykles_328.csv
    python analize/stociu_taisykles.py duomenys/*.txt --isvestis analize/taisykles_telefonai.csv   # GnssLogger
    python analize/stociu_taisykles.py duomenys/*MO.crx.gz --lygiagreciai 1      # vienu procesu (pagal nutylėjimą – visais branduoliais)

Ką daro:
  1. Kiekvienai stoties parai paleidžia aptikimas.Stotis (taisyklės, pasitikėjimo balas, patvirtinimas).
     Jei yra ir ankstesnės paros failas, jis naudojamas kaip siderinė bazė (R14).
     Jei duomenys/ yra tos dienos navigacijos failas (BRDC..._MN.rnx.gz), skaičiuojamos palydovų kryptys.
  2. Suskaičiuoja, kiek epochų suveikė kiekviena taisyklė (dar prieš patvirtinimą).
  3. Išrašo patvirtintus įvykius: vienas fizinis įvykis = viena eilutė, net jei priežastis viduje keitėsi.
  4. Kelių stočių koreliacija pagal DUOMENŲ laiką (kaip sargas.py):
       - regioninis trukdymas / klastojimas: ≥ 2 stotys vienu metu atakos būsenoje;
       - platus natūralus trikdis: ≥ 60 % stočių vienu metu natūralioje būsenoje (visos juostos);
       - palydovo gedimas: tas pats palydovas krito ≥ 3 stotyse vienu metu.
  5. Įvykius įrašo į CSV (numatytai analize/taisykles_rezultatai.csv) – projekto katalogų neperrašo.

Stočių RINEX failuose nėra AGC (R7), padėties sprendinio (R3) ir telefono laikrodžio; stotims laikrodžio
šuolis (R6) skaičiuojamas iš pseudoatstumų ir orbitų.
"""
import csv
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aptikimas import LYGIAI, Stotis, palydovu_gedimai, siderine_baze  # noqa: E402
from dangaus_kauke import skaityti_kaukes  # noqa: E402
from skaitytuvai import skaityti_faila, telefono_pavadinimas, yra_gnsslogger  # noqa: E402

TAISYKLES = ["R1", "R2", "R3", "R6", "R7", "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15", "R16", "R17",
             "R18", "R19", "L1_sustiprejo"]
TIK_TELEFONUI = {"R7", "R18", "R19"}
TIK_STOCIAI = {"R12", "R13", "R17"}
ATAKOS = ("trukdymas", "klastojimas")
NATURALIOS = ("sniegas_ar_apledejimas", "irangos_gedimas", "jonosferos_trikdis")


def diena_is_vardo(kelias):
    if yra_gnsslogger(kelias):
        return "telefonas:" + telefono_pavadinimas(kelias)
    m = re.search(r"_(\d{4})(\d{3})0000_", os.path.basename(kelias))
    return f"{m.group(1)}-{m.group(2)}" if m else "?"


def vakar_diena(diena):
    try:
        m, d = map(int, diena.split("-"))
    except ValueError:
        return None
    v = date(m, 1, 1) + timedelta(days=d - 2)
    return f"{v.year}-{v.timetuple().tm_yday:03d}"


def analizuoti_faila(kelias, kaukes, vakar=None, info_epochos=None):
    info, epochos = info_epochos or skaityti_faila(kelias)
    kodas = info["kodas"]
    st = Stotis(kodas, info.get("platuma"), info.get("ilguma"), info["intervalas_s"], kaukes.get(kodas), vakar=vakar)
    suveikimai = Counter()
    busenos, rezultatai = {}, {}
    ivykiai, atviras = [], None
    for e in epochos:
        r = st.analizuoti(e)
        suveikimai.update(r["taisykles"])
        rezultatai[e["laikas"]] = r
        if atviras:                                    # kaupiame, kas vyko įvykio metu
            atviras["_taisykles"].update(r["taisykles"])
            atviras["pasitikejimas"] = max(atviras["pasitikejimas"], r.get("pasitikejimas", 0))
        iv = st.patvirtinti(r)
        if iv:
            if atviras:
                atviras["pabaiga"] = e["laikas"]
                if iv["nauja"] != "normalu":
                    atviras["eskaluota_i"] = iv["nauja"]
                ivykiai.append(atviras)
                atviras = None
            if iv["nauja"] != "normalu":
                atviras = {"stotis": kodas, "pradzia": e["laikas"], "pabaiga": None, "priezastis": iv["nauja"],
                           "lygis": LYGIAI[iv["nauja"]], "pasitikejimas": r.get("pasitikejimas", 0),
                           "_taisykles": Counter(r["taisykles"]),
                           "juostu_pokytis_db": r["rodikliai"].get("juostu_pokytis_db"),
                           "sistemu_l1_pokytis_db": r["rodikliai"].get("sistemu_l1_pokytis_db"),
                           "nukentejo": r["rodikliai"].get("nukentejo", "") or ",".join(r["rodikliai"].get("agc_juostos", []))}
        busenos[e["laikas"]] = st.busena
    if atviras:
        atviras["pabaiga"] = epochos[-1]["laikas"] + " (paros pabaiga)"
        ivykiai.append(atviras)
    for iv in ivykiai:
        iv["trukme_s"] = _trukme(iv["pradzia"], iv["pabaiga"])
        iv["taisykles"] = " ".join(t for t, _ in iv.pop("_taisykles").most_common())
    return info, epochos, suveikimai, ivykiai, busenos, rezultatai


def _trukme(a, b):
    try:
        ta = datetime.fromisoformat(a.replace("Z", "+00:00"))
        tb = datetime.fromisoformat(b.split()[0].replace("Z", "+00:00"))
        return int((tb - ta).total_seconds())
    except ValueError:
        return ""


def koreliacija(laiko_juosta, rezultatai_laike):
    """laiko_juosta: laikas -> {stotis: būsena}. Grąžina regioninius įvykius ir palydovų gedimus."""
    regioniniai, regionas, platus = [], None, None
    for laikas in sorted(laiko_juosta):
        b = laiko_juosta[laikas]
        if len(b) < 3:
            continue
        atak = frozenset(k for k, v in b.items() if v in ATAKOS)
        nat = {k for k, v in b.items() if v in NATURALIOS}
        if len(atak) >= 2:
            if regionas is None:
                tipas = "regioninis_klastojimas" if any(b[k] == "klastojimas" for k in atak) else "regioninis_trukdymas"
                regionas = {"tipas": tipas, "pradzia": laikas, "stotys": set(atak)}
            else:
                regionas["stotys"] |= atak
        elif regionas:
            regionas["pabaiga"] = laikas
            regioniniai.append(regionas)
            regionas = None
        if len(nat) >= 0.6 * len(b):
            if platus is None:
                platus = {"tipas": "platus_naturalus_trikdis", "pradzia": laikas, "stotys": set(nat)}
            else:
                platus["stotys"] |= nat
        elif platus and len(nat) < 0.3 * len(b):
            platus["pabaiga"] = laikas
            regioniniai.append(platus)
            platus = None
    for liko in (regionas, platus):
        if liko:
            liko["pabaiga"] = "paros pabaiga"
            regioniniai.append(liko)
    # Palydovų gedimai: sujungiame iš eilės einančias epochas
    gedimai = {}
    for laikas in sorted(rezultatai_laike):
        for s, stotys in palydovu_gedimai(rezultatai_laike[laikas]).items():
            g = gedimai.get(s)
            if g and g["_paskutinis"] >= laikas[:15]:     # tęsiasi (tame pačiame ~10 min intervale)
                g["stotys"] |= set(stotys)
                g["pabaiga"] = laikas
            else:
                if g:
                    regioniniai.append(g)
                gedimai[s] = {"tipas": f"palydovo_gedimas {s}", "pradzia": laikas, "pabaiga": laikas,
                              "stotys": set(stotys)}
            gedimai[s]["_paskutinis"] = laikas[:15]
    regioniniai += gedimai.values()
    return regioniniai


def _vakar_failas(f, visi):
    """To paties imtuvo ankstesnės paros failas (siderinei bazei R14), jei jis yra tarp analizuojamų."""
    if yra_gnsslogger(f):
        return None
    vakar = vakar_diena(diena_is_vardo(f))
    kodas = os.path.basename(f)[:4]
    return next((g for g in visi if os.path.basename(g)[:4] == kodas and diena_is_vardo(g) == vakar), None)


def _darbas(uzduotis):
    """Vieno failo analizė (gali vykti atskirame procese). Grąžina tik tai, ko reikia ataskaitai."""
    f, vakar_f = uzduotis
    vakar = None
    if vakar_f:
        info_v, ep_v = skaityti_faila(vakar_f)
        vakar = siderine_baze(ep_v, info_v["intervalas_s"])
    info, epochos, sv, ivykiai, busenos, rez = analizuoti_faila(f, skaityti_kaukes(), vakar)
    krite = {laikas: {"stotis": r["stotis"],
                      "rodikliai": {"stipriai_krite_palydovai": r["rodikliai"]["stipriai_krite_palydovai"]}}
             for laikas, r in rez.items() if r["rodikliai"].get("stipriai_krite_palydovai")}
    return {"f": f, "kodas": info["kodas"], "data": epochos[0]["laikas"][:10] if epochos else "?", "n": len(epochos),
            "sv": sv, "ivykiai": ivykiai, "busenos": busenos, "krite": krite, "telefonas": yra_gnsslogger(f),
            "vakar": bool(vakar), "kryptys": info.get("kryptys_is")}


def main():
    args = sys.argv[1:]
    isvestis = "analize/taisykles_rezultatai.csv"
    if "--isvestis" in args:
        i = args.index("--isvestis")
        isvestis = args[i + 1]
        del args[i:i + 2]
    procesu = max(1, (os.cpu_count() or 2) - 1)      # pagal nutylėjimą – visi branduoliai, išskyrus vieną
    if "--lygiagreciai" in args:
        i = args.index("--lygiagreciai")
        procesu = int(args[i + 1])
        del args[i:i + 2]
    failai = sorted(f for f in args if "_MN.rnx" not in f)       # navigacijos failai – ne stebėjimai
    if not failai:
        sys.exit(__doc__)

    uzduotys = [(f, _vakar_failas(f, failai)) for f in failai]
    procesu = min(procesu, len(uzduotys))
    pagal_diena = defaultdict(list)

    def priimti(nr, x):
        pagal_diena[diena_is_vardo(x["f"])].append(x)
        print(f"  [{nr}/{len(uzduotys)}] {x['data']} {x['kodas']}: įvykių {len(x['ivykiai'])}"
              f"{', siderinė bazė' if x['vakar'] else ''}{', kryptys' if x['kryptys'] else ''}", file=sys.stderr, flush=True)

    if procesu > 1:
        from multiprocessing import Pool
        with Pool(procesu) as pool:
            for nr, x in enumerate(pool.imap_unordered(_darbas, uzduotys), start=1):
                priimti(nr, x)
    else:
        for nr, u in enumerate(uzduotys, start=1):
            priimti(nr, _darbas(u))
    for d in pagal_diena.values():
        d.sort(key=lambda x: x["f"])                  # tvarka nepriklauso nuo to, kuris procesas baigė pirmas

    visi_ivykiai, visi_regioniniai, lentele = [], [], []
    for diena in sorted(pagal_diena):
        laiko_juosta, rezultatai_laike = defaultdict(dict), defaultdict(list)
        for x in pagal_diena[diena]:
            for laikas, b in x["busenos"].items():
                laiko_juosta[laikas][x["kodas"]] = b
            for laikas, r in x["krite"].items():
                rezultatai_laike[laikas].append(r)
            visi_ivykiai += x["ivykiai"]
            lentele.append((x["data"], x["kodas"], x["n"], x["sv"], x["ivykiai"], x["telefonas"], x["vakar"], x["kryptys"]))
        visi_regioniniai += koreliacija(laiko_juosta, rezultatai_laike)

    # 1. Taisyklių suveikimai (epochų skaičius, prieš patvirtinimą)
    trump = {"L1_sustiprejo": "L1+"}
    print("\nTAISYKLIŲ SUVEIKIMAI (kiek epochų suveikė, prieš patvirtinimą; '–' = šiam imtuvui taisyklė netaikoma)")
    print(f"{'Data':<11}{'Stotis':<10}{'Epoch.':>7}" + "".join(f"{trump.get(t, t):>5}" for t in TAISYKLES) + "  Įvyk.")
    for data, kodas, n, sv, iv, telefonas, vakar, kryptys in lentele:
        netaikoma = TIK_STOCIAI if telefonas else TIK_TELEFONUI
        langeliai = "".join(f"{('–' if t in netaikoma else sv.get(t, 0)):>5}" for t in TAISYKLES)
        print(f"{data:<11}{kodas[:9]:<10}{n:>7}{langeliai}  {len(iv)}")

    # 2. Patvirtinti įvykiai
    print(f"\nPATVIRTINTI ĮVYKIAI ({len(visi_ivykiai)})   balas = pasitikėjimas, kad tai trukdymas/klastojimas (0–100)")
    print(f"{'Stotis':<10}{'Pradžia':<22}{'Trukmė':>8}  {'Priežastis':<26}{'Lyg.':>4}{'Balas':>6}  Taisyklės | L1 pagal sistemas, dB")
    for iv in sorted(visi_ivykiai, key=lambda x: (x["pradzia"], x["stotis"])):
        print(f"{iv['stotis'][:9]:<10}{iv['pradzia']:<22}{str(iv['trukme_s']) + ' s':>8}  {iv['priezastis']:<26}"
              f"{iv['lygis']:>4}{iv['pasitikejimas']:>6}  {iv['taisykles']} | {iv.get('sistemu_l1_pokytis_db') or ''}")
    pagal_priezasti = Counter(iv["priezastis"] for iv in visi_ivykiai)
    print("Pagal priežastį: " + ", ".join(f"{k} {v}" for k, v in pagal_priezasti.most_common()))
    wazuh = [iv for iv in visi_ivykiai if iv["lygis"] >= 10]
    print(f"Į Wazuh kaip ataka (lygis ≥ 10): {len(wazuh)}; tik žurnalui (lygis 3): {len(visi_ivykiai) - len(wazuh)}")

    # 3. Kelių stočių koreliacija
    print(f"\nKELIŲ STOČIŲ KORELIACIJA ({len(visi_regioniniai)})")
    if not visi_regioniniai:
        print("  Regioninių atakų, plataus natūralaus trikdžio ir palydovų gedimų nerasta – visi įvykiai vietiniai.")
    for r in sorted(visi_regioniniai, key=lambda x: x["pradzia"]):
        print(f"  {r['tipas']:<26} {r['pradzia']} – {r['pabaiga']}  stotys: {', '.join(sorted(r['stotys']))}")

    os.makedirs(os.path.dirname(isvestis) or ".", exist_ok=True)
    with open(isvestis, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["stotis", "pradzia", "pabaiga", "trukme_s", "priezastis", "eskaluota_i", "lygis",
                                          "pasitikejimas", "taisykles", "nukentejo", "juostu_pokytis_db",
                                          "sistemu_l1_pokytis_db"])
        w.writeheader()
        for iv in sorted(visi_ivykiai, key=lambda x: (x["pradzia"], x["stotis"])):
            w.writerow(iv)
    print(f"\nĮvykiai įrašyti: {isvestis}")


if __name__ == "__main__":
    main()
