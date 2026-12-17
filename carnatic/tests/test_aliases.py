"""ADR-210 — uniform aliases on ragas, compositions, and musicians/composers."""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from carnatic.cli import _fuzzy_match_composition, _fuzzy_match_musician
from carnatic.writer import CarnaticWriter


def _sandbox(tmp_path: Path) -> tuple[Path, Path, Path]:
    musicians = tmp_path / "musicians"
    compositions = tmp_path / "compositions"
    ragas = tmp_path / "ragas"
    for d in (musicians, compositions, ragas):
        d.mkdir()
    (musicians / "_edges.json").write_text("[]\n", encoding="utf-8")
    (musicians / "singer.json").write_text(json.dumps({
        "id": "singer", "label": "Singer", "aliases": [],
        "sources": [], "youtube": [],
    }), encoding="utf-8")
    (ragas / "raga.json").write_text(json.dumps({
        "id": "raga", "name": "Raga", "aliases": [], "sources": [],
    }), encoding="utf-8")
    (compositions / "song.json").write_text(json.dumps({
        "id": "song", "title": "Song", "aliases": [],
        "composer_id": "singer", "raga_id": "raga",
    }), encoding="utf-8")
    return musicians, compositions, ragas


def test_add_alias_appends_and_deduplicates(tmp_path: Path) -> None:
    musicians, compositions, ragas = _sandbox(tmp_path)
    w = CarnaticWriter()

    res = w.add_alias(entity_type="musician", entity_id="singer",
                      alias="Singer Alternate", musicians_path=musicians)
    assert res.ok
    res = w.add_alias(entity_type="musician", entity_id="singer",
                      alias="Singer Alternate", musicians_path=musicians)
    assert res.skipped

    res = w.add_alias(entity_type="raga", entity_id="raga",
                      alias="Ragaa", compositions_path=compositions, ragas_path=ragas)
    assert res.ok
    res = w.add_alias(entity_type="composition", entity_id="song",
                      alias="Song Alternate", compositions_path=compositions)
    assert res.ok

    assert json.loads((musicians / "singer.json").read_text())["aliases"] == ["Singer Alternate"]
    assert json.loads((ragas / "raga.json").read_text())["aliases"] == ["Ragaa"]
    assert json.loads((compositions / "song.json").read_text())["aliases"] == ["Song Alternate"]


def test_fuzzy_match_uses_aliases() -> None:
    class FakeGraph:
        def __init__(self):
            self.musician = {
                "id": "m1", "label": "M One", "aliases": ["M. One", "M1"],
            }
            self.composition = {
                "id": "c1", "title": "Song One", "aliases": ["Song 1"],
            }

        def get_musician(self, query):
            return self.musician if query == "m1" else None

        def get_all_musicians(self):
            return [self.musician]

        def get_composition(self, query):
            return self.composition if query == "c1" else None

        def get_all_compositions(self):
            return [self.composition]

    g = FakeGraph()
    assert _fuzzy_match_musician(g, "M. One")["id"] == "m1"
    assert _fuzzy_match_composition(g, "Song 1")["id"] == "c1"


def test_all_entities_in_graph_have_aliases_list(graph) -> None:
    for label, items in (
        ("musician", graph.get_all_musicians()),
        ("composition", graph.get_all_compositions()),
        ("raga", graph.get_all_ragas()),
    ):
        for item in items:
            assert isinstance(item.get("aliases"), list), (
                f"{label} {item.get('id')} missing aliases[]"
            )
