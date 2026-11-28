**Environment-Aware GNSS Security Middleware**

**The problem**
GNSS signals are vulnerable to both environmental disturbances and intentional interference, such as jamming. Buildings, terrain, and other physical obstacles can weaken, obstruct, or reflect satellite signals, producing anomalies that may resemble intentional interference.
Existing detection methods often rely on signal characteristics that alone may be insufficient to reliably distinguish environmental disturbances from jamming. This can lead to false alarms, missed threats, and unreliable navigation measurements.
The main challenge is not only detecting signal disturbances but also understanding their underlying causes. Without sufficient environmental context, navigation systems may unnecessarily reject authentic signals or continue relying on compromised measurements.
This creates a need for a context-aware GNSS security solution capable of distinguishing environmental disturbances from intentional interference and assessing measurement reliability before position calculation.

**About**
Our project develops a GNSS security monitoring system that distinguishes natural signal disturbances, such as building-induced reflections (multipath), obstruction and equipment faults, from intentional interference: jamming and spoofing.
The system analyses GNSS measurements from each monitored site: signal strength per satellite and frequency band, receiver gain (AGC), satellite geometry (azimuth and elevation), position and clock. Statistical rules and an explainable scoring engine assess how reliable the signal is and identify the most likely cause of each anomaly. Context from nearby sites and open European reference stations (EUREF) shows whether an event is local or wide-area.
The system works as an additional security layer on top of existing receivers: natural disturbances are logged without an alarm, while likely attacks are sent to the security team's SIEM (Wazuh) with the reasons, the affected sites and the suspected source area.
Our key proposed innovation is incorporating the physical environment of each site into GNSS threat detection. A per-site sky mask describes where buildings and terrain block the sky, so weak signals from those directions are recognised as obstruction rather than attack. This reduces false alarms and improves threat classification. In the next step, the sky mask can be derived automatically from Copernicus Urban Atlas building height data.

**How it works**
```
Station RINEX files (EUREF / LatPos / ASG-EUPOS / LitPOS) ─┐
Phone GnssLogger log or live stream (adb)                  ─┼─> imitatorius.py (one per site, HMAC-signed JSON)
                                                            ▼
                                     TCP 7000 ──> sargas.py
                                     1. detection rules R1–R19 + confidence score
                                     2. cause: spoofing / jamming / obstruction (sky mask) / multipath / snow / equipment / space weather
                                     3. network correlation: regional attack, jammer location, spoofer target point
                                     4. time until a tower loses 5G-grade timing (oscillator holdover)
                                                            ▼
                                     ispejimai.jsonl ──> Wazuh agent ──> Wazuh manager ──> dashboard
```
Key principle: *nature can only weaken a signal, usually on all frequencies alike; only a human adds energy on specific frequencies or makes the signal lie consistently.* Today's attacks target L1/E1, so we compare it with L5/E5a.

**Interference fingerprint (`pedsakas.py`).** Each station tracks many frequencies (GPS, Galileo, BeiDou, and GLONASS with a separate frequency per satellite). Together they act as a coarse spectrum analyser from 1176 to 1606 MHz. For each event we record which frequencies were hit, the bandwidth, location, timing and recurrence, then name the likely source and explain why.

**Results on real data** (89 station-days, up to 44 stations in LT, LV, EE, PL, FI, including two G4 geomagnetic storms):
- 15 wideband L1 jamming events (1561–1606 MHz): Suwałki 6×, Riga 5×, Vilnius 2×, DLKS, KURE. One narrower device (1561–1575 MHz).
- A lower-L-band (aviation/radar-like) event at Redzikowo, and 3 adjacent-band events above 1606 MHz.
- 0 false alarms during G4 storms; no continuous jamming at any ground station.
- Ground vs sky: GPSJam (aircraft) shows regional jamming, while ground stations mostly see short *local* jammers.

**Quick start** (Python 3.12)
```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python atsisiusti.py --rinkinys visi                     # station data -> duomenys/
python demo.py --greitis 0.25                            # full chain demo + detection-time report
python demo.py --greitis 0.25 --skydelis                 # same + web dashboard at http://127.0.0.1:8080
                                                         # (duomenys/*gnss_log*.txt phone logs are added automatically)
python analize/anomaliju_paieska.py duomenys/*.txt       # offline analysis of phone (GnssLogger) logs
python pedsakas.py duomenys/*.crx* --grafikas            # fingerprint catalogue -> analize/
python -m pytest testai -q
```
Wazuh: load `wazuh/local_rules.xml` into the manager, add `wazuh/agento_konfiguracija.xml` to the agent (levels: 3 log, 5 space weather, 10 jamming, 12 regional / forged telemetry, 13 spoofing).

**Repository layout**

| File | Purpose |
|---|---|
| `skaitytuvai.py` | RINEX and GnssLogger readers -> uniform epochs (incl. satellite azimuth/elevation) |
| `aptikimas.py` | per-site rules R1–R19, confidence score (0–100) and cause classification |
| `orbitos.py` | satellite azimuth/elevation/range from broadcast ephemeris (GPS, Galileo) |
| `analize/stociu_taisykles.py` | all rules on station and phone files offline: what would be sent to Wazuh |
| `dangaus_kauke.py`, `konfig/dangaus_kaukes.json` | per-site sky mask (buildings / terrain) |
| `sargas.py` | TCP server, correlation, source location, Wazuh alerts |
| `imitatorius.py` | site imitator: replays real data, injects simulated attacks and natural disturbances |
| `pedsakas.py` | interference fingerprint and event catalogue |
| `saltiniai.py` | source identification: time shape (stationary / passing / duty cycle), device types, sky-direction test, solar radio burst detection, moving or airborne source, several sources at one site |
| `demo.py` | full demo with detection-time report |
| `skydelis.py`, `skydelis/index.html` | web dashboard: live map, alert feed, per-event explanation, event catalogue (stdlib only) |
| `atsisiusti.py` | EUREF data download |
| `bendra.py` | distances, frequency bands, HMAC signatures |
| `wazuh/` | Wazuh rules and agent config |
| `dokumentai/` | specification (LT), project page text, detailed README (LT) |
| `analize/` | real-data analysis, charts, fingerprint catalogue |

**Phone logs (GnssLogger `.txt`).** Every tool accepts them: `imitatorius.py`, `pedsakas.py`, `analize/anomaliju_paieska.py`, `demo.py`. A phone reports every second and its per-satellite signal strength jumps by several dB (hand, body, weak antenna), so detection uses a phone profile (`TELEFONO_PROFILIS` in `aptikimas.py`): 1 min baseline, median per band, AGC judged per band (interference often hits only L5 or only L1), an event is confirmed when seen in 3 of the last 5 seconds and cleared after 10 quiet seconds, and a stronger L1 alone is not treated as spoofing. Keep the phone still: the site is assumed to be stationary. Enable "Raw" measurements in GnssLogger settings; a dual-frequency phone (L1 + L5, e.g. Pixel) gives far better results.

**Honest limits.** Attacks in the demo are simulated (no radio transmission); signal strengths are real. Station position/clock fields are simulated because RINEX has no PVT solution. Device type is a probabilistic, physics-based label: without AGC or I/Q recordings it cannot be proven. Slow time spoofing and spoofing on all bands at once remain hard; Galileo OSNMA is the next step.
