"""GNSS Sargo valdymo skydelis naršyklėje.

Paleidimas (iš projekto aplanko):
    python skydelis.py                       # http://127.0.0.1:8080
    python skydelis.py --atidaryti           # iškart atidaro naršyklę
    python demo.py --skydelis                # demonstracija kartu su skydeliu

Ką rodo:
  - žemėlapį: stotys ir telefonai, nuspalvinti pagal būseną, tikėtina trukdžio šaltinio vieta,
    taškas, į kurį klastotojas "tempia" padėtis;
  - įvykių srautą gyvai (skaito Sargo ispejimai.jsonl, kurį pildo sargas.py);
  - pasirinkto įvykio paaiškinimą: kurios juostos ir sistemos krito, kurios taisyklės suveikė,
    pasitikėjimo balas;
  - pėdsakų katalogą (analize/pedsaku_baze.csv) ir visų taisyklių analizės rezultatus.

Naudojama tik Python standartinė biblioteka. Žemėlapio pagrindas (OpenStreetMap) kraunamas iš interneto;
be interneto skydelis veikia, tik vietoj žemėlapio rodomas paprastas stočių išdėstymas.
Serveris klausosi tik 127.0.0.1 – iš kitų kompiuterių jis nepasiekiamas.
"""
import argparse
import csv
import json
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SAKNIS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SAKNIS)

from bendra import KARALIAUCIUS, skaityti_stotis  # noqa: E402

PUSLAPIS = os.path.join(SAKNIS, "skydelis", "index.html")
KATALOGAI = {
    "pedsakai": os.path.join(SAKNIS, "analize", "pedsaku_baze.csv"),
    "taisykles": os.path.join(SAKNIS, "analize", "taisykles_rezultatai.csv"),
    "telefonai": os.path.join(SAKNIS, "analize", "taisykles_telefonai.csv"),
}


def nauji_irasai(kelias, nuo):
    """Įspėjimai nuo baito `nuo`. Grąžina tik pilnas eilutes (paskutinė gali būti dar rašoma).
    Jei failas sutrumpėjo (demo.py jį ištrina pradžioje), pradedame iš naujo."""
    if not os.path.exists(kelias):
        return {"irasai": [], "kitas": 0, "is_naujo": nuo > 0}
    dydis = os.path.getsize(kelias)
    is_naujo = nuo > dydis
    if is_naujo:
        nuo = 0
    with open(kelias, "rb") as f:
        f.seek(nuo)
        duomenys = f.read()
    pabaiga = duomenys.rfind(b"\n") + 1
    irasai = []
    for eil in duomenys[:pabaiga].decode("utf-8", errors="replace").splitlines():
        eil = eil.strip()
        if not eil:
            continue
        try:
            irasai.append(json.loads(eil))
        except json.JSONDecodeError:
            continue
    return {"irasai": irasai, "kitas": nuo + pabaiga, "is_naujo": is_naujo}


def skaityti_csv(kelias):
    if not os.path.exists(kelias):
        return None
    with open(kelias, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def stotys():
    s = skaityti_stotis(os.path.join(SAKNIS, "konfig", "stotys.csv"))
    return {"stotys": [{"kodas": k, "platuma": v["platuma"], "ilguma": v["ilguma"], "salis": v.get("salis"),
                        "grupe": v.get("grupe"), "imtuvas": v.get("imtuvas"),
                        "atstumas_km": v.get("atstumas_iki_Karaliauciaus_km")} for k, v in s.items()],
            "karaliaucius": {"platuma": KARALIAUCIUS[0], "ilguma": KARALIAUCIUS[1]}}


class Tvarkykle(BaseHTTPRequestHandler):
    ispejimai = "ispejimai.jsonl"

    def _siusti(self, kodas, turinys, tipas):
        self.send_response(kodas)
        self.send_header("Content-Type", tipas)
        self.send_header("Content-Length", str(len(turinys)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(turinys)

    def _json(self, duomenys, kodas=200):
        self._siusti(kodas, json.dumps(duomenys, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                with open(PUSLAPIS, "rb") as f:
                    self._siusti(200, f.read(), "text/html; charset=utf-8")
            elif u.path == "/api/stotys":
                self._json(stotys())
            elif u.path == "/api/ispejimai":
                nuo = int(q.get("nuo", ["0"])[0] or 0)
                self._json(nauji_irasai(self.ispejimai, max(0, nuo)))
            elif u.path == "/api/busena":
                kelias = os.path.splitext(self.ispejimai)[0] + "_busena.json"
                if os.path.exists(kelias):
                    with open(kelias, "rb") as f:
                        self._siusti(200, f.read(), "application/json; charset=utf-8")
                else:
                    self._json({"stotys": {}})
            elif u.path == "/api/katalogas":
                self._json({k: skaityti_csv(v) for k, v in KATALOGAI.items()})
            else:
                self._json({"klaida": "nerasta"}, 404)
        except (OSError, ValueError) as klaida:
            self._json({"klaida": str(klaida)}, 500)

    def log_message(self, *args):          # užklausų nespausdiname – konsolėje lieka tik Sargo įspėjimai
        pass


def main():
    a = argparse.ArgumentParser(description="GNSS Sargo skydelis naršyklėje")
    a.add_argument("--prievadas", type=int, default=8080)
    a.add_argument("--ispejimai", default="ispejimai.jsonl", help="Sargo įspėjimų failas")
    a.add_argument("--atidaryti", action="store_true", help="atidaryti naršyklę")
    arg = a.parse_args()
    Tvarkykle.ispejimai = os.path.abspath(arg.ispejimai)
    serveris = ThreadingHTTPServer(("127.0.0.1", arg.prievadas), Tvarkykle)
    adresas = f"http://127.0.0.1:{arg.prievadas}"
    print(f"Skydelis: {adresas}   (sustabdyti – Ctrl+C)", flush=True)
    if arg.atidaryti:
        webbrowser.open(adresas)
    try:
        serveris.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveris.server_close()


if __name__ == "__main__":
    main()
