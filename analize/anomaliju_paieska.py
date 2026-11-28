"""Tikrų stočių duomenų analizė TA PAČIA logika, kurią naudoja Sargas.

Paleidimas (iš projekto aplanko):
    python analize/anomaliju_paieska.py duomenys/*.crx
    python analize/anomaliju_paieska.py duomenys/gnss_log_*.txt       # telefono (GnssLogger) įrašai

Ką daro:
  1. Per visą parą kiekvienai stočiai paleidžia aptikimą (be tinklo, be atakų).
  2. Išspausdina visus patvirtintus įvykius -> taip matome netikrų aliarmų skaičių.
  3. Nupiešia SWKI įvykio grafiką pristatymui (analize/swki_ivykis.png).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aptikimas import Stotis  # noqa: E402
from skaitytuvai import skaityti_faila  # noqa: E402


def analizuoti_faila(kelias):
    info, epochos = skaityti_faila(kelias)
    st = Stotis(info["kodas"], info.get("platuma"), info.get("ilguma"), info["intervalas_s"])
    ivykiai, eilute = [], []
    for e in epochos:
        r = st.analizuoti(e)
        eilute.append((e["laikas"], r["rodikliai"].get("juostu_pokytis_db", {})))
        iv = st.patvirtinti(r)
        if iv:
            rod = r["rodikliai"]
            pokyciai = dict(rod.get("juostu_pokytis_db") or {})
            if rod.get("agc_juostos"):
                pokyciai["AGC krito"] = rod["agc_juostos"]
            ivykiai.append((e["laikas"], iv["nauja"], r["taisykles"], pokyciai))
    return info, epochos, ivykiai, eilute


def piesti_swki(epochos, kelias_png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    juostos = {"1": ("L1 / E1 (1575 MHz) – puolama juosta", "#c0392b"),
               "2": ("L2 (1227 MHz)", "#e67e22"),
               "5": ("L5 / E5a (1176 MHz)", "#1f77b4"),
               "7": ("E5b (1207 MHz)", "#17becf")}
    laikai, vid = [], {j: [] for j in juostos}
    for e in epochos:
        if not ("12:30:00" <= e["laikas"][11:19] <= "13:05:00"):
            continue
        laikai.append(e["laikas"][11:16] if e["laikas"][17:19] == "00" else "")
        for j in juostos:
            v = [p["stiprumas"] for p in e["palydovai"] if p["juosta"] == j and p["sistema"] in "GE"]
            vid[j].append(sum(v) / len(v) if v else None)
    fig, ax = plt.subplots(figsize=(10, 4.5), dpi=150)
    x = range(len(laikai))
    for j, (pav, sp) in juostos.items():
        ax.plot(x, vid[j], label=pav, color=sp, lw=2 if j in "15" else 1.3)
    i = next(k for k, e in enumerate([e for e in epochos if "12:30:00" <= e["laikas"][11:19] <= "13:05:00"])
             if e["laikas"][11:19] == "12:48:00")
    ax.axvspan(i - 1, i + 0.5, color="#c0392b", alpha=0.12)
    ax.annotate("L1/E1 krenta ~7 dB,\nL2C, L5 ir E5b nepakinta", xy=(i, 35.3), xytext=(i - 16, 36.6),
                arrowprops=dict(arrowstyle="->", color="#555"), fontsize=9)
    ax.set_xticks([k for k, l in enumerate(laikai) if l and l.endswith(("0", "5"))])
    ax.set_xticklabels([l for l in laikai if l and l.endswith(("0", "5"))])
    ax.set_ylabel("Vidutinis signalo stiprumas, dB-Hz")
    ax.set_xlabel("Laikas (UTC), 2026-11-24")
    ax.set_title("SWKI stotis (Suvalkai, Lenkija): tikra anomalija, atitinkanti trukdymo parašą")
    ax.grid(alpha=0.25)
    ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    fig.savefig(kelias_png)


if __name__ == "__main__":
    viso = 0
    for kelias in sorted(sys.argv[1:]):
        info, epochos, ivykiai, _ = analizuoti_faila(kelias)
        print(f"\n{info['kodas']}: {len(epochos)} epochų, patvirtintų būsenos pokyčių: {len(ivykiai)}")
        for laikas, b, t, p in ivykiai:
            print(f"   {laikas}  -> {b:<26} taisyklės={t} pokyčiai={p}")
        viso += sum(1 for i in ivykiai if i[1] != "normalu")
        if info["kodas"] == "SWKI":
            png = os.path.join(os.path.dirname(os.path.abspath(__file__)), "swki_ivykis.png")
            piesti_swki(epochos, png)
            print("   grafikas:", png)
    print(f"\nIš viso įvykių (be grįžimų į normalią būseną): {viso}")
