"""Dangaus kaukė (sky mask): kur stotį ar bokštą supa pastatai ir reljefas.

Jei silpni signalai ateina būtent iš tų krypčių, kur dangų užstoja pastatas, tai užstojimas,
o ne ataka. Taip mažiname netikrus aliarmus.

Kaukės aprašomos konfig/dangaus_kaukes.json:
{
  "KAUNAS-TEL": [
    {"az_nuo": 200, "az_iki": 320, "aukstis_iki": 35, "aprasymas": "daugiabutis pietvakariuose"}
  ]
}
az – azimutas laipsniais (0 = šiaurė, 90 = rytai), aukstis_iki – iki kokio aukščio virš horizonto užstota.
Kitas žingsnis: kaukę apskaičiuoti automatiškai iš Copernicus Urban Atlas pastatų aukščių.
"""
import json
import os

ZEMAS_AUKSTIS = 10.0          # žemiau 10° signalai natūraliai silpni (ilgas kelias per atmosferą)


def skaityti_kaukes(kelias="konfig/dangaus_kaukes.json"):
    if not os.path.exists(kelias):
        return {}
    with open(kelias, encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith("_")}


def uzstota(kauke, azimutas, aukstis):
    """Ar palydovas šia kryptimi yra už kliūties (arba per žemai)."""
    if aukstis < ZEMAS_AUKSTIS:
        return True
    for s in kauke or []:
        a1, a2 = s["az_nuo"] % 360, s["az_iki"] % 360
        kryptimi = a1 <= azimutas <= a2 if a1 <= a2 else (azimutas >= a1 or azimutas <= a2)   # per šiaurę
        if kryptimi and aukstis <= s["aukstis_iki"]:
            return True
    return False
