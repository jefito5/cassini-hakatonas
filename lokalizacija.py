"""Trukdžio šaltinio vietos ir jos neapibrėžties įvertinimas iš kelių stočių.

Kiekviena stotis duoda dvi žinias: ar ji trukdį mato ir kiek stipriai krito signalas (dB).
Modelis: kritimas(d) = P − 20·log10(d), kai d – atstumas km, P – nežinoma šaltinio "galia".
  - paveikta stotis: modelis turi paaiškinti jos kritimą;
  - ramią stotį: modelio kritimas joje turi būti mažesnis už aptikimo ribą (kitaip ji būtų mačiusi trukdį).
Tinklelyje ieškome taškų, kurie paaiškina visas stotis; ne vieną tašką, o SRITĮ: visi langeliai, kurių
paklaida neviršija geriausios daugiau nei statistiškai leistina (95 %, 2 laisvės laipsniai).

Kuo daugiau stočių ir kuo jos tankiau, tuo mažesnė sritis. Viena paveikta stotis duoda tik "kažkur
šalia jos" – sritį riboja tik ramios kaimynės.
"""
import math

import numpy as np

KM_LAT = 110.57


def _tinklelis(matavimai, ribos, zingsnis):
    if ribos is None:
        lats = [m[0] for m in matavimai]
        lons = [m[1] for m in matavimai]
        ribos = (min(lats) - 1.5, max(lats) + 1.5, min(lons) - 2.5, max(lons) + 2.5)
    lat = np.arange(ribos[0], ribos[1] + 1e-9, zingsnis)
    lon = np.arange(ribos[2], ribos[3] + 1e-9, zingsnis)
    return np.meshgrid(lat, lon, indexing="ij")


def rasti_saltinio_sriti(matavimai, ribos=None, zingsnis=0.05, riba_db=2.0, sigma_db=1.0):
    """matavimai: [(platuma, ilguma, kritimas_db), ...] – visos stotys; ramių kritimas 0.

    Grąžina None, jei nė viena stotis nepaveikta, kitaip:
      {"lat", "lon" – tikėtiniausias taškas, "spindulys_km" – srities dydis nuo taško,
       "plotas_km2", "paveikta" – kiek stočių matė, "sritis" – [[lat, lon], ...] srities langeliai,
       "patikimumas" – "taškas" (≥ 3 paveiktos), "sritis" (2) arba "apylinkės" (1)}
    """
    paveiktos = [m for m in matavimai if m[2] >= riba_db]
    if not paveiktos:
        return None
    LAT, LON = _tinklelis(matavimai, ribos, zingsnis)
    km_lon = 111.32 * np.cos(np.radians(LAT))
    st = np.array(matavimai, dtype=float)
    # atstumai kiekvienam langeliui iki kiekvienos stoties (lygios Žemės artinys – paklaida < 1 % iki 500 km)
    dy = (LAT[..., None] - st[:, 0]) * KM_LAT
    dx = (LON[..., None] - st[:, 1]) * km_lon[..., None]
    d = np.maximum(np.hypot(dx, dy), 1.0)
    slopinimas = 20 * np.log10(d)                          # 20·log10(d) kiekvienai stočiai
    pav = st[:, 2] >= riba_db
    # P, geriausiai paaiškinanti paveiktas stotis (mažiausių kvadratų sprendinys): P = vidurkis(k + 20·log10 d)
    P = (st[pav, 2] + slopinimas[..., pav]).mean(axis=-1)
    prog = np.maximum(P[..., None] - slopinimas, 0.0)
    klaida_pav = ((prog[..., pav] - st[pav, 2]) ** 2).sum(axis=-1)
    klaida_ram = (np.maximum(prog[..., ~pav] - riba_db, 0.0) ** 2).sum(axis=-1)
    klaida = (klaida_pav + klaida_ram) / sigma_db ** 2
    i = np.unravel_index(np.argmin(klaida), klaida.shape)
    min_k = klaida[i]
    sritis = klaida <= min_k + 5.99                        # χ² 95 %, 2 laisvės laipsniai
    blat, blon = float(LAT[i]), float(LON[i])
    sy = (LAT[sritis] - blat) * KM_LAT
    sx = (LON[sritis] - blon) * 111.32 * math.cos(math.radians(blat))
    spindulys = float(np.hypot(sx, sy).max()) if sritis.any() else 0.0
    langelio_plotas = (zingsnis * KM_LAT) * (zingsnis * 111.32 * math.cos(math.radians(blat)))
    n = int(pav.sum())
    return {"lat": round(blat, 3), "lon": round(blon, 3), "spindulys_km": round(spindulys, 1),
            "plotas_km2": round(float(sritis.sum()) * langelio_plotas), "paveikta": n,
            "patikimumas": "taškas" if n >= 3 else "sritis" if n == 2 else "apylinkės",
            "sritis": [[round(float(a), 3), round(float(b), 3)] for a, b in zip(LAT[sritis], LON[sritis])]}
