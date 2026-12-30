from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    CanvasBackgroundSpec,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.operations.sketch_matcher import (
    apply_sketch_fabric_replacements,
    build_sketch_match_plan,
    format_fabric_shopping_list,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.storage.solid_color_cards import (
    builtin_solid_color_cards,
    load_solid_color_card_file,
    rank_closest_fabrics_oklab,
)
from gracie_blue.ui.dialogs.sketch_matcher_dialog import SketchMatcherDialog


def test_builtin_solid_color_cards_and_csv_json_import(tmp_path: Path) -> None:
    cards = builtin_solid_color_cards()
    assert len(cards) >= 120
    codes = {c.code for c in cards}
    assert len(codes) == len(cards)
    for c in cards:
        assert c.color_hex.startswith("#") and len(c.color_hex) == 7

    csv_path = tmp_path / "custom_solids.csv"
    csv_path.write_text(
        "code,name,manufacturer,collection,hex\n"
        "K-001,Kona Snow,Robert Kaufman,Kona Cotton,#F5F4EE\n"
        "K-002,Kona Navy,Robert Kaufman,Kona Cotton,#1E3A5F\n",
        encoding="utf-8",
    )
    loaded_csv = load_solid_color_card_file(csv_path)
    assert len(loaded_csv) == 2
    assert loaded_csv[0].name == "Kona Snow"

    json_path = tmp_path / "custom_solids.json"
    json_path.write_text(
        '[{"code": "B-10", "name": "Bella Cerulean", "hex": "#2B7BBA"}]',
        encoding="utf-8",
    )
    loaded_json = load_solid_color_card_file(json_path)
    assert len(loaded_json) == 1
    assert loaded_json[0].color_hex == "#2B7BBA"


def test_oklab_ranking_match_plan_apply_and_shopping_list() -> None:
    navy = Fabric(name="Deep Navy", color_hex="#1E3A5F", source_library_id=1)
    cream = Fabric(name="Warm Cream", color_hex="#F7F4EC", source_library_id=2)
    red = Fabric(name="Poppy Red", color_hex="#DC2626", source_library_id=3)
    ranked = rank_closest_fabrics_oklab("#1D395D", [red, cream, navy], top_k=3)
    assert ranked[0][0].name == "Deep Navy"
    assert ranked[0][1] < ranked[-1][1]

    doc = QuiltDocument(name="Sketch Quilt", width_in=24.0, height_in=24.0)
    sk_blue = make_sketch_fabric("#1D3B60", "Sketch Blue")
    sk_bg = make_sketch_fabric("#F6F2E8", "Sketch Bg")
    fk_blue = doc.add_fabric(sk_blue)
    fk_bg = doc.add_fabric(sk_bg)
    doc.canvas_background = CanvasBackgroundSpec(
        mode="fabric", color_hex="#F6F2E8", fabric_id=fk_bg, include_in_yardage=True
    )

    repo = LibraryRepository(":memory:")
    try:
        star = next(b for b in repo.list_blocks() if b.name == "Sawtooth Star")
        bk = doc.ensure_library_block(star)
        doc.add_layer(
            GridLayer(
                id="g1",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=2, rows=2, cell_width_in=12.0, cell_height_in=12.0
                ),
                cells={
                    "0,0": CellPlacement(block_key=bk, slot_fabrics={1: fk_blue, 2: fk_bg}),
                    "1,0": CellPlacement(block_key=bk, slot_fabrics={1: fk_blue, 2: fk_bg}),
                },
            )
        )
    finally:
        repo.close()

    # Sufficient stash filter excludes navy (0.01 yd on hand) but keeps cream (5.0 yd on hand)
    stash_plan = build_sketch_match_plan(
        doc,
        library_fabrics=[navy, cream, red],
        stash_yards_by_lib_id={1: 0.01, 2: 5.0},
        include_library=False,
        include_stash=True,
        include_solid_cards=False,
        require_sufficient_stash=True,
    )
    by_key = {r.fabric_key: r for r in stash_plan}
    assert all(f.name != "Deep Navy" for f, _ in by_key[fk_blue].candidates)
    assert by_key[fk_bg].candidates and by_key[fk_bg].candidates[0][0].name == "Warm Cream"

    # Full match plan includes library + solid cards
    full_plan = build_sketch_match_plan(
        doc,
        library_fabrics=[navy, cream, red],
        include_library=True,
        include_stash=True,
        include_solid_cards=True,
    )
    chosen = {r.fabric_key: r.candidates[0][0] for r in full_plan if r.candidates}
    md = format_fabric_shopping_list(full_plan, chosen, quilt_name="Sketch Quilt")
    assert "Fabric Shopping List" in md
    assert "Total Estimated Yardage" in md

    changed = apply_sketch_fabric_replacements(doc, chosen)
    assert changed == 2
    assert not any(is_sketch_fabric(f) for f in doc.fabrics.values())
    assert doc.canvas_background.mode == "fabric"
    assert doc.canvas_background.fabric_id in doc.fabrics


def test_sketch_matcher_dialog_ui_and_screen_fit(qapp: QApplication) -> None:
    doc = QuiltDocument(name="Dialog Sketch", width_in=24.0, height_in=24.0)
    sk = make_sketch_fabric("#EA5F52", "Idea Coral")
    fk = doc.add_fabric(sk)
    repo = LibraryRepository(":memory:")
    try:
        star = next(b for b in repo.list_blocks() if b.name == "Sawtooth Star")
        bk = doc.ensure_library_block(star)
        doc.add_layer(
            GridLayer(
                id="g1",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=1, rows=1, cell_width_in=12.0, cell_height_in=12.0
                ),
                cells={"0,0": CellPlacement(block_key=bk, slot_fabrics={1: fk})},
            )
        )
        dlg = SketchMatcherDialog(doc, library_fabrics=repo.list_fabrics())
        try:
            dlg.show()
            qapp.processEvents()
            assert dlg.table.rowCount() == 1
            assert dlg.width() <= 1240 and dlg.height() <= 690
            dlg.save_to_lib_check.setChecked(True)
            dlg._on_apply()
            assert dlg.replacements_applied == 1
            assert not any(is_sketch_fabric(f) for f in doc.fabrics.values())
        finally:
            dlg.close()
    finally:
        repo.close()
