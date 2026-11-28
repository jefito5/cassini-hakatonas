"""Duomenų skaitytuvai: paverčia stočių RINEX failus ir telefono GnssLogger įrašus
į vienodas "epochas" (vieno laiko momento matavimus).

Viena epocha = {
    "laikas": "2026-11-24T12:47:30Z",
    "palydovai": [{"sistema": "E", "nr": 12, "juosta": "1", "stiprumas": 43.2,
                   "azimutas": 274.0, "aukstis": 86.0}, ...],   # azimutas ir aukštis tik telefone
    "padetis": {"lat": .., "lon": ..} arba None,
    "laikrodis": {"poslinkis_ns": .., "drift_ns_s": .., "laikas_ns": ..} arba None,
    "stiprinimas_db": {"G1": .., "E5": ..} arba None,    # AGC pagal sistemą+juostą, tik telefone
}
"""
import gzip
import os
from datetime import datetime, timezone

from bendra import ecef_i_geo, juosta_is_daznio, juosta_is_rinex


# ---------------------------------------------------------------- RINEX (stotys)

def _atidaryti_rinex(kelias):
    """Grąžina RINEX tekstą. .crx (Hatanaka) išspaudžiamas bibliotekos 'hatanaka' pagalba."""
    with open(kelias, "rb") as f:
        duomenys = f.read()
    if kelias.endswith(".gz"):
        duomenys = gzip.decompress(duomenys)
        kelias = kelias[:-3]
    if kelias.endswith(".crx") or kelias.lower().endswith("d"):
        import hatanaka
        duomenys = hatanaka.decompress(duomenys)
    return duomenys.decode(errors="replace")


def skaityti_rinex(kelias):
    """Skaito RINEX 3 stebėjimų failą. Naudojami tik signalo stiprumai (S stebėjimai).

    Grąžina (informacija, epochos). Informacijoje: kodas, platuma, ilguma, imtuvas, intervalas_s.
    """
    eilutes = _atidaryti_rinex(kelias).splitlines()
    tipai, info, i, dabartine = {}, {}, 0, None
    while "END OF HEADER" not in eilutes[i]:
        l = eilutes[i]
        zyme = l[60:].strip()
        if zyme == "SYS / # / OBS TYPES":
            if l[0] != " ":
                dabartine = l[0]
                tipai[dabartine] = l[7:60].split()
            else:
                tipai[dabartine] += l[7:60].split()
        elif zyme == "MARKER NAME":
            info["kodas"] = l[:4].strip()
        elif zyme == "REC # / TYPE / VERS":
            info["imtuvas"] = l[20:40].strip()
        elif zyme == "INTERVAL":
            info["intervalas_s"] = float(l[:10])
        elif zyme == "APPROX POSITION XYZ":
            x, y, z = map(float, l[:42].split())
            info["platuma"], info["ilguma"], _ = ecef_i_geo(x, y, z)
        i += 1
    info.setdefault("intervalas_s", 30.0)

    epochos, epocha, praleisti = [], None, 0
    for l in eilutes[i + 1:]:
        if praleisti:                     # specialaus įvykio (pvz. antraštės pakeitimo) eilutės
            praleisti -= 1
            continue
        if l.startswith(">"):
            veliava = l[31:32]
            if veliava not in ("0", "1", ""):   # 2–5: ne matavimai, po jų eina N papildomų eilučių
                praleisti = int(l[32:35] or 0)
                epocha = None
                continue
            d = l[2:29].split()
            laikas = "%s-%02d-%02dT%02d:%02d:%02dZ" % (d[0], int(d[1]), int(d[2]), int(d[3]), int(d[4]), int(float(d[5])))
            epocha = {"laikas": laikas, "palydovai": {}}
            epochos.append(epocha)
            continue
        if epocha is None or len(l) < 3 or not l[1:3].strip().isdigit():
            continue
        sistema = l[0]
        for k, kodas in enumerate(tipai.get(sistema, [])):
            if kodas[0] != "S":
                continue
            juosta = juosta_is_rinex(sistema, kodas)
            if juosta is None:
                continue
            try:
                v = float(l[3 + 16 * k: 3 + 16 * k + 14])
            except ValueError:
                continue
            raktas = (sistema, int(l[1:3]), juosta)
            # Jei ta pati juosta turi kelis signalus (pvz. S1C ir S1L), imame stipresnį
            epocha["palydovai"][raktas] = max(v, epocha["palydovai"].get(raktas, 0))

    for e in epochos:
        e["palydovai"] = [{"sistema": s, "nr": n, "juosta": j, "stiprumas": round(v, 2)}
                          for (s, n, j), v in sorted(e["palydovai"].items())]
        e["padetis"] = None
        e["laikrodis"] = None
        e["stiprinimas_db"] = None
    return info, epochos


# ---------------------------------------------------------- GnssLogger (telefonas)

SISTEMOS = {1: "G", 3: "R", 4: "J", 5: "C", 6: "E", 7: "I"}


def _skaicius(irasas, laukas):
    """Grąžina lauką kaip float arba None, jei jo nėra ar jis tuščias."""
    v = irasas.get(laukas)
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def gnsslogger_epochos(eiluciu_srautas):
    """Skaito GnssLogger eilutes (iš failo arba gyvai per adb) ir grąžina epochas po vieną.

    Epocha baigiama, kai ateina 'Raw' eilutė su nauju laiku. Naudojamos eilutės:
    Raw (signalai, laikrodis, atsarginis AgcDb), Agc (stiprinimas),
    Status (palydovo kryptis ir aukštis), Fix (tik GPS padėtis).
    """
    antrastes = {}
    dabartinis_laikas, raw, agc, padetis = None, [], {}, None
    kryptys = {}          # (sistema, nr) -> (azimutas, aukštis); kinta lėtai, todėl laikome visą laiką

    def sudaryti():
        if not raw:
            return None
        p = raw[0]
        laikrodis = None
        try:
            # FullBiasNanos yra ~10^18 dydžio, todėl skaičiuojame tik sveikaisiais skaičiais:
            # float tokio dydžio skaičiuje prarastų kelis šimtus nanosekundžių tikslumo.
            laikrodis = {"poslinkis_ns": int(p["FullBiasNanos"]) + round(float(p.get("BiasNanos") or 0)),
                         "drift_ns_s": _skaicius(p, "DriftNanosPerSecond"),
                         "laikas_ns": int(p["TimeNanos"]),
                         "nutrukimai": int(float(p.get("HardwareClockDiscontinuityCount") or 0))}
        except (KeyError, ValueError, TypeError):
            pass

        palydovai, agc_is_raw = {}, {}
        for r in raw:
            try:
                juosta = juosta_is_daznio(float(r["CarrierFrequencyHz"]))
                sistema = SISTEMOS.get(int(r["ConstellationType"]))
                v = float(r["Cn0DbHz"])
                nr = int(r["Svid"])
            except (KeyError, ValueError, TypeError):
                continue
            if not (juosta and sistema):
                continue
            k = (sistema, nr, juosta)
            palydovai[k] = max(v, palydovai.get(k, 0))
            a = _skaicius(r, "AgcDb")              # kai kurios versijos AgcDb rašo tik Raw eilutėje
            if a is not None:
                agc_is_raw.setdefault(sistema + juosta, []).append(a)

        stiprinimas = agc or agc_is_raw
        laikas = datetime.fromtimestamp(round(dabartinis_laikas / 1000), tz=timezone.utc)
        sarasas = []
        for (s, n, j), v in sorted(palydovai.items()):
            irasas = {"sistema": s, "nr": n, "juosta": j, "stiprumas": round(v, 2)}
            if (s, n) in kryptys:
                irasas["azimutas"], irasas["aukstis"] = kryptys[(s, n)]
            sarasas.append(irasas)
        return {"laikas": laikas.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "palydovai": sarasas,
                "padetis": padetis,
                "laikrodis": laikrodis,
                "stiprinimas_db": {j: round(sum(v) / len(v), 2) for j, v in stiprinimas.items()} or None}

    for eilute in eiluciu_srautas:
        eilute = eilute.strip()
        if not eilute:
            continue
        if eilute.startswith("#"):
            dalys = eilute[1:].strip().split(",")
            if len(dalys) > 2:
                antrastes[dalys[0]] = dalys
            continue
        dalys = eilute.split(",")
        tipas = dalys[0]
        if tipas not in antrastes:
            continue
        irasas = dict(zip(antrastes[tipas], dalys))

        if tipas == "Raw":
            try:
                t = int(float(irasas["utcTimeMillis"]))
            except (KeyError, ValueError):
                continue
            if dabartinis_laikas is not None and t != dabartinis_laikas:
                e = sudaryti()
                if e:
                    yield e
                raw, agc = [], {}
            dabartinis_laikas = t
            raw.append(irasas)

        elif tipas == "Agc":
            try:
                j = juosta_is_daznio(float(irasas["CarrierFrequencyHz"]))
                sist = SISTEMOS.get(int(irasas["ConstellationType"]), "?")
                if j:
                    agc.setdefault(sist + j, []).append(float(irasas["AgcDb"]))   # pvz. "G1", "E5"
            except (KeyError, ValueError):
                pass

        elif tipas == "Status":
            try:
                sist = SISTEMOS.get(int(irasas["ConstellationType"]))
                az, el = float(irasas["AzimuthDegrees"]), float(irasas["ElevationDegrees"])
                if sist:
                    kryptys[(sist, int(irasas["Svid"]))] = (az, el)
            except (KeyError, ValueError):
                pass

        elif tipas == "Fix":
            # Tik palydovinė padėtis: mobiliojo tinklo ir mišrios (FLP, NLP) šokinėja
            # ir sukeltų klaidingus padėties šuolius.
            if irasas.get("Provider", "").upper() != "GPS":
                continue
            try:
                padetis = {"lat": float(irasas["LatitudeDegrees"]), "lon": float(irasas["LongitudeDegrees"])}
            except (KeyError, ValueError):
                pass

    e = sudaryti()
    if e:
        yield e


def telefono_pavadinimas(kelias):
    """GnssLogger failo pavadinimas -> stoties kodas.

    'gnss_log_2026_11_28_11_11_10.txt'          -> 'TEL-11:11:10'
    'prie_ktu_gnss_log_2026_11_28_11_11_10.txt' -> 'prie_ktu'   (jei prieš 'gnss_log' yra jūsų užrašas)
    """
    vardas = os.path.basename(kelias)
    if vardas.endswith(".txt"):
        vardas = vardas[:-4]
    if "gnss_log" in vardas:
        priesdelis, _, likusi = vardas.partition("gnss_log")
        priesdelis = priesdelis.strip("_- ")
        if priesdelis:
            return priesdelis
        dalys = likusi.strip("_").split("_")
        if len(dalys) >= 6:
            return "TEL-" + ":".join(dalys[3:6])
    return vardas or "telefonas"


def yra_gnsslogger(kelias):
    """Ar failas yra GnssLogger įrašas (.txt arba .csv su 'Raw,' eilutėmis)."""
    if kelias.lower().endswith((".txt", ".csv")):
        return True
    return False


def skaityti_faila(kelias):
    """Bet koks palaikomas failas -> (informacija, epochos): RINEX (.crx/.rnx/.gz) arba GnssLogger (.txt)."""
    if yra_gnsslogger(kelias):
        return skaityti_gnsslogger(kelias)
    return skaityti_rinex(kelias)


def skaityti_gnsslogger(kelias):
    """Visas GnssLogger failas -> (informacija, epochos)."""
    with open(kelias, encoding="utf-8", errors="replace") as f:
        epochos = list(gnsslogger_epochos(f))
    if not epochos:
        raise ValueError(f"{kelias}: nerasta 'Raw' eilučių. Ar GnssLogger nustatymuose įjungtas Raw matavimų įrašymas?")
    info = {"kodas": telefono_pavadinimas(kelias), "intervalas_s": 1.0, "telefonas": True}
    fiksai = [e["padetis"] for e in epochos if e["padetis"]]
    if fiksai:
        info["platuma"] = sorted(p["lat"] for p in fiksai)[len(fiksai) // 2]
        info["ilguma"] = sorted(p["lon"] for p in fiksai)[len(fiksai) // 2]
    return info, epochos
