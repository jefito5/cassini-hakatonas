"""Aptikimo tikslumo vertinimas: į tikrus stočių duomenis įterpiama daug atsitiktinių imituotų įvykių
(atakų ir natūralių trikdžių), ir skaičiuojama, kiek jų Sargas atpažino teisingai.

Paleidimas (iš projekto aplanko):
    python analize/vertinimas.py duomenys/*_202632[567]*MO.crx.gz
    python analize/vertinimas.py duomenys/*_2026325*MO.crx.gz --kiekis 30 --sekla 7
    python analize/vertinimas.py duomenys/*_2026325*MO.crx.gz --lygiagreciai 1    # vienu procesu (pagal nutylėjimą – visais branduoliais)

Ką matuoja:
  - atakos (trukdymas, klastojimas): ar kilo aliarmas (lygis ≥ 10) įvykio metu, ar teisinga klasė, per kiek epochų;
  - natūralūs įvykiai: ar NEKILO aliarmas (netikras aliarmas = klaida);
  - tikri duomenys be įterpimų: kiek aliarmų kyla už įterptų įvykių ribų (lyginama su švariu paleidimu,
    kad tikri trukdžiai duomenyse nebūtų laikomi klaida).

Svarbu: imituoti įvykiai yra mūsų pačių modeliai. Gerai išlaikytas testas reiškia, kad taisyklės atpažįsta
TOKIUS įvykius; tikrų atakų įvairovė didesnė. Todėl kartu žiūrime ir į netikrus aliarmus tikruose duomenyse.
"""
import argparse
import copy
import math
import os
import random
import re
import sys
import zlib
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aptikimas import Stotis, siderine_baze  # noqa: E402
from skaitytuvai import skaityti_rinex  # noqa: E402

ATAKOS = ("trukdymas", "klastojimas")

# Įvykių tipai: (pavadinimas, kokia išvada teisinga, generatorius parametrams)
TIPAI = {
    "L1 trukdys (platus)":        ("trukdymas", lambda r: {"juostos": {"1"}, "db": r.uniform(3, 12)}),
    "L1 trukdys (silpnas)":       ("trukdymas", lambda r: {"juostos": {"1"}, "db": r.uniform(2, 3.5)}),
    "1575 MHz siauras trukdys":   ("trukdymas", lambda r: {"juostos": {"1"}, "sistemos": {"G", "E", "J"}, "db": r.uniform(4, 12)}),
    "L1+L2 trukdys":              ("trukdymas", lambda r: {"juostos": {"1", "2"}, "db": r.uniform(4, 12)}),
    "L5 trukdys (aviacija)":      ("trukdymas", lambda r: {"juostos": {"5", "7"}, "db": r.uniform(4, 12)}),
    "Signalų klastojimas L1":     ("klastojimas", lambda r: {"stiprumas": r.uniform(47, 53)}),
    "Laiko klastojimas":          ("klastojimas", lambda r: {"m_epochai": r.choice([150, 400, 2000])}),
    "Sniegas":                    ("naturalus", lambda r: {"db": r.uniform(3, 8), "rampa": r.randint(3, 10)}),
    "Įrangos gedimas":            ("naturalus", lambda r: {"db": r.uniform(5, 12), "prarasta": r.uniform(0.1, 0.5)}),
    "Atspindžiai":                ("naturalus", lambda r: {"dalis": r.uniform(0.2, 0.4)}),
    "Kliūtis vienoje pusėje":     ("naturalus", lambda r: {"az": r.uniform(0, 360), "plotis": r.uniform(60, 120),
                                                           "el": r.uniform(25, 45), "db": r.uniform(6, 15)}),
    "Jonosferos audra":           ("naturalus", lambda r: {"db": r.uniform(2, 5)}),
    "Vieno palydovo gedimas":     ("naturalus", lambda r: {"db": r.uniform(8, 15)}),
}


def _trukme(rng, tipas):
    if tipas in ("Sniegas", "Kliūtis vienoje pusėje"):
        return rng.randint(8, 20)
    if tipas == "Laiko klastojimas":
        return rng.randint(4, 10)
    return rng.randint(1, 8)                       # trumpi trukdžiai – sunkiausia


def _h(*dalys):
    """Pastovi (tarp paleidimų) maiša: Python hash() kiekvieną kartą kitokia."""
    return zlib.crc32(repr(dalys).encode())


def taikyti(e, tipas, p, n, rng, sekla):
    """Pakeičia epochą e (jau nukopijuotą) pagal įvykį. n – kelinta įvykio epocha."""
    pal = e["palydovai"]
    if tipas in ("L1 trukdys (platus)", "L1 trukdys (silpnas)", "1575 MHz siauras trukdys", "L1+L2 trukdys",
                 "L5 trukdys (aviacija)"):
        # Trukdytuvas pakelia triukšmo lygį: visų tos juostos palydovų C/N0 krenta vienodai
        liko = []
        for s in pal:
            if s["juosta"] in p["juostos"] and ("sistemos" not in p or s["sistema"] in p["sistemos"]):
                s["stiprumas"] = round(s["stiprumas"] - p["db"] + rng.gauss(0, 0.3), 2)
                if s["stiprumas"] < 22:
                    continue                       # per silpnas – imtuvas palydovą praranda
                if "faze" in s and p["db"] > 6 and rng.random() < 0.3:
                    s["lli"] = True
            liko.append(s)
        e["palydovai"] = liko
    elif tipas == "Signalų klastojimas L1":
        for s in pal:
            if s["juosta"] == "1":
                s["stiprumas"] = round(p["stiprumas"] + rng.gauss(0, 0.5), 2)
    elif tipas == "Laiko klastojimas":
        for s in pal:
            if "pseudo" in s:
                s["pseudo"] += p["m_epochai"] * (n + 1)
    elif tipas == "Sniegas":
        gylis = p["db"] * min(1.0, (n + 1) / p["rampa"])
        for s in pal:
            s["stiprumas"] = round(s["stiprumas"] - gylis + rng.gauss(0, 0.2), 2)
    elif tipas == "Įrangos gedimas":
        liko = []
        for s in pal:
            if (_h(s["sistema"], s["nr"], sekla) % 1000) / 1000 < p["prarasta"]:
                continue
            s["stiprumas"] = round(s["stiprumas"] - p["db"], 2)
            liko.append(s)
        e["palydovai"] = liko
    elif tipas == "Atspindžiai":
        for s in pal:
            if (_h(s["sistema"], s["nr"], sekla) % 1000) / 1000 < p["dalis"]:
                s["stiprumas"] = round(s["stiprumas"] + 6 * math.sin(n * 1.7 + s["nr"]), 2)
    elif tipas == "Kliūtis vienoje pusėje":
        for s in pal:
            az, el = s.get("azimutas"), s.get("aukstis")
            if az is None:                         # be krypties (GLONASS, BeiDou): atsitiktinai ~ tokia pati dalis
                uz = (_h(s["sistema"], s["nr"], sekla) % 360) < p["plotis"] * 0.6
            else:
                uz = abs((az - p["az"] + 180) % 360 - 180) < p["plotis"] / 2 and el < p["el"]
            if uz:
                s["stiprumas"] = round(s["stiprumas"] - p["db"] + rng.gauss(0, 1), 2)
    elif tipas == "Jonosferos audra":
        for s in pal:
            koef = 1.0 if s["juosta"] == "1" else 1.25
            s["stiprumas"] = round(s["stiprumas"] - p["db"] * koef + rng.gauss(0, 0.8), 2)
            if "faze" in s:                        # scintiliacija: fazės svyravimai tarp juostų
                s["faze"] += rng.gauss(0, 3.0) * (1 if s["juosta"] == "1" else 1.3)
    elif tipas == "Vieno palydovo gedimas":
        aukstesni = [s for s in pal if s["sistema"] in "GE" and (s.get("aukstis") or 0) > 30]
        if aukstesni:
            tikslas = sorted({(s["sistema"], s["nr"]) for s in aukstesni})[sekla % len({(s["sistema"], s["nr"]) for s in aukstesni})]
            for s in pal:
                if (s["sistema"], s["nr"]) == tikslas:
                    s["stiprumas"] = round(s["stiprumas"] - p["db"], 2)


def paleisti(epochos, info, ivykiai, vakar, rng):
    """Paleidžia Stotis per parą su įterptais įvykiais. Grąžina [(epochos nr, rezultatas)] ir aliarmų epochas."""
    st = Stotis(info["kodas"], info.get("platuma"), info.get("ilguma"), info["intervalas_s"], vakar=vakar)
    pagal_epocha = {}
    for iv in ivykiai:
        for n in range(iv["trukme"]):
            pagal_epocha[iv["nuo"] + n] = (iv, n)
    busenos = []
    for k, e in enumerate(epochos):
        if k in pagal_epocha:
            iv, n = pagal_epocha[k]
            e = copy.deepcopy(e)
            taikyti(e, iv["tipas"], iv["param"], n, rng, iv["sekla"])
        r = st.analizuoti(e)
        st.patvirtinti(r)
        busenos.append((st.busena, r.get("pasitikejimas", 0), r["taisykles"], r["rodikliai"].get("juostu_pokytis_db"),
                        r["rodikliai"].get("sistemu_l1_pokytis_db")))
    return busenos


def pastebimumas(iv, juostos_imtuvo, sistemos_imtuvo):
    """Ar imtuvas apskritai gali pastebėti šį trukdį. Stotyse nėra AGC, todėl trukdys, apimantis VISAS
    imtuvo juostas, atrodo lygiai kaip sniegas ant antenos; o juostos, kurios imtuvas nemato, trukdžio nėra kaip matyti."""
    p = iv["param"]
    if "juostos" not in p:
        return "taip"
    paveiktos = set(p["juostos"]) & juostos_imtuvo
    if "sistemos" in p and not (set(p["sistemos"]) & sistemos_imtuvo):
        return "nematomas imtuvui"
    if not paveiktos:
        return "nematomas imtuvui"
    if juostos_imtuvo <= set(p["juostos"]):
        return "neatskiriamas be AGC"
    return "taip"


def vertinti(busenos, ivykiai):
    rez = []
    for iv in ivykiai:
        langas = busenos[iv["nuo"]: iv["nuo"] + iv["trukme"] + 2]
        aliarmai = [(i, x[0]) for i, x in enumerate(langas) if x[0] in ATAKOS]
        kodel = [(x[1], x[2], x[3], x[4]) for x in langas[:iv["trukme"]]]
        tikimasi = TIPAI[iv["tipas"]][0]
        if tikimasi in ATAKOS:
            aptikta = bool(aliarmai)
            teisinga = any(b == tikimasi for _, b in aliarmai)
            rez.append({"tipas": iv["tipas"], "ataka": True, "aptikta": aptikta, "teisinga": teisinga,
                        "per": aliarmai[0][0] + 1 if aliarmai else None, "param": iv["param"], "kodel": kodel,
                        "trukme": iv["trukme"]})
        else:
            rez.append({"tipas": iv["tipas"], "ataka": False, "netikras": bool(aliarmai), "param": iv["param"],
                        "kodel": kodel, "trukme": iv["trukme"]})
    return rez


def _vertinti_faila(uzduotis):
    """Vienos stoties paros vertinimas (gali vykti atskirame procese). Atsitiktinumas priklauso tik nuo
    sėklos ir failo vardo, todėl rezultatas nepriklauso nuo procesų skaičiaus."""
    f, kiekis, sekla = uzduotis
    rng = random.Random(f"{sekla}-{os.path.basename(f)}")
    info, epochos = skaityti_rinex(f)
    svarus = paleisti(epochos, info, [], None, rng)
    tikri = {k for k, x in enumerate(svarus) if x[0] in ATAKOS}
    tikru = sum(1 for k in range(1, len(svarus)) if svarus[k][0] in ATAKOS and svarus[k - 1][0] not in ATAKOS)
    tipai = list(TIPAI)
    ivykiai, k = [], 60
    while len(ivykiai) < kiekis and k < len(epochos) - 40:
        tipas = tipai[len(ivykiai) % len(tipai)] if len(ivykiai) < len(tipai) else rng.choice(tipai)
        trukme = _trukme(rng, tipas)
        if not any(t in tikri for t in range(k - 5, k + trukme + 5)):
            ivykiai.append({"tipas": tipas, "nuo": k, "trukme": trukme, "param": TIPAI[tipas][1](rng),
                            "sekla": rng.randint(0, 10 ** 6)})
        k += trukme + rng.randint(40, 80)
    busenos = paleisti(epochos, info, ivykiai, None, rng)
    rez = vertinti(busenos, ivykiai)
    juostos_imtuvo = {s["juosta"] for e in epochos[:200] for s in e["palydovai"]}
    sistemos_imtuvo = {s["sistema"] for e in epochos[:200] for s in e["palydovai"] if s["juosta"] == "1"}
    for x, iv in zip(rez, ivykiai):
        x["pastebimas"] = pastebimumas(iv, juostos_imtuvo, sistemos_imtuvo)
        x["stotis"] = info["kodas"]
    langai = {t for iv in ivykiai for t in range(iv["nuo"], iv["nuo"] + iv["trukme"] + 25)}
    papildomi = sum(1 for t in range(1, len(busenos)) if busenos[t][0] in ATAKOS and busenos[t - 1][0] not in ATAKOS
                    and t not in langai and t not in tikri)
    for x in rez:
        x.pop("kodel_full", None)
    return rez, tikru, papildomi, info["kodas"], epochos[0]["laikas"][:10] if epochos else "?", len(ivykiai)


def main():
    a = argparse.ArgumentParser(description="Sargo tikslumo vertinimas įterpiant imituotus įvykius")
    a.add_argument("failai", nargs="+")
    a.add_argument("--kiekis", type=int, default=26, help="kiek įvykių įterpti į kiekvieną stoties parą")
    a.add_argument("--sekla", type=int, default=1)
    a.add_argument("--tylus", action="store_true")
    a.add_argument("--klaidos", action="store_true", help="išspausdinti kiekvieną klaidą su suveikusiomis taisyklėmis")
    a.add_argument("--lygiagreciai", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                   help="kiek procesų naudoti (pagal nutylėjimą – visi branduoliai, išskyrus vieną)")
    arg = a.parse_args()
    failai = sorted(f for f in arg.failai if "_MN.rnx" not in f)

    uzduotys = [(f, arg.kiekis, arg.sekla) for f in failai]
    rezultatai = []
    if min(arg.lygiagreciai, len(uzduotys)) > 1:
        from multiprocessing import Pool
        with Pool(min(arg.lygiagreciai, len(uzduotys))) as pool:
            for x in pool.imap_unordered(_vertinti_faila, uzduotys):
                rezultatai.append(x)
                print(f"  [{len(rezultatai)}/{len(uzduotys)}] {x[3]} {x[4]}", file=sys.stderr, flush=True)
    else:
        for u in uzduotys:
            rezultatai.append(_vertinti_faila(u))
            print(f"  [{len(rezultatai)}/{len(uzduotys)}] {rezultatai[-1][3]} {rezultatai[-1][4]}", file=sys.stderr, flush=True)
    rezultatai.sort(key=lambda x: (x[3], x[4]))
    visi, realus_fa, tikru_sum = [], 0, 0
    realus_be = len(rezultatai)
    for rez, tikru, papildomi, kodas, data, n_iv in rezultatai:
        visi += rez
        tikru_sum += tikru
        realus_fa += papildomi
        if not arg.tylus:
            print(f"  {kodas} {data}: įvykių {n_iv}, aliarmų švariuose duomenyse {tikru}, papildomų netikrų {papildomi}",
                  file=sys.stderr)

    # ---------------- ataskaita
    print(f"\n{'Įvykio tipas':<30}{'Kiek':>6}{'Aptikta':>10}{'Teisinga klasė':>16}{'Vid. per ep.':>14}{'Netikri aliarmai':>18}")
    pagal = defaultdict(list)
    nepastebimi = [x for x in visi if x["pastebimas"] != "taip"]
    for x in visi:
        if x["pastebimas"] == "taip":
            pagal[x["tipas"]].append(x)
    sum_at = sum_ap = sum_te = sum_nat = sum_fa = 0
    for tipas in TIPAI:
        xs = pagal.get(tipas, [])
        if not xs:
            continue
        if xs[0]["ataka"]:
            ap = sum(x["aptikta"] for x in xs)
            te = sum(x["teisinga"] for x in xs)
            per = [x["per"] for x in xs if x["per"]]
            print(f"{tipas:<30}{len(xs):>6}{ap / len(xs):>9.0%}{te / len(xs):>15.0%}"
                  f"{(sum(per) / len(per) if per else float('nan')):>14.1f}{'':>18}")
            sum_at += len(xs); sum_ap += ap; sum_te += te
        else:
            fa = sum(x["netikras"] for x in xs)
            print(f"{tipas:<30}{len(xs):>6}{'':>10}{'':>16}{'':>14}{fa:>12} ({fa / len(xs):.0%})")
            sum_nat += len(xs); sum_fa += fa
    print("-" * 94)
    print(f"Atakos: aptikta {sum_ap}/{sum_at} ({sum_ap / max(sum_at, 1):.0%}), teisinga klasė {sum_te}/{sum_at} "
          f"({sum_te / max(sum_at, 1):.0%})")
    print(f"Natūralūs įvykiai: netikrų aliarmų {sum_fa}/{sum_nat} ({sum_fa / max(sum_nat, 1):.0%})")
    if nepastebimi:
        from collections import Counter
        c = Counter((x["stotis"], x["tipas"], x["pastebimas"]) for x in nepastebimi)
        print(f"Neįskaičiuota (imtuvas fiziškai negali pastebėti; aptikta vis tiek "
              f"{sum(x.get('aptikta', False) for x in nepastebimi)}/{len(nepastebimi)}): "
              + "; ".join(f"{k[0]} {k[1]} – {k[2]} ×{n}" for k, n in sorted(c.items())))
    print(f"Tikri duomenys be įterpimų: aliarmų {tikru_sum} per {realus_be} stoties parų (tikri trukdžiai arba netikri – "
          f"žr. analize/stociu_taisykles.py); įterpimai sukėlė papildomų aliarmų už įvykių ribų: {realus_fa}")
    if arg.klaidos:
        print("\nKLAIDOS (praleistos atakos ir netikri aliarmai):")
        for x in visi:
            if x["pastebimas"] == "taip" and ((x["ataka"] and not x["teisinga"]) or (not x["ataka"] and x["netikras"])):
                par = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in x["param"].items()}
                print(f"  {x['stotis']} {x['tipas']} {par} trukmė {x['trukme']} ep.")
                for balas, t, j, sist in x["kodel"][:3]:
                    print(f"      balas {balas:>3} {t} juostos {j} sistemos {sist}")
    # Praleisti silpni trukdžiai – pagal stiprumą
    silpni = [x for x in visi if x["ataka"] and "db" in x["param"] and x["pastebimas"] == "taip"]
    if silpni:
        print("\nTrukdžių aptikimas pagal stiprumą:")
        for nuo, iki in ((2, 3), (3, 4), (4, 6), (6, 9), (9, 13)):
            xs = [x for x in silpni if nuo <= x["param"]["db"] < iki]
            if xs:
                print(f"  {nuo}–{iki} dB: {sum(x['aptikta'] for x in xs)}/{len(xs)} ({sum(x['aptikta'] for x in xs) / len(xs):.0%})")


if __name__ == "__main__":
    main()
