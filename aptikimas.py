"""Aptikimo logika vienai stočiai (arba bokštui, arba telefonui).

Pagrindinė idėja:
    Gamta signalą gali tik SUSILPNINTI arba SUTRIKDYTI, ir dažniausiai visose juostose panašiai.
    Tik žmogus gali įnešti papildomos energijos (trukdymas) arba priversti signalą
    nuosekliai meluoti (klastojimas).

Kiekvienam palydovui ir juostai saugome paskutinių N "ramių" matavimų medianą (bazę).
Kiekvieną epochą skaičiuojame, kiek dabartinis signalas nukrypo nuo bazės (decibelais).
Iš šių nuokrypių ir kitų matavimų (fazė, pseudoatstumas, AGC, padėtis) sudarome taisykles,
o sprendimą priimame pagal pasitikėjimo balą (0–100).

Taisyklės:
    R1  visų juostų signalai krito (gamta: sniegas, gedimas)
    R2  L1 signalai įtartinai vienodi ir stiprūs (klastojimas)
    R3  stovintis imtuvas "pajudėjo" arba telefono padėtis šoktelėjo neįmanomai (klastojimas)
    R6  imtuvo laikrodis nušoko (telefonas – iš laikrodžio lauko, stotis – iš pseudoatstumų) (klastojimas)
    R7  AGC krito: į juostą atėjo papildomos radijo energijos (trukdymas, tik telefonas)
    R8  L1 elgiasi kitaip nei kita juosta (trukdymas)
    R9  dalis palydovų stipriai svyruoja, vidurkis nekinta (atspindžiai)
    R10 visos juostos kartu sustiprėjo (priėmimo sąlygų pokytis)
    R11 kritę palydovai yra už kliūties pagal dangaus kaukę (užstojimas)
    R12 L1 praranda sekimą (fazės šuoliai), kitos juostos – ne (trukdymas)
    R13 jonosferos scintiliacija pagal ROTI indeksą (kosminiai orai – ne ataka)
    R14 tas pats kritimas buvo ir vakar tuo pačiu siderinės paros metu (geometrija/atspindžiai – ne ataka)
    R15 L1 sritis krito kelių sistemų (GPS, Galileo, GLONASS, BeiDou) palydovuose vienu metu (trukdymas)
    R16 tame pačiame dažnyje krito tik viena sistema (GPS ar Galileo) – ne radijo trukdys
    R17 pseudoatstumas nesutampa su faze daugeliui palydovų (sekimo klaidos – trukdymo/klastojimo požymis)
    R18 telefonas juda (vaikščiojimas nėra klastojimas)
    R19 telefono padėtį pateikė programa (Android MockLocation) (klastojimas)
    R20 signalo stiprumas nepriklauso nuo palydovo aukščio – signalai iš vieno siųstuvo (klastojimas)
    R21 vienoje juostoje krito beveik VISI palydovai, kitoje – beveik nė vienas (trukdymas: pakilo triukšmo lygis)
    R22 1575 MHz dažnyje krito ir GPS, ir Galileo, o kitų dažnių sistemos sveikos – siauras trukdys (trukdymas)
    R23 kelios žemosios juostos (L5, E5b, L2, E6) krito, L1 sveika – aviacija, radaras (trukdymas)
"""
import math
from collections import deque
from datetime import datetime
from statistics import median, pstdev

from bendra import atstumas_km
from dangaus_kauke import ZEMAS_AUKSTIS, uzstota

# ---- Slenksčiai. Pagrįsti tikrais 7 stočių duomenimis (2026-11-21–25 ir G4 audros 2025-11-11, 2026-01-19)
BAZES_ILGIS = 10             # kiek paskutinių ramių matavimų laikome bazėje
MIN_BAZE = 3                 # kiek matavimų reikia, kad palydovą įtrauktume
KRITIMAS_DB = 3.0            # juostos vidurkio kritimas, laikomas reikšmingu (~6 kartus didesnis už triukšmą)
JUOSTU_SKIRTUMAS_DB = 3.0    # R8: L1 pokytis skiriasi nuo kitos juostos pokyčio
STIPRUS_DB = 4.5             # stiprus įvykis: patvirtinamas iš karto (stotyse duomenys kas 30 s)
SVEIKA_DB = -1.5             # stoties juosta laikoma sveika, jei nukrito mažiau (R8, R15)
SVYRAVIMAS_DB = 4.0          # R9: atskiro palydovo svyravimas (atspindžiai)
VIENODUMAS_DB = 1.5          # R2: L1 signalų sklaida tarp palydovų (tikri palydovai labai skiriasi)
POSLINKIS_M = 30.0           # R3: stovinti stotis "pajudėjo"
LAIKRODIS_NS = 1000.0        # R6: laikrodžio šuolis (1 mikrosekundė)
AGC_DB = 3.0                 # R7: stiprinimo (AGC) kritimas
LLI_L1_DALIS = 0.3           # R12: L1 sekimą prarado ≥ 30 % palydovų (ramiu metu ≤ 14 %)
ROTI_RIBA = 0.4              # R13: ROTI mediana, TECU/min (ramu ~0,05; G4 audra 0,7–1,8)
ROT_SUOLIS = 5.0             # TECU/min: didesnis ROT – nepažymėtas fazės šuolis, ne jonosfera
SISTEMOS_KRITIMAS_DB = 2.0   # R15: sistemos L1 mediana krito bent tiek
LAIKRODZIO_SUOLIS_M = 300.0  # R6 stotims: 1 µs = 300 m (stebėta ramiu metu ir per audras: ≤ 25 m)
LAIKRODZIO_DREIFAS_M = 60.0  # R6 stotims: lėtas laiko "tempimas" – 2 epochos iš eilės
CMC_RIBA_M = 10.0            # R17: kodo ir fazės skirtumo pokytis per epochą
CMC_DALIS = 0.3              # R17: tiek palydovų (ramiu metu ≤ 14 %)
VIENODUMAS_TIK_DB = 1.0      # R2 be stiprumo sąlygos: ramiu metu L1 sklaida niekada < 1,4 dB (7 stotys, 9 paros)
KORELIACIJA_RIBA = 0.2       # R20: stiprumo ir aukščio koreliacija ramiu metu 0,6–0,96 (retai iki 0,1 vienai epochai)
TOLYGUS_DALIS = 0.8          # R21: krito ≥ 80 % juostos palydovų (ramiu metu ≤ 30 %, tik tikrų trukdžių metu daugiau)
SIDERINIS_POSLINKIS_S = 236  # palydovų geometrija kartojasi kas 23 h 56 min (~236 s anksčiau)
KARTOJASI_DB = 2.0           # R14: šiandien ir vakar signalas skiriasi mažiau nei tiek
JUDEJIMO_GREITIS = 0.7       # R18: m/s (ėjimas ~1,5 m/s, stovint 0)
MS_M = 299792.458            # 1 ms šviesos kelias: imtuvai laikrodį koreguoja 1 ms šuoliais – tai normalu

C = 299792458.0
DAZNIS = {("G", "1"): 1575.42e6, ("G", "2"): 1227.60e6, ("G", "5"): 1176.45e6,
          ("E", "1"): 1575.42e6, ("E", "5"): 1176.45e6}

# ---- Telefono (GnssLogger, 1 s) profilis. Telefono signalai kas sekundę svyruoja daug labiau nei
# stoties 30 s vidurkiai (ranka, kūnas, prasta antena), todėl bazė ilgesnė, ribos platesnės,
# o įvykis patvirtinamas pagal kelių sekundžių langą. Patikrinta su tikrais Samsung S21 ir Pixel 8 įrašais.
TELEFONO_PROFILIS = {
    "bazes_ilgis": 60,           # 1 min ramių matavimų
    "svyravimas_db": 8.0,        # R9: vienas telefono palydovas lengvai pašoka 4–6 dB
    "svyruojanciu_dalis": 0.4,
    "agc_db": 4.0,               # Samsung AGC ramiu metu svyruoja ±3 dB
    "langas": 5,                 # patvirtinimas: bent 3 iš paskutinių 5 sekundžių
    "langas_reikia": 3,
    "ramu_reikia": 10,           # atgal į "normalu" tik po 10 ramių sekundžių iš eilės (be "mirksėjimo")
    "laikrodis_ns": 5000.0,      # R6: telefono laikrodis pirmomis sekundėmis pasitaiso ~1 µs žingsniais
}

# Pasitikėjimo balas: kiek kiekvienas požymis prideda (+) arba atima (−) trukdymo versijai.
# Trukdymas skelbiamas, kai balas ≥ 50; stiprus (patvirtinamas per 1 epochą), kai ≥ 60.
BALAI_TRUKDYMAS = {"R7": 50, "R8": 40, "R21": 40, "R22": 40, "R15": 30, "R23": 30, "R12": 25, "R17": 10}
BALAI_PRIES = {"R13": -40, "R14": -30, "R16": -40, "R1": -20, "R11": -40, "R18": -20}
TRUKDYMO_RIBA, STIPRAUS_RIBA = 50, 60

# Wazuh lygiai
LYGIAI = {"normalu": 0, "atspindys_ar_uzstojimas": 3, "sniegas_ar_apledejimas": 3,
          "irangos_gedimas": 3, "priemimo_salygu_pokytis": 3, "uzstojimas_pagal_kauke": 3,
          "jonosferos_trikdis": 3, "atspindys_kartojasi": 3, "sistemos_anomalija": 3,
          "pasikartojantis_trukdymas": 6, "trukdymas": 10, "klastojimas": 13}
PASIKARTOJIMO_LANGAS_S = 6 * 3600   # kiek laiko atgal ieškome to paties pėdsako trukdžių
PASIKARTOJIMO_KARTU = 3             # po tiek tos pačios rūšies trukdžių tolesni – "pasikartojantis" (lygis 6)


def siderine_baze(epochos, intervalas_s=30.0):
    """Vakarykštės paros epochos -> {(sistema, nr, juosta): {paros sekundė: stiprumas}} R14 taisyklei."""
    vakar = {}
    for e in epochos:
        t = e["laikas"]
        sek = int(t[11:13]) * 3600 + int(t[14:16]) * 60 + int(t[17:19])
        for p in e["palydovai"]:
            vakar.setdefault((p["sistema"], p["nr"], p["juosta"]), {})[sek] = p["stiprumas"]
    return vakar


def _koreliacija(poros):
    """Pirsono koreliacija tarp porų pirmų ir antrų narių (None, jei sklaidos nėra)."""
    n = len(poros)
    mx = sum(x for x, _ in poros) / n
    my = sum(y for _, y in poros) / n
    sxy = sum((x - mx) * (y - my) for x, y in poros)
    sxx = sum((x - mx) ** 2 for x, _ in poros)
    syy = sum((y - my) ** 2 for _, y in poros)
    if sxx < 1e-9 or syy < 1e-9:
        return 0.0
    return sxy / math.sqrt(sxx * syy)


def palydovu_gedimai(rezultatai, min_stociu=3):
    """Kelių stočių vienos epochos rezultatai -> palydovai, kurių signalas vienu metu krito ≥ 6 dB
    bent min_stociu stotyse, nors tos stotys kitaip ramios. Tai palydovo (ne stoties ir ne trukdžio) problema:
    trukdytuvas žemėje paveiktų visus palydovus vienoje vietoje, o ne vieną palydovą visur."""
    kiek = {}
    for r in rezultatai:
        krite = r["rodikliai"].get("stipriai_krite_palydovai") or []
        if len(krite) > 2:                      # krito daug palydovų – tai stoties įvykis, ne palydovo
            continue
        for s in krite:
            kiek.setdefault(s, set()).add(r["stotis"])
    return {s: sorted(st) for s, st in kiek.items() if len(st) >= min_stociu}


class Stotis:
    """Vienos stoties būsena: bazės, ankstesni rezultatai, patvirtinimo skaitliukai."""

    def __init__(self, kodas, lat=None, lon=None, intervalas_s=30.0, kauke=None, vakar=None):
        self.kodas = kodas
        self.kauke = kauke                       # dangaus kaukė: kur dangų užstoja pastatai / reljefas
        self.vakar = vakar                       # vakarykštės paros signalai (siderinė bazė, R14)
        self.lat, self.lon = lat, lon            # žinoma tikra vieta (stotims) arba None
        self.intervalas_s = intervalas_s
        self.baze = {}                           # (sistema, nr, juosta) -> deque stiprumų
        self.agc_baze = {}                       # juosta -> deque AGC reikšmių
        self.ankstesnis_laikrodis = None
        self.padeciu_pradzia = []                # telefonui: pirmos padėtys vietai nustatyti
        self.ankstesne_padetis = None            # telefonui: (laikas, padetis) šuoliams tikrinti
        self.ankstesni_l1 = deque(maxlen=5)      # L1 pokyčių istorija (ar kritimas lėtas)
        self.ankstesnis_palydovu_sk = None
        self.busena = "normalu"                  # patvirtinta būsena
        self.kandidatas, self.kandidato_kartai = "normalu", 0
        self.ivykio_pradzia = None
        self.paskutinis_laikas = None            # spragoms aptikti
        self.naturalus_is_eiles = 0              # kiek epochų iš eilės trunka natūralus trikdis
        # Fazės ir pseudoatstumų būsena (stotys)
        self.tec = {}                            # (sistema, nr) -> paskutinis TEC
        self.rot = {}                            # (sistema, nr) -> deque ROT (TECU/min)
        self.q = {}                              # (sistema, nr) -> pseudoatstumas − geometrinis atstumas
        self.cmc = {}                            # (sistema, nr) -> pseudoatstumas − fazė (m)
        self.laikrodzio_pokytis = None           # paskutinių ramių epochų laikrodžio pokyčiai (m)
        self.dreifo_is_eiles = 0
        self.laikrodzio_triuksmas = deque(maxlen=240)   # |nuokrypis| ramiu metu – imtuvo laikrodžio "norma" (2 val.)
        self.laukiantis_suolis = None                    # šuolis, kurį patvirtinsime, jei kitą epochą jis nedings
        self.suoliu_laikai = deque(maxlen=10)            # patvirtintų laikrodžio šuolių laikai
        self.trukdziu_istorija = deque(maxlen=200)       # (laikas, pėdsakas, gylis) – pasikartojantiems trukdžiams
        self.nuo_r1 = 999                        # kiek epochų praėjo nuo paskutinio visų juostų kritimo (R1)
        self.koreliacija_is_eiles = 0            # R20: kiek epochų iš eilės stiprumas nepriklauso nuo aukščio
        # Telefonas (GnssLogger) siunčia kas 1 s, stotys kas 30 s
        self.telefonas = intervalas_s < 10
        self.bazes_ilgis = TELEFONO_PROFILIS["bazes_ilgis"] if self.telefonas else BAZES_ILGIS
        self.svyravimas_db = TELEFONO_PROFILIS["svyravimas_db"] if self.telefonas else SVYRAVIMAS_DB
        self.svyruojanciu_dalis = TELEFONO_PROFILIS["svyruojanciu_dalis"] if self.telefonas else 0.2
        self.agc_db = TELEFONO_PROFILIS["agc_db"] if self.telefonas else AGC_DB
        self.laikrodis_ns = TELEFONO_PROFILIS["laikrodis_ns"] if self.telefonas else LAIKRODIS_NS
        self.istorija = deque(maxlen=TELEFONO_PROFILIS["langas"])   # telefonui: paskutinių sekundžių priežastys
        self.ramu_is_eiles = 0
        self.nuo_atakos = 999                    # telefonui: kiek sekundžių praėjo nuo paskutinio atakos požymio

    def _patikrinti_spraga(self, laikas):
        """Po ilgos duomenų spragos bazė pasensta (palydovai pasislinko), todėl ją pradedame iš naujo."""
        try:
            t = datetime.fromisoformat(laikas.replace("Z", "+00:00")).timestamp()
        except (ValueError, AttributeError):
            return None
        if self.paskutinis_laikas is not None and t - self.paskutinis_laikas > max(10 * self.intervalas_s, 300):
            self.baze.clear()
            self.agc_baze.clear()
            self.ankstesni_l1.clear()
            self.ankstesnis_laikrodis = None
            self.tec.clear(), self.rot.clear(), self.q.clear(), self.cmc.clear()
            self.laikrodzio_pokytis = None
        dt = t - self.paskutinis_laikas if self.paskutinis_laikas is not None else None
        self.paskutinis_laikas = t
        return dt

    # ---------------------------------------------------------------- pagalbinės

    def _reikia_patvirtinimu(self, stiprus):
        """Kiek epochų iš eilės reikia, kad įvykį patvirtintume."""
        if self.intervalas_s >= 10:              # stotys: kas 30 s
            return 1 if stiprus else 2
        return 3                                 # telefonas: kas 1 s -> 3 sekundės iš eilės

    def _atnaujinti_bazes(self, epocha):
        for p in epocha["palydovai"]:
            k = (p["sistema"], p["nr"], p["juosta"])
            self.baze.setdefault(k, deque(maxlen=self.bazes_ilgis)).append(p["stiprumas"])
        for j, v in (epocha.get("stiprinimas_db") or {}).items():
            self.agc_baze.setdefault(j, deque(maxlen=self.bazes_ilgis)).append(v)

    # ---------------------------------------------------------------- fazė ir pseudoatstumai (stotys)

    def _sekimo_praradimas(self, epocha, rod):
        """R12: kokia dalis palydovų kiekvienoje juostoje pranešė apie sekimo praradimą (LLI)
        arba turi fazę kitoje juostoje, bet ne L1 (L1 sekimas nutrūko)."""
        juostos, faze_pagal = {}, {}
        for p in epocha["palydovai"]:
            if "faze" not in p:
                continue
            a = juostos.setdefault(p["juosta"], [0, 0])
            a[0] += 1
            a[1] += 1 if p.get("lli") else 0
            faze_pagal.setdefault((p["sistema"], p["nr"]), set()).add(p["juosta"])
        if not juostos:
            return None
        # Palydovai, kurie seka L2/L5, bet L1 fazės nebeturi – L1 sekimas nutrūko
        be_l1 = sum(1 for j in faze_pagal.values() if "1" not in j and j & {"2", "5"})
        dalis = {j: (b + (be_l1 if j == "1" else 0)) / (a + (be_l1 if j == "1" else 0))
                 for j, (a, b) in juostos.items() if a >= 4}
        rod["sekimo_praradimas"] = {j: round(v, 2) for j, v in dalis.items()}
        return dalis

    def _jonosfera(self, epocha, dt, rod):
        """R13: ROTI – TEC (bendro elektronų kiekio) kitimo greičio standartinis nuokrypis per ~5 min.
        Skaičiuojama iš L1 ir L2/L5 fazių skirtumo (GPS, Galileo), palydovams aukščiau 20°."""
        pal = {}
        for p in epocha["palydovai"]:
            if p["sistema"] in ("G", "E") and "faze" in p:
                pal.setdefault((p["sistema"], p["nr"]), {})[p["juosta"]] = p
        rotis = []
        for k, b in pal.items():
            j2 = "2" if "2" in b else ("5" if "5" in b else None)
            if "1" not in b or not j2 or b["1"].get("aukstis", 90) < 20 or (k[0], j2) not in DAZNIS:
                self.tec.pop(k, None)
                continue
            if b["1"].get("lli") or b[j2].get("lli"):
                self.tec.pop(k, None)
                self.rot.pop(k, None)
                continue
            f1, f2 = DAZNIS[(k[0], "1")], DAZNIS[(k[0], j2)]
            tec = ((b["1"]["faze"] * C / f1 - b[j2]["faze"] * C / f2)
                   * f1 ** 2 * f2 ** 2 / (40.3 * (f1 ** 2 - f2 ** 2)) / 1e16)
            if k in self.tec and dt:
                rot = (tec - self.tec[k]) / (dt / 60)
                if abs(rot) > ROT_SUOLIS:          # nepažymėtas fazės šuolis – pradedame iš naujo
                    self.rot.pop(k, None)
                else:
                    self.rot.setdefault(k, deque(maxlen=10)).append(rot)
            self.tec[k] = tec
            h = self.rot.get(k)
            if h and len(h) >= 5:
                rotis.append(pstdev(h))
        if len(rotis) >= 5:
            rod["roti"] = round(median(rotis), 3)
            return median(rotis)
        return None

    def _laikrodis_is_pseudo(self, epocha, rod):
        """R6 stotims: imtuvo laikrodžio pokytis = pseudoatstumo − geometrinio atstumo pokyčio mediana.
        Imtuvai laikrodį koreguoja tiksliai 1 ms šuoliais – juos atmetame. Klastotojas, keičiantis laiką,
        visus pseudoatstumus pastumia vienodai, o geometrija (iš orbitų) to nerodo.
        R17: kodo ir fazės skirtumo pokytis – sekimo klaidos (trukdis) arba nesuderintas signalas (klastojimas)."""
        dq, cmc_pokyciai, nauji_q, nauji_cmc = [], [], {}, {}
        for p in epocha["palydovai"]:
            if p["juosta"] != "1" or p["sistema"] not in ("G", "E") or "pseudo" not in p:
                continue
            k = (p["sistema"], p["nr"])
            if "atstumas" in p and p.get("aukstis", 0) >= ZEMAS_AUKSTIS:
                nauji_q[k] = p["pseudo"] - p["atstumas"]
                if k in self.q:
                    dq.append(nauji_q[k] - self.q[k])
            if "faze" in p and not p.get("lli"):
                nauji_cmc[k] = p["pseudo"] - p["faze"] * C / DAZNIS[(p["sistema"], "1")]
                if k in self.cmc:
                    cmc_pokyciai.append(nauji_cmc[k] - self.cmc[k])
        self.q, self.cmc = nauji_q, nauji_cmc
        suolis = dreifas = False
        if len(dq) >= 5:
            m = median(dq)
            sklaida = median(abs(x - m) for x in dq)
            m -= round(m / MS_M) * MS_M                 # 1 ms šuoliai – normali imtuvo korekcija
            if self.laikrodzio_pokytis and sklaida < 30:
                # Lyginame su įprastu dreifu (paskutinių ramių epochų mediana): taip pagauname ir staigų
                # šuolį, ir lėtą "tempimą", kai klastotojas pakeičia laiko eigos greitį
                nuokrypis = m - median(self.laikrodzio_pokytis)
                rod["laikrodzio_nuokrypis_m"] = round(nuokrypis, 1)
                # Riba prisitaiko prie imtuvo: kai kurie (pvz. Topcon) laikrodį koreguoja kas epochą 1–3 µs
                # žingsniais. Riba – ne mažiau 300 m ir ne mažiau 10× įprasto šio imtuvo triukšmo (95 proc.).
                norma = sorted(self.laikrodzio_triuksmas)[int(len(self.laikrodzio_triuksmas) * 0.95)] \
                    if len(self.laikrodzio_triuksmas) >= 20 else 0.0
                suolio_riba = max(LAIKRODZIO_SUOLIS_M, 10 * norma)
                dreifo_riba = max(LAIKRODZIO_DREIFAS_M, 4 * norma)
                # Šuolis patvirtinamas tik jei KITĄ epochą nedingsta: vienos epochos matavimo klaida
                # (pvz. Javad imtuvuose) kitą epochą grįžta atgal (nuokrypis ≈ −šuolis).
                if self.laukiantis_suolis is not None:
                    grizo = abs(nuokrypis + self.laukiantis_suolis) < 0.3 * abs(self.laukiantis_suolis)
                    self.laukiantis_suolis = None
                    if grizo:
                        nuokrypis = 0.0
                    else:
                        # Pavienį laikrodžio perstatymą daro ir patys imtuvai (pvz. Javad). Klastotojas laiką
                        # stumia toliau, todėl aliarmas – kai šuolių ≥ 2 per 10 min (arba veikia "tempimas").
                        t_dab = self.paskutinis_laikas or 0
                        self.suoliu_laikai.append(t_dab)
                        suolis = sum(1 for x in self.suoliu_laikai if t_dab - x <= 600) >= 2
                        rod["laikrodzio_suolis"] = True
                elif abs(nuokrypis) > suolio_riba:
                    self.laukiantis_suolis = nuokrypis
                self.dreifo_is_eiles = self.dreifo_is_eiles + 1 if dreifo_riba < abs(nuokrypis) <= suolio_riba else 0
                dreifas = self.dreifo_is_eiles >= 2
                if self.dreifo_is_eiles > 10:
                    # 5 min kitokia laiko eiga – imtuvas pakeitė režimą; priimame kaip naują normą
                    self.laikrodzio_pokytis.clear()
                    self.dreifo_is_eiles = 0
                elif not (suolis or self.dreifo_is_eiles or self.laukiantis_suolis is not None):
                    self.laikrodzio_triuksmas.append(abs(nuokrypis))
            if not (suolis or self.dreifo_is_eiles or self.laukiantis_suolis is not None):
                if self.laikrodzio_pokytis is None:
                    self.laikrodzio_pokytis = deque(maxlen=20)
                self.laikrodzio_pokytis.append(m)
        cmc_blogi = None
        if len(cmc_pokyciai) >= 5:
            m = median(cmc_pokyciai)
            cmc_blogi = sum(1 for x in cmc_pokyciai if abs(x - m) > CMC_RIBA_M) / len(cmc_pokyciai)
            rod["kodo_fazes_neatitikimas"] = round(cmc_blogi, 2)
        return suolis or dreifas, cmc_blogi

    # ---------------------------------------------------------------- pagrindinė

    def analizuoti(self, epocha):
        """Išanalizuoja vieną epochą. Grąžina rezultatą (žodyną) su taisyklėmis ir priežastimi."""
        r = {"stotis": self.kodas, "duomenu_laikas": epocha.get("duomenu_laikas", epocha["laikas"]),
             "epocha": epocha.get("epocha"), "taisykles": [], "rodikliai": {}}
        rod = r["rodikliai"]
        dt = self._patikrinti_spraga(r["duomenu_laikas"])
        laikas = r["duomenu_laikas"]
        paros_sek = None
        try:
            paros_sek = int(laikas[11:13]) * 3600 + int(laikas[14:16]) * 60 + int(laikas[17:19])
        except (TypeError, ValueError):
            pass

        # 1. Nuokrypiai nuo bazės kiekvienam palydovui
        pokyciai = {}                            # juosta -> [nuokrypiai]
        sistemu_l1 = {}                          # sistema -> [L1 srities nuokrypiai] (R15, R16)
        svyruojantys, palydovai_su_baze = set(), set()
        krite_su_kryptimi = {}                   # (sistema, nr) -> ar užstota pagal dangaus kaukę
        neiprasti = []                           # (raktas, dabartinė reikšmė) – R14 palyginimui su vakar
        stipriai_krite = set()                   # palydovai, kurių signalas krito ≥ 6 dB (palydovo gedimui)
        l1_dabar = []
        for p in epocha["palydovai"]:
            k = (p["sistema"], p["nr"], p["juosta"])
            if p["juosta"] == "1":
                l1_dabar.append(p["stiprumas"])
            hist = self.baze.get(k)
            if not hist or len(hist) < MIN_BAZE:
                continue
            d = p["stiprumas"] - median(hist)
            # Palydovai žemiau 10° natūraliai silpni ir triukšmingi – į juostų vidurkius jų nededame
            if p.get("aukstis") is not None and p["aukstis"] < ZEMAS_AUKSTIS:
                continue
            if d <= -KRITIMAS_DB and p.get("azimutas") is not None and p.get("aukstis") is not None:
                krite_su_kryptimi[(p["sistema"], p["nr"])] = uzstota(self.kauke, p["azimutas"], p["aukstis"])
            pokyciai.setdefault(p["juosta"], []).append(d)
            if p["juosta"] == "1":
                sistemu_l1.setdefault(p["sistema"], []).append(d)
            palydovai_su_baze.add((p["sistema"], p["nr"]))
            if abs(d) >= self.svyravimas_db:
                svyruojantys.add((p["sistema"], p["nr"]))
            if d <= -KRITIMAS_DB or abs(d) >= self.svyravimas_db:
                neiprasti.append((k, p["stiprumas"]))
            # Palydovo gedimui – tik palydovai su žinomu aukščiu ≥ 15°: žemas palydovas, kylantis ar leidžiantis,
            # silpsta visose kaimyninėse stotyse vienu metu, ir tai ne gedimas, o geometrija
            if d <= -2 * KRITIMAS_DB and (p.get("aukstis") or 0) >= 15:
                stipriai_krite.add(f"{p['sistema']}{p['nr']:02d}")

        # Stotims – vidurkis. Telefonui – mediana: vienas sumirksėjęs palydovas neturi pakeisti visos juostos.
        if self.telefonas:
            juostu_pokytis = {j: median(v) for j, v in pokyciai.items() if len(v) >= 4}
        else:
            juostu_pokytis = {j: sum(v) / len(v) for j, v in pokyciai.items() if len(v) >= 4}
        rod["juostu_pokytis_db"] = {j: round(v, 2) for j, v in juostu_pokytis.items()}
        if stipriai_krite:
            rod["stipriai_krite_palydovai"] = sorted(stipriai_krite)
        sistemu_pokytis = {s: median(v) for s, v in sistemu_l1.items() if len(v) >= 3}
        if len(sistemu_pokytis) >= 2:
            rod["sistemu_l1_pokytis_db"] = {s: round(v, 2) for s, v in sistemu_pokytis.items()}

        # Dingę palydovai: buvo bazėje ir matyti praeitą kartą, o dabar nebėra
        dabar = {(p["sistema"], p["nr"]) for p in epocha["palydovai"]}
        zinomi = {(s, n) for (s, n, j), h in self.baze.items() if len(h) >= MIN_BAZE}
        prarasta = len(zinomi - dabar) / len(zinomi) if zinomi else 0.0
        rod["prarasta_palydovu_dalis"] = round(prarasta, 2)

        l1 = juostu_pokytis.get("1")
        # Kita juosta palyginimui: pirmiausia L5/E5a, jei nėra – E5b, jei nėra – L2
        kita_j = next((j for j in ("5", "7", "2") if j in juostu_pokytis), None)
        kita = juostu_pokytis.get(kita_j) if kita_j else None
        rod["palyginimo_juosta"] = kita_j

        visi = [d for v in pokyciai.values() for d in v]
        krite = sum(1 for d in visi if d <= -2) / len(visi) if visi else 0
        rod["kritusiu_signalu_dalis"] = round(krite, 2)
        rod["svyruojanciu_palydovu_dalis"] = round(len(svyruojantys) / len(palydovai_su_baze), 2) if palydovai_su_baze else 0
        # Kokia dalis kiekvienos juostos palydovų krito ≥ 1 dB. Trukdytuvas pakelia triukšmo lygį visai juostai,
        # todėl krenta (beveik) VISI tos juostos palydovai; kliūtis ar atspindys – tik dalis.
        krito_dalis = {j: sum(1 for d in v if d <= -1.0) / len(v) for j, v in pokyciai.items() if len(v) >= 6}
        rod["krito_dalis"] = {j: round(v, 2) for j, v in krito_dalis.items()}
        # Signalo stiprumo ir palydovo aukščio koreliacija: tikri signalai aukštesniems palydovams stipresni
        # (trumpesnis kelias per atmosferą, antenos kryptingumas); klastotojo signalai ateina iš vieno siųstuvo.
        su_aukstiu = [(p["stiprumas"], p["aukstis"]) for p in epocha["palydovai"]
                      if p["juosta"] == "1" and p.get("aukstis") is not None and p["aukstis"] >= ZEMAS_AUKSTIS]
        koreliacija = _koreliacija(su_aukstiu) if len(su_aukstiu) >= 6 else None
        if koreliacija is not None:
            rod["cn0_aukscio_koreliacija"] = round(koreliacija, 2)

        # 2. Taisyklės
        t = r["taisykles"]
        # R1: visų juostų signalų kritimas
        if l1 is not None and l1 <= -KRITIMAS_DB and (kita is None or kita <= -KRITIMAS_DB) and krite >= 0.6:
            t.append("R1")
        # R2: L1 signalai įtartinai vienodi ir stiprūs (gamtoje taip nebūna)
        if len(l1_dabar) >= 5:
            sklaida = pstdev(l1_dabar)
            rod["l1_sklaida_db"] = round(sklaida, 2)
            if (sklaida < VIENODUMAS_DB and (l1 or 0) >= KRITIMAS_DB) or sklaida < VIENODUMAS_TIK_DB:
                t.append("R2")
        # R3, R18, R19: padėtis
        self._padetis(epocha, rod, t)
        # R6: laikrodis nušoko nuo prognozės (prognozė = ankstesnis + drift * laikas)
        lk = epocha.get("laikrodis")
        if lk and lk.get("poslinkis_ns") is not None:
            a = self.ankstesnis_laikrodis
            # Telefono imtuvas kartais perkrauna laikrodį (HardwareClockDiscontinuityCount padidėja).
            # Tai ne ataka, o tik nauja atskaita, todėl tokio šuolio nevertiname.
            if a and a.get("nutrukimai") != lk.get("nutrukimai"):
                a = None
            if a and a.get("laikas_ns") is not None and lk.get("laikas_ns") is not None:
                dtl = (lk["laikas_ns"] - a["laikas_ns"]) / 1e9
                prognoze = a["poslinkis_ns"] + (a.get("drift_ns_s") or 0) * dtl
                nuokrypis = lk["poslinkis_ns"] - prognoze
                rod["laikrodzio_nuokrypis_ns"] = round(nuokrypis, 1)
                if abs(nuokrypis) > self.laikrodis_ns:
                    t.append("R6")
            self.ankstesnis_laikrodis = lk
        # R6 (stotys) ir R17: iš pseudoatstumų ir fazės
        if not self.telefonas:
            laikrodis_suoko, cmc_blogi = self._laikrodis_is_pseudo(epocha, rod)
            if laikrodis_suoko and "R6" not in t:
                t.append("R6")
            if cmc_blogi is not None and cmc_blogi >= CMC_DALIS:
                t.append("R17")
        # R7: stiprinimas (AGC) krito – į juostą atėjo papildomos energijos
        agc = epocha.get("stiprinimas_db") or {}
        agc_pokytis = {}
        for j, v in agc.items():
            h = self.agc_baze.get(j)
            if h and len(h) >= MIN_BAZE:
                agc_pokytis[j] = v - median(h)
        if agc_pokytis:
            rod["agc_pokytis_db"] = {j: round(v, 2) for j, v in agc_pokytis.items()}
            # Stiprinimas matuojamas kiekvienai sistemai ir juostai atskirai (pvz. "G1", "E5").
            # Vertiname kiekvieną juostą atskirai: trukdis dažnai būna tik vienoje (pvz. tik L5),
            # tada kitose juostose AGC nepakinta ir bendras balsavimas jį "užgožtų".
            # Juosta laikoma paveikta, kai krito bent pusėje jos matavimų (vienas triukšmingas nesvarbu).
            pagal_juosta = {}
            for raktas, v in agc_pokytis.items():
                pagal_juosta.setdefault(raktas[-1], []).append(v)
            agc_juostos = sorted(j for j, v in pagal_juosta.items()
                                 if sum(1 for x in v if x <= -self.agc_db) >= max(1, len(v) / 2)
                                 and median(v) <= -self.agc_db)
            if agc_juostos:
                rod["agc_juostos"] = agc_juostos
                # Stotyse AGC nėra. Kai kurie telefonai rodo tik vieną matavimą – tada reikia bent dviejų sistemų.
                if len(agc_pokytis) >= 2:
                    t.append("R7")
        # R8: L1 elgiasi kitaip nei kita juosta (gamta paveikia juostas panašiai)
        # Trukdis signalą tik SILPNINA, todėl bent viena juosta turi būti kritusi, o kita – likti sveika.
        # (Kai krenta visos juostos, tik L1 daugiau – tai kliūtis ar gedimas, ne siauros juostos trukdis.)
        sveikos_riba = -KRITIMAS_DB if self.telefonas else SVEIKA_DB
        if l1 is not None and kita is not None and abs(l1 - kita) >= JUOSTU_SKIRTUMAS_DB \
                and min(l1, kita) <= -KRITIMAS_DB and max(l1, kita) > sveikos_riba:
            t.append("R8")
            # kuri pusė nukentėjo: L1 (šiandieninės atakos) ar žemesnės juostos (aviacija, radarai)
            rod["nukentejo"] = "L1" if l1 < kita else "zemesnes_juostos"
        # R10: visos juostos kartu sustiprėjo (pvz. nutirpo sniegas, pasikeitė imtuvo režimas) – ne ataka
        if l1 is not None and kita is not None and min(l1, kita) >= KRITIMAS_DB and "L1_sustiprejo" not in t:
            t.append("R10")
        # R9: dalis palydovų stipriai svyruoja, o vidurkis beveik nekinta (atspindžiai)
        if rod["svyruojanciu_palydovu_dalis"] >= self.svyruojanciu_dalis and "R1" not in t and "R8" not in t:
            t.append("R9")
        # R11: dauguma kritusių palydovų yra už kliūties pagal dangaus kaukę -> užstojimas, ne ataka
        if len(krite_su_kryptimi) >= 3:
            uz = sum(krite_su_kryptimi.values()) / len(krite_su_kryptimi)
            rod["kritusiu_uz_kliuties_dalis"] = round(uz, 2)
            if uz >= 0.7:
                t.append("R11")
        # R12: L1 praranda sekimą, kitos juostos – ne
        dalis = self._sekimo_praradimas(epocha, rod) if not self.telefonas else None
        if dalis and dalis.get("1", 0) >= LLI_L1_DALIS:
            kitos = [v for j, v in dalis.items() if j != "1"]
            if kitos and max(kitos) <= 0.1:
                t.append("R12")
        # R13: jonosferos scintiliacija
        if not self.telefonas:
            roti = self._jonosfera(epocha, dt, rod)
            if roti is not None and roti >= ROTI_RIBA:
                t.append("R13")
        # R15: L1 sritis krito keliose sistemose vienu metu, žemesnės juostos sveikos
        #      (GPS L1, Galileo E1 – 1575 MHz, GLONASS G1 – 1602 MHz, BeiDou B1I – 1561 MHz)
        krito_sistemu = [s for s, v in sistemu_pokytis.items() if v <= -SISTEMOS_KRITIMAS_DB]
        rod["krito_sistemu"] = len(krito_sistemu)
        # Telefone kūnas ar siena slopina visus dažnius vienodai, todėl be antros (L5) juostos R15 netaikome.
        if len(krito_sistemu) >= 2 and l1 is not None and l1 <= -2.5 \
                and (kita > sveikos_riba if kita is not None else not self.telefonas):
            t.append("R15")
        # R16: tame pačiame 1575 MHz dažnyje GPS ir Galileo elgiasi skirtingai -> ne radijo trukdys
        #      Telefone kelių palydovų mediana per triukšminga (antenos kryptingumas), todėl tik stotims.
        g, e = sistemu_pokytis.get("G"), sistemu_pokytis.get("E")
        if not self.telefonas and g is not None and e is not None and min(g, e) <= -KRITIMAS_DB and max(g, e) > -1.0:
            t.append("R16")
            rod["anomali_sistema"] = "GPS" if g < e else "Galileo"
        # R22: 1575 MHz dažnyje krito IR GPS, IR Galileo (vienodai), o kitų dažnių sistemos (GLONASS 1602,
        #      BeiDou 1561) sveikos – siauros juostos trukdys tiksliai 1575 MHz. L1 vidurkis tai "praskiedžia",
        #      todėl R8 jo nepagauna.
        #      Imtuvas be Galileo (pvz. VLNS): visų GPS palydovų tolygus kritimas, kai GLONASS sveika, irgi
        #      rodo 1575 MHz trukdį (visos GPS sistemos gedimas vienoje vietoje praktiškai neįmanomas).
        kitos_sist = [v for s, v in sistemu_pokytis.items() if s in ("R", "C")]
        gps_tolygiai = g is not None and e is None and len(sistemu_l1.get("G", [])) >= 4 \
            and sum(1 for d in sistemu_l1["G"] if d <= -2.0) / len(sistemu_l1["G"]) >= TOLYGUS_DALIS
        if not self.telefonas and g is not None and kitos_sist and max(kitos_sist) > -1.0 \
                and (kita is None or kita > SVEIKA_DB) \
                and ((e is not None and max(g, e) <= -KRITIMAS_DB and abs(g - e) <= 2.5)
                     or (gps_tolygiai and g <= -KRITIMAS_DB)):
            t.append("R22")
            rod["siauras_1575_db"] = round(max(g, e) if e is not None else g, 2)
        # R21: vienoje juostoje krito beveik visi palydovai, kitoje – beveik nė vienas. Trukdytuvas pakelia
        #      visos juostos triukšmo lygį, todėl paveikia VISUS jos palydovus; kliūtis – tik dalį.
        kd = rod["krito_dalis"]
        if kita_j and "1" in kd and kita_j in kd and len(pokyciai.get("1", [])) >= 8:
            if (kd["1"] >= TOLYGUS_DALIS and kd[kita_j] <= 0.2 and (l1 or 0) <= -1.5) or \
                    (kd[kita_j] >= TOLYGUS_DALIS and kd["1"] <= 0.2 and (kita or 0) <= -1.5):
                t.append("R21")
        # R23: kelios žemosios juostos krito, o L1 sveika – aviacijos (DME/TACAN 960–1215 MHz) ar radaro trukdys
        zemos = [j for j in ("5", "7", "2", "6") if juostu_pokytis.get(j, 0) <= -KRITIMAS_DB and kd.get(j, 0) >= 0.6]
        if len(zemos) >= 2 and l1 is not None and l1 > -1.0:
            t.append("R23")
            rod["nukentejo"] = "zemesnes_juostos"
        # R20: signalo stiprumas nepriklauso nuo palydovo aukščio (2 epochas iš eilės) – signalai iš vieno siųstuvo.
        #      Telefone kūnas ir rankos šią priklausomybę iškraipo, todėl tik stotims.
        #      Vien maža koreliacija nepakanka (kai palydovų su žinomu aukščiu mažai, ji kartais trumpam krenta),
        #      todėl reikia ir antro požymio: signalai stipresni nei įprastai arba įtartinai vienodi.
        kor = rod.get("cn0_aukscio_koreliacija")
        if not self.telefonas and kor is not None:
            self.koreliacija_is_eiles = self.koreliacija_is_eiles + 1 if kor < KORELIACIJA_RIBA else 0
            if self.koreliacija_is_eiles >= 2 and ((l1 or 0) >= 1.0 or rod.get("l1_sklaida_db", 99) < 1.2):
                t.append("R20")
        # R14: tas pats neįprastas signalas buvo ir vakar, kai palydovai buvo toje pačioje vietoje danguje
        if self.vakar and paros_sek is not None and len(neiprasti) >= 4:
            sek = int(round((paros_sek - SIDERINIS_POSLINKIS_S) / self.intervalas_s) * self.intervalas_s) % 86400
            palyginta = kartojasi = 0
            for k, v in neiprasti:
                vv = self.vakar.get(k, {}).get(sek)
                if vv is not None:
                    palyginta += 1
                    kartojasi += abs(v - vv) <= KARTOJASI_DB
            if palyginta >= 4:
                rod["kartojasi_kaip_vakar"] = round(kartojasi / palyginta, 2)
                if kartojasi / palyginta >= 0.7:
                    t.append("R14")
        # L1 sustiprėjo LABIAU nei kitos juostos – gamta to padaryti negali.
        # (Jei visos juostos kyla kartu, tai ne klastojimas: pvz. nutirpo sniegas ar pasikeitė imtuvo režimas.)
        if l1 is not None and l1 >= KRITIMAS_DB and (kita is None or l1 - kita >= JUOSTU_SKIRTUMAS_DB):
            t.append("L1_sustiprejo")

        # 3. Priežastis
        self.nuo_r1 = 0 if "R1" in t else self.nuo_r1 + 1
        r["priezastis"], stiprus = self._priezastis(t, l1, kita, prarasta, rod)
        if r["priezastis"] == "trukdymas" and not self.telefonas:
            r["trukdzio_pedsakas"] = self._pedsakas(rod, l1, kita)
            kartu = self._pasikartojimai(r["trukdzio_pedsakas"])
            if kartu >= PASIKARTOJIMO_KARTU:
                r["priezastis"] = "pasikartojantis_trukdymas"
                rod["pasikartojimu_per_6_val"] = kartu
        r["lygis"] = LYGIAI[r["priezastis"]]
        r["stiprus"] = stiprus
        r["pasitikejimas"] = rod.get("pasitikejimas", 0)

        # 4. Bazes atnaujiname tik ramiu metu, kad ataka "neužnuodytų" bazės
        # Natūralus trikdis, trunkantis > 10 min (20 epochų), tampa "nauja norma" (pvz. pasikeitė antena).
        naturalus = r["priezastis"] not in ("normalu", "trukdymas", "pasikartojantis_trukdymas", "klastojimas")
        self.naturalus_is_eiles = self.naturalus_is_eiles + 1 if naturalus else 0
        if r["priezastis"] in ("normalu", "priemimo_salygu_pokytis") or self.naturalus_is_eiles > 20:
            self._atnaujinti_bazes(epocha)
        self.ankstesni_l1.append(l1 if l1 is not None else 0.0)
        return r

    def _padetis(self, epocha, rod, t):
        """R3 (padėties šuolis), R18 (telefonas juda), R19 (programinė padėtis)."""
        pos = epocha.get("padetis")
        if not pos:
            return
        if pos.get("netikra"):
            t.append("R19")
        greitis = pos.get("greitis")
        if greitis is not None:
            rod["greitis_m_s"] = round(greitis, 2)
        laikas = self.paskutinis_laikas
        if self.telefonas and greitis is not None and greitis >= JUDEJIMO_GREITIS:
            # Telefonas juda: vieta nebėra fiksuota, ją išmoksime iš naujo, kai sustos.
            # Klastojimą judant atpažįstame iš neįmanomo šuolio: padėtis pasislinko daug daugiau nei leidžia greitis.
            t.append("R18")
            if self.ankstesne_padetis:
                t0, p0 = self.ankstesne_padetis
                tarp = max(laikas - t0, 1.0) if laikas and t0 else 1.0
                suolis = atstumas_km(p0["lat"], p0["lon"], pos["lat"], pos["lon"]) * 1000
                rod["padeties_suolis_m"] = round(suolis, 1)
                if suolis > max(POSLINKIS_M * 2, 3 * greitis * tarp + 20):
                    t.append("R3")
            self.lat = self.lon = None
            self.padeciu_pradzia = []
            self.ankstesne_padetis = (laikas, pos)
            return
        self.ankstesne_padetis = (laikas, pos)
        if self.lat is None:                         # telefonas: vietą nustatome iš pirmų padėčių
            self.padeciu_pradzia.append(pos)
            if len(self.padeciu_pradzia) >= 30:
                self.lat = median(p["lat"] for p in self.padeciu_pradzia)
                self.lon = median(p["lon"] for p in self.padeciu_pradzia)
        if self.lat is not None:
            poslinkis = atstumas_km(self.lat, self.lon, pos["lat"], pos["lon"]) * 1000
            rod["poslinkis_m"] = round(poslinkis, 1)
            if poslinkis > POSLINKIS_M:
                t.append("R3")

    def _priezastis(self, t, l1, kita, prarasta, rod):
        """Sprendimas pagal pasitikėjimo balą. Grąžina (priežastis, ar įvykis stiprus)."""
        T = set(t)
        # 1) Požymiai, kurių gamta sukelti negali -> klastojimas
        # Telefone L1 sustiprėjimas vienas pats nieko neįrodo: pasukus telefoną ar priėjus prie lango
        # L1 antena pagerėja labiau nei silpna L5 antena. Telefonui reikia dar vieno požymio.
        klastojimo = {"R2", "R3", "R6", "R19", "R20"} | (set() if self.telefonas else {"L1_sustiprejo"})
        if klastojimo & T:
            rod["pasitikejimas"] = min(100, 60 + 20 * (len(klastojimo & T) - 1) + (20 if "R17" in T else 0))
            return "klastojimas", True
        # 2) Trukdymas: sumuojame už ir prieš
        balas = sum(v for k, v in BALAI_TRUKDYMAS.items() if k in T)
        if balas:
            if kita is not None and max(l1 if l1 is not None else -99, kita) > -1.0:
                balas += 10                              # nepaveikta juosta (L1 arba palyginimo) visiškai sveika
            if l1 is not None and kita is not None and abs(l1 - kita) >= STIPRUS_DB:
                balas += 10                              # didelis juostų skirtumas
            if l1 is not None and kita is not None and abs(l1 - kita) >= 8:
                balas += 10                              # labai didelis skirtumas – gamtoje tokio nėra
            if "R22" in T and rod.get("siauras_1575_db", 0) <= -4.0:
                balas += 10                              # stiprus siauras trukdys – patvirtinamas per vieną epochą
            if self.nuo_r1 <= 4 and not T & {"R7", "R8"}:
                # Visų juostų įvykio "uodega": atsistatant L1 dažnai atsilieka nuo L2/L5. Vien R15/R12 čia
                # trukdymo neįrodo – reikia tiesioginio požymio (R8 – juostų skirtumas, R7 – AGC)
                balas -= 40
            if rod.get("krito_sistemu", 0) >= 3:
                # ≥ 3 sistemos skirtingais dažniais (1561, 1575, 1602 MHz) vienu metu, o L2/L5 sveikos –
                # plačiajuostis L1 trukdytuvas. Toks pėdsakas patvirtinamas per vieną epochą.
                balas += 20
            # R1 ("visos juostos krito") rodo gamtą tik tada, kai tikrai yra kelios juostos. Tik L1 matančiame
            # imtuve R1 reiškia vien "L1 krito" – tą patį daro ir trukdytuvas, todėl baudos netaikome.
            balas += sum(v for k, v in BALAI_PRIES.items() if k in T and not (k == "R1" and kita is None))
        if self.nuo_r1 <= 4 and not T & {"R7", "R8"}:
            balas = min(balas, TRUKDYMO_RIBA - 10)       # visų juostų įvykio uodega: be R7/R8 aliarmo nekeliame
        balas = max(0, min(100, balas))
        rod["pasitikejimas"] = balas
        if balas >= TRUKDYMO_RIBA:
            return "trukdymas", balas >= STIPRAUS_RIBA
        # 3) Natūralios priežastys (ne ataka)
        if "R16" in T:
            return "sistemos_anomalija", False
        if "R11" in T:
            return "uzstojimas_pagal_kauke", False
        neramu = T & {"R1", "R8", "R9", "R12", "R15"}
        if "R13" in T and neramu:
            return "jonosferos_trikdis", False
        if "R14" in T and neramu:
            return "atspindys_kartojasi", False
        # 4) Visos juostos krito panašiai -> gamta. Kokia?
        if "R1" in T:
            ankstesni = list(self.ankstesni_l1)
            staigu = len(ankstesni) >= 1 and ankstesni[-1] > -1.5 and (l1 or 0) <= -5
            if staigu or prarasta >= 0.3:
                return "irangos_gedimas", True
            return "sniegas_ar_apledejimas", False
        if "R9" in T:
            return "atspindys_ar_uzstojimas", False
        if "R10" in T:
            return "priemimo_salygu_pokytis", False
        return "normalu", False

    def _pedsakas(self, rod, l1, kita):
        """Trukdžio pėdsakas palyginimui: kurios sistemos (L1 srityje) ir kuri juostos pusė nukentėjo."""
        sist = rod.get("sistemu_l1_pokytis_db") or {}
        krito = tuple(sorted(s for s, v in sist.items() if v <= -SISTEMOS_KRITIMAS_DB))
        gylis = min([v for v in sist.values()] + [l1 or 0, kita or 0])
        return krito, rod.get("nukentejo", "L1"), round(gylis, 1)

    def _pasikartojimai(self, pedsakas):
        """Kiek per paskutines 6 val. buvo trukdžių su tuo pačiu pėdsaku ir ne silpnesniu nei dabar −3 dB."""
        t = self.paskutinis_laikas or 0
        return sum(1 for (tt, p) in self.trukdziu_istorija
                   if t - tt <= PASIKARTOJIMO_LANGAS_S and p[:2] == pedsakas[:2] and pedsakas[2] >= p[2] - 3)

    def patvirtinti(self, rezultatas):
        """Patvirtina būseną tik jei ji kartojasi pakankamai epochų. Grąžina įvykį arba None.

        Įvykis grąžinamas tik pasikeitus būsenai (kad neužtvindytume SIEM tais pačiais aliarmais).
        Vieno įvykio viduje natūrali priežastis gali keistis (gedimas -> atspindys -> gedimas) – tai vis dar
        tas pats įvykis, naujo pranešimo nesiunčiame. Naujas pranešimas – tik kai įvykis tampa pavojingesnis
        (pvz. natūralus -> trukdymas) arba baigiasi.
        """
        p = rezultatas["priezastis"]
        if self.telefonas:
            return self._patvirtinti_telefonui(rezultatas)
        if p == self.kandidatas:
            self.kandidato_kartai += 1
        else:
            self.kandidatas, self.kandidato_kartai = p, 1
        reikia = self._reikia_patvirtinimu(rezultatas["stiprus"]) if p != "normalu" else 2
        if self.kandidato_kartai >= reikia and p != self.busena:
            ankstesne = self.busena
            if ankstesne != "normalu" and p != "normalu" and LYGIAI[p] <= LYGIAI[ankstesne]:
                return None                              # tas pats įvykis, tik kita (ne pavojingesnė) priežastis
            self.busena = p
            if p != "normalu":
                self.ivykio_pradzia = rezultatas["duomenu_laikas"]
            if p in ("trukdymas", "pasikartojantis_trukdymas") and rezultatas.get("trukdzio_pedsakas"):
                self.trukdziu_istorija.append((self.paskutinis_laikas or 0, rezultatas["trukdzio_pedsakas"]))
            return {"nauja": p, "ankstesne": ankstesne}
        return None

    def _patvirtinti_telefonui(self, rezultatas):
        """Telefono duomenys kas 1 s, o trukdžiai dažnai pertraukiami (įsijungia ir išsijungia kas kelias
        sekundes). Todėl įvykį patvirtiname, kai priežastis pasikartoja bent 3 iš paskutinių 5 sekundžių,
        o grįžtame į "normalu" tik po 10 ramių sekundžių iš eilės. Taip nėra "mirksėjimo" aliarmų."""
        p = rezultatas["priezastis"]
        self.istorija.append(p)
        self.ramu_is_eiles = self.ramu_is_eiles + 1 if p == "normalu" else 0
        self.nuo_atakos = 0 if LYGIAI[p] >= 10 else self.nuo_atakos + 1
        nauja = None
        kandidatai = [x for x in set(self.istorija) if x != "normalu"
                      and self.istorija.count(x) >= TELEFONO_PROFILIS["langas_reikia"]]
        if kandidatai:
            nauja = max(kandidatai, key=lambda x: LYGIAI[x])    # pavojingiausia priežastis laimi
            # Pertraukiama ataka (įsijungia ir išsijungia) laikoma vienu įvykiu: kol nuo paskutinio
            # atakos požymio nepraėjo 10 s, jos nepakeičiame į natūralią priežastį
            if LYGIAI.get(self.busena, 0) >= 10 and LYGIAI[nauja] < LYGIAI[self.busena] \
                    and self.nuo_atakos < TELEFONO_PROFILIS["ramu_reikia"]:
                nauja = None
            # Natūralaus įvykio viduje priežastis keičiasi – tai tas pats įvykis
            elif self.busena != "normalu" and LYGIAI[nauja] <= LYGIAI[self.busena] and LYGIAI[nauja] < 10:
                nauja = None
        elif self.ramu_is_eiles >= TELEFONO_PROFILIS["ramu_reikia"]:
            nauja = "normalu"
        if nauja and nauja != self.busena:
            ankstesne = self.busena
            self.busena = nauja
            if nauja != "normalu":
                self.ivykio_pradzia = rezultatas["duomenu_laikas"]
            return {"nauja": nauja, "ankstesne": ankstesne}
        return None
