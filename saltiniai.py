"""Trukdžio šaltinio identifikavimas: KOKS prietaisas, ar tas pats, ar juda, ar vienoje vietoje keli.

Pėdsakas (pedsakas.py) pasako, KURIUOS DAŽNIUS trukdis palietė. Šis modulis prideda:

  1. Laiko pėdsaką – kaip trukdžio galia kito laike:
       - staigūs kraštai ir pastovi galia      -> stovintis prietaisas, kurį kažkas įjungė ir išjungė;
       - simetriškas kilimas ir kritimas        -> šaltinis praėjo pro šalį (galia ~ 1 / atstumas²);
         iš kreivės pločio gaunamas santykis atstumas / greitis, todėl įvertinamas artimiausias atstumas;
       - keli impulsai, reguliarus ciklas       -> automatinis įrenginys (pvz. besisukantis radaras);
       - keli impulsai, nereguliarūs            -> rankinis valdymas arba judėjimas tarp kliūčių.
  2. Spektro pėdsaką be atstumo įtakos: kiekvieno dažnio kritimas padalytas iš didžiausio,
     todėl tas pats prietaisas arti ir toli duoda tą pačią formą. Taip pat L1 srities centras (MHz).
  3. Prietaisų tipus: įvykiai su panašiu spektro pėdsaku sugrupuojami (P1, P2, ...).
  4. Ryšius tarp įvykių:
       - vienas tipas kelose vietose;  - vienoje vietoje keli skirtingi tipai;
       - tuo pačiu metu toli viena nuo kitos esančios stotys -> koks turi būti šaltinio aukštis
         (radijo horizontas), kad vienas šaltinis pasiektų abi; jei šimtai metrų ar daugiau – orlaivis;
       - tas pats tipas iš eilės skirtingose stotyse -> ar greitis suderinamas su automobiliu;
       - tas pats tipas toje pačioje stotyje skirtingomis dienomis tuo pačiu paros metu -> reguliarus maršrutas.

Ribos (svarbu sąžiningai pasakyti):
  - Stotys matuoja kas 30 s, telefonas kas 1 s. Trukdytuvo vidinio impulso ar dažnio skenavimo greičio
    (mikrosekundės–milisekundės) šiais duomenimis išmatuoti negalima, matomas tik įjungimas ir išjungimas.
    Tam reikėtų pasyvaus SDR imtuvo (tik priėmimas, be siuntimo).
  - Vienodas pėdsakas reiškia vienodą prietaiso TIPĄ. Pigūs trukdytuvai gaminami masiškai, todėl
    tas pats tipas dar neįrodo, kad tai tas pats fizinis prietaisas. Ryšiai pateikiami kaip hipotezės.
"""
import math
from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean, median, pstdev

from bendra import atstumas_km

# ---------------------------------------------------------------- konstantos

STOTIES_ANTENA_M = 10          # nuolatinės stoties antenos aukštis virš žemės (tipinis stogas / stiebas)
ANTZEMINIS_M = 2               # trukdytuvas automobilyje
AUTO_GREITIS = (14, 25)        # m/s: 50 km/h mieste, 90 km/h kelyje
EJIMO_GREITIS = 1.4            # m/s: žmogus su telefonu
PANASUMO_RIBA = 0.30           # spektro pėdsakų atstumas, iki kurio laikome tuo pačiu tipu
TRUKDZIU_KLASES = ("L1 trukdytuvas", "regioninis L1", "žemųjų L juostų", "gretimos juostos", "L1 trukdys",
                   "plačiajuostis", "neaiškus")

# Spektro dėžės: kiekviena – viena signalų grupė (GLONASS G1 padalytas į dvi puses, kad matytųsi plotis)
DEZES = [("L5/E5a 1176", 1170, 1180), ("E5b 1207", 1200, 1212), ("L2 1227", 1222, 1232),
         ("G2 1240–1252", 1238, 1253), ("B3 1268", 1265, 1272), ("E6 1278", 1274, 1282),
         ("B1I 1561", 1558, 1564), ("L1 1575", 1572, 1579), ("G1 1597–1602", 1596, 1602.2),
         ("G1 1602–1607", 1602.2, 1608)]
L1_DEZES = {"B1I 1561", "L1 1575", "G1 1597–1602", "G1 1602–1607"}
ZEMOS_DEZES = {"L5/E5a 1176", "E5b 1207"}
VIDURIO_DEZES = {"L2 1227", "G2 1240–1252", "B3 1268", "E6 1278"}


def radijo_horizontas_km(h1_m, h2_m):
    """Radijo matomumo atstumas tarp dviejų antenų (su standartine atmosferos refrakcija, k = 4/3)."""
    return 4.12 * (math.sqrt(max(h1_m, 0)) + math.sqrt(max(h2_m, 0)))


def min_saltinio_aukstis_m(atstumas_tarp_stociu_km, h_stoties_m=STOTIES_ANTENA_M):
    """Kokiame aukštyje turi būti VIENAS šaltinis, kad matytų dvi stotis (geriausiu atveju – per vidurį)."""
    r = atstumas_tarp_stociu_km / 2 / 4.12 - math.sqrt(h_stoties_m)
    return max(0.0, r) ** 2


def _t(laikas):
    return datetime.fromisoformat(laikas.replace("Z", "+00:00")).timestamp()


# ---------------------------------------------------------------- 1. laiko pėdsakas

def _serijos_intensyvumas(iv):
    """Grąžina (juosta, šaltinis, [(t_s, intensyvumas_db)]). Intensyvumas – kiek dB trukdis "įkando":
    telefone su AGC – stiprinimo kritimas (tiesiogiai seka trukdžio galią), kitur – signalo kritimas."""
    serija = iv.get("serija") or []
    if not serija:
        return None, None, []
    t0 = _t(serija[0][0])
    agc_j = iv.get("agc_juostos") or []
    if iv.get("telefonas") and agc_j:
        def agc(d, j):
            v = [x for k, x in d.items() if k[-1] == j]
            return median(v) if v else None
        juosta = min(agc_j, key=lambda j: min([agc(a, j) for _, _, a in serija if agc(a, j) is not None] or [0]))
        return juosta, "AGC", [(_t(l) - t0, max(0.0, -(agc(a, juosta) or 0))) for l, _, a in serija]
    # Puolama juosta – ta, kurioje kritimas didžiausias
    minimumai = defaultdict(float)
    for _, j, _ in serija:
        for k, v in j.items():
            minimumai[k] = min(minimumai[k], v)
    if not minimumai:
        return None, None, []
    juosta = min(minimumai, key=minimumai.get)
    return juosta, "C/N0", [(_t(l) - t0, max(0.0, -(j.get(juosta) or 0))) for l, j, _ in serija]


def _atkarpos(ijungta, min_tarpas):
    """Iš eilės einančios įjungtos epochos -> [(pradžios indeksas, pabaigos indeksas)].
    Trumpesni nei min_tarpas tarpai nelaikomi išjungimu (vienos epochos triukšmas)."""
    atk, pr, tarpas = [], None, 0
    for i, on in enumerate(ijungta):
        if on:
            if pr is None:
                pr = i
            elif tarpas:
                if tarpas >= min_tarpas:
                    atk.append((pr, paskutinis))
                    pr = i
            paskutinis, tarpas = i, 0
        elif pr is not None:
            tarpas += 1
    if pr is not None:
        atk.append((pr, paskutinis))
    return atk


def _varpo_modelis(t, s, dt):
    """Praeinantis šaltinis: s(t) = A − 10·log10(1 + ((t − t0)/τ)²), ne mažiau 0.
    Grąžina (rmse, t0, τ, A). Paieška tinklelyje – taisyklinga ir be papildomų bibliotekų."""
    on = [i for i, v in enumerate(s) if v > 0]
    if not on:
        return None
    t_min, t_max = t[on[0]], t[on[-1]]
    trukme = max(t_max - t_min, dt)
    geriausias = None
    for k in range(0, 41):
        t0 = t_min + (t_max - t_min) * k / 40
        for m in range(30):
            tau = dt * 0.3 * (trukme * 3 / (dt * 0.3)) ** (m / 29)
            g = [10 * math.log10(1 + ((x - t0) / tau) ** 2) for x in t]
            a = mean(s[i] + g[i] for i in on)
            rmse = math.sqrt(mean((s[i] - max(0.0, a - g[i])) ** 2 for i in range(len(t))))
            if geriausias is None or rmse < geriausias[0]:
                geriausias = (rmse, t0, tau, a)
    return geriausias


def _dezes_modelis(s, riba):
    """Stovintis įjungiamas prietaisas: pastovi galia įjungus, 0 išjungus."""
    on = [v for v in s if v >= riba]
    if not on:
        return None
    a = mean(on)
    return math.sqrt(mean((v - (a if v >= riba else 0.0)) ** 2 for v in s))


def laiko_pedsakas(iv):
    """Laiko formos požymiai vienam įvykiui. Visi laikai sekundėmis."""
    dt = iv.get("intervalas_s", 30.0)
    juosta, saltinis, serija = _serijos_intensyvumas(iv)
    rez = {"juosta": juosta, "matas": saltinis}
    if not serija:
        return dict(rez, forma="nėra duomenų", kodel="")
    t = [x[0] for x in serija]
    s = [x[1] for x in serija]
    laikai = [x[0] for x in iv["serija"]]
    # Įvykio ribos serijoje (serijoje yra ir ramios epochos prieš bei po įvykio)
    i0 = next((i for i, l in enumerate(laikai) if l >= iv["pradzia"]), 0)
    i1 = max((i for i, l in enumerate(laikai) if l <= iv["pabaiga"]), default=len(laikai) - 1)
    gylis = max(s[i0:i1 + 1] or s)
    riba = max(4.0 if saltinis == "AGC" else 3.0 if iv.get("telefonas") else 2.5, 0.3 * gylis)
    # Histerezė: įsijungia viršijus ribą, išsijungia nukritus žemiau 60 % ribos –
    # kitaip prie ribos svyruojantis signalas atrodytų kaip daug impulsų
    ijungta, on = [], False
    for v in s:
        on = v >= riba if not on else v >= 0.6 * riba
        ijungta.append(on)
    rez["gylis_db"] = round(gylis, 1)
    atk = [x for x in _atkarpos(ijungta, 3 if iv.get("telefonas") else 1) if x[1] >= i0 and x[0] <= i1]
    if not atk:
        return dict(rez, forma="per silpnas formai",
                    kodel=f"juostos vidurkyje kritimas tik {gylis:.1f} dB (paveikta tik dalis dažnių)")
    rez["impulsai"] = len(atk)
    rez["ijungta_s"] = round(sum((b - a + 1) for a, b in atk) * dt)
    pauzes = [(atk[i + 1][0] - atk[i][1] - 1) * dt for i in range(len(atk) - 1)]
    rez["impulsu_trukmes_s"] = [(b - a + 1) * dt for a, b in atk]
    rez["pauzes_s"] = pauzes
    if len(atk) >= 3:
        periodai = [(atk[i + 1][0] - atk[i][0]) * dt for i in range(len(atk) - 1)]
        rez["periodas_s"] = round(mean(periodai), 1)
        cv = pstdev(periodai) / mean(periodai) if mean(periodai) else 1
        rez["periodo_cv"] = round(cv, 2)
        if cv < 0.25 and len(atk) == 3:
            return dict(rez, forma="pertraukiamas, galimas ciklas",
                        kodel=f"3 impulsai kas ~{rez['periodas_s']:.0f} s – per mažai, kad ciklą laikytume įrodytu")
        if cv < 0.25:
            return dict(rez, forma="reguliarus ciklas",
                        kodel=f"{len(atk)} impulsai kas ~{rez['periodas_s']:.0f} s (svyravimas {cv:.0%}) – "
                              "automatinis įrenginys: besisukantis radaras arba programuotas trukdytuvas")
        return dict(rez, forma="pertraukiamas",
                    kodel=f"{len(atk)} nereguliarūs impulsai (pauzės {min(pauzes):.0f}–{max(pauzes):.0f} s) – "
                          "rankinis įjungimas ar šaltinis juda tarp kliūčių")
    # Viena ar kelios atkarpos: kraštų statumas ir forma
    pirmas, paskutinis = atk[0][0], atk[-1][1]
    virsus = [i for i in range(pirmas, paskutinis + 1) if s[i] >= 0.8 * gylis]
    rez["kilimas_s"] = round((virsus[0] - pirmas) * dt)
    rez["kritimas_s"] = round((paskutinis - virsus[-1]) * dt)
    rez["virsune_s"] = round((virsus[-1] - virsus[0] + 1) * dt)
    taskai = paskutinis - pirmas + 1
    if taskai < 4:
        staigu = rez["kilimas_s"] == 0 and rez["kritimas_s"] == 0
        return dict(rez, forma="per trumpas formai",
                    kodel=f"tik {taskai} ep. po {dt:.0f} s" + (", staigūs kraštai" if staigu else ""))
    ivykio = s[pirmas:paskutinis + 1]
    virsus_s = [s[i] for i in virsus]
    rez["virsunes_svyravimas_db"] = round(pstdev(virsus_s), 1) if len(virsus_s) > 1 else 0.0
    # Pakopa: du aiškūs galios lygiai (pvz. 8 dB, paskui 2,5 dB), kiekvienas bent 2 epochas
    auksti = [v for v in ivykio if v >= 0.8 * gylis]
    zemi = [v for v in ivykio if riba * 0.6 <= v < 0.55 * gylis]
    if len(auksti) >= 2 and len(zemi) >= 2 and mean(auksti) - mean(zemi) >= 3 and \
            pstdev(auksti) <= 1.0 and pstdev(zemi) <= 1.0:
        return dict(rez, forma="pakopinis",
                    kodel=f"du pastovūs galios lygiai: {mean(auksti):.1f} dB ({len(auksti)} ep.) ir "
                          f"{mean(zemi):.1f} dB ({len(zemi)} ep.) – prietaisas persijungė, buvo užstotas "
                          "arba staigiai nutolo (pvz. automobilis pasuko už pastato)")
    lango = range(max(0, pirmas - 3), min(len(s), paskutinis + 4))
    tl, sl = [t[i] for i in lango], [s[i] for i in lango]
    varpas = _varpo_modelis(tl, [v if v >= riba * 0.5 else 0.0 for v in sl], dt)
    deze = _dezes_modelis(sl, riba)
    if varpas and deze is not None:
        rez["varpo_rmse"], rez["dezes_rmse"] = round(varpas[0], 2), round(deze, 2)
    simetriska = abs(rez["kilimas_s"] - rez["kritimas_s"]) <= max(dt, 0.5 * max(rez["kilimas_s"], rez["kritimas_s"]))
    # Praeinančio šaltinio viršūnė apvali: plokščia (< 0,5 dB) kelių epochų viršūnė jam netinka
    plokscia = len(virsus_s) >= 3 and rez["virsunes_svyravimas_db"] < 0.5
    if (varpas and deze is not None and varpas[0] < 0.75 * deze and rez["kilimas_s"] >= dt
            and rez["kritimas_s"] >= dt and simetriska and not plokscia
            and varpas[2] < 2 * (t[paskutinis] - t[pirmas] + dt)):
        tau = varpas[2]
        rez["tau_s"] = round(tau, 1)
        if iv.get("telefonas") and "R18" in iv.get("taisykles", []):
            d = EJIMO_GREITIS * tau
            rez["artimiausias_m"] = (round(d),)
            return dict(rez, forma="praeinamas (judėjo telefonas)",
                        kodel=f"simetriškas kilimas ir kritimas, τ = {tau:.0f} s; einant {EJIMO_GREITIS} m/s "
                              f"artimiausias atstumas iki šaltinio ~{d:.0f} m")
        d1, d2 = AUTO_GREITIS[0] * tau / 1000, AUTO_GREITIS[1] * tau / 1000
        rez["artimiausias_km"] = (round(d1, 2), round(d2, 2))
        return dict(rez, forma="praeinantis šaltinis",
                    kodel=f"simetriškas kilimas ({rez['kilimas_s']} s) ir kritimas ({rez['kritimas_s']} s), "
                          f"galia kinta kaip 1/atstumas², τ = {tau:.0f} s; jei automobilis važiuoja 50–90 km/h, "
                          f"arčiausiai buvo ~{d1:.1f}–{d2:.1f} km")
    if rez["kilimas_s"] <= dt and rez["kritimas_s"] <= dt and rez["virsune_s"] >= 3 * dt:
        pastovi = rez["virsunes_svyravimas_db"] <= 1.5
        return dict(rez, forma="stovintis, įjungiamas",
                    kodel=f"staigūs kraštai, {'pastovi' if pastovi else 'kintanti'} galia "
                          f"({rez['virsune_s']} s, svyravimas {rez['virsunes_svyravimas_db']} dB) – "
                          "prietaisas stovėjo vietoje ir buvo įjungtas bei išjungtas")
    if rez["kilimas_s"] == 0 and rez["kritimas_s"] >= 3 * dt:
        return dict(rez, forma="staigus įjungimas, lėtas nykimas",
                    kodel=f"įsijungė staiga, nyko {rez['kritimas_s']} s – šaltinis įjungtas arti ir tolsta")
    if rez["kritimas_s"] == 0 and rez["kilimas_s"] >= 3 * dt:
        return dict(rez, forma="lėtas artėjimas, staigus išjungimas",
                    kodel=f"stiprėjo {rez['kilimas_s']} s, dingo staiga – šaltinis artėjo ir buvo išjungtas")
    return dict(rez, forma="nereguliari",
                kodel=f"kilimas {rez['kilimas_s']} s, kritimas {rez['kritimas_s']} s, viršūnė {rez['virsune_s']} s")


# ---------------------------------------------------------------- 2. spektro pėdsakas

def spektro_pedsakas(profilis):
    """profilis: {MHz: (pokytis_db, n)} -> {"dezes": {dėžė: santykinis kritimas}, "centras_mhz", "gylis_db",
    "dvi_sritys"}. Santykinis kritimas: 1 = stipriausiai paveiktas dažnis, 0 = nepaveiktas."""
    dezes = {}
    for pav, nuo, iki in DEZES:
        v = [(d, n) for mhz, (d, n) in profilis.items() if nuo <= mhz < iki]
        if v:
            dezes[pav] = sum(d * n for d, n in v) / sum(n for _, n in v)
    if not dezes:
        return {"dezes": {}, "gylis_db": 0}
    gylis = min(dezes.values())
    rez = {"gylis_db": round(-gylis, 1), "dezes_db": {k: round(v, 1) for k, v in dezes.items()}}
    rez["dezes"] = ({k: round(max(-0.5, v / gylis), 2) for k, v in dezes.items()} if gylis <= -1.5 else {})
    l1 = [(mhz, -d) for mhz, (d, n) in profilis.items() if 1555 <= mhz <= 1610 and d < -1.0]
    l1_min = min([v for k, v in dezes.items() if k in L1_DEZES] or [0])
    kitu_min = min([v for k, v in dezes.items() if k not in L1_DEZES] or [0])
    if l1 and l1_min <= kitu_min:
        w = sum(x for _, x in l1)
        rez["centras_mhz"] = round(sum(m * x for m, x in l1) / w, 1)
    paveikta = {k for k, v in dezes.items() if v <= -2.5}
    sveika = {k for k, v in dezes.items() if v >= -1.0}
    if paveikta & L1_DEZES and paveikta & ZEMOS_DEZES and (VIDURIO_DEZES & set(dezes)) <= sveika \
            and VIDURIO_DEZES & set(dezes):
        rez["dvi_sritys"] = True
    return rez


AGC_DEZES = {"1": "L1 1575", "5": "L5/E5a 1176", "7": "E5b 1207", "2": "L2 1227", "6": "E6 1278"}


def agc_pedsakas(iv):
    """Telefonas: AGC kiekvienoje juostoje tiesiogiai rodo papildomą radijo energiją, todėl pėdsakas –
    kiek AGC krito kiekvienoje juostoje (mediana per įvykio epochas, kai trukdis stipriausias)."""
    serija = iv.get("serija") or []
    pagal = defaultdict(list)
    for _, _, agc in serija:
        juostos = defaultdict(list)
        for k, v in agc.items():
            juostos[k[-1]].append(v)
        for j, v in juostos.items():
            pagal[j].append(median(v))
    if not pagal:
        return None
    # Imame 30 % stipriausių epochų (kai trukdis aktyvus), kad ramios epochos neužgožtų
    dezes = {}
    for j, v in pagal.items():
        v = sorted(v)[:max(1, len(v) * 3 // 10)]
        dezes[AGC_DEZES.get(j, j)] = mean(v)
    gylis = min(dezes.values())
    if gylis > -2:
        return None
    return {"gylis_db": round(-gylis, 1), "dezes_db": {k: round(v, 1) for k, v in dezes.items()},
            "dezes": {k: round(max(-0.5, v / gylis), 2) for k, v in dezes.items()}, "matas": "AGC"}


def spektro_atstumas(a, b):
    """Dviejų įvykių spektro pėdsakų skirtumas (0 = vienodi). None, jei palyginti nėra pagal ką.
    Stotims reikia bent 4 bendrų dažnių grupių; telefono AGC pėdsakams pakanka 2 juostų."""
    da, db = a.get("dezes") or {}, b.get("dezes") or {}
    bendros = set(da) & set(db)
    if a.get("matas") != b.get("matas"):
        return None
    if len(bendros) < (2 if a.get("matas") == "AGC" else 4):
        return None
    d = mean(abs(da[k] - db[k]) for k in bendros)
    if "centras_mhz" in a and "centras_mhz" in b:
        d += abs(a["centras_mhz"] - b["centras_mhz"]) / 30
    return d


# ---------------------------------------------------------------- 2a. krypties testas

def _lankas(azimutai):
    """Mažiausias lankas (laipsniais), į kurį telpa visi azimutai, ir jo vidurys."""
    a = sorted(x % 360 for x in azimutai)
    if len(a) == 1:
        return 0.0, a[0]
    tarpai = [(a[(i + 1) % len(a)] - a[i]) % 360 for i in range(len(a))]
    i = max(range(len(a)), key=lambda k: tarpai[k])
    pradzia = a[(i + 1) % len(a)]
    plotis = 360 - tarpai[i]
    return plotis, (pradzia + plotis / 2) % 360


def krypties_testas(iv):
    """Ar signalai krito VISOMIS kryptimis, ar tik IŠ VIENOS dangaus pusės, ar tik keli palydovai.

    Fizika: radijo trukdys (trukdytuvas, Saulės radijo pliūpsnis) pakelia triukšmo lygį imtuvo įėjime,
    todėl visų tos juostos palydovų C/N0 krenta vienodai, nesvarbu, kurioje dangaus vietoje palydovas.
    Todėl iš vienos stoties trukdytuvo krypties nustatyti NEGALIMA. Bet kliūtis ar atspindys veikia tik
    palydovus už jos – tada kryptį gauname. O kritę 1–2 palydovai iš daugelio – palydovo ar jo kelio problema."""
    pal = iv.get("palydovai") or []
    if not pal:
        return {"kryptis": "nėra duomenų"}
    # Labiausiai paveikta juosta (pagal palydovų medianą)
    pagal = defaultdict(list)
    for p in pal:
        pagal[p["juosta"]].append(-10.0 if p["krito_db"] is None else p["krito_db"])
    juosta = min(pagal, key=lambda j: median(pagal[j]) if len(pagal[j]) >= 4 else 0)
    sar = [p for p in pal if p["juosta"] == juosta]
    if len(sar) < 4:
        return {"kryptis": "per mažai palydovų", "juosta": juosta}
    d = {id(p): (-10.0 if p["krito_db"] is None else p["krito_db"]) for p in sar}
    krite = [p for p in sar if d[id(p)] <= -2.5]
    sveiki = [p for p in sar if d[id(p)] >= -1.0]
    rez = {"juosta": juosta, "palydovu": len(sar), "krito": len(krite), "dalis": round(len(krite) / len(sar), 2),
           "krite_palydovai": sorted(f"{p['sistema']}{p['nr']:02d}" for p in krite)}
    su_kryptimi = [p for p in krite if p["az"] is not None]
    zemai = [d[id(p)] for p in sar if p["el"] is not None and p["el"] < 30]
    aukstai = [d[id(p)] for p in sar if p["el"] is not None and p["el"] >= 30]
    if zemai and aukstai:
        rez["zemu_aukstu_db"] = (round(median(zemai), 1), round(median(aukstai), 1))
    if 1 <= len(krite) <= 2 and len(sar) >= 6 and rez["dalis"] <= 0.25:
        return dict(rez, kryptis="keli palydovai",
                    kodel=f"krito tik {', '.join(rez['krite_palydovai'])} iš {len(sar)} – palydovo ar jo signalo kelio "
                          "problema, ne radijo trukdys (trukdys paveiktų visus)")
    if len(su_kryptimi) >= 2 and rez["dalis"] < 0.7:
        plotis, centras = _lankas([p["az"] for p in su_kryptimi])
        sveiki_kryptis = [p for p in sveiki if p["az"] is not None]
        uz_lanko = [p for p in sveiki_kryptis if abs((p["az"] - centras + 180) % 360 - 180) > plotis / 2 + 10]
        if plotis <= 100 and len(uz_lanko) >= 2:
            el_max = max(p["el"] for p in su_kryptimi)
            rez.update(azimutas=round(centras), plotis_deg=round(plotis), aukstis_iki=round(el_max))
            kodel = (f"krito tik palydovai azimutu {(centras - plotis / 2) % 360:.0f}–{(centras + plotis / 2) % 360:.0f}° "
                     f"(iki {el_max:.0f}° aukščio), kitomis kryptimis sveiki – kliūtis ar atspindys ta kryptimi")
            if iv.get("agc_juostos"):
                kodel += ("; trukdys patvirtintas AGC, todėl sektorinis kritimas gali būti telefono antenos "
                          "kryptingumas ar kūno užstojimas, ne trukdytuvo kryptis")
            return dict(rez, kryptis="vienas sektorius", kodel=kodel)
    if rez["dalis"] >= 0.6:
        plotis = _lankas([p["az"] for p in su_kryptimi])[0] if len(su_kryptimi) >= 3 else None
        rez["plotis_deg"] = round(plotis) if plotis is not None else None
        return dict(rez, kryptis="visomis kryptimis",
                    kodel=f"krito {len(krite)} iš {len(sar)} palydovų"
                          + (f", išsidėsčiusių {plotis:.0f}° lanke" if plotis else "")
                          + " – priežastis pačioje antenoje ar imtuve (radijo energija: trukdys, Saulės pliūpsnis; "
                            "arba gedimas, sniegas, užstotas telefonas), ne kliūtis kurioje nors pusėje; ar tai trukdys, "
                            "sprendžia juostų palyginimas; trukdytuvo krypties iš vienos stoties nustatyti negalima")
    return dict(rez, kryptis="neaiški", kodel=f"krito {len(krite)} iš {len(sar)} palydovų, aiškaus šablono nėra")


# ---------------------------------------------------------------- 2b. regioninis patikrinimas

def saules_aukstis(lat, lon, laikas):
    """Saulės aukštis virš horizonto (laipsniais), ~0,5° tikslumu – pakanka "diena ar naktis"."""
    t = datetime.fromisoformat(laikas.replace("Z", "+00:00"))
    n = t.timetuple().tm_yday
    b = 2 * math.pi * (n - 81) / 364
    laiko_lygtis = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)      # minutės
    deklinacija = math.radians(23.44) * math.sin(2 * math.pi * (284 + n) / 365)
    valandos = t.hour + t.minute / 60 + t.second / 3600 + lon / 15 + laiko_lygtis / 60
    h = math.radians(15 * (valandos - 12))
    f = math.radians(lat)
    return math.degrees(math.asin(math.sin(f) * math.sin(deklinacija) + math.cos(f) * math.cos(deklinacija) * math.cos(h)))


def regioninis_patikrinimas(pradzia, pabaiga, eilutes, intervalas_s=30.0):
    """Kiek VISŲ stočių (ne tik tų, kuriose aptiktas įvykis) tuo metu matė kritimą bent 2 juostose.
    Grąžina None, jei duomenų nėra, kitaip {"paveiktos", "visos", "plotis_km", "saule_virs": bool}."""
    if not eilutes:
        return None
    t0, t1 = _t(pradzia) - intervalas_s, _t(pabaiga) + intervalas_s
    paveiktos, visos = [], []
    for stotis, e in eilutes.items():
        laikai = [l for l in e["pokyciai"] if t0 <= _t(l) <= t1]
        if not laikai:
            continue
        visos.append(stotis)
        for l in laikai:
            j = e["pokyciai"][l]
            if sum(1 for v in j.values() if v <= -1.5) >= 2:
                paveiktos.append(stotis)
                break
    if len(visos) < 3:
        return None
    koord = [(eilutes[s]["lat"], eilutes[s]["lon"]) for s in paveiktos if eilutes[s]["lat"] is not None]
    plotis = max([atstumas_km(*a, *b) for a in koord for b in koord] or [0])
    saule = [saules_aukstis(la, lo, pradzia) for la, lo in koord]
    return {"paveiktos": sorted(paveiktos), "visos": sorted(visos), "plotis_km": round(plotis),
            "saule_virs": bool(saule) and min(saule) > 0, "saules_aukstis": [round(x) for x in saule]}


def regioninis_ivykis(iv, eilutes):
    """Įvykis yra regioninio triukšmo pakilimo dalis, jei ≥ 3 stotys ir ≥ 60 % visų stočių per ≥ 200 km
    tuo pačiu metu matė kritimą keliose juostose. Jei visur Saulė virš horizonto – Saulės radijo pliūpsnis."""
    if iv.get("telefonas"):
        return None
    r = regioninis_patikrinimas(iv["pradzia"], iv["pabaiga"], eilutes, iv.get("intervalas_s", 30.0))
    if not r or len(r["paveiktos"]) < 3 or len(r["paveiktos"]) < 0.6 * len(r["visos"]) or r["plotis_km"] < 200:
        return None
    return r


# ---------------------------------------------------------------- 3. prietaisų tipai

def yra_trukdys(iv):
    if iv["klase"] == SAULES_KLASE:
        return False
    return iv["klase"].startswith(TRUKDZIU_KLASES) and not iv["klase"].startswith("neaiškus") \
        or (iv["klase"].startswith("neaiškus") and iv["spektras"].get("gylis_db", 0) >= 2.5)


def grupuoti(ivykiai):
    """Trukdžių įvykiai su panašiu spektru -> tas pats prietaiso tipas. Telefonai ir stotys atskirai
    (skirtingi imtuvai mato skirtingus dažnius). Grąžina {tipas: [įvykiai]}."""
    grupes = []
    for iv in sorted((x for x in ivykiai if yra_trukdys(x)), key=lambda x: -x["spektras"].get("gylis_db", 0)):
        geriausia, geriausias_d = None, None
        for g in grupes:
            if g[0]["telefonas"] != iv["telefonas"]:
                continue
            ds = [d for d in (spektro_atstumas(iv["spektras"], x["spektras"]) for x in g) if d is not None]
            if not ds:
                continue
            d = mean(ds)
            if d <= PANASUMO_RIBA and (geriausias_d is None or d < geriausias_d):
                geriausia, geriausias_d = g, d
        if geriausia is None:
            grupes.append([iv])
        else:
            geriausia.append(iv)
    grupes.sort(key=lambda g: (-len(g), g[0]["pradzia"]))
    tipai = {}
    for n, g in enumerate(grupes, start=1):
        vardas = f"P{n}"
        for iv in g:
            iv["prietaisas"] = vardas
        tipai[vardas] = g
    return tipai


def tipo_aprasas(vardas, g):
    klase = Counter(iv["klase"].split(" (")[0] for iv in g).most_common(1)[0][0]
    agc = [iv for iv in g if iv["spektras"].get("matas") == "AGC"]
    nuo = [iv["pedsakas"]["nuo_mhz"] for iv in g if iv["pedsakas"].get("nuo_mhz") and iv not in agc]
    iki = [iv["pedsakas"]["iki_mhz"] for iv in g if iv["pedsakas"].get("iki_mhz") and iv not in agc]
    centras = [iv["spektras"]["centras_mhz"] for iv in g if "centras_mhz" in iv["spektras"]]
    formos = Counter(iv["laikas"]["forma"] for iv in g)
    valandos = sorted({iv["pradzia"][11:13] for iv in g})
    return {
        "tipas": vardas, "klase": klase, "ivykiu": len(g),
        "stotys": sorted({iv["stotis"] for iv in g}),
        "dienos": sorted({iv["pradzia"][:10] for iv in g}),
        "valandos_utc": valandos,
        "dazniai": (f"{median(nuo):.0f}–{median(iki):.0f} MHz" if nuo and iki
                    else "AGC: " + ", ".join(sorted({k for iv in agc for k, v in iv["spektras"]["dezes"].items() if v >= 0.5}))
                    if agc else "—"),
        "centras_mhz": round(median(centras), 1) if centras else None,
        "gylis_db": round(median(iv["spektras"].get("gylis_db", 0) for iv in g), 1),
        "formos": ", ".join(f"{f} ×{k}" for f, k in formos.most_common()),
        "dvi_sritys": sum(1 for iv in g if iv["spektras"].get("dvi_sritys")),
    }


# ---------------------------------------------------------------- 4. ryšiai tarp įvykių

def rysiai(ivykiai, tipai):
    """Hipotezės apie šaltinius. Kiekviena – {"rusis", "aprasas", ...}."""
    rez = []
    trukdziai = [iv for iv in ivykiai if iv.get("prietaisas")]
    # a) vienas tipas – kelios vietos
    for vardas, g in tipai.items():
        stotys = sorted({iv["stotis"] for iv in g})
        if len(stotys) >= 2:
            rez.append({"rusis": "vienas tipas, kelios vietos", "tipas": vardas,
                        "aprasas": f"{vardas} pėdsakas matytas {len(stotys)} vietose: {', '.join(stotys)} "
                                   f"({len(g)} įvykiai). Tas pats prietaiso modelis; ar tas pats fizinis prietaisas – "
                                   "žr. judėjimo ryšius žemiau."})
    # b) viena vieta – keli tipai
    pagal_stoti = defaultdict(set)
    for iv in trukdziai:
        pagal_stoti[iv["stotis"]].add(iv["prietaisas"])
    for stotis, ts in sorted(pagal_stoti.items()):
        if len(ts) >= 2:
            rez.append({"rusis": "viena vieta, keli šaltiniai", "stotis": stotis,
                        "aprasas": f"{stotis}: {len(ts)} skirtingi pėdsakai ({', '.join(sorted(ts, key=lambda x: int(x[1:])))}) – "
                                   "vietą paveikė skirtingų tipų prietaisai"})
    # c) vienu metu toli esančios stotys
    for i, a in enumerate(trukdziai):
        for b in trukdziai[i + 1:]:
            if a["stotis"] == b["stotis"] or None in (a["lat"], b["lat"]):
                continue
            if not (_t(b["pradzia"]) - 60 <= _t(a["pabaiga"]) and _t(a["pradzia"]) - 60 <= _t(b["pabaiga"])):
                continue
            d = atstumas_km(a["lat"], a["lon"], b["lat"], b["lon"])
            ds = spektro_atstumas(a["spektras"], b["spektras"])
            panasus = ds is not None and ds <= PANASUMO_RIBA
            h = min_saltinio_aukstis_m(d)
            antzeminis = radijo_horizontas_km(ANTZEMINIS_M, STOTIES_ANTENA_M)
            if d <= 2 * antzeminis:
                isvada = "vienas antžeminis šaltinis tarp stočių gali pasiekti abi"
            elif h >= 300:
                isvada = (f"vienas šaltinis turėtų būti ≥ {h:.0f} m aukštyje – orlaivis"
                          + ("" if panasus else ", arba (kadangi pėdsakai skiriasi) du atskiri šaltiniai")
                          + "; arba priežastis ne Žemėje (palydovas, jonosfera) – patikrinti, ar krito tie patys palydovai")
            else:
                isvada = f"vienas šaltinis turėtų būti ≥ {h:.0f} m aukštyje (bokštas, kalva) arba du šaltiniai"
            ka, kb = set(a["kryptis"].get("krite_palydovai", [])), set(b["kryptis"].get("krite_palydovai", []))
            if a["kryptis"].get("dalis", 0) >= 0.6 and b["kryptis"].get("dalis", 0) >= 0.6:
                isvada += "; abiejose krito beveik visi palydovai – ne palydovo gedimas"
            elif ka and kb:
                bendri = ka & kb
                isvada += (f"; kritę palydovai sutampa {len(bendri)} iš {len(ka | kb)}"
                           + (" – tie patys palydovai visur: palydovo problema" if len(bendri) >= 0.7 * len(ka | kb)
                              else " – skirtingi palydovai, todėl ne palydovo gedimas"))
            rez.append({"rusis": "vienu metu kelios vietos", "laikas": a["pradzia"],
                        "aprasas": f"{a['pradzia'][:16].replace('T', ' ')} {a['stotis']} ({a['prietaisas']}) ir "
                                   f"{b['stotis']} ({b['prietaisas']}), {d:.0f} km: pėdsakai "
                                   f"{'panašūs' if panasus else 'skirtingi' if ds is not None else 'nepalyginami'}; {isvada}"})
    # d) tas pats tipas iš eilės skirtingose stotyse – judantis šaltinis?
    antzeminis = radijo_horizontas_km(ANTZEMINIS_M, STOTIES_ANTENA_M)
    for vardas, g in tipai.items():
        g = sorted(g, key=lambda x: x["pradzia"])
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if a["stotis"] == b["stotis"] or None in (a["lat"], b["lat"]):
                    continue
                dt_h = (_t(b["pradzia"]) - _t(a["pabaiga"])) / 3600
                if not 0.05 < dt_h <= 6:
                    continue
                d = atstumas_km(a["lat"], a["lon"], b["lat"], b["lon"])
                v = max(0.0, d - 2 * antzeminis) / dt_h
                if 30 <= v <= 130:
                    rez.append({"rusis": "galimai judantis šaltinis", "tipas": vardas,
                                "aprasas": f"{vardas}: {a['stotis']} {a['pradzia'][:16].replace('T', ' ')} -> "
                                           f"{b['stotis']} {b['pradzia'][11:16]} ({d:.0f} km per {dt_h:.1f} h, "
                                           f"reikia ~{v:.0f} km/h) – suderinama su tuo pačiu automobiliu"})
    # e) pasikartojimas: tas pats tipas toje pačioje vietoje skirtingomis dienomis
    savaites = ["pirm.", "antr.", "treč.", "ketv.", "penkt.", "šešt.", "sekm."]
    for vardas, g in tipai.items():
        pagal = defaultdict(list)
        for iv in g:
            pagal[iv["stotis"]].append(iv)
        for stotis, sar in pagal.items():
            dienos = sorted({iv["pradzia"][:10] for iv in sar})
            if len(dienos) < 2:
                continue
            minutes = sorted(int(iv["pradzia"][11:13]) * 60 + int(iv["pradzia"][14:16]) for iv in sar)
            sd = sorted({savaites[datetime.fromisoformat(d).weekday()] for d in dienos}, key=savaites.index)
            nuo, iki = minutes[0], minutes[-1]
            tekstas = (f"{vardas} prie {stotis}: {len(sar)} įvykiai {len(dienos)} skirtingomis dienomis "
                       f"({', '.join(sd)}), visi {nuo // 60:02d}:{nuo % 60:02d}–{iki // 60:02d}:{iki % 60:02d} UTC")
            if len(sar) >= 3 and nuo >= 5 * 60 and iki <= 19 * 60:
                tekstas += " – tik dienos metu, naktį nė vieno: žmogaus veiklos ritmas (eismas, darbo valandos)"
            # Tas pats paros metas (±30 min) skirtingomis dienomis
            poros = [(x, y) for i, x in enumerate(sar) for y in sar[i + 1:] if x["pradzia"][:10] != y["pradzia"][:10]
                     and abs((int(x["pradzia"][11:13]) * 60 + int(x["pradzia"][14:16]))
                             - (int(y["pradzia"][11:13]) * 60 + int(y["pradzia"][14:16]))) <= 30]
            if poros:
                tekstas += "; tuo pačiu metu (±30 min) kartojosi: " + ", ".join(
                    f"{x['pradzia'][5:16].replace('T', ' ')} ir {y['pradzia'][5:16].replace('T', ' ')}" for x, y in poros)
            rez.append({"rusis": "kartojasi", "tipas": vardas, "stotis": stotis, "aprasas": tekstas})
    # h) regioniniai reiškiniai (sugrupuoti pagal minutę)
    matyti = set()
    for iv in ivykiai:
        reg = iv.get("regionas")
        if not reg or iv["pradzia"][:16] in matyti:
            continue
        matyti.add(iv["pradzia"][:16])
        tie = [x for x in ivykiai if x.get("regionas") and x["pradzia"][:16] == iv["pradzia"][:16]]
        kryptys = {x["stotis"]: x["kryptis"].get("kryptis") for x in tie}
        rinkiniai = [set(x["kryptis"].get("krite_palydovai", [])) for x in tie if x["kryptis"].get("krite_palydovai")]
        palydovai = ""
        if tie and all(x["kryptis"].get("dalis", 0) >= 0.6 for x in tie):
            # Kai krito beveik visi palydovai, sutapimas didelis savaime (stotys mato tą patį dangų)
            palydovai = "; visose stotyse krito beveik visi palydovai – ne vieno ar kelių palydovų gedimas"
        elif len(rinkiniai) >= 2:
            bendri, visi = set.intersection(*rinkiniai), set.union(*rinkiniai)
            palydovai = (f"; kritę palydovai visose stotyse sutampa {len(bendri)} iš {len(visi)}"
                         + (" – ne vieno palydovo gedimas" if len(bendri) < 0.7 * len(visi) else " – tie patys palydovai"))
        rez.append({"rusis": "regioninis reiškinys", "laikas": iv["pradzia"],
                    "aprasas": f"{iv['pradzia'][:16].replace('T', ' ')}: kritimas keliose juostose "
                               f"{len(reg['paveiktos'])} iš {len(reg['visos'])} stočių ({', '.join(reg['paveiktos'])}), "
                               f"plotas iki {reg['plotis_km']} km; Saulės aukštis {reg['saules_aukstis']}° – "
                               + ("Saulės radijo pliūpsnis tikėtinas (patikrinti NOAA GOES žybsnių sąrašą)"
                                  if reg["saule_virs"] else "naktis: jonosfera ar kitas regioninis reiškinys")
                               + "; krypties testas: " + ", ".join(f"{k} {v}" for k, v in sorted(kryptys.items()))
                               + palydovai})

    # g) seansas: to paties tipo įvykiai toje pačioje vietoje su trumpais tarpais – vienas šaltinio veikimo laikotarpis
    for vardas, g in tipai.items():
        pagal = defaultdict(list)
        for iv in g:
            pagal[iv["stotis"]].append(iv)
        for stotis, sar in pagal.items():
            sar.sort(key=lambda x: x["pradzia"])
            tarpas_max = 600 if sar[0]["telefonas"] else 1800
            seansai, dabar = [], [sar[0]]
            for iv in sar[1:]:
                if _t(iv["pradzia"]) - _t(dabar[-1]["pabaiga"]) <= tarpas_max:
                    dabar.append(iv)
                else:
                    seansai.append(dabar)
                    dabar = [iv]
            seansai.append(dabar)
            for se in seansai:
                if len(se) < 2:
                    continue
                tarpai = [_t(se[i + 1]["pradzia"]) - _t(se[i]["pradzia"]) for i in range(len(se) - 1)]
                impulsu = sum(iv["laikas"].get("impulsai", 1) for iv in se)
                trukme = _t(se[-1]["pabaiga"]) - _t(se[0]["pradzia"]) + se[0]["intervalas_s"]
                cv = pstdev(tarpai) / mean(tarpai) if len(tarpai) >= 2 and mean(tarpai) else None
                ritmas = ("reguliarūs" if cv is not None and cv < 0.25 else "nereguliarūs") if cv is not None else ""
                rez.append({"rusis": "seansas", "tipas": vardas, "stotis": stotis,
                            "aprasas": f"{vardas} prie {stotis} {se[0]['pradzia'][:16].replace('T', ' ')}–"
                                       f"{se[-1]['pabaiga'][11:16]} ({trukme / 60:.0f} min): {len(se)} pliūpsniai"
                                       + (f", iš viso {impulsu} impulsai" if impulsu > len(se) else "")
                                       + f", tarpai {min(tarpai):.0f}–{max(tarpai):.0f} s"
                                       + (f" ({ritmas})" if ritmas else "")
                                       + " – galimai tas pats šaltinis, veikęs su pertraukomis"})

    # f) dvi atskiros dažnių sritys viename įvykyje
    for iv in trukdziai:
        if iv["spektras"].get("dvi_sritys"):
            rez.append({"rusis": "du šaltiniai vienu metu?", "stotis": iv["stotis"],
                        "aprasas": f"{iv['stotis']} {iv['pradzia'][:16].replace('T', ' ')}: paveikta ir L1 sritis, ir "
                                   "L5/E5, o tarp jų (L2, E6) sveika – du šaltiniai vienu metu arba daugiajuostis trukdytuvas"})
    return rez


# ---------------------------------------------------------------- viskas kartu

SAULES_KLASE = "Saulės radijo pliūpsnis (regioninis triukšmo pakilimas)"


def analizuoti(ivykiai, eilutes=None):
    """Prideda kiekvienam įvykiui "kryptis", "laikas", "spektras", "prietaisas"; grąžina (tipų aprašai, ryšiai).
    eilutes – visų stočių paros juostų pokyčiai (pedsakas.STOCIU_EILUTES) regioniniam patikrinimui."""
    for iv in ivykiai:
        iv["kryptis"] = krypties_testas(iv)
        reg = regioninis_ivykis(iv, eilutes)
        iv["regionas"] = reg
        if reg:
            # Daug stočių šimtų km plote vienu metu: tai ne vietinis prietaisas. Antžeminis trukdytuvas
            # tiek stočių nepasiektų (radijo horizontas ~19 km), o dieną – tikėtinas Saulės radijo pliūpsnis.
            if reg["saule_virs"]:
                iv["klase_pries"] = iv["klase"]
                iv["klase"], iv["tikimybe"] = SAULES_KLASE, "vidutinė"
                iv["kodel"] = (f"kritimas keliose juostose vienu metu {len(reg['paveiktos'])} iš {len(reg['visos'])} stočių "
                               f"({', '.join(reg['paveiktos'])}, iki {reg['plotis_km']} km), visur Saulė virš horizonto; "
                               f"anksčiau klasifikuota: {iv['klase_pries']}; " + iv["kodel"])
            elif not iv["klase"].startswith("kosminiai orai"):
                iv["kodel"] = (f"tuo pačiu metu krito {len(reg['paveiktos'])} iš {len(reg['visos'])} stočių "
                               f"(iki {reg['plotis_km']} km) – regioninis reiškinys; " + iv["kodel"])
    for iv in ivykiai:
        agc = agc_pedsakas(iv) if iv.get("telefonas") and iv.get("agc_juostos") else None
        iv["spektras"] = agc or spektro_pedsakas(iv["profilis"])
        iv["prietaisas"] = ""
        # Laiko forma aiškinama tik trukdžiams: natūralaus kritimo (kliūtis, sniegas) forma šaltinio neapibūdina
        iv["laikas"] = laiko_pedsakas(iv) if yra_trukdys(iv) else {"forma": "", "kodel": ""}
    tipai = grupuoti(ivykiai)
    return [tipo_aprasas(v, g) for v, g in tipai.items()], rysiai(ivykiai, tipai)


def spausdinti(aprasai, rysiu_sarasas):
    print(f"\nPRIETAISŲ TIPAI pagal spektro pėdsaką ({len(aprasai)})")
    print(f"{'Tipas':<6}{'Įvyk.':>6}  {'Klasė':<34}{'Dažniai':<18}{'Centras':>8}{'Gylis':>7}  Stotys | Laiko forma")
    for a in aprasai:
        c = f"{a['centras_mhz']:.0f}" if a["centras_mhz"] else "—"
        print(f"{a['tipas']:<6}{a['ivykiu']:>6}  {a['klase'][:33]:<34}{a['dazniai']:<18}{c:>8}{a['gylis_db']:>6} dB"
              f"  {', '.join(a['stotys'])} | {a['formos']}")
    print(f"\nRYŠIAI TARP ĮVYKIŲ (hipotezės, {len(rysiu_sarasas)})")
    tvarka = ["regioninis reiškinys", "vienu metu kelios vietos", "galimai judantis šaltinis", "vienas tipas, kelios vietos",
              "viena vieta, keli šaltiniai", "seansas", "kartojasi", "du šaltiniai vienu metu?"]
    for rusis in tvarka:
        sar = [r for r in rysiu_sarasas if r["rusis"] == rusis]
        if sar:
            print(f"  [{rusis}]")
            for r in sar:
                print(f"    {r['aprasas']}")
