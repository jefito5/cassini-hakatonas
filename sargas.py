"""GNSS Sargas: priima stočių / bokštų duomenis, aptinka atakas, atskiria jas nuo gamtos,
sieja kelių stočių įvykius ir rašo įspėjimus Wazuh SIEM sistemai (ispejimai.jsonl).

Paleidimas:
    python sargas.py                          # klausosi 127.0.0.1:7000
    python sargas.py --kp-failas konfig/kp.json
    python sargas.py --kp-noaa                # tikras NOAA geomagnetinis indeksas (reikia interneto)

Kiekviena gauta eilutė turi galiojantį HMAC parašą, kitaip ji atmetama ir apie tai
pranešama kaip apie saugumo įvykį (kažkas bando siųsti netikrus duomenis).
"""
import argparse
import asyncio
import json
import math
import os
import time
import urllib.request
from datetime import datetime, timezone

from aptikimas import Stotis, palydovu_gedimai
from bendra import JUOSTU_PAVADINIMAI, KARALIAUCIUS, atstumas_km, patikrinti, skaityti_stotis
from dangaus_kauke import skaityti_kaukes
from pedsakas import greitas_pedsakas

# Kiek laiko bokštas išlaiko ±1,5 mikrosekundės tikslumą be palydovų (supaprastintas modelis:
# laiko klaida auga tiesiškai pagal generatoriaus dažnio nuokrypį).
GENERATORIAI = {"TCXO": 1e-9, "OCXO": 1e-10, "RUBIDIS": 1e-11}
TIKSLUMO_RIBA_S = 1.5e-6

SPALVOS = {3: "\033[90m", 5: "\033[36m", 10: "\033[33m", 12: "\033[31m", 13: "\033[1;31m"}
REGIONO_ATSTUMAS_KM = 300      # regioninei atakai: paveiktos stotys ne toliau kaip tiek viena nuo kitos (grandine)


def laikas_iki_gedimo_min(generatorius):
    return round(TIKSLUMO_RIBA_S / GENERATORIAI.get(generatorius, 1e-10) / 60, 1)


class KpSaltinis:
    """Geomagnetinis Kp indeksas (0–9). Kp >= 5 reiškia geomagnetinę audrą."""

    def __init__(self, failas=None, noaa=False):
        self.failas, self.noaa = failas, noaa
        self._reiksme, self._kada = None, 0

    def gauti(self):
        if self.failas and os.path.exists(self.failas):
            try:
                return float(json.load(open(self.failas))["kp"])
            except (ValueError, KeyError, OSError):
                return None
        if self.noaa and time.time() - self._kada > 600:
            self._kada = time.time()
            try:
                url = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
                d = json.load(urllib.request.urlopen(url, timeout=5))
                pask = d[-1]
                self._reiksme = float(pask["Kp"] if isinstance(pask, dict) else pask[1])
            except Exception:                       # formatas gali keistis – tada tiesiog nežinome
                self._reiksme = None
        return self._reiksme


def rasti_saltini(matavimai):
    """Trukdytuvo vietos įvertinimas.

    matavimai: [(lat, lon, kritimas_db), ...] – ir paveiktos, ir nepaveiktos stotys (kritimas 0).
    Modelis: kritimas = P - 20*log10(atstumas_km). Ieškome taško tinklelyje (0,05° žingsniu),
    kuris geriausiai paaiškina, kur kiek krito. Nepaveiktos stotys irgi padeda: šaltinis negali
    būti arti jų.
    """
    geriausias = None
    for i in range(101):
        lat = 53.0 + i * 0.05
        for j in range(261):
            lon = 15.0 + j * 0.05
            atst = [max(atstumas_km(lat, lon, a, b), 1.0) for a, b, _ in matavimai]
            paveikti = [(20 * math.log10(d), k) for d, (_, _, k) in zip(atst, matavimai) if k > 0]
            if not paveikti:
                return None
            p = sum(l + k for l, k in paveikti) / len(paveikti)
            klaida = sum((max(p - 20 * math.log10(d), 0) - k) ** 2 for d, (_, _, k) in zip(atst, matavimai))
            if geriausias is None or klaida < geriausias[0]:
                geriausias = (klaida, lat, lon)
    return {"lat": round(geriausias[1], 3), "lon": round(geriausias[2], 3)}


def rasti_tempimo_taska(stotys):
    """Į kurį tašką klastotojas "tempia" padėtis.

    stotys: [(tikra_lat, tikra_lon, {"lat", "lon"} melaginga padėtis), ...]
    Kiekvienos stoties melaginga padėtis juda tiese nuo tikros vietos link tikslo.
    Ieškome taško, kuris yra arčiausiai visų tų tiesių (mažiausių kvadratų sankirta).
    Reikia bent 2 stočių, kurios jau pajudėjo.
    """
    lat0 = sum(s[0] for s in stotys) / len(stotys) if stotys else 0
    kx = 111.32 * math.cos(math.radians(lat0))       # km viename ilgumos laipsnyje
    a11 = a12 = a22 = b1 = b2 = 0.0
    tiesiu = 0
    for lat, lon, p in stotys:
        x0, y0 = lon * kx, lat * 111.32
        dx, dy = p["lon"] * kx - x0, p["lat"] * 111.32 - y0
        ilgis = math.hypot(dx, dy)
        if ilgis < 0.03:                              # dar nepajudėjo (< 30 m)
            continue
        nx, ny = -dy / ilgis, dx / ilgis              # statmuo tiesei
        a11 += nx * nx; a12 += nx * ny; a22 += ny * ny
        c = nx * x0 + ny * y0
        b1 += nx * c; b2 += ny * c
        tiesiu += 1
    det = a11 * a22 - a12 * a12
    if tiesiu < 2 or abs(det) < 1e-9:
        return None
    x = (b1 * a22 - b2 * a12) / det
    y = (a11 * b2 - a12 * b1) / det
    return {"lat": round(y / 111.32, 3), "lon": round(x / kx, 3)}


def _sekundes(laikas):
    """'2026-11-24T12:48:00Z' -> sekundės (arba None)."""
    try:
        return datetime.fromisoformat(laikas.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def vietos_tekstas(v):
    """{'lat': 54.6, 'lon': 20.3, 'iki_Karaliauciaus_km': 16} -> '54.6, 20.3 (~16 km nuo Karaliaučiaus)'."""
    if not isinstance(v, dict):
        return str(v)
    tekstas = f"{v['lat']}, {v['lon']}"
    if v.get("iki_Karaliauciaus_km") is not None:
        tekstas += f" (~{v['iki_Karaliauciaus_km']} km nuo Karaliaučiaus)"
    return tekstas


class Sargas:
    def __init__(self, isvestis, kp):
        self.konfig = skaityti_stotis()
        self.kaukes = skaityti_kaukes()
        self.stotys = {}                   # kodas -> Stotis
        self.paskutiniai = {}              # kodas -> (gavimo laikas, rezultatas, padetis)
        self.regionas = frozenset()
        self.kosminiai_orai = False
        self.isvestis = isvestis
        # Visų stočių būsena skydeliui (ir ramių – jos įspėjimų nesiunčia): ispejimai.jsonl -> ispejimai_busena.json
        self.busenos_failas = os.path.splitext(isvestis)[0] + "_busena.json"
        self.busena_irasyta = 0.0
        self.kp = kp
        self.atmesta = 0
        self.palydovu_gedimai = {}         # palydovas -> kada paskutinį kartą pranešta (kad nekartotume)

    # ------------------------------------------------------------ įspėjimų rašymas

    def ispeti(self, tipas, lygis, stotis, aprasymas, **papildoma):
        irasas = {"saltinis": "gnss-sargas", "laikas": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "tipas": tipas, "lygis": lygis, "stotis": stotis, "aprasymas": aprasymas, **papildoma}
        with open(self.isvestis, "a", encoding="utf-8") as f:
            f.write(json.dumps(irasas, ensure_ascii=False) + "\n")
        print(f"{SPALVOS.get(lygis, '')}[{lygis:>2}] {stotis:<9} {tipas:<26} {aprasymas}\033[0m", flush=True)

    # ------------------------------------------------------------ vienos žinutės apdorojimas

    def apdoroti(self, z):
        kodas = z["bokstas"]
        st = self.stotys.get(kodas)
        if st is None:
            k = self.konfig.get(kodas, {})
            vieta = z.get("stoties_vieta") or {}
            st = Stotis(kodas, k.get("platuma", vieta.get("lat")), k.get("ilguma", vieta.get("lon")),
                        z.get("intervalas_s", 30.0), self.kaukes.get(kodas))
            self.stotys[kodas] = st
        r = st.analizuoti(z)
        if z.get("imituota"):
            st.imituota = (z.get("epocha") or 0, sorted(set(z["imituota"])))
        self.paskutiniai[kodas] = (time.time(), r, z.get("padetis"))
        iv = st.patvirtinti(r)
        if iv:
            self._stoties_ispejimas(st, r, iv)
        self._koreliacija()
        if time.time() - self.busena_irasyta > 2:
            self._irasyti_busena()

    def _irasyti_busena(self):
        """Kas 2 s įrašo visų stočių būseną (vieta, būsena, paskutinis duomenų laikas) skydeliui."""
        self.busena_irasyta = time.time()
        stotys = {}
        for k, st in self.stotys.items():
            gavimas, r, padetis = self.paskutiniai.get(k, (0, {}, None))
            lat, lon = st.lat, st.lon
            if lat is None and padetis:                 # telefonas, kurio vieta dar neišmokta
                lat, lon = padetis.get("lat"), padetis.get("lon")
            stotys[k] = {"platuma": lat, "ilguma": lon, "busena": st.busena, "telefonas": st.telefonas,
                         "duomenu_laikas": r.get("duomenu_laikas"), "pries_s": round(time.time() - gavimas, 1)}
        laikinas = self.busenos_failas + ".tmp"
        try:
            with open(laikinas, "w", encoding="utf-8") as f:
                json.dump({"laikas": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stotys": stotys},
                          f, ensure_ascii=False)
            os.replace(laikinas, self.busenos_failas)
        except OSError:
            pass

    def _stoties_ispejimas(self, st, r, iv):
        p, rod = iv["nauja"], r["rodikliai"]
        bendra = {"duomenu_laikas": r["duomenu_laikas"], "epocha": r.get("epocha"),
                  "intervalas_s": st.intervalas_s, "taisykles": r["taisykles"],
                  "pasitikejimas": r.get("pasitikejimas", 0),
                  "juostu_pokytis_db": rod.get("juostu_pokytis_db"), "priezastis": p,
                  "pedsakas": greitas_pedsakas(rod.get("juostu_pokytis_db") or {}),
                  # skydeliui: vieta žemėlapyje (telefonams – iš jų padėties) ir L1 pokytis pagal sistemas
                  "platuma": st.lat, "ilguma": st.lon,
                  "sistemu_l1_pokytis_db": rod.get("sistemu_l1_pokytis_db"),
                  "agc_pokytis_db": rod.get("agc_pokytis_db")}
        imit = getattr(st, "imituota", None)
        if imit and (r.get("epocha") or 0) - imit[0] <= 10:
            bendra["imituota"] = imit[1]           # demonstracijos imitacija, ne tikri duomenys
        if p == "normalu":
            self.ispeti("atsistatė", 3, st.kodas, f"signalai normalūs (buvo: {iv['ankstesne']})", **bendra)
            return
        gen = self.konfig.get(st.kodas, {}).get("generatorius", "OCXO")
        if p == "klastojimas":
            self.ispeti("klastojimas", 13, st.kodas,
                        "KLASTOJIMAS: požymiai, kurių gamta sukelti negali (" + ", ".join(r["taisykles"]) + "). "
                        "Laikas jau gali būti klaidingas – atjungti palydovinį laiko įėjimą.",
                        laikas_iki_gedimo_min=0, poslinkis_m=rod.get("poslinkis_m"),
                        laikrodzio_nuokrypis_ns=rod.get("laikrodzio_nuokrypis_ns"), **bendra)
        elif p == "trukdymas":
            iki = laikas_iki_gedimo_min(gen)
            if rod.get("agc_juostos"):
                kur = "papildoma radijo energija juostoje " + ", ".join(JUOSTU_PAVADINIMAI.get(j, j) for j in rod["agc_juostos"])
            elif rod.get("nukentejo") == "zemesnes_juostos":
                kur = "nukentėjo žemesnės juostos, L1 sveika"
            elif rod.get("krito_sistemu", 0) >= 2:
                kur = (f"L1 sritis krito {rod['krito_sistemu']} sistemose vienu metu "
                       f"({', '.join(sorted(rod.get('sistemu_l1_pokytis_db', {})))}), L2/L5 sveikos")
            else:
                kur = "L1 nukentėjo kitaip nei kitos juostos"
            if "R12" in r["taisykles"]:
                kur += "; L1 praranda sekimą"
            self.ispeti("trukdymas", 10, st.kodas,
                        f"TRUKDYMAS (pasitikėjimas {r.get('pasitikejimas', 0)}/100): {kur} ({', '.join(r['taisykles'])}). "
                        f"Generatorius {gen}: tikslumas išliks ~{iki} min.",
                        laikas_iki_gedimo_min=iki, generatorius=gen, agc_juostos=rod.get("agc_juostos"), **bendra)
        elif p == "pasikartojantis_trukdymas":
            self.ispeti(p, 6, st.kodas,
                        f"Pasikartojantis trukdys: per 6 val. jau {rod.get('pasikartojimu_per_6_val', 3)}-as su tuo pačiu "
                        f"pėdsaku ({', '.join(r['taisykles'])}). Žinomas vietinis šaltinis – aliarmas nekartojamas.", **bendra)
        else:
            self.ispeti(p, 3, st.kodas, "natūralus trikdis, aliarmas nekeliamas (" + ", ".join(r["taisykles"]) + ")",
                        **bendra)

    def _didziausias_telkinys(self, stotys, km=REGIONO_ATSTUMAS_KM):
        """Regioninei atakai stotys turi būti arti viena kitos: vienas šaltinis 800 km atstumu esančių stočių
        nepasiekia (išskyrus labai aukštus). Grąžina didžiausią grupę, kurioje kiekviena stotis turi kaimynę
        iki `km` km (vietiniai trukdžiai toli viena nuo kitos – tik sutapimas)."""
        liko, geriausia = set(stotys), set()
        while liko:
            grupe, eile = set(), [liko.pop()]
            while eile:
                a = eile.pop()
                grupe.add(a)
                for b in list(liko):
                    sa, sb = self.stotys.get(a), self.stotys.get(b)
                    if sa and sb and None not in (sa.lat, sb.lat) and atstumas_km(sa.lat, sa.lon, sb.lat, sb.lon) <= km:
                        liko.discard(b)
                        eile.append(b)
            if len(grupe) > len(geriausia):
                geriausia = grupe
        return geriausia

    def _imituota(self, stotys):
        """Jei bent vienoje stotyje neseniai buvo įterptas imituotas įvykis – {"imituota": [tipai]}."""
        tipai = set()
        for k in stotys:
            st, r = self.stotys.get(k), self.paskutiniai.get(k, (0, {}, None))[1]
            imit = getattr(st, "imituota", None)
            if imit and (r.get("epocha") or 0) - imit[0] <= 10:
                tipai |= set(imit[1])
        return {"imituota": sorted(tipai)} if tipai else {}

    # ------------------------------------------------------------ kelių stočių koreliacija

    def _koreliacija(self):
        dabar = time.time()
        aktyvios = {k: v for k, v in self.paskutiniai.items() if dabar - v[0] < 10}
        # Lyginame tik stotis, kurių DUOMENŲ laikas sutampa (±2 min). Kitaip, pvz., grojant skirtingų dienų
        # įrašus (telefonas iš 11-27, stotys iš 11-24), "vienu metu" atrodytų įvykiai, vykę skirtingomis dienomis.
        laikai = {k: _sekundes(v[1].get("duomenu_laikas")) for k, v in aktyvios.items()}
        zinomi = sorted(t for t in laikai.values() if t is not None)
        if zinomi:
            centras = zinomi[len(zinomi) // 2]
            aktyvios = {k: v for k, v in aktyvios.items() if laikai[k] is None or abs(laikai[k] - centras) <= 120}
        if len(aktyvios) < 3:
            return
        atakuojamos = {k for k in aktyvios if self.stotys[k].busena in ("trukdymas", "klastojimas")}
        atakuojamos = self._didziausias_telkinys(atakuojamos)
        dl = max(v[1]["duomenu_laikas"] for v in aktyvios.values())
        ep = max((v[1].get("epocha") or 0) for v in aktyvios.values())

        # Regioninė ataka: bent 2 stotys vienu metu
        if len(atakuojamos) >= 2 and not atakuojamos <= self.regionas:
            self.regionas = frozenset(atakuojamos)
            klast = [k for k in atakuojamos if self.stotys[k].busena == "klastojimas"]
            if klast:
                taskas = rasti_tempimo_taska([(self.stotys[k].lat, self.stotys[k].lon, aktyvios[k][2])
                                              for k in klast if aktyvios[k][2] and self.stotys[k].lat is not None])
                if taskas:
                    taskas["iki_Karaliauciaus_km"] = round(atstumas_km(taskas["lat"], taskas["lon"], *KARALIAUCIUS))
                self.ispeti("regioninis_klastojimas", 13, "REGIONAS",
                            f"KLASTOJIMAS {len(klast)} stotyse vienu metu: {', '.join(sorted(klast))}. "
                            f"Melagingos padėtys tempiamos į tašką {vietos_tekstas(taskas)}.",
                            stotys=sorted(atakuojamos), melagingos_padeties_taskas=taskas, duomenu_laikas=dl, epocha=ep,
                            **self._imituota(atakuojamos))
            else:
                matavimai = []
                for k, (_, r, _) in aktyvios.items():
                    c = self.konfig.get(k)
                    if not c:
                        continue
                    l1 = r["rodikliai"].get("juostu_pokytis_db", {}).get("1", 0)
                    matavimai.append((c["platuma"], c["ilguma"], max(-l1, 0) if k in atakuojamos else 0))
                # Vietai nustatyti reikia bent 3 paveiktų stočių (su 2 sprendinys neapibrėžtas)
                vieta = rasti_saltini(matavimai) if sum(1 for m in matavimai if m[2] > 0) >= 3 else None
                if vieta:
                    vieta["iki_Karaliauciaus_km"] = round(atstumas_km(vieta["lat"], vieta["lon"], *KARALIAUCIUS))
                else:
                    vieta = "per mažai paveiktų stočių vietai nustatyti (reikia ≥ 3)"
                self.ispeti("regioninis_trukdymas", 12, "REGIONAS",
                            f"TRUKDYMAS {len(atakuojamos)} stotyse: {', '.join(sorted(atakuojamos))}. "
                            f"Tikėtina šaltinio vieta: {vietos_tekstas(vieta)}.",
                            stotys=sorted(atakuojamos), saltinio_vieta=vieta, duomenu_laikas=dl, epocha=ep,
                            **self._imituota(atakuojamos))
        elif len(atakuojamos) < 2 and self.regionas:
            self.ispeti("regioninė_ataka_baigėsi", 3, "REGIONAS", "regioninė ataka nebestebima", duomenu_laikas=dl, epocha=ep)
            self.regionas = frozenset()

        # Kosminiai orai: dauguma stočių vienu metu, visos juostos, be L1 išskirtinumo
        nat = {k for k in aktyvios if self.stotys[k].busena in ("sniegas_ar_apledejimas", "irangos_gedimas",
                                                                 "jonosferos_trikdis")}
        if len(nat) >= 0.6 * len(aktyvios) and not self.kosminiai_orai:
            self.kosminiai_orai = True
            kp = self.kp.gauti()
            if kp is not None and kp >= 5:
                self.ispeti("kosminiai_orai", 5, "REGIONAS",
                            f"Geomagnetinė audra (Kp={kp:g}): {len(nat)} iš {len(aktyvios)} stočių, visos juostos. "
                            "Tai ne ataka.", stotys=sorted(nat), kp=kp, duomenu_laikas=dl, epocha=ep, **self._imituota(nat))
            else:
                self.ispeti("platus_naturalus_trikdis", 5, "REGIONAS",
                            f"{len(nat)} iš {len(aktyvios)} stočių visose juostose (Kp={kp}). Ne L1 ataka, "
                            "bet verta patikrinti.", stotys=sorted(nat), kp=kp, duomenu_laikas=dl, epocha=ep,
                            **self._imituota(nat))
        elif len(nat) < 0.3 * len(aktyvios):
            self.kosminiai_orai = False

        # Palydovo gedimas: tas pats palydovas vienu metu krito ≥ 3 stotyse, kitos stotys ramios -> ne ataka
        for sp, stotys in palydovu_gedimai([v[1] for v in aktyvios.values()]).items():
            if dabar - self.palydovu_gedimai.get(sp, 0) > 600:
                self.palydovu_gedimai[sp] = dabar
                self.ispeti("palydovo_gedimas", 3, "REGIONAS",
                            f"Palydovo {sp} signalas krito {len(stotys)} stotyse vienu metu ({', '.join(stotys)}) – "
                            "palydovo problema, ne trukdymas", palydovas=sp, stotys=stotys, duomenu_laikas=dl, epocha=ep)

    # ------------------------------------------------------------ tinklas

    async def klientas(self, skaitytuvas, rasytojas):
        adresas = rasytojas.get_extra_info("peername")
        while True:
            eilute = await skaitytuvas.readline()
            if not eilute:
                break
            z = patikrinti(eilute.decode(errors="replace"))
            if z is None:
                self.atmesta += 1
                if self.atmesta in (1, 10, 100):
                    self.ispeti("netikras_pranesimas", 12, "TINKLAS",
                                f"Atmesta pranešimų su netinkamu parašu: {self.atmesta} (iš {adresas[0]})",
                                siuntejas=adresas[0])
                continue
            try:
                self.apdoroti(z)
            except (KeyError, TypeError, ValueError) as klaida:
                print("Klaidingas pranešimas:", klaida)
        rasytojas.close()


async def main():
    a = argparse.ArgumentParser(description="GNSS Sargas")
    a.add_argument("--adresas", default="127.0.0.1")
    a.add_argument("--prievadas", type=int, default=7000)
    a.add_argument("--isvestis", default="ispejimai.jsonl")
    a.add_argument("--kp-failas", default=None)
    a.add_argument("--kp-noaa", action="store_true")
    arg = a.parse_args()
    sargas = Sargas(arg.isvestis, KpSaltinis(arg.kp_failas, arg.kp_noaa))
    serveris = await asyncio.start_server(sargas.klientas, arg.adresas, arg.prievadas)
    print(f"GNSS Sargas klausosi {arg.adresas}:{arg.prievadas}, įspėjimai -> {arg.isvestis}", flush=True)
    async with serveris:
        await serveris.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
