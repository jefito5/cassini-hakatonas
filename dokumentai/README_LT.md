# GNSS Sargas

**Sistema, kuri atskiria palydovinio signalo atakas (trukdymą ir klastojimą) nuo natūralių trikdžių ir įspėja saugumo komandą tik tada, kai tai ataka.**

12-asis CASSINI hakatonas „ES kosmosas taikai ir atsparumui“, Tech-Park Kaunas, 2026-11-27–29.
Iššūkis: RRT „LitPOS 2.0“ (CASSINI #1, kibernetinis saugumas kosmoso infrastruktūrai).

## Kaip tai veikia

```
Stočių RINEX failai (EUREF / LatPos / ASG-EUPOS / LitPOS)  ─┐
Telefono GnssLogger įrašas arba gyvas srautas (adb)        ─┼─> imitatorius.py  (po vieną stočiai)
                                                            │     • groja tikrus duomenis kaip gyvus
                                                            │     • gali įterpti atakas ir gamtos trikdžius
                                                            │     • kiekviena žinutė pasirašyta HMAC
                                                            ▼
                                     TCP 7000, viena JSON eilutė per epochą
                                                            ▼
                                     sargas.py
                                     1. aptikimas (taisyklės R1–R9)
                                     2. priežastis: klastojimas / trukdymas / sniegas / atspindys / įranga
                                     3. kelių stočių koreliacija: regioninė ataka, šaltinio vieta,
                                        klastotojo "tempimo" taškas, kosminiai orai
                                     4. laikas iki tikslumo praradimo (pagal generatorių)
                                                            ▼
                                     ispejimai.jsonl -> Wazuh agentas -> Wazuh valdytojas -> skydelis
```

Pagrindinė idėja: **gamta signalą gali tik susilpninti, ir dažniausiai visose juostose panašiai. Tik žmogus prideda energijos arba priverčia signalą nuosekliai meluoti.** Šiandien atakos taikomos į L1/E1 juostą, todėl lyginame ją su L5/E5a (taisyklė R8).

## Greitas paleidimas

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Stočių failai į duomenys/ (2026-11-24, paros, kas 30 s), pvz. iš https://www.epncb.eu/pub/obs/
#    VLNS, VAIN, SWKI, DLKS, LAMA, REDZ, RIGA

# 2. Visa demonstracija vienu kartu (~3 min; --greitis 0.25 -> ~45 s)
python demo.py
python demo.py --telefonas duomenys/telefonas.txt     # + telefonas kaip "Kauno bokštas"

# 3. Arba rankiniu būdu, atskiruose terminaluose
python sargas.py --kp-failas konfig/kp.json
python imitatorius.py duomenys/SWKI00POL_S_20263280000_01D_30S_MO.crx --nuo 12:30:00
python imitatorius.py duomenys/LAMA00POL_R_20263280000_01D_30S_MO.crx --nuo 12:30:00 --scenarijus konfig/scenarijus_demo.json

# 4. Gyvas telefonas
adb shell 'tail -n +1 -f $(ls -t /sdcard/Android/data/com.google.android.apps.location.gps.gnsslogger/files/gnss_log/*.txt | head -1)' \
  | python imitatorius.py - --stotis Kaunas-gyvas

# 5. Tikrų duomenų analizė per visą parą ir SWKI grafikas
python analize/anomaliju_paieska.py duomenys/*.crx

# 6. Pėdsakų katalogas per visas dienas + grafikas
python pedsakas.py duomenys/*.crx duomenys/*.crx.gz --grafikas

# 7. Testai
python -m pytest testai -q
```

## Wazuh

1. `wazuh/local_rules.xml` turinį įkelti į valdytojo `local_rules.xml` ir perkrauti valdytoją.
2. `wazuh/agento_konfiguracija.xml` įterpti į agento `ossec.conf` (pakeisti kelią į `ispejimai.jsonl`).
3. Lygiai: 3 natūralus trikdis (žurnalas), 5 kosminiai orai, 10 trukdymas, 12 regioninis trukdymas arba netikri pranešimai, 13 klastojimas.

## Failai

| Failas | Paskirtis |
|---|---|
| `dangaus_kauke.py` | dangaus kaukė: kur dangų užstoja pastatai ir reljefas (taisyklė R11) |
| `bendra.py` | atstumai, juostų grupės, HMAC parašai, stočių konfigūracija |
| `skaitytuvai.py` | RINEX (.crx/.rnx) ir GnssLogger skaitymas į vienodas epochas |
| `aptikimas.py` | taisyklės R1–R9 ir priežasties nustatymas vienai stočiai |
| `sargas.py` | TCP serveris, koreliacija, šaltinio vieta, įspėjimai |
| `imitatorius.py` | stoties / bokšto imitatorius su atakų ir gamtos įvykių modeliais |
| `demo.py` | visa grandinė + aptikimo laiko ataskaita |
| `pedsakas.py` | trukdžio pėdsakas: dažniai, plotis, vieta, laikas, klasė su paaiškinimu; pėdsakų katalogas |
| `atsisiusti.py` | EUREF stočių failų parsisiuntimas (audros, ramios, eilinės dienos) |
| `konfig/stotys.csv` | 7 stotys: koordinatės, atstumas iki Karaliaučiaus, bazinės reikšmės, generatorius |
| `konfig/scenarijus_demo.json` | demonstracijos įvykiai |
| `analize/` | tikrų duomenų analizė ir SWKI įvykio grafikas |
| `wazuh/` | Wazuh taisyklės ir agento nustatymai |
| `dokumentai/SPECIFIKACIJA.md` | taisyklės, slenksčiai ir jų pagrindimas, ribos |
| `dokumentai/PROJEKTO_PUSLAPIS.md` | tekstas hakatono platformai |

## Sąžiningos ribos

- Aptinkame **požymius**, ne kriptografinį tikrumą. Tai papildo Galileo OSNMA, o ne pakeičia.
- Stotims RINEX faile nėra padėties ir laikrodžio sprendinio, todėl tie laukai **imituojami**. Signalų stiprumai yra **tikri**.
- Atakos yra **simuliuotos** (jokio radijo siuntimo). Parametrai paimti iš RRT ir Jammertest stebėjimų.
- Lėtas laiko klastojimas ir klastojimas **visose juostose** vienu metu sunkiai pagaunami.
- Sistema **neblokuoja**: ji įspėja, o sprendimą priima žmogus (arba Wazuh automatinis atsakas).
