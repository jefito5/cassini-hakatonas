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
