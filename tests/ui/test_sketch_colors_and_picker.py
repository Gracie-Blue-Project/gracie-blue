"""Tests for Sketch Colors tab, CIELAB Closest-Fabric matcher, and Block/FPP fabric pickers."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.operations import (
    cielab_distance,
    cycle_slot_fabrics,
    extract_quilt_block_variants,
    find_closest_fabrics,
    find_sketch_fabrics_in_document,
    swap_fabric_in_document,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    BlockDesignerDialog,
    BlockEditorTool,
    FabricColorPickerDialog,
    FPPDesignerDialog,
    FPPEditorTool,
    MainWindow,
    MatchClosestFabricsDialog,
    QuiltSketchMatchDialog,
)


def _ensure_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_cielab_distance_and_find_closest_fabrics_filters() -> None:
    fabrics = [
        Fabric(
            name="Kona Indigo",
            color_hex="#2B4C7E",
            manufacturer="Robert Kaufman",
            fabric_type="solid",
            source_library_id=1,
        ),
        Fabric(
            name="Kona Ochre",
            color_hex="#C88A2B",
            manufacturer="Robert Kaufman",
            fabric_type="solid",
            source_library_id=2,
        ),
        Fabric(
            name="Moda Gold Print",
            color_hex="#CC8E30",
            manufacturer="Moda",
            fabric_type="print",
            source_library_id=3,
        ),
        make_sketch_fabric("#C88A2B", "Sketch Ochre"),
    ]
    assert cielab_distance("#2B4C7E", "#2B4C7E") == 0.0
    assert cielab_distance("#C88A2B", "#CC8E30") < cielab_distance("#C88A2B", "#2B4C7E")

    # Closest overall excludes sketch fabrics by default
    matches = find_closest_fabrics("#C88A2B", fabrics, limit=5, stash_ids={3})
    assert all(not is_sketch_fabric(m.fabric) for m in matches)
    assert matches[0].fabric.name == "Kona Ochre"
    assert matches[0].match_label == "Near-Exact"

    # Brand filter
    moda_only = find_closest_fabrics("#C88A2B", fabrics, manufacturer="Moda")
    assert [m.fabric.name for m in moda_only] == ["Moda Gold Print"]

    # Stash-only filter
    stash_only = find_closest_fabrics("#C88A2B", fabrics, stash_ids={3}, stash_only=True)
    assert [m.fabric.name for m in stash_only] == ["Moda Gold Print"]
    assert stash_only[0].in_stash is True

    # Solids-only filter excludes print
    solids = find_closest_fabrics("#CC8E30", fabrics, solids_only=True)
    assert all(m.fabric.fabric_type == "solid" for m in solids)
    assert solids[0].fabric.name == "Kona Ochre"


def test_palette_colors_tab_and_quilt_sketch_matching(tmp_path) -> None:
    _ensure_app()
    repo = LibraryRepository(db_path=tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # Lower dock has Fabrics (0), Colors (1), and Palettes (2) tabs
        assert win.palette.lower_tabs.count() == 3
        assert win.palette.lower_tabs.tabText(0) == "Fabrics"
        assert win.palette.lower_tabs.tabText(1) == "Colors"
        assert win.palette.lower_tabs.tabText(2) == "Palettes"

        # Switching to Colors tab selects a sketch fabric
        win.palette.lower_tabs.setCurrentIndex(1)
        sk = win.palette.selected_fabric()
        assert sk is not None and is_sketch_fabric(sk)

        # Adding a custom sketch color selects it and emits fabric_selected
        custom = win.palette.add_sketch_color("#D97706", "Warm Amber")
        assert win.palette.selected_fabric() == custom
        assert custom.color_hex == "#D97706"

        # Painting a quilt cell with a Sketch Color and batch-matching it via QuiltSketchMatchDialog
        doc = QuiltDocument(name="Sketch Test", width_in=24.0, height_in=24.0)
        blk = repo.list_blocks()[0]
        blk_key = doc.ensure_library_block(blk)
        sk_id = doc.add_fabric(custom)
        layer = GridLayer(
            id="grid-1",
            name="Grid",
            grid_spec=GridSpec(
                grid_type="square",
                cols=2,
                rows=2,
                cell_width_in=12.0,
                cell_height_in=12.0,
            ),
            cells={"0,0": CellPlacement(block_key=blk_key, slot_fabrics={1: sk_id, 2: sk_id})},
        )
        doc.add_layer(layer)

        found = find_sketch_fabrics_in_document(doc)
        assert len(found) == 1
        assert found[0][0] == sk_id

        dlg = QuiltSketchMatchDialog(
            doc=doc,
            library_fabrics=repo.list_fabrics(),
            stash_ids=repo.stash_fabric_ids(),
            parent=win,
        )
        replacements = dlg.chosen_replacements()
        assert sk_id in replacements
        real_fab = replacements[sk_id]
        assert not is_sketch_fabric(real_fab)

        new_key = doc.ensure_library_fabric(real_fab)
        changed = swap_fabric_in_document(doc, sk_id, new_key).changed_count
        assert changed >= 1
        assert find_sketch_fabrics_in_document(doc) == []

        # Eyedropper round-trip selects custom sketch color in Colors tab
        assert win.palette.select_fabric(custom) is True
        assert win.palette.lower_tabs.currentIndex() == 1
    finally:
        win.close()


def test_block_and_fpp_designers_use_shared_fabric_and_color_pickers(tmp_path) -> None:
    _ensure_app()
    repo = LibraryRepository(db_path=tmp_path / "lib.db")
    fabrics = repo.list_fabrics()
    assert len(fabrics) >= 5

    # Shared FabricColorPickerDialog works in both Fabrics and Colors tabs
    picker = FabricColorPickerDialog(fabrics=fabrics, current_color_hex="#C88A2B")
    picker.tabs.setCurrentIndex(1)
    picker._set_sketch_color("#E76F51", "Coral Idea")
    picker._on_accept()
    picked_sketch = picker.selected_fabric()
    assert picked_sketch is not None and is_sketch_fabric(picked_sketch)
    assert picked_sketch.color_hex == "#E76F51"

    # MatchClosestFabricsDialog ranks real library matches
    matcher = MatchClosestFabricsDialog(
        target_color_hex="#E76F51",
        target_label="Coral Idea",
        library_fabrics=fabrics,
    )
    assert matcher.match_list.count() >= 1
    matcher._on_accept()
    matched = matcher.selected_fabric()
    assert matched is not None and not is_sketch_fabric(matched)

    # Block Designer assigns any Library Fabric or Sketch Color to slots live
    bd = BlockDesignerDialog(fabrics=fabrics, stash_ids=set(), dark_mode=True)
    bd.set_tool(BlockEditorTool.PAINT_SLOT)
    assert not bd.btn_pick_slot_fabric.isHidden()
    bd.set_slot_fabric(1, matched)
    assert bd.slot_fabric(1) == matched
    assert matched.name[:12] in bd.btn_pick_slot_fabric.text()
    bd.set_slot_fabric(2, picked_sketch)
    assert bd.slot_fabric(2) == picked_sketch
    bd.close()

    # FPP Designer assigns any Library Fabric (no 120-item cap) or Sketch Color cleanly
    fpp = FPPDesignerDialog(fabrics=fabrics, stash_ids=set(), dark_mode=False)
    fpp.set_tool(FPPEditorTool.PAINT_FABRIC)
    assert not fpp.btn_pick_fpp_fabric.isHidden()
    fpp.set_slot_fabric(1, matched)
    assert fpp.canvas._active_fabric_name == matched.name
    fpp.set_slot_fabric(2, picked_sketch)
    assert fpp.canvas._active_fabric_name == picked_sketch.name
    fpp.close()


def test_place_block_slot_chips_cycle_quilt_variants_and_eyedropper(tmp_path) -> None:
    _ensure_app()
    repo = LibraryRepository(db_path=tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # Select a 2-slot block (Half-Square Triangle)
        assert win.palette.select_block_by_name("Half-Square Triangle")
        win.set_tool(win.canvas.active_tool)
        hst = win.palette.selected_block()
        assert hst is not None and len(hst.color_slots()) == 2

        # Slot chips show exactly 2 visible swatches + Cycle button; Variants hidden on blank quilt
        visible_chips = [b for b in win.tool_options.place_slot_buttons if not b.isHidden()]
        assert len(visible_chips) == 2
        assert not win.tool_options.place_cycle_slots_button.isHidden()
        assert win.tool_options.place_variants_combo.isHidden()

        # Cycle slots swaps Slot 1 <-> Slot 2 cleanly
        before = win._active_place_slot_fabrics(hst)
        cycled_unit = cycle_slot_fabrics(before, hst.color_slots())
        assert cycled_unit[1] == before[2] and cycled_unit[2] == before[1]

        # Place cell (0,0) with original recipe, then Cycle and place cell (1,0)
        layer = win.document.layers[0]
        assert isinstance(layer, GridLayer)
        win._place_or_rotate_cell("0,0")
        win._on_cycle_place_block_slots()
        after = win._active_place_slot_fabrics(hst)
        assert after[1] == before[2] and after[2] == before[1]
        win._place_or_rotate_cell("1,0")

        # Auto-detected Quilt Variants now shows 2 distinct colorings without duplicating blocks!
        variants = extract_quilt_block_variants(win.document, hst.name)
        assert len(variants) == 2
        assert not win.tool_options.place_variants_combo.isHidden()
        # Combo has header item + 2 variants = 3 items
        assert win.tool_options.place_variants_combo.count() == 3

        # Selecting variant 1 loads its exact slot fabrics for stamping
        win.tool_options.place_variants_combo.setCurrentIndex(1)
        loaded = win._active_place_slot_fabrics(hst)
        assert loaded[1].name == variants[0].slot_fabrics[1].name
        assert loaded[2].name == variants[0].slot_fabrics[2].name

        # Full-block Eyedropper sampling loads a placed cell's exact slot coloring
        cell_0_0 = layer.cells["0,0"]
        win._on_eyedropper_block_coloring_sampled(cell_0_0.block_key, dict(cell_0_0.slot_fabrics))
        sampled = win._active_place_slot_fabrics(hst)
        assert sampled[1].name == win.document.fabrics[cell_0_0.slot_fabrics[1]].name
        assert sampled[2].name == win.document.fabrics[cell_0_0.slot_fabrics[2]].name

        # Fabric-only grid hides slot chips, Cycle button, and Variants dropdown
        win.tool_options.set_fabric_grid_mode(True, "hexagon")
        assert win.tool_options.place_colors_label.isHidden()
        assert win.tool_options.place_cycle_slots_button.isHidden()
        assert win.tool_options.place_variants_combo.isHidden()

        # Top toolbar combo popups are height-bounded and scrollable (never overflow monitor)
        from gracie_blue.ui.theme import build_studio_stylesheet

        assert "combobox-popup: 0;" in build_studio_stylesheet("light")
        assert "combobox-popup: 0;" in build_studio_stylesheet("dark")
        for combo in (
            win.tool_options.place_block_combo,
            win.tool_options.place_fabric_combo,
            win.tool_options.recolor_fabric_combo,
            win.tool_options.place_variants_combo,
        ):
            max_px, max_items = combo._compute_popup_bounds()  # type: ignore[attr-defined]
            assert 200 <= max_px <= 1200
            assert 6 <= max_items <= 18
    finally:
        win._is_modified = False
        win.close()


def test_border_creation_and_properties_support_sketch_colors(tmp_path: Path) -> None:
    _ensure_app()
    from gracie_blue.ui.dialogs import AddBorderDialog

    repo = LibraryRepository(tmp_path / "border_colors.db")
    win = MainWindow(library_repo=repo)
    try:
        sketch_edge = make_sketch_fabric("#245A73", "Sketch: Ocean Teal")
        sketch_corner = make_sketch_fabric("#D9A441", "Sketch: Marigold")

        # 1. FabricColorPickerDialog honors initial_tab="colors"
        picker = FabricColorPickerDialog(
            fabrics=repo.list_fabrics(),
            initial_tab="colors",
            parent=win,
        )
        assert picker.tabs.currentIndex() == 1
        picker.close()

        # 2. AddBorderDialog accepts sketch colors for edges & cornerstones
        dlg = AddBorderDialog(
            fabrics=win.palette.all_fabrics(),
            blocks=repo.list_blocks(),
            initial_primary_fabric=sketch_edge,
            parent=win,
        )
        # Solid non-cornerstone disables secondary combo AND secondary Color button
        assert not dlg.secondary_fabric_combo.isEnabled()
        assert not dlg.secondary_color_btn.isEnabled()

        # Switch to Cornerstone mode -> enables secondary combo & Color button
        cs_idx = dlg.corner_style_combo.findData("cornerstone")
        assert cs_idx >= 0
        dlg.corner_style_combo.setCurrentIndex(cs_idx)
        assert dlg.secondary_fabric_combo.isEnabled()
        assert dlg.secondary_color_btn.isEnabled()

        dlg.set_secondary_fabric(sketch_corner)
        cfg = dlg.build_config()
        assert cfg["primary_fabric"] == sketch_edge
        assert cfg["secondary_fabric"] == sketch_corner
        assert is_sketch_fabric(cfg["primary_fabric"])  # type: ignore[arg-type]
        assert is_sketch_fabric(cfg["secondary_fabric"])  # type: ignore[arg-type]
        dlg.close()

        # 3. Adding the border stores the sketch colors in the quilt document
        border = win.add_border_layer(
            name=str(cfg["name"]),
            widths_in=cfg["widths_in"],  # type: ignore[arg-type]
            corner_style=cfg["corner_style"],  # type: ignore[arg-type]
            fill_mode=cfg["fill_mode"],  # type: ignore[arg-type]
            primary_fabric=cfg["primary_fabric"],  # type: ignore[arg-type]
            secondary_fabric=cfg["secondary_fabric"],  # type: ignore[arg-type]
            auto_expand_canvas=bool(cfg["auto_expand_canvas"]),
        )
        edge_fid = border.border_spec.edge_fabrics["top"]
        corner_fid = border.border_spec.cornerstone_fabrics["top_left"]
        assert win.document.fabrics[edge_fid].color_hex == "#245A73"
        assert is_sketch_fabric(win.document.fabrics[edge_fid])
        assert win.document.fabrics[corner_fid].color_hex == "#D9A441"
        assert is_sketch_fabric(win.document.fabrics[corner_fid])

        # 4. PropertiesPanel accurately displays the sketch colors & allows updating them
        props = win.properties_panel
        props.set_layer(border, document=win.document)
        assert props.border_edge_fabric_combo.currentText() == "Sketch: Ocean Teal"
        assert props.border_secondary_fabric_combo.currentText() == "Sketch: Marigold"
        assert props.border_edge_color_btn.isEnabled()
        assert props.border_secondary_color_btn.isEnabled()

        # Applying a new sketch color updates the border live
        sketch_plum = make_sketch_fabric("#6B3869", "Sketch: Plum")
        win.apply_border_fabric(border.id, "edge", sketch_plum)
        new_edge_fid = border.border_spec.edge_fabrics["top"]
        assert win.document.fabrics[new_edge_fid].color_hex == "#6B3869"
        assert is_sketch_fabric(win.document.fabrics[new_edge_fid])
    finally:
        win._is_modified = False
        win.close()
        repo.close()
