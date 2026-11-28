# Projekto puslapio tekstas (CASSINI platformai)

Platforma tarptautinė, todėl tekstas angliškai. Lietuviškas trumpinys apačioje.

---

## GNSS Sargas — telling attacks from nature

### The problem
Mobile towers, power grids, banks and national positioning networks such as **LitPOS** take their precise time and position from satellites. 5G needs time accurate to about **1.5 microseconds**. In the Baltic region, GNSS signals are **jammed and spoofed every day**: positions are pulled to a single point in Kaliningrad and clocks are pushed off by up to 5 minutes (RRT monitoring, 2026).

The receivers in these systems **do not recognise an attack and do not tell anyone**. Jamming at least makes the signal disappear. Spoofing replaces it with a lie, so the existing automatic fallback ("switch to the internal clock when the signal is lost") never triggers. On top of that, signals also drop for natural reasons: snow on an antenna, reflections from buildings, equipment faults, solar storms. A system that alarms on every drop gets ignored.

### Our solution
**GNSS Sargas** ("GNSS Guard") sits behind existing receivers, reads their measurements, **separates attacks from natural disturbances** and alerts the security team in their SIEM **only when it is an attack**.

The key idea: *nature can only weaken a signal, and usually on all frequencies alike. Only a human adds energy or makes the signal lie consistently.* Today's attacks target L1/E1, so we compare it with L5/E5a.

- **19 detection rules (R1–R19)** and a **confidence score (0–100)** for every decision:
  - *Attack evidence*: L1 vs L5/E5a mismatch, AGC (automatic gain control) drop per band, L1 band hit in ≥ 2 constellations (1561/1575/1602 MHz), L1 loss of lock while other bands keep tracking, code-minus-carrier jumps.
  - *Spoofing evidence*: suspiciously uniform strong L1 signals, a stationary station "moving" > 30 m, clock jump, signals getting stronger on L1, Android mock location.
  - *Natural explanations that lower the score*: drop on all bands, multipath on some satellites, satellites blocked according to the site's **sky mask**, ionospheric scintillation (ROTI), the same drop at the same sidereal time yesterday, a 1575 MHz drop on GPS only or Galileo only (not radio interference), a moving phone.
- **Per-site sky mask**: weak signals from directions blocked by buildings or terrain are treated as obstruction, not attack.
- **Cause classification**: spoofing / jamming / snow / reflection / equipment fault / satellite fault / space weather (NOAA Kp).
- **Network correlation**: regional attack, **jammer location estimate**, the **point the spoofer drags positions to**.
- **Time to failure**: how long each tower keeps 5G-grade time on its oscillator.
- **Wazuh SIEM integration**: alert levels 3 (log only) to 13 (critical), HMAC-signed telemetry.

### Built and tested on real data
We use **real observations from 7 permanent stations around Kaliningrad** (LitPOS, LatPos, ASG-EUPOS, EUREF; 24 Nov 2026) and a dual-frequency smartphone.

- Running the detector over a full day (~20 000 epochs) gave **no alarms at 6 of the 7 stations**.
- At **Suwałki (SWKI)** it found a **real event**: L1/E1 dropped 6–8 dB for under a minute while L2C, L5/E5a and E5b stayed flat and no other station was affected. That is the signature of a local L1 jammer. A second, weaker event at the same station followed the same pattern. (Without AGC data we call it "consistent with jamming", not proven.)
- Over **9 days at the same 7 stations**: 20 jamming alarms, 17 of them match independent fingerprint catalogue events, and **0 alarms from G4 geomagnetic storms**.
- **Smartphones** (8 GnssLogger recordings in Kaunas, Pixel 8, 1 Hz): 5 alarms. Short **L5-only interference** detected through AGC (−13 to −17 dB) next to KTU on 28 Nov and in another recording on 27 Nov, consistent with aviation equipment at 960–1215 MHz. Walking with the phone no longer triggers false spoofing alarms.
- In the simulated demo scenario all 7 events were classified correctly. The jammer was located **~16 km** from its true position, and the spoofer's target point was found exactly.

### Fingerprinting: who is interfering
Each station tracks many frequencies at once, and GLONASS gives every satellite its own frequency. Together they work as a **coarse spectrum analyser from 1176 to 1606 MHz**. For every event GNSS Sargas builds a **fingerprint**: which frequencies were hit, how wide the interference was, where, when and for how long. From that it names the likely source and explains why.

Over 89 station-days (7 days, up to 44 stations in Lithuania, Latvia, Estonia, Poland and Finland, including two G4 geomagnetic storms) it found:
- **15 wideband L1 jamming events** (mostly 1561–1606 MHz): Suwałki 6 times on 3 different days, Riga 5 times, and also Vilnius, DLKS (Latvia) and KURE (Estonia). A different, narrower device (1561–1575 MHz) showed up at DLKS.
- A **lower-L-band event** at Redzikowo (L5, E5b, B3 hit, L1 clean), the signature of aviation or radar interference.
- **Adjacent-band emissions** above 1606 MHz, 3 times.
- **No false alarms from the G4 storms** and no continuous jamming at any station.

**Ground vs sky.** GPSJam (aircraft ADS-B) shows heavy jamming over the Baltics on the same days, yet ground stations saw only local, short events. Aircraft see distant jammers over the horizon; ground infrastructure is mostly hit by *local* jammers that are invisible from the air. GNSS Sargas covers the ground layer, and together with ADS-B data the picture is complete.

### Use of EU space technologies
- **Galileo** E1, E5a, E5b and E6 signals: the band cross-check is the core rule. Galileo gives the most satellites on L5/E5a.
- **Galileo OSNMA** is the next step: our indicators complement its cryptographic authentication.
- **EUREF / EUPOS** permanent station networks and **LitPOS** (national station network).
- Planned: **Copernicus Urban Atlas** building heights to generate each site's sky mask automatically, and Registrų centras population grids to estimate how many people an affected tower serves.

### Limitations
- We detect **indicators**, not cryptographic proof. Galileo OSNMA is the planned complement.
- Station RINEX files contain no position or clock solution, so those are simulated for stations; a full position solution is not done yet.
- Slow time spoofing and spoofing on all bands at once are hard to catch without an independent time source (PTP/NTP from FTMC, UTC(LT)).
- GLONASS and BeiDou satellite directions are not computed yet; the "same time yesterday" rule runs in offline analysis only.

### Link with the challenges
- **CASSINI #1, Cybersecurity for space-based enablers**: detection, attribution and SIEM alerting for GNSS attacks.
- **RRT Challenge B "LitPOS 2.0"**: 01 spoofing alarm, 02 find the source, 04 time without satellites.
- Measure of success: *time to detect: seconds, not after the damage*. With 1 Hz phone data, an event is confirmed after 3 of 5 seconds; with 30 s station data, after one epoch.

### Team
*(įrašyti vardus ir vaidmenis)*
- … imitators and data
- … detection rules
- … infrastructure (Podman, Wazuh)
- … presentation and testing

### Links
- Code: https://github.com/jefito5/cassini-hakatonas
- Demo video: *(nuoroda)*

---

## Lietuviškas trumpinys

**GNSS Sargas** stovi po esamais palydovinių signalų imtuvais (bokštuose, LitPOS stotyse), atskiria atakas (trukdymą ir klastojimą) nuo natūralių trikdžių (sniego, atspindžių, gedimų, kosminių orų) ir įspėja saugumo komandą per Wazuh SIEM **tik tada, kai tai ataka**. Pagrindinė taisyklė lygina puolamą L1/E1 juostą su Galileo E5a/L5, iš viso 19 taisyklių (R1–R19) ir pasitikėjimo balas 0–100. Ištestuota su tikrais 7 stočių aplink Karaliaučių duomenimis: Suvalkų stotyje rastas tikras įvykis, atitinkantis trukdymo parašą. Sistema nustato trukdytuvo vietą, klastotojo tikslo tašką ir kiek laiko bokštas išlaikys tikslų laiką.
