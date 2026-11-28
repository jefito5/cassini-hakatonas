"""Skydelio serverio testai. Paleidimas iš projekto aplanko:  python -m pytest testai -q"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sargas import vietos_tekstas  # noqa: E402
from skydelis import nauji_irasai, stotys  # noqa: E402


def test_nauji_irasai_tik_pilnos_eilutes(tmp_path):
    f = tmp_path / "ispejimai.jsonl"
    f.write_text(json.dumps({"tipas": "trukdymas"}) + "\n" + '{"tipas": "kla', encoding="utf-8")   # antra dar rašoma
    d = nauji_irasai(str(f), 0)
    assert [i["tipas"] for i in d["irasai"]] == ["trukdymas"] and not d["is_naujo"]
    with open(f, "a", encoding="utf-8") as a:
        a.write('stojimas"}\n')
    d2 = nauji_irasai(str(f), d["kitas"])
    assert [i["tipas"] for i in d2["irasai"]] == ["klastojimas"]


def test_nauji_irasai_failas_pradetas_is_naujo(tmp_path):
    f = tmp_path / "ispejimai.jsonl"
    f.write_text('{"tipas": "a"}\n', encoding="utf-8")
    d = nauji_irasai(str(f), 10_000)                 # demo.py ištrynė ir pradėjo naują failą
    assert d["is_naujo"] and len(d["irasai"]) == 1
    assert nauji_irasai(str(tmp_path / "nera.jsonl"), 5)["is_naujo"]


def test_stotys_su_karaliaucium():
    d = stotys()
    assert d["karaliaucius"]["platuma"] > 54 and any(s["kodas"] == "SWKI" for s in d["stotys"])


def test_vietos_tekstas():
    assert vietos_tekstas({"lat": 54.6, "lon": 20.3, "iki_Karaliauciaus_km": 16}) == "54.6, 20.3 (~16 km nuo Karaliaučiaus)"
    assert vietos_tekstas("per mažai stočių") == "per mažai stočių"
