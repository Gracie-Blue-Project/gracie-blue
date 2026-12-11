from __future__ import annotations

from pathlib import Path

import pytest

from gracie_blue.geometry import transform_normalized_point
from gracie_blue.models import (
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
)
from gracie_blue.operations import (
    DocumentHistory,
    copy_grid_cells,
    display_to_inches,
    format_length,
    inches_to_display,
    paste_grid_cells,
    scrappy_randomize_cells,
    symmetric_cell_transforms,
)
from gracie_blue.storage import (
    AutosaveManager,
    RecentFilesStore,
    builtin_starter_blocks,
    load_project,
    save_project,
)


def _sample_grid_doc() -> QuiltDocument:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    hst = blocks["Half-Square Triangle"]
    hst.is_builtin = False
    grid = GridLayer(
        id="grid_1",
        name="Main Grid",
        grid_spec=GridSpec(cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
        cells={
            "0,0": CellPlacement(block_key="hst", rotation_deg=90, slot_fabrics={1: "f1", 2: "f2"}),
            "1,0": CellPlacement(block_key="hst", rotation_deg=0, slot_fabrics={1: "f2", 2: "f3"}),
        },
    )
    return QuiltDocument(
        name="QoL Test",
        width_in=48.0,
        height_in=48.0,
        fabrics={
            "f1": Fabric(name="Navy", color_hex="#1E3A8A"),
            "f2": Fabric(name="Cream", color_hex="#F8F5EE"),
            "f3": Fabric(name="Coral", color_hex="#E06D53"),
            "f4": Fabric(name="Sage", color_hex="#5F8575"),
        },
        blocks={"hst": hst},
        layers=[grid],
    )


def test_document_history_undo_redo_branching_jump_and_cap() -> None:
    doc = _sample_grid_doc()
    history = DocumentHistory(max_steps=4)
    history.reset(doc, active_layer_id="grid_1", label="Initial")
    assert not history.can_undo
    assert not history.can_redo

    doc.name = "Step 1"
    history.push(doc, "Rename 1", active_layer_id="grid_1")
    doc.name = "Step 2"
    history.push(doc, "Rename 2", active_layer_id="grid_1")
    assert history.can_undo
    assert history.undo_label == "Rename 2"

    # Mutating live doc must not corrupt stored snapshots
    doc.name = "Unsaved Mutation"
    prev = history.undo()
    assert prev is not None
    assert prev.document.name == "Step 1"
    assert history.can_redo
    assert history.redo_label == "Rename 2"

    # Pushing a new branch discards the redo branch
    prev.document.name = "Branch B"
    history.push(prev.document, "Branch Edit")
    assert not history.can_redo
    assert history.undo_label == "Branch Edit"

    # Direct jump_to works for History Palette navigation
    jumped = history.jump_to(0)
    assert jumped is not None
    assert jumped.document.name == "QoL Test"

    # Bounded max_steps cap evicts oldest entries
    for idx in range(6):
        doc.name = f"Cap {idx}"
        history.push(doc, f"Edit {idx}")
    assert len(history.entries) == 4
    assert history.entries[-1].document.name == "Cap 5"


def test_display_units_conversions_and_cm_roundtrip(tmp_path: Path) -> None:
    assert inches_to_display(10.0, "in") == pytest.approx(10.0)
    assert inches_to_display(10.0, "mm") == pytest.approx(254.0)
    assert inches_to_display(10.0, "cm") == pytest.approx(25.4)
    assert display_to_inches(254.0, "mm") == pytest.approx(10.0)
    assert display_to_inches(25.4, "cm") == pytest.approx(10.0)

    assert format_length(12.0, "in") == '12.00"'
    assert format_length(12.0, "mm") == "305 mm"
    assert format_length(12.0, "cm") == "30.5 cm"

    doc = _sample_grid_doc()
    doc.display_units = "cm"
    out = tmp_path / "metric_cm.gracie"
    save_project(doc, out)
    loaded = load_project(out)
    assert loaded.display_units == "cm"


def test_four_way_symmetry_math_and_odd_grid_deduplication() -> None:
    # Verify exact dihedral reflection of an asymmetric point (0.2, 0.1) under rot=90
    pt = (0.2, 0.1)
    syms = symmetric_cell_transforms(4, 4, "0,0", rotation_deg=90, flip_h=False, flip_v=False)
    by_key = {k: (r, fh, fv) for k, r, fh, fv in syms}
    assert set(by_key.keys()) == {"0,0", "3,0", "0,3", "3,3"}

    def _xf(cell_key: str) -> tuple[float, float]:
        r, fh, fv = by_key[cell_key]
        return transform_normalized_point(pt, rotation_deg=r, flip_h=fh, flip_v=fv)

    p_tl = _xf("0,0")
    p_tr = _xf("3,0")
    p_bl = _xf("0,3")
    p_br = _xf("3,3")

    assert p_tr == pytest.approx((1.0 - p_tl[0], p_tl[1]))
    assert p_bl == pytest.approx((p_tl[0], 1.0 - p_tl[1]))
    assert p_br == pytest.approx((1.0 - p_tl[0], 1.0 - p_tl[1]))

    # Center cell on a 3x3 odd grid deduplicates cleanly to 1 entry
    center_syms = symmetric_cell_transforms(3, 3, "1,1", rotation_deg=0)
    assert len(center_syms) == 1
    assert center_syms[0][0] == "1,1"


def test_copy_paste_grid_cells_and_scrappy_randomize() -> None:
    doc = _sample_grid_doc()
    grid = doc.get_layer("grid_1")
    assert isinstance(grid, GridLayer)

    clip = copy_grid_cells(grid, ["0,0", "1,0"])
    assert clip is not None
    assert (clip.span_cols, clip.span_rows) == (2, 1)

    pasted = paste_grid_cells(grid, clip, "2,2")
    assert set(pasted) == {"2,2", "3,2"}
    assert grid.cells["2,2"].rotation_deg == 90
    assert grid.cells["3,2"].slot_fabrics == {1: "f2", 2: "f3"}

    # Out-of-bounds cells are skipped safely
    edge_pasted = paste_grid_cells(grid, clip, "3,3")
    assert edge_pasted == ["3,3"]

    # Scrappy randomize assigns distinct slot fabrics within each HST block
    changed = scrappy_randomize_cells(doc, grid, ["f1", "f2", "f3", "f4"], seed=42)
    assert changed == len(grid.cells)
    for cell in grid.cells.values():
        assert cell.slot_fabrics[1] != cell.slot_fabrics[2]
        assert cell.patch_overrides == {}

    # Locked layer is protected
    grid.locked = True
    assert paste_grid_cells(grid, clip, "0,2") == []
    assert scrappy_randomize_cells(doc, grid, ["f1", "f2"], seed=7) == 0


def test_recent_files_store_and_autosave_recovery(tmp_path: Path) -> None:
    store = RecentFilesStore(tmp_path / "recent.json", max_items=2)
    f1 = tmp_path / "a.gracie"
    f2 = tmp_path / "b.gracie"
    f3 = tmp_path / "c.gracie"
    for f in (f1, f2, f3):
        f.write_text("{}", encoding="utf-8")

    store.add(f1)
    store.add(f2)
    store.add(f1)  # Moves f1 to top
    assert store.list_existing() == [f1.resolve(), f2.resolve()]

    store.add(f3)  # Evicts oldest (f2) due to max_items=2
    assert store.list_existing() == [f3.resolve(), f1.resolve()]

    f1.unlink()
    assert store.list_existing() == [f3.resolve()]
    store.clear()
    assert store.list_all() == []

    # AutosaveManager write -> inspect -> load -> clear
    autosave = AutosaveManager(tmp_path / "autosave")
    assert not autosave.has_recovery()
    doc = _sample_grid_doc()
    autosave.write_recovery(doc, source_path=f3)
    assert autosave.has_recovery()
    meta = autosave.recovery_metadata()
    assert meta is not None
    assert meta["quilt_name"] == "QoL Test"

    loaded = autosave.load_recovery()
    assert loaded is not None
    rec_doc, src_path = loaded
    assert rec_doc == doc
    assert src_path == f3.resolve()

    autosave.clear_recovery()
    assert not autosave.has_recovery()
