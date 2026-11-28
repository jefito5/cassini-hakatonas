**Environment-Aware GNSS Security Middleware**

**The problem**
GNSS signals are vulnerable to both environmental disturbances and intentional interference, such as jamming. Buildings, terrain, and other physical obstacles can weaken, obstruct, or reflect satellite signals, producing anomalies that may resemble intentional interference.
Existing detection methods often rely on signal characteristics that alone may be insufficient to reliably distinguish environmental disturbances from jamming. This can lead to false alarms, missed threats, and unreliable navigation measurements.
The main challenge is not only detecting signal disturbances but also understanding their underlying causes. Without sufficient environmental context, navigation systems may unnecessarily reject authentic signals or continue relying on compromised measurements.
This creates a need for a context-aware GNSS security solution capable of distinguishing environmental disturbances from intentional interference and assessing measurement reliability before position calculation.

**About**
Our project aims to develop an intelligent GNSS security system capable of distinguishing natural signal disturbances, such as building-induced reflections (multipath) and signal obstruction, from intentional interference - jamming.
The system would analyze GNSS signal characteristics, multi-frequency measurements, satellite geometry, and the surrounding physical environment. Using statistical analysis, it would assess signal reliability and identify potential causes of various anomalies.
The solution would act as an additional security layer between GNSS receiver measurements and the navigation engine, helping detect and inform users about unreliable measurements before position calculation.
Our key proposed innovation is incorporating physical environmental context into GNSS threat detection to reduce false alarms, improve threat classification, and increase navigation system resilience. 
