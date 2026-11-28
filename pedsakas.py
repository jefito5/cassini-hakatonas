"""Trukdžio pėdsakas ("track mark"): KAS, KUR, KADA ir KOKIU DAŽNIU trukdė.

Stotis vienu metu mato daug skirtingų dažnių:
    1176 MHz L5/E5a/B2a, 1207 E5b/B2b, 1227 L2C, 1243–1249 GLONASS G2 (kiekvienas palydovas savo dažniu),
    1268 B3, 1278 E6, 1561 B1I, 1575 L1/E1/B1C, 1598–1606 GLONASS G1 (kiekvienas palydovas savo dažniu).
Kartu tai veikia kaip grubus spektro analizatorius: matome, kuriuos dažnius trukdis palietė, o kurių ne.

Paleidimas (iš projekto aplanko):
    python pedsakas.py duomenys/*.crx duomenys/*.crx.gz          # visi failai, visos dienos
    python pedsakas.py duomenys/*2026328* --grafikas              # + pėdsakų grafikai
    python pedsakas.py duomenys/*.txt                             # telefono (GnssLogger) įrašai
    python pedsakas.py duomenys/*.crx* --darbai=4                 # kiek failų apdoroti lygiagrečiai
    python pedsakas.py duomenys/*.crx* --aplankas=/tmp/bandymas   # rezultatus rašyti kitur (neperrašyti katalogo)

Šaltinio identifikavimas (saltiniai.py): laiko forma (stovintis / praeinantis / ciklas), prietaisų tipai
pagal spektro pėdsaką, ryšiai tarp vietų (judantis šaltinis, orlaivis, keli šaltiniai vienoje vietoje).
Perskaityti failai laikomi analize/.podelis/, todėl antras paleidimas greitas.

Rezultatas:
    analize/pedsaku_baze.csv   – visų įvykių katalogas (pėdsakų bazė)
    analize/prietaisu_tipai.csv – prietaisų tipai (P1, P2, ...) ir kur jie matyti
    analize/pedsakai.png       – svarbiausių įvykių dažnių profiliai (su --grafikas)
"""
import csv
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from statistics import mean, median

from aptikimas import Stotis
from skaitytuvai import SISTEMOS, _atidaryti_rinex, skaityti_faila, yra_gnsslogger

# ---------------------------------------------------------------- dažniai

# (sistema, RINEX juostos skaičius) -> dažnis MHz. GLONASS (R) skaičiuojamas pagal kanalą.
DAZNIAI = {
    ("G", "1"): 1575.42, ("G", "2"): 1227.60, ("G", "5"): 1176.45,
    ("E", "1"): 1575.42, ("E", "5"): 1176.45, ("E", "7"): 1207.14, ("E", "6"): 1278.75,
    ("C", "2"): 1561.098, ("C", "1"): 1575.42, ("C", "5"): 1176.45, ("C", "7"): 1207.14, ("C", "6"): 1268.52,
    ("J", "1"): 1575.42, ("J", "2"): 1227.60, ("J", "5"): 1176.45,
}
# Signalai, kurie sekami L1 pagalba (GPS P(Y) "semi-codeless"): jų kritimas – L1 trukdžio atspindys,
# o ne tikras L2 trukdis, todėl spektrui jų nenaudojame.
NETINKAMI_KODAI = ("S1W", "S2W", "S1P", "S2P", "S2D", "S1Y", "S2Y")

# Dažnių sritys pėdsakui aprašyti
SRITYS = [
    ("L1 sritis", 1555, 1610, "B1I 1561, L1/E1 1575, GLONASS G1 1598–1606"),
    ("L2/G2", 1220, 1255, "L2C 1227, GLONASS G2 1243–1249"),
    ("E6/B3", 1260, 1285, "B3 1268, E6 1278"),
    ("L5/E5", 1170, 1215, "L5/E5a 1176, E5b 1207"),
]
JUOSTOS_MHZ = {"1": "1561–1606", "2": "1227–1249", "6": "1268–1278", "7": "1207", "5": "1176"}

KRITO_DB = -2.5          # dažnis laikomas paveiktu
SVEIKAS_DB = -1.0        # dažnis laikomas nepaveiktu


def skaityti_daznius_gnsslogger(kelias):
    """GnssLogger -> {laikas: {(sistema, nr, MHz): stiprumas}}. Telefonas pats rašo kiekvieno signalo dažnį."""
    from datetime import timezone
    antraste, epochos = None, {}
    with open(kelias, encoding="utf-8", errors="replace") as f:
        for eilute in f:
            eilute = eilute.strip()
            if eilute.startswith("# Raw,"):
                antraste = eilute[2:].split(",")
                continue
            if not eilute.startswith("Raw,") or antraste is None:
                continue
            r = dict(zip(antraste, eilute.split(",")))
            try:
                ms = int(float(r["utcTimeMillis"]))
                s = SISTEMOS.get(int(r["ConstellationType"]))
                mhz = round(float(r["CarrierFrequencyHz"]) / 1e6, 3)
                v = float(r["Cn0DbHz"])
                nr = int(r["Svid"])
            except (KeyError, ValueError):
                continue
            if not s or v <= 0:
                continue
            laikas = datetime.fromtimestamp(round(ms / 1000), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            ep = epochos.setdefault(laikas, {})
            ep[(s, nr, mhz)] = max(v, ep.get((s, nr, mhz), 0))
    return epochos


def skaityti_daznius(kelias):
    """RINEX arba GnssLogger -> {laikas: {(sistema, nr, MHz): stiprumas}} kiekvienam signalui atskirai."""
    if yra_gnsslogger(kelias):
        return skaityti_daznius_gnsslogger(kelias)
    eil = _atidaryti_rinex(kelias).splitlines()
    tipai, glonass, i, cur = {}, {}, 0, None
    while "END OF HEADER" not in eil[i]:
        l, z = eil[i], eil[i][60:].strip()
        if z == "SYS / # / OBS TYPES":
            if l[0] != " ":
                cur = l[0]
                tipai[cur] = l[7:60].split()
            else:
                tipai[cur] += l[7:60].split()
        elif z == "GLONASS SLOT / FRQ #":
            p = l[4:60].split()
            for s, k in zip(p[::2], p[1::2]):
                glonass[int(s[1:])] = int(k)
        i += 1
    epochos, ep, praleisti = {}, None, 0
    for l in eil[i + 1:]:
        if praleisti:
            praleisti -= 1
            continue
        if l.startswith(">"):
            if l[31:32] not in ("0", "1", ""):
                praleisti, ep = int(l[32:35] or 0), None
                continue
            d = l[2:29].split()
            laikas = "%s-%02d-%02dT%02d:%02d:%02dZ" % (d[0], int(d[1]), int(d[2]), int(d[3]), int(d[4]), int(float(d[5])))
            ep = epochos.setdefault(laikas, {})
            continue
        if ep is None or len(l) < 3 or not l[1:3].strip().isdigit():
            continue
        s, nr = l[0], int(l[1:3])
        for k, kodas in enumerate(tipai.get(s, [])):
            if kodas[0] != "S" or kodas in NETINKAMI_KODAI:
                continue
            if s == "R":
                if nr not in glonass or kodas[1] not in "12":
                    continue
                mhz = 1602 + 0.5625 * glonass[nr] if kodas[1] == "1" else 1246 + 0.4375 * glonass[nr]
            else:
                mhz = DAZNIAI.get((s, kodas[1]))
                if mhz is None:
                    continue
            try:
                v = float(l[3 + 16 * k: 3 + 16 * k + 14])
            except ValueError:
                continue
            raktas = (s, nr, round(mhz, 3))
            ep[raktas] = max(v, ep.get(raktas, 0))
    return epochos


# ---------------------------------------------------------------- įvykių išskyrimas

def _t(laikas):
    return datetime.fromisoformat(laikas.replace("Z", "+00:00")).timestamp()


def isskirti_ivykius(kelias):
    """Paleidžia aptikimą per failą ir sujungia iš eilės einančias neramias epochas į įvykius."""
    info, epochos = skaityti_faila(kelias)
    st = Stotis(info["kodas"], info.get("platuma"), info.get("ilguma"), info["intervalas_s"])
    telefonas = info["intervalas_s"] < 10
    rez = []
    for e in epochos:
        r = st.analizuoti(e)
        if telefonas:
            # Telefono pavienės sekundės per triukšmingos: įvykį apibrėžia patvirtinta būsena
            st.patvirtinti(r)
            r = dict(r, priezastis=st.busena)
        rez.append((e["laikas"], r))
    # Stotyse įvykis baigiasi po 2 ramių epochų (1 min), telefone po 10 ramių sekundžių
    ramios = 2 if not telefonas else 10
    ivykiai, dabar, tarpas = [], None, 0
    for k, (laikas, r) in enumerate(rez):
        neramu = r["priezastis"] != "normalu"
        # Telefone patvirtinta būsena pasikeitė (pvz. užstojimas -> trukdymas) – tai jau kitas įvykis
        if neramu and dabar is not None and telefonas and dabar["epochos"][-1][2]["priezastis"] != r["priezastis"]:
            ivykiai.append(dabar)
            dabar = None
        if neramu:
            if dabar is None:
                dabar = {"pradzia_k": k, "epochos": []}
            dabar["epochos"].append((k, laikas, r))
            tarpas = 0
        elif dabar is not None:
            tarpas += 1
            if tarpas > ramios:                  # kelios ramios epochos iš eilės – įvykis baigėsi
                ivykiai.append(dabar)
                dabar = None
    if dabar:
        ivykiai.append(dabar)
    # Laiko eilutė aplink kiekvieną įvykį (su ramiomis epochomis prieš ir po) – laiko pėdsakui
    prides = 8 if not telefonas else 20
    for iv in ivykiai:
        k0, k1 = iv["epochos"][0][0], iv["epochos"][-1][0]
        iv["serija"] = [(rez[k][0], rez[k][1]["rodikliai"].get("juostu_pokytis_db") or {},
                         rez[k][1]["rodikliai"].get("agc_pokytis_db") or {})
                        for k in range(max(0, k0 - prides), min(len(rez), k1 + prides + 1))]
        piko = [_stipriausia(iv["epochos"])[0]] if not telefonas else [x[0] for x in iv["epochos"]]
        iv["palydovai"] = palydovu_pokyciai(epochos, k0, piko, 10 if not telefonas else 60)
    # Visos paros juostų pokyčiai – regioniniam patikrinimui (ar tuo pačiu metu krito ir kitos stotys)
    info["eilute"] = {l: r["rodikliai"].get("juostu_pokytis_db") or {} for l, r in rez}
    return info, [e["laikas"] for e in epochos], ivykiai


def palydovu_pokyciai(epochos, pradzia_k, piko_k, pries):
    """Kiekvienam palydovo signalui: kiek krito piko metu, lyginant su ramiu laiku prieš įvykį,
    ir iš kurios dangaus vietos jis atėjo. Prarastas signalas pažymimas krito_db = None."""
    baze = defaultdict(list)
    for e in epochos[max(0, pradzia_k - pries - 1):max(0, pradzia_k - 1)]:
        for p in e["palydovai"]:
            baze[(p["sistema"], p["nr"], p["juosta"])].append(p["stiprumas"])
    dabar, kryptys = defaultdict(list), {}
    for k in piko_k:
        for p in epochos[k]["palydovai"]:
            raktas = (p["sistema"], p["nr"], p["juosta"])
            dabar[raktas].append(p["stiprumas"])
            if p.get("azimutas") is not None and p.get("aukstis") is not None:
                kryptys[raktas] = (p["azimutas"], p["aukstis"])
    rez = []
    for raktas, b in baze.items():
        if len(b) < 3:
            continue
        az, el = kryptys.get(raktas, (None, None))
        d = round(mean(dabar[raktas]) - median(b), 1) if raktas in dabar else None
        rez.append({"sistema": raktas[0], "nr": raktas[1], "juosta": raktas[2], "az": az, "el": el, "krito_db": d})
    return rez


def _stipriausia(ep):
    """Stipriausia įvykio epocha: didžiausias kritimas kurioje nors juostoje."""
    def stiprumas(x):
        p = x[2]["rodikliai"].get("juostu_pokytis_db", {})
        return max([abs(v) for v in p.values()] or [0])
    return max(ep, key=stiprumas)


def daznio_profilis(dazniai, laikai, pradzia_k, piko_laikas, pries_epochu=12):
    """Kiekvienam dažniui: kiek pakito signalas piko metu, lyginant su ramiu laiku prieš įvykį.

    piko_laikas gali būti vienas laikas (stotys) arba sąrašas (telefonas: vidurkis per visą įvykį,
    nes vienos sekundės telefono matavimas per daug triukšmingas)."""
    pries = [laikai[j] for j in range(max(0, pradzia_k - pries_epochu), max(0, pradzia_k - 1))]
    baze = defaultdict(list)
    for t in pries:
        for k, v in dazniai.get(t, {}).items():
            baze[k].append(v)
    pokyciai = defaultdict(list)
    for t in ([piko_laikas] if isinstance(piko_laikas, str) else piko_laikas):
        for k, v in dazniai.get(t, {}).items():
            if len(baze.get(k, [])) >= 3:
                pokyciai[k[2]].append(v - median(baze[k]))
    return {mhz: (round(mean(v), 2), len(v)) for mhz, v in sorted(pokyciai.items())}


# ---------------------------------------------------------------- pėdsakas ir klasė

def apibudinti(profilis):
    """Iš dažnio profilio: kurios sritys paveiktos, dažnių ribos, minimalus plotis."""
    sritys = {}
    for pav, nuo, iki, _ in SRITYS:
        v = [(d, n) for mhz, (d, n) in profilis.items() if nuo <= mhz <= iki]
        if v:
            sritys[pav] = round(sum(d * n for d, n in v) / sum(n for _, n in v), 2)
    paveikti = sorted(m for m, (d, n) in profilis.items() if d <= KRITO_DB)
    sveiki = sorted(m for m, (d, n) in profilis.items() if d >= SVEIKAS_DB)
    p = {"sritys_db": sritys, "paveikti_mhz": paveikti, "nepaveikti_mhz": sveiki}
    if paveikti:
        p["nuo_mhz"], p["iki_mhz"] = round(min(paveikti), 1), round(max(paveikti), 1)
        p["plotis_bent_mhz"] = round(max(paveikti) - min(paveikti), 1)
        zemiau = [m for m in sveiki if m < min(paveikti)]
        auksciau = [m for m in sveiki if m > max(paveikti)]
        p["riba_apacioje_mhz"] = round(max(zemiau), 1) if zemiau else None
        p["riba_virsuje_mhz"] = round(min(auksciau), 1) if auksciau else None
    return p


def klasifikuoti(iv):
    """Grąžina (klasė, tikimybė, paaiškinimas). Visos taisyklės paremtos fizika, todėl paaiškinamos žodžiais."""
    s = iv["pedsakas"]["sritys_db"]
    l1 = s.get("L1 sritis", 0)
    zemos = [v for k, v in s.items() if k != "L1 sritis"]
    zem_min = min(zemos) if zemos else 0
    taisykles = iv["taisykles"]
    kartu = iv["kartu_stotys"]
    trukme = iv["trukme_s"]
    kodel = []
    p = iv["pedsakas"]
    if p.get("paveikti_mhz"):
        kodel.append(f"paveikta {p['nuo_mhz']}–{p['iki_mhz']} MHz"
                     + (f" (plotis ≥ {p['plotis_bent_mhz']} MHz)" if p["plotis_bent_mhz"] >= 1 else ""))
    if p.get("nepaveikti_mhz"):
        kodel.append(f"nepaveikta {min(p['nepaveikti_mhz']):.0f}–{max(p['nepaveikti_mhz']):.0f} MHz dalis")
    if iv.get("agc_juostos"):
        kodel.append("telefono AGC rodo papildomą radijo energiją juostoje "
                     + ", ".join({"1": "L1/E1", "5": "L5/E5a", "2": "L2", "6": "E6", "7": "E5b"}.get(j, j) for j in iv["agc_juostos"]))
    vieta = "vietinis (kitos stotys ramios)" if not kartu else f"kartu su {', '.join(kartu)}"
    kodel.append(vieta)
    kodel.append(f"trukmė {trukme:.0f} s, {'staigi' if iv['staigi'] else 'palaipsnė'} pradžia")

    if "klastojimas" in iv["priezastys"]:
        return "klastojimas", "didelė", "signalai sustiprėjo/suvienodėjo arba padėtis/laikas meluoja; " + "; ".join(kodel)
    paveikti = p.get("paveikti_mhz", [])
    # Telefono AGC tiesiogiai rodo, kurioje juostoje atsirado papildomos radijo energijos.
    # Tai patikimiau nei signalų stiprumai (telefoną pasukus jie keičiasi keliais dB).
    agc = iv.get("agc_juostos") or []
    if iv.get("telefonas") and agc:
        if "1" not in agc:
            kas = ("aviacija (DME/TACAN, 960–1215 MHz)" if set(agc) <= {"5", "7"}
                   else "L juostos radaras (1215–1400 MHz)" if set(agc) <= {"2", "6"}
                   else "radaras arba aviacija")
            return f"žemųjų L juostų trukdis: {kas}", "vidutinė", "L1 sveika, AGC krito tik žemesnėje juostoje; " + "; ".join(kodel)
        if len(agc) == 1:
            return "L1 trukdys (telefono AGC rodo papildomą energiją)", "vidutinė", "; ".join(kodel)
        return "plačiajuostis trukdys (AGC krito keliose juostose)", "vidutinė", "; ".join(kodel)
    # Telefonas, matantis tik L1 sritį: juostų palyginti negalima, todėl trukdį įrodo tik AGC
    if iv.get("telefonas") and not zemos:
        if "1" in iv.get("agc_juostos", []):
            return ("L1 trukdys (telefono AGC rodo papildomą energiją)", "vidutinė",
                    "telefonas mato tik L1 sritį; " + "; ".join(kodel))
        if "R9" in taisykles and l1 > KRITO_DB:
            return "atspindys / užstojimas (dalis palydovų)", "maža", "telefonas mato tik L1 sritį; " + "; ".join(kodel)
        return ("kliūtis / priėmimo sąlygos (papildomos energijos nėra)", "maža",
                "telefonas mato tik L1 sritį, AGC nepakito; " + "; ".join(kodel))
    l1_dazniai = {round(m) for m in paveikti if m > 1550}
    zemi_dazniai = {round(m) for m in paveikti if m < 1300}
    sveiki = set(round(m) for m in p.get("nepaveikti_mhz", []))
    # L1 srities "spektras": B1I 1561, L1 1575, GLONASS G1 ~1598–1606
    b1i, l1c, g1 = 1561 in l1_dazniai, 1575 in l1_dazniai, any(m >= 1590 for m in l1_dazniai)
    if b1i and l1c and g1:
        plotis = "platus, ≥ 40 MHz: 1561–1606"
    elif (b1i or l1c) and g1:
        plotis = "platus, ≥ 25 MHz: 1575–1606"
    elif b1i and l1c:
        plotis = "vidutinis, 1561–1575, GLONASS nepaliestas"
    else:
        plotis = "siauras"
    l1_dominuoja = l1 <= KRITO_DB and (zem_min > SVEIKAS_DB - 0.5 or l1 - zem_min <= -4)
    zem_dominuoja = zem_min <= KRITO_DB and (l1 > SVEIKAS_DB - 0.5 or zem_min - l1 <= -4)

    # Tik GLONASS G1 (≥ 1598 MHz), o L1 1575 sveikas -> šaltinis virš 1606 MHz (gretima juosta)
    l1_profilyje = any(abs(m - 1575.42) < 0.1 for m in iv["profilis"])
    if g1 and not l1c and not b1i and l1_profilyje and not zemi_dazniai and len(l1_dazniai) >= 2:
        return ("gretimos juostos siųstuvas virš 1606 MHz (pvz. palydovinis telefonas 1616–1626 MHz)", "maža",
                "paveikti tik aukščiausi GLONASS G1 dažniai, L1 1575 MHz sveikas; " + "; ".join(kodel))
    if l1_dominuoja and len(l1_dazniai) >= 2:
        if len(kartu) >= 2:
            return f"regioninis L1 trukdymas ({plotis})", "didelė", "nukentėjo L1 sritis keliose stotyse; " + "; ".join(kodel)
        if trukme <= 300:
            return (f"L1 trukdytuvas, judantis / transporto priemonėje ({plotis})", "vidutinė",
                    "L1 sritis, viena stotis, trumpai; " + "; ".join(kodel))
        return f"L1 trukdytuvas šalia stoties ({plotis})", "vidutinė", "L1 sritis, viena stotis, ilgai; " + "; ".join(kodel)
    # Telefonas mato tik vieną žemą dažnį (1176 MHz), bet daug palydovų jame
    zemu_daug = iv.get("telefonas") and any(n >= 3 for m, (d, n) in iv["profilis"].items() if m < 1300 and d <= KRITO_DB)
    if zem_dominuoja and (len(zemi_dazniai) >= 2 or zemu_daug):
        l5 = s.get("L5/E5", 0)
        auk = min(s.get("E6/B3", 0), s.get("L2/G2", 0))
        if l5 <= KRITO_DB and auk > KRITO_DB:
            kas = "aviacija (DME/TACAN, 960–1215 MHz)"
        elif auk <= KRITO_DB and l5 > KRITO_DB:
            kas = "L juostos radaras (1215–1400 MHz)"
        else:
            kas = "radaras arba aviacija (plati žemųjų juostų sritis)"
        return f"žemųjų L juostų trukdis: {kas}", "vidutinė", "L1 sveika, krito žemesnės juostos; " + "; ".join(kodel)
    if "R10" in taisykles:
        return "priėmimo sąlygų pokytis (visos juostos sustiprėjo)", "vidutinė", "; ".join(kodel)
    if l1 <= KRITO_DB and zem_min <= KRITO_DB:
        if len(kartu) >= 2:
            return "kosminiai orai / jonosfera", "vidutinė", "visos juostos keliose stotyse vienu metu; " + "; ".join(kodel)
        if iv["staigi"] or iv["prarasta"] >= 0.3:
            return "įrangos gedimas arba kliūtis", "vidutinė", "visos juostos, viena stotis, staigiai; " + "; ".join(kodel)
        return "sniegas / apledėjimas / vietinė kliūtis", "maža", "visos juostos, viena stotis, palaipsniui; " + "; ".join(kodel)
    if "R9" in taisykles:
        return "atspindys / užstojimas (dalis palydovų)", "vidutinė", "svyruoja tik dalis palydovų; " + "; ".join(kodel)
    return "neaiškus", "maža", "; ".join(kodel)


def greitas_pedsakas(juostu_pokytis):
    """Supaprastintas pėdsakas Sargo įspėjimams (tik juostų grupės, be GLONASS kanalų)."""
    paveiktos = [j for j, v in juostu_pokytis.items() if v <= KRITO_DB]
    sveikos = [j for j, v in juostu_pokytis.items() if v >= SVEIKAS_DB]
    return {"paveikti_mhz": [JUOSTOS_MHZ.get(j, j) for j in sorted(paveiktos)],
            "nepaveikti_mhz": [JUOSTOS_MHZ.get(j, j) for j in sorted(sveikos)],
            "puolama": ("L1 sritis" if "1" in paveiktos and not [j for j in paveiktos if j != "1"]
                        else "žemesnės juostos" if paveiktos and "1" not in paveiktos
                        else "visos" if paveiktos else "—")}


# ---------------------------------------------------------------- visas katalogas

PODELIO_VERSIJA = 3
PODELIS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analize", ".podelis")


def failo_ivykiai(kelias):
    """Vieno failo įvykiai su dažnių profiliu ir laiko eilute. Rezultatas saugomas podėlyje (cache),
    todėl antrą kartą (keičiant tik klasifikavimą ar šaltinių analizę) failas nebeskaitomas."""
    import pickle
    st = os.stat(kelias)
    raktas = (os.path.abspath(kelias), st.st_mtime, st.st_size, PODELIO_VERSIJA)
    podelis = os.path.join(PODELIS, os.path.basename(kelias) + ".pkl")
    if os.path.exists(podelis):
        try:
            with open(podelis, "rb") as f:
                r, ivykiai, aprasas, eilute = pickle.load(f)
            if r == raktas:
                return ivykiai, aprasas, eilute
        except Exception:
            pass
    info, laikai, iv = isskirti_ivykius(kelias)
    ivykiai = []
    telefonas = info["intervalas_s"] < 10
    dazniai = skaityti_daznius(kelias) if iv else {}
    for e in iv:
        k, piko_laikas, r = _stipriausia(e["epochos"])
        if telefonas:
            prof = daznio_profilis(dazniai, laikai, e["pradzia_k"], [x[1] for x in e["epochos"]], pries_epochu=60)
        else:
            prof = daznio_profilis(dazniai, laikai, e["pradzia_k"], piko_laikas)
        pradzia, pabaiga = e["epochos"][0][1], e["epochos"][-1][1]
        pirma = e["epochos"][0][2]["rodikliai"].get("juostu_pokytis_db", {})
        priezastys = {x[2]["priezastis"] for x in e["epochos"]}
        if priezastys == {"atspindys_ar_uzstojimas"} and len(e["epochos"]) < (2 if not telefonas else 5):
            continue                         # trumpas svyravimas – triukšmas, ne įvykis
        ivykiai.append({
            "stotis": info["kodas"], "lat": info.get("platuma"), "lon": info.get("ilguma"), "pradzia": pradzia,
            "pabaiga": pabaiga, "piko_laikas": piko_laikas, "intervalas_s": info["intervalas_s"],
            "trukme_s": _t(pabaiga) - _t(pradzia) + info["intervalas_s"],
            "staigi": min(pirma.values() or [0]) <= -4,
            "priezastys": sorted(priezastys),
            "taisykles": sorted({t for x in e["epochos"] for t in x[2]["taisykles"]}),
            "prarasta": max(x[2]["rodikliai"].get("prarasta_palydovu_dalis", 0) for x in e["epochos"]),
            "profilis": prof, "pedsakas": apibudinti(prof), "telefonas": telefonas,
            "agc_juostos": sorted({j for x in e["epochos"] if x[2]["priezastis"] == "trukdymas"
                                   for j in x[2]["rodikliai"].get("agc_juostos", [])}),
            "serija": e["serija"], "palydovai": e["palydovai"],
        })
    aprasas = f"{info['kodas']} {laikai[0][:10] if laikai else '?'}: {len(ivykiai)} įvykiai"
    eilute = None if telefonas else {"stotis": info["kodas"], "lat": info.get("platuma"), "lon": info.get("ilguma"),
                                     "pokyciai": info["eilute"]}
    try:
        os.makedirs(PODELIS, exist_ok=True)
        with open(podelis, "wb") as f:
            pickle.dump((raktas, ivykiai, aprasas, eilute), f)
    except OSError:
        pass
    return ivykiai, aprasas, eilute


# stotis -> {"lat", "lon", "pokyciai": {laikas: {juosta: dB}}} – užpildo katalogas(), naudoja saltiniai.py
STOCIU_EILUTES = {}


def katalogas(failai, darbai=None):
    """Visų failų įvykiai. Failai apdorojami lygiagrečiai (kiekvienas atskirame procese)."""
    from concurrent.futures import ProcessPoolExecutor
    darbai = darbai or min(8, os.cpu_count() or 1, max(1, len(failai)))
    ivykiai = []
    if darbai > 1 and len(failai) > 1:
        with ProcessPoolExecutor(darbai) as px:
            rezultatai = list(px.map(failo_ivykiai, failai))
    else:
        rezultatai = [failo_ivykiai(f) for f in failai]
    STOCIU_EILUTES.clear()
    for iv, aprasas, eilute in rezultatai:
        ivykiai += iv
        if eilute:
            st = STOCIU_EILUTES.setdefault(eilute["stotis"], {"lat": eilute["lat"], "lon": eilute["lon"], "pokyciai": {}})
            st["pokyciai"].update(eilute["pokyciai"])
        print("  " + aprasas, file=sys.stderr)
    # Erdvinis pėdsakas: kurios kitos stotys (iki 400 km) turėjo įvykį tuo pačiu metu (±60 s)
    from bendra import atstumas_km

    def arti(a, b):
        if None in (a["lat"], b["lat"]):
            return True
        return atstumas_km(a["lat"], a["lon"], b["lat"], b["lon"]) <= 400
    for a in ivykiai:
        a["kartu_stotys"] = sorted({b["stotis"] for b in ivykiai if b["stotis"] != a["stotis"] and arti(a, b)
                                    and _t(b["pradzia"]) - 60 <= _t(a["pabaiga"]) and _t(a["pradzia"]) - 60 <= _t(b["pabaiga"])})
    for a in ivykiai:
        a["klase"], a["tikimybe"], a["kodel"] = klasifikuoti(a)
    # Pasikartojimai: tos pačios klasės įvykiai toje pačioje stotyje
    kiek = defaultdict(int)
    for a in ivykiai:
        kiek[(a["stotis"], a["klase"].split(" (")[0])] += 1
    for a in ivykiai:
        a["pasikartoja"] = kiek[(a["stotis"], a["klase"].split(" (")[0])]
    return ivykiai


def issaugoti(ivykiai, kelias):
    with open(kelias, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["stotis", "pradzia", "trukme_s", "klase", "tikimybe", "nuo_mhz", "iki_mhz", "plotis_bent_mhz",
                    "L1_sritis_db", "L2_G2_db", "E6_B3_db", "L5_E5_db", "kartu_stotys", "pasikartoja", "kodel",
                    "prietaisas", "l1_centras_mhz", "gylis_db", "laiko_forma", "impulsai", "kilimas_s", "kritimas_s",
                    "artimiausias_km", "laiko_kodel", "kryptis", "kryptis_azimutas", "krypties_kodel"])
        for a in ivykiai:
            p, s = a["pedsakas"], a["pedsakas"]["sritys_db"]
            lk, sp = a.get("laikas", {}), a.get("spektras", {})
            art = lk.get("artimiausias_km")
            w.writerow([a["stotis"], a["pradzia"], int(a["trukme_s"]), a["klase"], a["tikimybe"],
                        p.get("nuo_mhz", ""), p.get("iki_mhz", ""), p.get("plotis_bent_mhz", ""),
                        s.get("L1 sritis", ""), s.get("L2/G2", ""), s.get("E6/B3", ""), s.get("L5/E5", ""),
                        " ".join(a["kartu_stotys"]), a["pasikartoja"], a["kodel"],
                        a.get("prietaisas", ""), sp.get("centras_mhz", ""), lk.get("gylis_db", ""),
                        lk.get("forma", ""), lk.get("impulsai", ""), lk.get("kilimas_s", ""), lk.get("kritimas_s", ""),
                        f"{art[0]}–{art[1]}" if art else "", lk.get("kodel", ""),
                        a.get("kryptis", {}).get("kryptis", ""), a.get("kryptis", {}).get("azimutas", ""),
                        a.get("kryptis", {}).get("kodel", "")])


def issaugoti_tipus(aprasai, kelias):
    with open(kelias, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        laukai = ["tipas", "klase", "ivykiu", "stotys", "dienos", "valandos_utc", "dazniai", "centras_mhz",
                  "gylis_db", "formos", "dvi_sritys"]
        w.writerow(laukai)
        for a in aprasai:
            w.writerow([" ".join(a[k]) if isinstance(a[k], list) else a[k] for k in laukai])


def piesti(ivykiai, kelias):
    """Svarbiausių skirtingų klasių įvykių dažnių profiliai."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    prioritetas = ["L1 trukdytuvas", "žemųjų L juostų", "gretimos juostos", "įrangos gedimas", "regioninis", "klastojimas"]
    rodomi = []
    for pr in prioritetas:
        kandidatai = [a for a in ivykiai if a["klase"].startswith(pr) and a["pedsakas"].get("paveikti_mhz")]
        if kandidatai:
            rodomi.append(min(kandidatai, key=lambda x: min(v[0] for v in x["profilis"].values())))
    rodomi = rodomi[:4]
    if not rodomi:
        return
    fig, asys = plt.subplots(len(rodomi), 1, figsize=(10, 2.6 * len(rodomi)), dpi=140, sharex=True)
    asys = asys if len(rodomi) > 1 else [asys]
    for ax, a in zip(asys, rodomi):
        x = list(a["profilis"].keys())
        y = [v[0] for v in a["profilis"].values()]
        spalvos = ["#c0392b" if v <= KRITO_DB else "#95a5a6" if v < SVEIKAS_DB else "#2e86c1" for v in y]
        ax.bar(x, y, width=2.2, color=spalvos)
        ax.axhline(0, color="#444", lw=0.6)
        ax.axhline(KRITO_DB, color="#c0392b", lw=0.6, ls="--")
        ax.set_ylabel("pokytis, dB")
        ax.set_title(f"{a['stotis']} {a['piko_laikas'][:16].replace('T', ' ')} UTC – {a['klase']}", fontsize=10)
        ax.grid(alpha=0.2)
        for pav, nuo, iki, _ in SRITYS:
            ax.axvspan(nuo, iki, color="#f4f6f7", zorder=0)
            ax.text((nuo + iki) / 2, 0.04, pav, ha="center", fontsize=7, color="#555",
                    transform=ax.get_xaxis_transform())
    asys[-1].set_xlabel("Dažnis, MHz (kiekvienas stulpelis – signalas; GLONASS – kiekvienas palydovas savo dažniu)")
    fig.suptitle("Trukdžių pėdsakai: kuriuos dažnius trukdis palietė", fontsize=12)
    fig.tight_layout()
    fig.savefig(kelias)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    failai = sorted(set(args), key=lambda f: (re.search(r"_(\d{11})_", f).group(1) if re.search(r"_(\d{11})_", f) else f, f))
    if not failai:
        sys.exit(__doc__)
    darbai = None
    for a in sys.argv[1:]:
        if a.startswith("--darbai="):
            darbai = int(a.split("=")[1])
    ivykiai = katalogas(failai, darbai)
    import saltiniai
    aprasai, rysiu_sarasas = saltiniai.analizuoti(ivykiai, STOCIU_EILUTES)
    aplankas = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analize")
    for a in sys.argv[1:]:
        if a.startswith("--aplankas="):
            aplankas = a.split("=", 1)[1]
            os.makedirs(aplankas, exist_ok=True)
    issaugoti(ivykiai, os.path.join(aplankas, "pedsaku_baze.csv"))
    issaugoti_tipus(aprasai, os.path.join(aplankas, "prietaisu_tipai.csv"))
    print(f"\n{'Stotis':<10} {'Pradžia (UTC)':<17} {'Trukmė':>7}  {'Klasė':<52} {'Dažniai':<20} {'Tipas':<5} Laiko forma")
    for a in ivykiai:
        p = a["pedsakas"]
        if a.get("telefonas") and a.get("agc_juostos"):
            d = ", ".join(JUOSTOS_MHZ.get(j, j) for j in a["agc_juostos"]) + " MHz (AGC)"
        else:
            d = f"{p['nuo_mhz']}–{p['iki_mhz']} MHz" if p.get("paveikti_mhz") else "—"
        print(f"{a['stotis'][:10]:<10} {a['pradzia'][:16].replace('T', ' '):<17} {a['trukme_s']:>6.0f}s  "
              f"{a['klase'][:52]:<52} {d:<20} {a.get('prietaisas') or '':<5} {a['laikas']['forma']}")
    saltiniai.spausdinti(aprasai, rysiu_sarasas)
    print(f"\nĮvykių: {len(ivykiai)}. Katalogas: {aplankas}/pedsaku_baze.csv, tipai: {aplankas}/prietaisu_tipai.csv")
    if "--grafikas" in sys.argv:
        piesti(ivykiai, os.path.join(aplankas, "pedsakai.png"))
        print("Grafikas: analize/pedsakai.png")
