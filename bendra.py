"""Bendros funkcijos, kurias naudoja ir imitatorius, ir Sargas.

- atstumai tarp taškų Žemėje,
- dažnių juostų pavadinimai,
- HMAC parašai (kad niekas tinkle negalėtų Sargui siųsti netikrų duomenų),
- stočių konfigūracijos skaitymas.
"""
import csv
import hashlib
import hmac
import json
import math
import os

# Karaliaučiaus centras: naudojamas tik ataskaitose ("kiek km nuo Karaliaučiaus")
KARALIAUCIUS = (54.7104, 20.4522)

# Bendras slaptas raktas parašams. Tikroje sistemoje jis būtų kiekvienai stočiai skirtingas
# ir laikomas saugiai. Demonstracijai galima nustatyti aplinkos kintamuoju GNSS_SARGAS_RAKTAS.
RAKTAS = os.environ.get("GNSS_SARGAS_RAKTAS", "hakatonas-demo-raktas").encode()

# Juostų grupės pagal dažnį. Skirtingos sistemos tą patį dažnį vadina skirtingai,
# todėl viską suvedame į kelias bendras grupes:
#   "1" = L1 / E1 / B1 / GLONASS G1  (~1560–1610 MHz)  <- šiandien puolama juosta
#   "2" = L2 / GLONASS G2            (~1227–1250 MHz)
#   "5" = L5 / E5a / B2a             (~1176 MHz)
#   "7" = E5b / B2b                  (~1207 MHz)
#   "6" = E6 / B3                    (~1268–1278 MHz)
JUOSTU_PAVADINIMAI = {"1": "L1/E1", "2": "L2", "5": "L5/E5a", "7": "E5b", "6": "E6"}


def juosta_is_rinex(sistema, kodas):
    """RINEX stebėjimo kodas (pvz. 'S1C', 'S5Q') -> juostų grupė.

    Svarbu: BeiDou sistemoje RINEX skaičius '2' reiškia B1I (1561 MHz), t. y. L1 grupę,
    o ne L2. Skaičius '8' (E5 AltBOC) persidengia su 5 ir 7, todėl jo nenaudojame.
    """
    nr = kodas[1]
    if sistema == "C" and nr == "2":
        return "1"
    if nr in ("1", "2", "5", "7", "6"):
        return nr
    return None


def juosta_is_daznio(hz):
    """Dažnis hercais (iš GnssLogger) -> juostų grupė."""
    mhz = hz / 1e6
    if mhz > 1550:
        return "1"
    if 1260 <= mhz <= 1290:
        return "6"
    if 1215 <= mhz < 1260:
        return "2"
    if 1195 <= mhz < 1215:
        return "7"
    if 1160 <= mhz < 1195:
        return "5"
    return None


def atstumas_km(lat1, lon1, lat2, lon2):
    """Atstumas tarp dviejų taškų Žemės paviršiuje (haversino formulė)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ecef_i_geo(x, y, z):
    """Stoties koordinatės iš RINEX antraštės (ECEF, metrais) -> platuma, ilguma, aukštis."""
    a, e2 = 6378137.0, 6.69437999014e-3
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    h = 0.0
    for _ in range(6):
        n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1 - e2 * n / (n + h)))
    return math.degrees(lat), math.degrees(lon), h


def _kanoninis(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def pasirasyti(obj):
    """Grąžina vieną JSON eilutę: {"duomenys": ..., "parasas": HMAC-SHA256}."""
    parasas = hmac.new(RAKTAS, _kanoninis(obj).encode(), hashlib.sha256).hexdigest()
    return json.dumps({"duomenys": obj, "parasas": parasas}, ensure_ascii=False)


def patikrinti(eilute):
    """Patikrina parašą. Grąžina duomenis arba None, jei parašas netinka."""
    try:
        d = json.loads(eilute)
        tiketinas = hmac.new(RAKTAS, _kanoninis(d["duomenys"]).encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(tiketinas, d.get("parasas", "")):
            return d["duomenys"]
    except (ValueError, KeyError, TypeError):
        pass
    return None


def skaityti_stotis(kelias="konfig/stotys.csv"):
    """Stočių sąrašas: kodas -> {platuma, ilguma, generatorius, ...}."""
    stotys = {}
    if not os.path.exists(kelias):
        return stotys
    with open(kelias, encoding="utf-8") as f:
        for eil in csv.DictReader(f):
            eil["platuma"] = float(eil["platuma"])
            eil["ilguma"] = float(eil["ilguma"])
            eil.setdefault("generatorius", "OCXO")
            stotys[eil["kodas"]] = eil
    return stotys
