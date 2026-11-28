"""Palydovų kryptys (azimutas, aukštis) iš navigacijos (efemeridžių) failo.

Stočių RINEX stebėjimų failuose palydovų krypčių nėra, todėl jas apskaičiuojame patys
iš transliuojamų efemeridžių (RINEX 3 navigacijos failas, pvz. BRDC00GOP_R_20263280000_01D_MN.rnx.gz).
Skaičiuojama tik GPS ir Galileo (Keplerio orbitos elementai, IS-GPS-200 algoritmas). Tikslumas –
keli kilometrai palydovo padėčiai, t. y. daug geriau nei 0,1° kryptimi, ko visiškai pakanka.

Kryptys naudojamos:
  - R11 (dangaus kaukė) ir žemų palydovų atmetimui (žemiau 10° signalas natūraliai silpnas);
  - palydovo signalo palyginimui su jo aukščiu.
"""
import gzip
import math
import os
import re
from datetime import datetime, timezone

GM = {"G": 3.986005e14, "E": 3.986004418e14}
OMEGA_E = 7.2921151467e-5
GPS_PRADZIA = datetime(1980, 1, 6, tzinfo=timezone.utc)
SAVAITE_S = 604800


def _f(s):
    s = s.strip().replace("D", "E")
    return float(s) if s else 0.0


def skaityti_navigacija(kelias):
    """RINEX 3 navigacijos failas -> {(sistema, nr): [efemeridžių žodynai]} (tik GPS ir Galileo)."""
    atidaryti = gzip.open if kelias.endswith(".gz") else open
    with atidaryti(kelias, "rt", errors="replace") as f:
        eil = f.read().splitlines()
    i = next(k for k, l in enumerate(eil) if "END OF HEADER" in l) + 1
    ef = {}
    while i < len(eil):
        l = eil[i]
        sist = l[:1]
        eiluciu = 4 if sist in ("R", "S") else 8
        if sist in ("G", "E") and l[1:3].strip().isdigit():
            blokas = eil[i:i + eiluciu]
            if len(blokas) == 8:
                v = [_f(blokas[0][23 + 19 * k: 42 + 19 * k]) for k in range(3)]
                for b in blokas[1:]:
                    v += [_f(b[4 + 19 * k: 23 + 19 * k]) for k in range(4)]
                ef.setdefault((sist, int(l[1:3])), []).append({
                    "Crs": v[4], "dn": v[5], "M0": v[6], "Cuc": v[7], "e": v[8], "Cus": v[9], "sqrtA": v[10],
                    "toe": v[11], "Cic": v[12], "W0": v[13], "Cis": v[14], "i0": v[15], "Crc": v[16],
                    "w": v[17], "Wdot": v[18], "idot": v[19], "savaite": v[21]})
        i += eiluciu if sist.strip() else 1
    return ef


def _gps_laikas(laikas):
    """'2026-11-24T12:00:00Z' -> (GPS savaitė, sekundės nuo savaitės pradžios). RINEX laikas jau GPS laikas."""
    t = datetime.fromisoformat(laikas.replace("Z", "+00:00"))
    s = (t - GPS_PRADZIA).total_seconds()
    return int(s // SAVAITE_S), s % SAVAITE_S


def palydovo_padetis(e, sistema, savaite, sow):
    """Palydovo ECEF koordinatės (m) laiku (savaitė, sekundės)."""
    tk = (savaite - e["savaite"]) * SAVAITE_S + sow - e["toe"]
    A = e["sqrtA"] ** 2
    n = math.sqrt(GM[sistema] / A ** 3) + e["dn"]
    M = e["M0"] + n * tk
    E = M
    for _ in range(10):
        E = M + e["e"] * math.sin(E)
    v = math.atan2(math.sqrt(1 - e["e"] ** 2) * math.sin(E), math.cos(E) - e["e"])
    fi = v + e["w"]
    du, dr, di = (e["Cus"] * math.sin(2 * fi) + e["Cuc"] * math.cos(2 * fi),
                  e["Crs"] * math.sin(2 * fi) + e["Crc"] * math.cos(2 * fi),
                  e["Cis"] * math.sin(2 * fi) + e["Cic"] * math.cos(2 * fi))
    u, r, inc = fi + du, A * (1 - e["e"] * math.cos(E)) + dr, e["i0"] + di + e["idot"] * tk
    x, y = r * math.cos(u), r * math.sin(u)
    W = e["W0"] + (e["Wdot"] - OMEGA_E) * tk - OMEGA_E * e["toe"]
    return (x * math.cos(W) - y * math.cos(inc) * math.sin(W),
            x * math.sin(W) + y * math.cos(inc) * math.cos(W),
            y * math.sin(inc))


def kryptis(imtuvas_xyz, palydovas_xyz, lat, lon):
    """Azimutas, aukštis (laipsniais) ir geometrinis atstumas (m) iš imtuvo į palydovą."""
    dx = [p - i for p, i in zip(palydovas_xyz, imtuvas_xyz)]
    fl, ll = math.radians(lat), math.radians(lon)
    e = -math.sin(ll) * dx[0] + math.cos(ll) * dx[1]
    n = -math.sin(fl) * math.cos(ll) * dx[0] - math.sin(fl) * math.sin(ll) * dx[1] + math.cos(fl) * dx[2]
    u = math.cos(fl) * math.cos(ll) * dx[0] + math.cos(fl) * math.sin(ll) * dx[1] + math.sin(fl) * dx[2]
    return (math.degrees(math.atan2(e, n)) % 360, math.degrees(math.atan2(u, math.hypot(e, n))),
            math.sqrt(dx[0] ** 2 + dx[1] ** 2 + dx[2] ** 2))


def rasti_navigacija(stebejimu_kelias):
    """Šalia stebėjimų failo ieško tos pačios dienos navigacijos failo (BRDC..._YYYYDDD0000_01D_MN.rnx[.gz])."""
    m = re.search(r"_(\d{7})0000_", os.path.basename(stebejimu_kelias))
    if not m:
        return None
    aplankas = os.path.dirname(stebejimu_kelias) or "."
    for v in sorted(os.listdir(aplankas)):
        if f"_{m.group(1)}0000_01D_" in v and "_MN.rnx" in v:
            return os.path.join(aplankas, v)
    return None


def prideti_kryptis(epochos, imtuvas_xyz, lat, lon, nav_kelias):
    """Kiekvienam GPS ir Galileo palydovui epochose prideda 'azimutas' ir 'aukstis'. Grąžina, kiek prideta."""
    ef = skaityti_navigacija(nav_kelias)
    talpykla, prideta = {}, 0
    for e in epochos:
        savaite, sow = _gps_laikas(e["laikas"])
        for p in e["palydovai"]:
            k = (p["sistema"], p["nr"])
            if k not in ef:
                continue
            raktas = (k, e["laikas"])
            if raktas not in talpykla:
                artimiausia = min(ef[k], key=lambda x: abs((savaite - x["savaite"]) * SAVAITE_S + sow - x["toe"]))
                if abs((savaite - artimiausia["savaite"]) * SAVAITE_S + sow - artimiausia["toe"]) > 4 * 3600:
                    talpykla[raktas] = None
                else:
                    talpykla[raktas] = kryptis(imtuvas_xyz, palydovo_padetis(artimiausia, k[0], savaite, sow), lat, lon)
            kr = talpykla[raktas]
            if kr:
                p["azimutas"], p["aukstis"], p["atstumas"] = round(kr[0], 1), round(kr[1], 1), kr[2]
                prideta += 1
    return prideta
