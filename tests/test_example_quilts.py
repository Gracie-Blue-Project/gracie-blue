from __future__ import annotations

from pathlib import Path

from gracie_blue.models import FPPLayer
from gracie_blue.operations.colorways import apply_colorway
from gracie_blue.operations.yardage import estimate_yardage
from gracie_blue.storage import load_project

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"

EXPECTED_EXAMPLES = (
    "01_indigo_star_sampler.gracie",
    "02_barn_raising_log_cabin.gracie",
    "03_autumn_on_point_stars.gracie",
    "04_modern_drunkards_path.gracie",
    "05_grandmothers_flower_garden.gracie",
    "06_heirloom_wedding_ring.gracie",
    "07_alpine_starburst_medallion.gracie",
)


def test_all_example_quilts_load_and_calculate_yardage() -> None:
    for filename in EXPECTED_EXAMPLES:
        path = EXAMPLES_DIR / filename
        assert path.is_file(), f"Missing example quilt: {path}"
        doc = load_project(path)
        assert doc.name
        assert doc.width_in > 0 and doc.height_in > 0
        assert len(doc.layers) >= 1
        assert len(doc.fabrics) >= 3
        assert doc.project_spec.has_content()

        report = estimate_yardage(doc)
        assert len(report.entries) >= 2
        assert report.total_recommended_yards > 0.5
        assert report.unassigned_piece_count == 0


def test_example_quilt_colorways_and_fpp_border_alignment() -> None:
    # 01 includes two switchable colorways
    star_doc = load_project(EXAMPLES_DIR / "01_indigo_star_sampler.gracie")
    assert len(star_doc.colorways) == 2
    cw_names = [cw.name for cw in star_doc.colorways]
    assert "Indigo & Gold" in cw_names
    assert "Autumn Terracotta" in cw_names
    apply_colorway(star_doc, star_doc.colorways[1].id)
    assert star_doc.active_colorway_id == star_doc.colorways[1].id

    # 07 FPP centerpiece stayed centered at (15.0, 15.0) after adding the 3" outer border
    medallion_doc = load_project(EXAMPLES_DIR / "07_alpine_starburst_medallion.gracie")
    fpp_layers = [lyr for lyr in medallion_doc.layers if isinstance(lyr, FPPLayer)]
    assert len(fpp_layers) == 1
    assert len(fpp_layers[0].sections) == 4
    for sec in fpp_layers[0].sections:
        assert sec.x_in == 15.0
        assert sec.y_in == 15.0
        assert sec.width_in == 24.0
        assert sec.height_in == 24.0
