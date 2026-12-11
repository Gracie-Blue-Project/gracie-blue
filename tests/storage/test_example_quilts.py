from __future__ import annotations

from pathlib import Path

from gracie_blue.models import BorderLayer, GridLayer
from gracie_blue.operations.yardage import estimate_yardage
from gracie_blue.storage import load_project

EXAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "examples"

EXPECTED_EXAMPLES = ("simple_sampler.gracie",)


def test_only_simple_starter_example_quilt_exists_and_loads() -> None:
    found = sorted(p.name for p in EXAMPLES_DIR.glob("*.gracie"))
    assert found == list(EXPECTED_EXAMPLES)

    path = EXAMPLES_DIR / "simple_sampler.gracie"
    doc = load_project(path)
    assert doc.name == "Simple Sampler Quilt"
    assert doc.width_in == 42.0 and doc.height_in == 42.0
    assert len(doc.layers) == 2
    assert isinstance(doc.layers[0], GridLayer)
    assert isinstance(doc.layers[1], BorderLayer)

    grid = doc.layers[0]
    assert grid.grid_spec.grid_type == "square"
    assert grid.grid_spec.cols == 3 and grid.grid_spec.rows == 3
    assert len(grid.cells) == 9
    assert len(doc.blocks) == 3
    assert set(b.name for b in doc.blocks.values()) == {
        "Four-Patch",
        "Nine-Patch",
        "Sawtooth Star",
    }
    assert len(doc.fabrics) == 4
    assert doc.project_spec.has_content()

    report = estimate_yardage(doc)
    assert len(report.entries) == 4
    assert report.total_recommended_yards > 0.5
    assert report.unassigned_piece_count == 0
