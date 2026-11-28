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
| R6 | laikrodis nušoko nuo prognozės. Telefonas: laikrodžio laukas. Stotis: pseudoatstumo − geometrinio atstumo (iš orbitų) pokyčio mediana, 1 ms imtuvo korekcijos atmetamos | telefonas > 5 µs; stotis > 300 m (1 µs) arba > 60 m dvi epochas iš eilės (lėtas „tempimas“) |
| R7 | stiprinimas (AGC) krito, vertinama kiekvienai juostai atskirai | telefonas ≤ −4 dB |
| **R8** | **L1 pokytis skiriasi nuo kitos juostos (L5 → E5b → L2) pokyčio, o kita juosta sveika** | **≥ 3 dB; kita juosta > −1,5 dB** |
| R9 | ≥ 20 % palydovų svyruoja ≥ 4 dB, o vidurkis beveik nekinta | — |
| R11 | ≥ 70 % kritusių palydovų yra už kliūties pagal dangaus kaukę (arba < 10° virš horizonto) | reikia palydovų krypčių (telefone iš Status įrašų) |
| R12 | L1 praranda sekimą (fazės šuolio žymė arba L1 fazė dingo, o L2/L5 liko), kitos juostos ne | ≥ 30 % palydovų L1, ≤ 10 % kitose |
| R13 | jonosferos scintiliacija: ROTI (TEC kitimo greičio sklaida per 5 min, iš L1−L2/L5 fazių) | mediana ≥ 0,4 TECU/min |
| R14 | tas pats neįprastas signalas buvo ir vakar, kai palydovai buvo toje pačioje vietoje (siderinė para, −236 s) | ≥ 70 % palydovų skiriasi ≤ 2 dB |
| R15 | L1 sritis krito ≥ 2 sistemose (GPS, Galileo, GLONASS, BeiDou – 1561, 1575, 1602 MHz), kita juosta sveika | sistemos L1 mediana ≤ −2 dB |
| R16 | 1575 MHz dažnyje krito tik GPS arba tik Galileo – tai ne radijo trukdys (tik stotims) | viena ≤ −3 dB, kita > −1 dB |
| R17 | pseudoatstumo ir fazės skirtumas šoktelėjo daugeliui palydovų (sekimo klaidos) | ≥ 30 % palydovų > 10 m |
| R18 | telefonas juda (greitis iš Fix) – vaikščiojimas nėra klastojimas; tada R3 tikrina tik neįmanomą šuolį | ≥ 0,7 m/s |
| R19 | telefono padėtį pateikė programa (Android MockLocation) | — |
| L1↑ | L1 sustiprėjo (gamta to negali) | ≥ +3 dB |

Palydovai žemiau 10° į juostų vidurkius nededami. Stotims palydovų kryptys skaičiuojamos iš tos dienos navigacijos
failo (`BRDC00GOP_..._MN.rnx.gz`, `orbitos.py`), telefonui imamos iš GnssLogger `Status` įrašų.
GPS P(Y) signalai (`S2W` ir pan.) nenaudojami: jie sekami L1 pagalba ir per L1 trukdį krenta kartu su L1.

### Naujų rodiklių pagrindimas (7 stotys, 9 paros, įskaitant G4 audras 2025-11-11 ir 2026-01-19)

| Rodiklis | Ramu | G4 audra | Trukdžio metu |
|---|---|---|---|
| ROTI mediana | ~0,05 TECU/min | iki 1,8 | – |
| Stoties laikrodžio pokyčio nuokrypis | ≤ 25 m | ≤ 25 m | – |
| L1 sekimo praradimas | ≤ 14 % (99 proc.) | ≤ 14 % | 20–55 % (trukdžio pabaigoje) |
| Kiek sistemų L1 krito ≥ 2 dB | 0–1 | 0–1 | 3–4 (visi SWKI įvykiai) |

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

## 4. Priežasties nustatymas (pasitikėjimo balas)

```
1. Yra R2, R3, R6, R19 arba L1↑ (telefone L1↑ vienas neskaičiuojamas)  -> KLASTOJIMAS (13)
2. Trukdymo balas (0–100):
     už:    R7 +50, R8 +40, R15 +30, R12 +25, R17 +10;
            kita juosta visai sveika (> −1 dB) +10, L1 − kita ≥ 4,5 dB +10, krito ≥ 3 sistemos +20
     prieš: R13 −40, R16 −40, R11 −40, R14 −30, R1 −20 (tik jei yra kelios juostos), R18 −20;
            visų juostų įvykio „uodega“ (R1 per paskutines 4 epochas, nėra R7/R8) −40
   balas ≥ 50                                                       -> TRUKDYMAS (10)
   balas ≥ 60 – stiprus, patvirtinamas per vieną epochą
3. R16 -> sistemos anomalija; R11 -> užstojimas pagal kaukę;
   R13 + neramu -> jonosferos trikdis; R14 + neramu -> atspindys kartojasi     (visi 3)
4. Yra R1 (visos juostos krito panašiai):
     staigu (L1 ≤ −5 dB, prieš tai normalu) arba dingo ≥ 30 % palydovų -> įrangos gedimas (3)
     kitu atveju (palaipsniui)                                          -> sniegas / apledėjimas (3)
5. Yra R9                                                  -> atspindys / užstojimas (3)
```

Balas įrašomas į kiekvieną Wazuh įspėjimą (laukas `pasitikejimas`).

Patvirtinimas: stotyse (kas 30 s) stiprus įvykis iš karto, silpnas po 2 epochų; telefone (kas 1 s) 3 iš 5 sekundžių.
Įspėjimas rašomas tik **pasikeitus būsenai**, kad SIEM nebūtų užtvindyta. **Vienas fizinis įvykis = vienas
pranešimas**: jei įvykio viduje natūrali priežastis keičiasi (gedimas → atspindys → gedimas), naujo pranešimo nėra;
naujas siunčiamas tik įvykiui tapus pavojingesniam (pvz. natūralus → trukdymas) arba pasibaigus.

## 5. Kelių stočių koreliacija

- **Regioninis trukdymas** (12): ≥ 2 stotys trukdymo arba klastojimo būsenoje vienu metu.
- **Šaltinio vieta** (≥ 3 paveiktos stotys): modelis `kritimas = P − 20·log10(atstumas)`. Tinklelyje (0,05° žingsniu) ieškomas taškas, geriausiai paaiškinantis kritimus. Nepaveiktos stotys irgi naudojamos: šaltinis negali būti arti jų.
- **Klastotojo tikslas**: kiekvienos klastojamos stoties melaginga padėtis juda tiese link to paties taško. Tiesių sankirta (mažiausių kvadratų metodu) = taškas, į kurį tempiama.
- **Kosminiai orai** (5): ≥ 60 % stočių vienu metu natūraliame visų juostų kritime arba jonosferos trikdyje (R13). Jei NOAA Kp ≥ 5, tai geomagnetinė audra, ne ataka.
- **Palydovo gedimas** (3): tas pats palydovas (aukščiau 15°) vienu metu krito ≥ 6 dB ≥ 3 stotyse, o tose stotyse kiti palydovai sveiki. Trukdytuvas žemėje paveiktų visus palydovus vienoje vietoje, o ne vieną palydovą visur.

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

### Visos taisyklės, tikri duomenys (`analize/stociu_taisykles.py`)

7 stotys × 9 paros (2026-11-21–25, G4 audros 2025-11-11/12 ir 2026-01-19/20, iš viso 63 stoties paros):
- **20 trukdymo aliarmų.** 17 sutampa su `pedsakas.py` kataloge esančiais L1 trukdytuvais (SWKI, RIGA, DLKS, VLNS),
  įskaitant 30 s SWKI 2026-11-24 11:08 ir VLNS 2025-11-12 22:05, kuriuos ankstesnė taisyklių versija praleido.
  3 nauji: RIGA 2026-11-22 00:12 ir 17:26 (siauras trukdis tik 1575 MHz – GPS ir Galileo −7 dB, GLONASS ir BeiDou
  sveiki; gamta taip neveikia, tikėtina vietinė elektronika) ir SWKI 2026-01-20 10:15 (silpnas, tarp dviejų žinomų).
- **0 aliarmų dėl audrų**: per G4 audras aliarmai kilo tik dėl tų pačių trukdytuvų, kuriuos rodo pėdsakų katalogas.
- REDZ 2026-11-23 11:21 (7,5 min visų juostų kritimas) – vienas įvykis „įrangos gedimas“, ne 4 pranešimai su klaidingu trukdymu.

Telefonai (8 GnssLogger įrašai): 5 aliarmai – 4 Pixel 8 L5 trukdžiai pagal AGC (2026-11-27 15:43–15:49 vietos laiku)
ir Pabaigoj_suprasteja 08:37 (L1 AGC ir signalas krito kartu). Einant įrašas (vaikščiojimas) klastojimo nebekelia.

## 9. Ribos ir kiti žingsniai

- Galileo **OSNMA** autentifikacija (kriptografinis patvirtinimas): reikia navigacijos pranešimų (GnssLogger „Nav“ įrašai, OSNMAlib).
- Lėtas laiko klastojimas: stotyse R6 pagauna laiko eigos pakeitimą > 60 m (0,2 µs) per 30 s; dar lėtesniam reikia lyginti su nepriklausomu laiku (PTP / NTP iš FTMC, UTC(LT)).
- GLONASS ir BeiDou palydovų kryptys neskaičiuojamos (GLONASS orbitai reikia skaitinio integravimo), todėl jiems neveikia žemų palydovų atmetimas ir palydovo gedimo patikra.
- Siderinė bazė (R14) veikia analizėje, kai yra ir vakarykštės paros failas; gyvame Sarge jos dar nėra.
- Klastojimas visose juostose vienu metu: R8 nebeveiktų, lieka R2, R3, R6 ir koreliacija.
- Stotims pilnas padėties sprendinys (PVT iš pseudoatstumų) R3 taisyklei – kitas žingsnis (laikrodis jau skaičiuojamas).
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

## 11. Šaltinio identifikavimas (`saltiniai.py`)

Dažnių pėdsakas atsako, **kokiu dažniu** trukdė. Šaltinio identifikavimas prideda, **koks prietaisas**, **ar tas pats** ir **ar juda**. Paleidžiama kartu su `pedsakas.py`.

### Laiko pėdsakas (kaip trukdžio galia kito laike)

Matuojama puolamos juostos kritimo kreivė. Telefone naudojamas AGC kritimas, nes jis tiesiogiai seka trukdžio galią. Įjungimas nustatomas su histereze: įsijungia viršijus ribą, išsijungia nukritus žemiau 60 % ribos.

| Forma | Požymis | Reikšmė |
|---|---|---|
| Stovintis, įjungiamas | staigūs kraštai, plokščia viršūnė | prietaisas stovėjo vietoje, buvo įjungtas ir išjungtas |
| Praeinantis šaltinis | simetriškas kilimas ir kritimas, apvali viršūnė; geriau tinka modelis `A − 10·log10(1 + ((t − t0)/τ)²)` nei stačiakampis | šaltinis pravažiavo; τ = atstumas / greitis, todėl esant 50–90 km/h gaunamas artimiausias atstumas |
| Pakopinis | du pastovūs galios lygiai | persijungė, buvo užstotas ar staiga nutolo |
| Staigus įjungimas, lėtas nykimas (arba atvirkščiai) | vienas kraštas status, kitas lėtas | įjungtas arti ir tolsta (arba artėjo ir buvo išjungtas) |
| Reguliarus ciklas | ≥ 4 impulsai, periodo svyravimas < 25 % | automatinis įrenginys (besisukantis radaras, programuotas trukdytuvas) |
| Pertraukiamas | nereguliarūs impulsai | rankinis valdymas ar judėjimas tarp kliūčių |

Riba: stotys matuoja kas 30 s, telefonas kas 1 s. Trukdytuvo vidinio dažnio skenavimo (mikrosekundės–milisekundės) šiais duomenimis matyti negalima, matomas tik įjungimas ir išjungimas. Stotims dauguma įvykių trunka 1–3 epochas, todėl jų forma dažnai „per trumpa formai“. Toks rezultatas ir pateikiamas, nespėliojama.

### Spektro pėdsakas ir prietaisų tipai

Kiekvienos dažnių grupės kritimas (L5, E5b, L2, G2, B3, E6, B1I, L1, G1 apatinė ir viršutinė pusė) padalijamas iš didžiausio. Gaunama **forma, nepriklausanti nuo atstumo**: tas pats prietaisas arti ir toli duoda tą patį pėdsaką. Pridedamas L1 srities centras (MHz). Telefone pėdsakas sudaromas iš AGC pagal juostas. Įvykiai su panašiu pėdsaku (skirtumas ≤ 0,30) sujungiami į tipą P1, P2 ir t. t.

**Tas pats tipas reiškia tą patį prietaiso modelį, ne būtinai tą patį fizinį prietaisą** (pigūs trukdytuvai gaminami masiškai). Todėl ryšiai pateikiami kaip hipotezės.

### Ryšiai tarp įvykių

| Ryšys | Kaip nustatoma |
|---|---|
| Vienu metu kelios vietos | radijo horizontas `4,12·(√h₁ + √h₂)` km. Automobilis (2 m) ir stoties antena (10 m) mato vienas kitą ~19 km atstumu. Jei stotys toliau, apskaičiuojamas mažiausias aukštis, kuriame turi būti vienas šaltinis. Šimtai metrų ar daugiau reiškia orlaivį arba du šaltinius |
| Galimai judantis šaltinis | tas pats tipas iš eilės skirtingose stotyse, reikalingas greitis 30–130 km/h |
| Vienas tipas, kelios vietos / viena vieta, keli tipai | pagal tipų ir stočių sąsajas |
| Seansas | to paties tipo įvykiai vienoje vietoje su tarpais iki 10 min (telefonas) ar 30 min (stotis) |
| Kartojasi | tas pats tipas toje pačioje vietoje skirtingomis dienomis; paros laikas, savaitės dienos, ar kartojasi tuo pačiu metu ±30 min |
| Du šaltiniai vienu metu? | paveikta L1 ir L5/E5, o tarp jų (L2, E6) sveika |
| Regioninis reiškinys | žr. žemiau |

### Krypties testas (vienai stočiai)

Kiekvienam įvykiui tikrinama, **iš kurios dangaus pusės** krito palydovai (GPS ir Galileo kryptys iš navigacijos failo).

**Trukdytuvo krypties iš vienos stoties C/N0 duomenimis nustatyti negalima.** Trukdys pakelia triukšmo lygį imtuvo įėjime, todėl visų tos juostos palydovų C/N0 krenta vienodai, kad ir kur danguje jie būtų. Duomenys tai patvirtina: L1 trukdžių įvykiuose krito 57–100 % palydovų, išsidėsčiusių 220–316° azimuto lanke. Trukdytuvo vietai reikia kelių stočių (tinklelio paieška, `sargas.py`).

Testas atskiria tris atvejus:

| Rezultatas | Požymis | Reikšmė |
|---|---|---|
| Visomis kryptimis | krito ≥ 60 % palydovų | priežastis pačioje antenoje ar imtuve: radijo energija (trukdys, Saulės pliūpsnis) arba gedimas, sniegas, užstotas telefonas. Kuris iš jų, sprendžia juostų palyginimas |
| Vienas sektorius | kritę palydovai telpa ≤ 100° azimuto lanke, už jo ≥ 2 sveiki | kliūtis ar atspindys **ta kryptimi**: grąžinamas azimutas ir aukštis |
| Keli palydovai | krito 1–2 iš ≥ 6 | palydovo ar jo signalo kelio problema, ne radijo trukdys |

### Regioninis patikrinimas: ar tai Saulė

Kiekvienam stoties įvykiui tikrinamos **visos** stotys, ne tik tos, kuriose įvykis aptiktas: kiek jų tuo pačiu metu (±1 epocha) turėjo ≥ 1,5 dB kritimą bent 2 juostose. Jei paveikta ≥ 3 stotys ir ≥ 60 % visų stočių per ≥ 200 km, tai ne vietinis prietaisas, nes antžeminio trukdytuvo radijo horizontas yra ~19 km. Jei visose paveiktose stotyse Saulė virš horizonto, įvykis perklasifikuojamas į **„Saulės radijo pliūpsnis“** ir prie prietaisų nebepriskiriamas.

### Rezultatai (7 stotys × 9 paros ir 8 telefono įrašai, 57 įvykiai)

- **P1** – platus L1 trukdytuvas (1561–1605 MHz, centras ~1595 MHz): 15 įvykių, SWKI ir RIGA. Prie SWKI 10 įvykių 4 skirtingomis dienomis, visi 10:07–17:45 UTC, naktį nė vieno. Tai **žmogaus veiklos ritmas** (eismas Via Baltica keliu), ne gamtos.
- **2025-11-11 10:03 UTC – Saulės radijo pliūpsnis, ne trukdytuvas.** Iš pradžių DLKS ir LAMA (439 km) buvo klasifikuoti kaip „žemųjų L juostų trukdis“. Regioninis patikrinimas parodė, kad tuo metu kritimą keliose juostose matė **visos 7 stotys iš 7** (iki 622 km), visose Saulė buvo 15–18° virš horizonto, o krito beveik visi palydovai visomis kryptimis. Tai sutampa su **X5.1 klasės Saulės žybsniu** (pikas ~10:04 UTC) ir ESA SMOS užfiksuotu ~30 min 1,4 GHz radijo pliūpsniu.
- **RIGA**: 5 skirtingi pėdsakai, vadinasi, vietą veikia keli skirtingų tipų šaltiniai.
- **Telefonas, 2026-11-27 13:43–13:49 UTC**: vienas L5 tipas (P2), 4 pliūpsniai per 6 min su impulsais kas 6–10 s. Atitinka aviacijos ar radaro įrangą, ne nešiojamą L1 trukdytuvą.

Rezultatai: `analize/pedsaku_baze.csv` (stulpeliai `prietaisas`, `laiko_forma`, `artimiausias_km`, `kryptis`, `kryptis_azimutas` ir kt.), `analize/prietaisu_tipai.csv`. Bandymams: `python pedsakas.py ... --aplankas=KITUR`, kad nebūtų perrašytas pilnas katalogas.
