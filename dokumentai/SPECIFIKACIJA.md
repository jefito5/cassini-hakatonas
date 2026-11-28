# GNSS Sargas: techninė specifikacija

## 1. Duomenys

| Šaltinis | Kas tikra | Dažnis | Juostos |
|---|---|---|---|
| 7 nuolatinės stotys (RINEX, 2026-11-24) | signalų stiprumai (C/N0) | kas 30 s | L1/E1, L2, L5/E5a, E5b, E6 (priklauso nuo imtuvo) |
| Telefonas Pixel 8 (GnssLogger) | stiprumai, AGC, padėtis, laikrodis | kas 1 s | L1/E1, L5/E5a |

Stotys aplink Karaliaučių (`konfig/stotys.csv`):

| Stotis | Kryptis | Atstumas | Galileo | Grupė |
|---|---|---|---|---|
| LAMA (Lenkija) | pietūs | 92 km | taip | arti |
| SWKI (Suvalkai) | pietryčiai | 174 km | taip | arti |
| VAIN (Latvija) | šiaurė | 209 km | taip | arti |
| REDZ (Lenkija) | vakarai | 216 km | taip | arti |
| VLNS (Vilnius, LitPOS) | rytai | 312 km | ne (tik L1, L2) | kontrolinė |
| RIGA (Latvija) | šiaurė | 336 km | taip | kontrolinė |
| DLKS (Latvija) | šiaurės rytai | 411 km | taip | kontrolinė |

Juostų grupės: `1` = L1/E1/B1/G1 (puolama), `2` = L2, `5` = L5/E5a, `7` = E5b, `6` = E6.
BeiDou RINEX kodas `2` (B1I, 1561 MHz) priskiriamas grupei `1`.

## 2. Bazė

Kiekvienam palydovui ir juostai saugoma paskutinių **10 ramių** matavimų mediana.
Nuokrypis = dabartinis stiprumas − mediana. Juostos pokytis = visų palydovų nuokrypių vidurkis.
**Bazė neatnaujinama, kol stotis ne normalios būsenos**, todėl ilga ataka jos „neužnuodija“.

## 3. Taisyklės

| Kodas | Ką tikrina | Slenkstis |
|---|---|---|
| R1 | visų juostų signalų kritimas, ≥ 60 % signalų krito ≥ 2 dB | L1 ir kita juosta ≤ −3 dB |
| R2 | L1 signalai įtartinai vienodi ir stiprūs | sklaida tarp palydovų < 1,5 dB ir L1 ≥ +3 dB |
| R3 | stovinti stotis „pajudėjo“ | > 30 m nuo žinomos vietos |
| R6 | laikrodis nušoko nuo prognozės (ankstesnis + drift × laikas) | > 1 000 ns |
| R7 | stiprinimas (AGC) krito daugumoje sistemų ir juostų | ≤ −3 dB |
| **R8** | **L1 pokytis skiriasi nuo kitos juostos (L5 → E5b → L2) pokyčio** | **≥ 3 dB** |
| R9 | ≥ 20 % palydovų svyruoja ≥ 4 dB, o vidurkis beveik nekinta | — |
| R11 | ≥ 70 % kritusių palydovų yra už kliūties pagal dangaus kaukę (arba < 10° virš horizonto) | reikia palydovų krypčių (telefone iš Status įrašų) |
| L1↑ | L1 sustiprėjo (gamta to negali) | ≥ +3 dB |

### Slenksčių pagrindimas (tikri duomenys, visa para, ~20 000 epochų)

| Stotis | L1 pokyčio triukšmas | L1 − kitos juostos triukšmas | Didžiausias natūralus L1 − kita |
|---|---|---|---|
| DLKS | 0,18 dB | 0,29 dB | 1,25 dB |
| LAMA | 0,21 dB | 0,32 dB | 1,16 dB |
| REDZ | 0,13 dB | 0,20 dB | 0,82 dB |
| RIGA | 0,23 dB | 0,30 dB | 1,63 dB |
| SWKI | 0,14 dB | 0,19 dB | 2,07 dB |
| VAIN | 0,17 dB | 0,29 dB | 1,07 dB |
| VLNS | 0,30 dB | 0,37 dB (L2) | 1,77 dB |

Slenkstis 3 dB yra **8–16 kartų didesnis už triukšmą** ir didesnis už didžiausią natūralų nuokrypį per visą parą.

Pastaba: absoliutus E1−E5a skirtumas priklauso nuo imtuvo (REDZ −0,6 dB, RIGA +1,9 dB), todėl lyginami **pokyčiai nuo kiekvienos stoties bazės**, o ne absoliutūs skirtumai.

## 4. Priežasties nustatymas (sprendimo medis)

```
1. Yra R2, R3, R6 arba L1↑ (gamtai neįmanomi požymiai)   -> KLASTOJIMAS (13)
2. Yra R7 arba R8 (atėjo energijos / nukentėjo tik L1)    -> TRUKDYMAS (10)
3. Yra R1 (visos juostos krito panašiai):
     staigu (L1 ≤ −5 dB, prieš tai normalu) arba dingo ≥ 30 % palydovų -> įrangos gedimas (3)
     kitu atveju (palaipsniui)                                          -> sniegas / apledėjimas (3)
4. Yra R11 (silpni tik palydovai už pastatų / reljefo)       -> užstojimas pagal dangaus kaukę (3)
5. Yra R9                                                  -> atspindys / užstojimas (3)
```

Patvirtinimas: stotyse (kas 30 s) stiprus įvykis iš karto, silpnas po 2 epochų; telefone (kas 1 s) po 3 sekundžių.
Įspėjimas rašomas tik **pasikeitus būsenai**, kad SIEM nebūtų užtvindyta.

## 5. Kelių stočių koreliacija

- **Regioninis trukdymas** (12): ≥ 2 stotys trukdymo arba klastojimo būsenoje vienu metu.
- **Šaltinio vieta** (≥ 3 paveiktos stotys): modelis `kritimas = P − 20·log10(atstumas)`. Tinklelyje (0,05° žingsniu) ieškomas taškas, geriausiai paaiškinantis kritimus. Nepaveiktos stotys irgi naudojamos: šaltinis negali būti arti jų.
- **Klastotojo tikslas**: kiekvienos klastojamos stoties melaginga padėtis juda tiese link to paties taško. Tiesių sankirta (mažiausių kvadratų metodu) = taškas, į kurį tempiama.
- **Kosminiai orai** (5): ≥ 60 % stočių vienu metu natūraliame visų juostų kritime. Jei NOAA Kp ≥ 5, tai geomagnetinė audra, ne ataka.

## 6. Laikas iki tikslumo praradimo

Bokštas be palydovų laiką palaiko vidiniu generatoriumi. Supaprastintas modelis: klaida = dažnio nuokrypis × laikas.
Riba 5G sinchronizacijai: ±1,5 mikrosekundės.

| Generatorius | Dažnio nuokrypis (prielaida) | Tikslumas išlieka |
|---|---|---|
| TCXO | 1·10⁻⁹ | ~25 min |
| OCXO | 1·10⁻¹⁰ | ~4,2 val. |
| Rubidžio | 1·10⁻¹¹ | ~42 val. |

Klastojimo atveju laikas iki gedimo = 0: laikas jau gali būti klaidingas.

## 7. Saugumas

- Kiekviena imitatoriaus žinutė pasirašyta **HMAC-SHA256** (raktas iš `GNSS_SARGAS_RAKTAS`). Neteisingas parašas reiškia, kad žinutė atmetama, o į SIEM rašomas įvykis `netikras_pranesimas` (12).
- Wazuh prievadai tik `127.0.0.1`; agentas į valdytoją siunčia šifruotu kanalu.

## 8. Rezultatai

### Tikri duomenys be jokių simuliacijų (7 stotys × 24 val.)
Rasti 3 įvykiai:
1. **SWKI 12:47:30–12:48:00 UTC**: L1/E1 −6…−8 dB, L2C, L5/E5a ir E5b nepakito, kitos stotys ramios. Atitinka vietinio L1 trukdytuvo parašą (pro Suvalkus eina Via Baltica magistralė). R8 aptiko per 2 epochas.
2. **SWKI 12:21–12:22 UTC**: tas pats parašas, silpnesnis (L1 −4 dB).
3. **RIGA 08:25 UTC**: trumpas atspindys (R9, lygis 3, aliarmo nėra).

Aliarmai (lygis ≥ 10) kilo tik dėl dviejų SWKI įvykių; kitose 6 stotyse per visą parą aliarmų nebuvo. Be AGC duomenų trukdymo **įrodyti negalime**, todėl sakome „atitinka trukdymo parašą“.

### Demonstracijos scenarijus (`python demo.py`)

| Įvykis | Sargo išvada | Aptikta per |
|---|---|---|
| Sniegas ant VAIN antenos | sniegas / apledėjimas | 6 ep. (lėtas, palaipsnis) |
| ★ Tikras SWKI įvykis | trukdymas | 2 ep. |
| Atspindžiai RIGA | atspindys / užstojimas | 2 ep. |
| Įrangos gedimas DLKS | įrangos gedimas | 1 ep. |
| Geomagnetinė audra (Kp=7) | kosminiai orai | 2 ep. |
| Trukdymas iš Karaliaučiaus | regioninis trukdymas, šaltinis ~16 km nuo tikro | 1 ep. |
| Klastojimas iš Karaliaučiaus | klastojimas, tempimo taškas tiksliai rastas | 1 ep. |

1 epocha = 30 s stoties duomenų. Su 1 s duomenimis (telefonas arba didelės raiškos stočių srautas) aptikimas trunka 1–3 sekundes.

## 9. Ribos ir kiti žingsniai

- Galileo **OSNMA** autentifikacija (kriptografinis patvirtinimas): reikia navigacijos pranešimų (GnssLogger „Nav“ įrašai, OSNMAlib).
- Lėtas laiko klastojimas (< 1 µs per epochą) R6 nepagaunamas. Reikia lyginti su nepriklausomu laiku (PTP / NTP iš FTMC, UTC(LT)).
- Klastojimas visose juostose vienu metu: R8 nebeveiktų, lieka R2, R3, R6 ir koreliacija.
- Stotims tikri padėties ir laikrodžio sprendiniai (PVT iš pseudoatstumų) – kitas žingsnis.
- Paveiktų gyventojų skaičius: Registrų centro 500×500 m gardelės (geoportal.lt).

## 10. Trukdžio pėdsakas (`pedsakas.py`)

Stotis vienu metu mato daug dažnių, o GLONASS kiekvienas palydovas siunčia **savo dažniu** (FDMA). Kartu tai veikia kaip grubus spektro analizatorius 1176–1606 MHz srityje.

Kiekvienam įvykiui sudaromas pėdsakas:

| Bruožas | Kaip nustatomas |
|---|---|
| **Dažnis** | kiekvieno signalo pokytis piko metu, lyginant su 10 epochų prieš įvykį: kurie MHz paveikti, kurie ne |
| **Plotis** | B1I 1561 + L1 1575 + GLONASS 1598–1606 → ≥ 40 MHz; tik 1561–1575 → vidutinis; tik 1575 → siauras |
| **Vieta** | kurios kitos stotys turėjo įvykį ±60 s: vietinis / regioninis |
| **Laikas** | pradžia (staigi / palaipsnė), trukmė |
| **Tipas** | silpnina (triukšmas) ar meluoja (klastojimas) |
| **Pasikartojimas** | kiek kartų ta pati klasė toje pačioje stotyje |

GPS L2 P(Y) (`S2W`) sekamas L1 pagalba, todėl jo kritimas tik atspindi L1 trukdį. Spektrui jis nenaudojamas.

### Klasės

| Klasė | Pėdsakas |
|---|---|
| L1 trukdytuvas (judantis / šalia stoties / regioninis) | krito L1 sritis (1561–1606), žemesnės juostos sveikos; trukmė ir stočių skaičius nusako tipą |
| Žemųjų L juostų trukdis: aviacija (DME/TACAN) / L juostos radaras | L1 sveika; krito L5/E5 (960–1215 MHz aviacija) ir/ar L2/E6 (1215–1400 MHz radarai) |
| Gretimos juostos siųstuvas virš 1606 MHz | krito tik aukščiausi GLONASS G1 dažniai, L1 1575 sveikas (pvz. palydoviniai telefonai 1616–1626 MHz) |
| Kosminiai orai / jonosfera | visos juostos, keliose stotyse vienu metu |
| Įrangos gedimas / kliūtis / sniegas | visos juostos, viena stotis |
| Atspindys / užstojimas | svyruoja tik dalis palydovų |
| Klastojimas | signalai sustiprėjo ar suvienodėjo, padėtis ar laikas meluoja |

### Rezultatai: 89 stočių paros (7 dienos, iki 44 stočių Lietuvoje, Latvijoje, Estijoje, Lenkijoje, Suomijoje)

Dienos: 2025-11-11/12 ir 2026-01-19/20 (G4 audros), 2026-11-21/22 (visas regionas), 2026-11-24.

- **41 įvykis**, iš jų **15 L1 trukdžių**: SWKI 6 (3 skirtingomis dienomis), RIGA 5 (2 dienomis), VLNS 2, DLKS 1, KURE (Estija) 1. Beveik visi platūs (1561–1606 MHz). DLKS: tik 1561–1575 MHz, GLONASS nepaliestas – **kitas prietaisas**.
- **REDZ** (Redzikovas, prie aerodromo): L1 sveika, krito L5, E5b, G2, B3 – **žemųjų juostų (aviacijos / radaro) parašas**.
- **Gretimos juostos siųstuvas** virš 1606 MHz: 3 kartus (RIGA, KURE).
- **G4 geomagnetinė audra** signalų stiprumo **nepakeitė** (L1 svyravimai 0,11–0,17 dB, kaip ramią dieną). Audra netikrų aliarmų nesukelia.
- **Nuolatinio trukdymo nėra**: L1 ir L5 santykis kiekvienoje stotyje visas dienas tas pats (±0,5 dB).

### Žemė ir dangus: GPSJam palyginimas
GPSJam (lėktuvų ADS-B duomenys) tomis dienomis rodo stiprų trukdymą virš Lietuvos, Estijos ir Suomijos įlankos. Tačiau 54 antžeminių stočių paros (lapkričio 21–22 d.) parodė tik 2 L1 įvykius. Priežastys:
- lėktuvai ~10 km aukštyje mato trukdytuvą per šimtus km, o antžeminei antenai jis už horizonto;
- geodezinės antenos specialiai slopina signalus iš horizonto krypties;
- GPSJam rodo parą, mūsų tinklas – 30 s įvykius.

Išvada: **oro ir žemės sluoksniai mato skirtingas grėsmes**. Regioninis trukdymas veikia aviaciją, o antžeminę infrastruktūrą (stotis, bokštus) dažniausiai veikia **vietiniai trukdytuvai**, kurių iš oro nesimato. Pilnam vaizdui reikia abiejų sluoksnių.

Grafikas: `analize/pedsakai.png`. Katalogas: `analize/pedsaku_baze.csv`.
