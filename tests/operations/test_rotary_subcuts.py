from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    Block,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    Patch,
    QuiltDocument,
)
from gracie_blue.operations.rotary_subcuts import (
    analyze_rotary_subcuts,
    format_rotary_subcuts_text,
)
from gracie_blue.storage.export.pattern_pdf import export_pattern_summary_pdf
from gracie_blue.ui.dialogs.yardage import YardageDialog


def _two_fabs() -> dict[str, Fabric]:
    return {
        "a": Fabric(name="Navy", color_hex="#1E3A8A", width_in=42.0),
        "b": Fabric(name="Snow", color_hex="#F8FAFC", width_in=42.0),
        "c": Fabric(name="Gold", color_hex="#D97706", width_in=42.0),
    }


def test_detects_2up_and_magic8_hst() -> None:
    hst_blk = Block(
        name="HST",
        patches=[
            Patch(0, [(0, 0), (1, 0), (0, 1)], color_slot=1),
            Patch(1, [(1, 0), (1, 1), (0, 1)], color_slot=2),
        ],
    )
    cells = {
        f"{c},{r}": CellPlacement(block_key="hst", slot_fabrics={1: "a", 2: "b"})
        for r in range(2)
        for c in range(4)
    }
    doc = QuiltDocument(
        name="HST Study",
        width_in=16.0,
        height_in=8.0,
        seam_allowance_in=0.25,
        fabrics=_two_fabs(),
        blocks={"hst": hst_blk},
        layers=[
            GridLayer(
                id="g",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=4, rows=2, cell_width_in=4.0, cell_height_in=4.0
                ),
                cells=cells,
            )
        ],
    )
    recs = analyze_rotary_subcuts(doc)
    assert len(recs) == 1
    rec = recs[0]
    assert rec.unit_kind == "hst_2up"
    assert rec.yield_count == 8
    assert rec.batches_needed == 4
    assert rec.total_yield == 8
    assert rec.fabric_cuts[0][4] == '4 7/8"'
    assert rec.trim_to_label == '4 1/2" sq.'
    assert "Magic 8" in rec.magic_8_note
    assert '9 3/4"' in rec.magic_8_note


def test_detects_4up_flying_geese_and_hourglass_qst() -> None:
    fg_blk = Block(
        name="FG",
        patches=[
            Patch(0, [(0.0, 1.0), (1.0, 1.0), (0.5, 0.0)], color_slot=1),
            Patch(1, [(0.0, 0.0), (0.5, 0.0), (0.0, 1.0)], color_slot=2),
            Patch(2, [(0.5, 0.0), (1.0, 0.0), (1.0, 1.0)], color_slot=2),
        ],
    )
    hg_blk = Block(
        name="Hourglass",
        patches=[
            Patch(0, [(0, 0), (1, 0), (0.5, 0.5)], color_slot=1),
            Patch(1, [(1, 0), (1, 1), (0.5, 0.5)], color_slot=2),
            Patch(2, [(1, 1), (0, 1), (0.5, 0.5)], color_slot=1),
            Patch(3, [(0, 1), (0, 0), (0.5, 0.5)], color_slot=2),
        ],
    )
    doc = QuiltDocument(
        name="FG and HG",
        width_in=16.0,
        height_in=8.0,
        fabrics=_two_fabs(),
        blocks={"fg": fg_blk, "hg": hg_blk},
        layers=[
            GridLayer(
                id="g_fg",
                name="FG Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=2, rows=2, cell_width_in=4.0, cell_height_in=2.0
                ),
                cells={
                    f"{c},{r}": CellPlacement(block_key="fg", slot_fabrics={1: "a", 2: "b"})
                    for r in range(2)
                    for c in range(2)
                },
            ),
            GridLayer(
                id="g_hg",
                name="HG Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=2, rows=1, cell_width_in=4.0, cell_height_in=4.0
                ),
                cells={
                    f"{c},0": CellPlacement(block_key="hg", slot_fabrics={1: "a", 2: "b"})
                    for c in range(2)
                },
            ),
        ],
    )
    recs = analyze_rotary_subcuts(doc)
    by_kind = {r.unit_kind: r for r in recs}
    assert "flying_geese_4up" in by_kind
    fg = by_kind["flying_geese_4up"]
    assert fg.yield_count == 4
    assert fg.batches_needed == 1
    assert fg.fabric_cuts[0][4] == '5 1/4"'
    assert fg.fabric_cuts[1][4] == '2 7/8"'
    assert fg.trim_to_label == '4 1/2" × 2 1/2"'

    assert "qst_4up" in by_kind
    hg = by_kind["qst_4up"]
    assert hg.yield_count == 2
    assert hg.fabric_cuts[0][4] == '5 1/4"'


def test_detects_rail_fence_strip_set_and_surfaces_in_ui_and_pdf(
    qapp: QApplication, tmp_path: Path
) -> None:
    rf = Block(
        name="Rail Fence",
        patches=[
            Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1 / 3), (0.0, 1 / 3)], color_slot=1),
            Patch(1, [(0.0, 1 / 3), (1.0, 1 / 3), (1.0, 2 / 3), (0.0, 2 / 3)], color_slot=2),
            Patch(2, [(0.0, 2 / 3), (1.0, 2 / 3), (1.0, 1.0), (0.0, 1.0)], color_slot=3),
        ],
    )
    doc = QuiltDocument(
        name="Rail Fence Quilt",
        width_in=12.0,
        height_in=12.0,
        fabrics=_two_fabs(),
        blocks={"rf": rf},
        layers=[
            GridLayer(
                id="g",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=2, rows=2, cell_width_in=6.0, cell_height_in=6.0
                ),
                cells={
                    f"{c},{r}": CellPlacement(
                        block_key="rf", slot_fabrics={1: "a", 2: "b", 3: "c"}
                    )
                    for r in range(2)
                    for c in range(2)
                },
            )
        ],
    )
    recs = analyze_rotary_subcuts(doc)
    assert any(r.unit_kind == "strip_set" for r in recs)
    txt = format_rotary_subcuts_text(recs)
    assert "WOF Strip-Set" in txt

    dlg = YardageDialog(doc)
    try:
        assert dlg.subcut_table.rowCount() >= 1
        assert "Rotary Sub-Cuts (1)" in dlg.tabs.tabText(2)
    finally:
        dlg.close()

    pdf_path = tmp_path / "rf_guide.pdf"
    pages = export_pattern_summary_pdf(doc, pdf_path)
    assert pages >= 2
    assert pdf_path.exists()
