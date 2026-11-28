"""Aptikimo logika vienai stočiai (arba bokštui, arba telefonui).

Pagrindinė idėja:
    Gamta signalą gali tik SUSILPNINTI arba SUTRIKDYTI, ir dažniausiai visose juostose panašiai.
    Tik žmogus gali įnešti papildomos energijos (trukdymas) arba priversti signalą
    nuosekliai meluoti (klastojimas).

Kiekvienam palydovui ir juostai saugome paskutinių N "ramių" matavimų medianą (bazę).
Kiekvieną epochą skaičiuojame, kiek dabartinis signalas nukrypo nuo bazės (decibelais).
Iš šių nuokrypių sudarome taisykles R1–R9 ir nustatome priežastį.
"""
from collections import deque
from datetime import datetime
from statistics import median, pstdev

from bendra import atstumas_km
from dangaus_kauke import uzstota

# ---- Slenksčiai. Pagrįsti tikrais 7 stočių duomenimis (2026-11-24, žr. dokumentai/SPECIFIKACIJA.md)
BAZES_ILGIS = 10             # kiek paskutinių ramių matavimų laikome bazėje
MIN_BAZE = 3                 # kiek matavimų reikia, kad palydovą įtrauktume
KRITIMAS_DB = 3.0            # juostos vidurkio kritimas, laikomas reikšmingu (~6 kartus didesnis už triukšmą)
JUOSTU_SKIRTUMAS_DB = 3.0    # R8: L1 pokytis skiriasi nuo kitos juostos pokyčio
STIPRUS_DB = 4.5             # stiprus įvykis: patvirtinamas iš karto (stotyse duomenys kas 30 s)
SVYRAVIMAS_DB = 4.0          # R9: atskiro palydovo svyravimas (atspindžiai)
VIENODUMAS_DB = 1.5          # R2: L1 signalų sklaida tarp palydovų (tikri palydovai labai skiriasi)
POSLINKIS_M = 30.0           # R3: stovinti stotis "pajudėjo"
LAIKRODIS_NS = 1000.0        # R6: laikrodžio šuolis (1 mikrosekundė)
AGC_DB = 3.0                 # R7: stiprinimo (AGC) kritimas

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

# Wazuh lygiai
LYGIAI = {"normalu": 0, "atspindys_ar_uzstojimas": 3, "sniegas_ar_apledejimas": 3,
          "irangos_gedimas": 3, "priemimo_salygu_pokytis": 3, "uzstojimas_pagal_kauke": 3, "trukdymas": 10, "klastojimas": 13}


class Stotis:
    """Vienos stoties būsena: bazės, ankstesni rezultatai, patvirtinimo skaitliukai."""

    def __init__(self, kodas, lat=None, lon=None, intervalas_s=30.0, kauke=None):
        self.kodas = kodas
        self.kauke = kauke                       # dangaus kaukė: kur dangų užstoja pastatai / reljefas
        self.lat, self.lon = lat, lon            # žinoma tikra vieta (stotims) arba None
        self.intervalas_s = intervalas_s
        self.baze = {}                           # (sistema, nr, juosta) -> deque stiprumų
        self.agc_baze = {}                       # juosta -> deque AGC reikšmių
        self.ankstesnis_laikrodis = None
        self.padeciu_pradzia = []                # telefonui: pirmos padėtys vietai nustatyti
        self.ankstesni_l1 = deque(maxlen=5)      # L1 pokyčių istorija (ar kritimas lėtas)
        self.ankstesnis_palydovu_sk = None
        self.busena = "normalu"                  # patvirtinta būsena
        self.kandidatas, self.kandidato_kartai = "normalu", 0
        self.ivykio_pradzia = None
        self.paskutinis_laikas = None            # spragoms aptikti
        self.naturalus_is_eiles = 0              # kiek epochų iš eilės trunka natūralus trikdis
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
            return
        if self.paskutinis_laikas is not None and t - self.paskutinis_laikas > max(10 * self.intervalas_s, 300):
            self.baze.clear()
            self.agc_baze.clear()
            self.ankstesni_l1.clear()
            self.ankstesnis_laikrodis = None
        self.paskutinis_laikas = t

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

    # ---------------------------------------------------------------- pagrindinė

    def analizuoti(self, epocha):
        """Išanalizuoja vieną epochą. Grąžina rezultatą (žodyną) su taisyklėmis ir priežastimi."""
        r = {"stotis": self.kodas, "duomenu_laikas": epocha.get("duomenu_laikas", epocha["laikas"]),
             "epocha": epocha.get("epocha"), "taisykles": [], "rodikliai": {}}
        rod = r["rodikliai"]
        self._patikrinti_spraga(r["duomenu_laikas"])

        # 1. Nuokrypiai nuo bazės kiekvienam palydovui
        pokyciai = {}                    # juosta -> [nuokrypiai]
        svyruojantys, palydovai_su_baze = set(), set()
        krite_su_kryptimi = {}                   # (sistema, nr) -> ar užstota pagal dangaus kaukę
        l1_dabar = []
        for p in epocha["palydovai"]:
            k = (p["sistema"], p["nr"], p["juosta"])
            if p["juosta"] == "1":
                l1_dabar.append(p["stiprumas"])
            hist = self.baze.get(k)
            if not hist or len(hist) < MIN_BAZE:
                continue
            d = p["stiprumas"] - median(hist)
            pokyciai.setdefault(p["juosta"], []).append(d)
            palydovai_su_baze.add((p["sistema"], p["nr"]))
            if abs(d) >= self.svyravimas_db:
                svyruojantys.add((p["sistema"], p["nr"]))
            if d <= -KRITIMAS_DB and p.get("azimutas") is not None and p.get("aukstis") is not None:
                krite_su_kryptimi[(p["sistema"], p["nr"])] = uzstota(self.kauke, p["azimutas"], p["aukstis"])

        # Stotims – vidurkis. Telefonui – mediana: vienas sumirksėjęs palydovas neturi pakeisti visos juostos.
        if self.telefonas:
            juostu_pokytis = {j: median(v) for j, v in pokyciai.items() if len(v) >= 4}
        else:
            juostu_pokytis = {j: sum(v) / len(v) for j, v in pokyciai.items() if len(v) >= 4}
        rod["juostu_pokytis_db"] = {j: round(v, 2) for j, v in juostu_pokytis.items()}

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

        # 2. Taisyklės
        t = r["taisykles"]
        # R1: visų juostų signalų kritimas
        if l1 is not None and l1 <= -KRITIMAS_DB and (kita is None or kita <= -KRITIMAS_DB) and krite >= 0.6:
            t.append("R1")
        # R2: L1 signalai įtartinai vienodi ir stiprūs (gamtoje taip nebūna)
        if len(l1_dabar) >= 5:
            sklaida = pstdev(l1_dabar)
            rod["l1_sklaida_db"] = round(sklaida, 2)
            if sklaida < VIENODUMAS_DB and (l1 or 0) >= KRITIMAS_DB:
                t.append("R2")
        # R3: stovinti stotis "pajudėjo"
        if epocha.get("padetis"):
            pos = epocha["padetis"]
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
        # R6: laikrodis nušoko nuo prognozės (prognozė = ankstesnis + drift * laikas)
        lk = epocha.get("laikrodis")
        if lk and lk.get("poslinkis_ns") is not None:
            a = self.ankstesnis_laikrodis
            # Telefono imtuvas kartais perkrauna laikrodį (HardwareClockDiscontinuityCount padidėja).
            # Tai ne ataka, o tik nauja atskaita, todėl tokio šuolio nevertiname.
            if a and a.get("nutrukimai") != lk.get("nutrukimai"):
                a = None
            if a and a.get("laikas_ns") is not None and lk.get("laikas_ns") is not None:
                dt = (lk["laikas_ns"] - a["laikas_ns"]) / 1e9
                prognoze = a["poslinkis_ns"] + (a.get("drift_ns_s") or 0) * dt
                nuokrypis = lk["poslinkis_ns"] - prognoze
                rod["laikrodzio_nuokrypis_ns"] = round(nuokrypis, 1)
                if abs(nuokrypis) > self.laikrodis_ns:
                    t.append("R6")
            self.ankstesnis_laikrodis = lk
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
        # Trukdis signalą tik SILPNINA, todėl bent viena juosta turi būti kritusi
        # Telefone abi juostos dažnai krenta kartu (ranka, kišenė, siena), tik L5 antena silpnesnė ir krenta
        # daugiau. Todėl telefonui reikia, kad kita juosta liktų sveika.
        if l1 is not None and kita is not None and abs(l1 - kita) >= JUOSTU_SKIRTUMAS_DB \
                and min(l1, kita) <= -KRITIMAS_DB and (not self.telefonas or max(l1, kita) > -KRITIMAS_DB):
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
        # L1 sustiprėjo LABIAU nei kitos juostos – gamta to padaryti negali.
        # (Jei visos juostos kyla kartu, tai ne klastojimas: pvz. nutirpo sniegas ar pasikeitė imtuvo režimas.)
        if l1 is not None and l1 >= KRITIMAS_DB and (kita is None or l1 - kita >= JUOSTU_SKIRTUMAS_DB):
            t.append("L1_sustiprejo")

        # 3. Priežastis
        r["priezastis"], stiprus = self._priezastis(t, l1, kita, prarasta, agc_pokytis)
        r["lygis"] = LYGIAI[r["priezastis"]]
        r["stiprus"] = stiprus

        # 4. Bazes atnaujiname tik ramiu metu, kad ataka "neužnuodytų" bazės
        # Bazė atnaujinama ramiu metu. Atakos metu – NIEKADA (kad jos "neužnuodytų").
        # Natūralus trikdis, trunkantis > 10 min (20 epochų), tampa "nauja norma" (pvz. pasikeitė antena).
        naturalus = r["priezastis"] not in ("normalu", "trukdymas", "klastojimas")
        self.naturalus_is_eiles = self.naturalus_is_eiles + 1 if naturalus else 0
        if r["priezastis"] in ("normalu", "priemimo_salygu_pokytis") or self.naturalus_is_eiles > 20:
            self._atnaujinti_bazes(epocha)
        self.ankstesni_l1.append(l1 if l1 is not None else 0.0)
        return r

    def _priezastis(self, t, l1, kita, prarasta, agc_pokytis):
        """Sprendimo medis. Grąžina (priežastis, ar įvykis stiprus)."""
        # 1) Požymiai, kurių gamta sukelti negali -> klastojimas
        # Telefone L1 sustiprėjimas vienas pats nieko neįrodo: pasukus telefoną ar priėjus prie lango
        # L1 antena pagerėja labiau nei silpna L5 antena. Telefonui reikia dar vieno požymio.
        klastojimo = {"R2", "R3", "R6"} if self.telefonas else {"R2", "R3", "R6", "L1_sustiprejo"}
        if klastojimo & set(t):
            return "klastojimas", True
        # 2) Atėjo papildomos energijos arba nukentėjo tik L1 -> trukdymas
        if "R7" in t or "R8" in t:
            stiprus = abs((l1 or 0) - (kita or 0)) >= STIPRUS_DB or "R7" in t
            return "trukdymas", stiprus
        # 3) Silpni tik palydovai už pastatų / reljefo (dangaus kaukė) -> užstojimas
        if "R11" in t:
            return "uzstojimas_pagal_kauke", False
        # 4) Visos juostos krito panašiai -> gamta. Kokia?
        if "R1" in t:
            ankstesni = list(self.ankstesni_l1)
            staigu = len(ankstesni) >= 1 and ankstesni[-1] > -1.5 and (l1 or 0) <= -5
            if staigu or prarasta >= 0.3:
                return "irangos_gedimas", True
            return "sniegas_ar_apledejimas", False
        if "R9" in t:
            return "atspindys_ar_uzstojimas", False
        if "R10" in t:
            return "priemimo_salygu_pokytis", False
        return "normalu", False

    def patvirtinti(self, rezultatas):
        """Patvirtina būseną tik jei ji kartojasi pakankamai epochų. Grąžina įvykį arba None.

        Įvykis grąžinamas tik pasikeitus būsenai (kad neužtvindytume SIEM tais pačiais aliarmais).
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
            self.busena = p
            if p != "normalu":
                self.ivykio_pradzia = rezultatas["duomenu_laikas"]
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
        elif self.ramu_is_eiles >= TELEFONO_PROFILIS["ramu_reikia"]:
            nauja = "normalu"
        if nauja and nauja != self.busena:
            ankstesne = self.busena
            self.busena = nauja
            if nauja != "normalu":
                self.ivykio_pradzia = rezultatas["duomenu_laikas"]
            return {"nauja": nauja, "ankstesne": ankstesne}
        return None
