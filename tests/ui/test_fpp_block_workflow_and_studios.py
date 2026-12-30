from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGraphicsSimpleTextItem, QMenu

from gracie_blue.geometry import (
    FPPDesignerState,
    block_from_fpp_pattern,
    build_border_pieces,
    next_section_label,
    section_index_to_label,
    section_label_sort_key,
)
from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    FPPLayer,
    FPPPattern,
    FPPPiece,
    FPPSection,
    GridLayer,
    GridSpec,
    RectBounds,
)
from gracie_blue.storage import (
    LibraryRepository,
    SwatchStore,
    export_tiled_pdf,
    import_fpp_pack,
    load_project,
    save_project,
)
from gracie_blue.ui import (
    CanvasTool,
    FPPDesignerDialog,
    FPPEditorTool,
    MainWindow,
)
from gracie_blue.ui.dialogs import ExportPdfDialog
from gracie_blue.ui.fpp_designer import section_accent_hex


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    repo = LibraryRepository(tmp_path / "library.db")
    swatch_store = SwatchStore(tmp_path / "swatches")
    win = MainWindow(library_repo=repo, swatch_store=swatch_store)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


# ======================================================================
# 1. Unlimited FPP Designer Sections (A..Z, AA..AB..)
# ======================================================================


def test_fpp_section_label_helpers_and_deterministic_colors() -> None:
    assert section_index_to_label(0) == "A"
    assert section_index_to_label(25) == "Z"
    assert section_index_to_label(26) == "AA"
    assert section_index_to_label(27) == "AB"

    assert next_section_label(["A", "B", "C", "D", "E", "F"]) == "G"
    all_single = [section_index_to_label(i) for i in range(26)]
    assert next_section_label(all_single) == "AA"

    unsorted = ["AA", "B", "Z", "A", "G"]
    assert sorted(unsorted, key=section_label_sort_key) == ["A", "B", "G", "Z", "AA"]

    assert section_accent_hex("A") == "#2563EB"
    assert section_accent_hex("AA") == section_accent_hex("AA")


def test_fpp_designer_supports_unlimited_sections_and_many_section_patterns(
    qapp: QApplication,
) -> None:
    dlg = FPPDesignerDialog()
    dlg.show()
    # Initially has A-F
    assert [dlg.section_combo.itemData(i) for i in range(dlg.section_combo.count())] == [
        "A",
        "B",
        "C",
        "D",
        "E",
        "F",
    ]

    # Add sections past F, past Z, into AA..AB
    added_labels: list[str] = []
    for _ in range(22):
        added_labels.append(dlg.add_section(switch_tool=True))
    assert "G" in added_labels
    assert "Z" in added_labels
    assert "AA" in added_labels
    assert "AB" in added_labels
    assert dlg.section_combo.count() == 28
    assert dlg.quick_section_combo.isVisible() is True

    # Split canvas and assign a piece to section AA, then build pattern
    assert dlg._state.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    assert len(dlg._state.pieces) == 2
    dlg._state.assign_section(dlg._state.pieces[1].piece_id, "AA")
    pat = dlg.build_pattern()
    assert pat.section_labels == ["A", "AA"]
    dlg.close()

    # Opening a 12-section pattern immediately exposes A..L in section_combo
    sections = [
        FPPSection(
            id=f"s_{i}",
            label=section_index_to_label(i),
            pieces=[
                FPPPiece(piece_number=1, points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
            ],
        )
        for i in range(12)
    ]
    many_pat = FPPPattern(name="12-Section Mosaic", sections=sections)
    dlg2 = FPPDesignerDialog(initial_pattern=many_pat)
    dlg2.show()
    combo_labels = [dlg2.section_combo.itemData(i) for i in range(dlg2.section_combo.count())]
    assert combo_labels == [section_index_to_label(i) for i in range(12)]
    dlg2.set_tool(FPPEditorTool.ASSIGN_SECTION)
    assert dlg2.quick_section_combo.isVisible() is True
    dlg2.close()


# ======================================================================
# 2. FPP Library Management (Duplicate, Save As New, Rename, Export)
# ======================================================================


def test_fpp_library_duplicate_rename_save_as_new_and_single_export(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    initial_count = window.palette.fpp_list.count()
    starter = window._library_repo.list_fpp_patterns()[0]

    # Duplicate builtin starter -> editable custom copy
    copy_pat = window.duplicate_fpp_pattern(starter)
    assert copy_pat is not None
    assert copy_pat.is_builtin is False
    assert copy_pat.source_library_id is not None
    assert copy_pat.name == f"{starter.name} Copy"
    assert window.palette.fpp_list.count() == initial_count + 1

    # Save As New inside FPPDesignerDialog preserves original and creates a third entry
    dlg = FPPDesignerDialog(initial_pattern=copy_pat, parent=window)
    dlg.show()
    assert dlg.save_as_new_btn.isVisible() is True
    assert dlg.save_as_new_btn.isEnabled() is True
    dlg.name_edit.setText("Modified Copy Variant")
    dlg._on_save_as_new()
    assert dlg.save_as_new is True
    saved_new = window._save_fpp_pattern_to_library(
        dlg.build_pattern(),
        existing_id=None if dlg.save_as_new else dlg.editing_library_id,
    )
    window._refresh_palette()
    assert saved_new.source_library_id != copy_pat.source_library_id
    assert window._library_repo.get_fpp_pattern(copy_pat.source_library_id) is not None
    assert window.palette.fpp_list.count() == initial_count + 2

    # Rename custom pattern
    renamed = window.rename_fpp_pattern(copy_pat, "Renamed Star Copy")
    assert renamed is not None
    assert renamed.name == "Renamed Star Copy"
    assert window._library_repo.get_fpp_pattern_by_name("Renamed Star Copy") is not None

    # Context menu includes all management & block-placement actions
    menu: QMenu = window.palette.build_fpp_context_menu(renamed)
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert any("Place / Select as Block" in t for t in texts)
    assert any("Duplicate FPP Pattern" in t for t in texts)
    assert any("Rename Custom FPP Pattern" in t for t in texts)
    assert any("Export FPP Pattern (.graciefpp)" in t for t in texts)
    assert any("Delete Custom FPP Pattern" in t for t in texts)

    # Export single .graciefpp pack
    pack_path = tmp_path / "single.graciefpp"
    from gracie_blue.storage import export_fpp_pack

    export_fpp_pack([renamed], pack_path)
    loaded = import_fpp_pack(pack_path)
    assert len(loaded) == 1
    assert loaded[0].name == "Renamed Star Copy"


# ======================================================================
# 3. Place FPP Patterns Like Blocks Everywhere
# ======================================================================


def test_place_fpp_pattern_in_grid_modular_freeform_and_pieced_border(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    pat = window._library_repo.list_fpp_patterns()[0]
    window.palette.upper_tabs.setCurrentIndex(1)
    assert window.palette.select_fpp_pattern_by_name(pat.name)

    active_blk = window.palette.active_placeable_block()
    assert active_blk is not None
    assert active_blk.is_fpp is True
    assert active_blk.name == pat.name

    # 3a. Grid cell placement, rotate/flip, copy/paste, and FPP numbering on canvas
    grid_layer = window.canvas.active_grid_layer()
    assert isinstance(grid_layer, GridLayer)
    window._place_or_rotate_cell("0,0")
    assert "0,0" in grid_layer.cells
    placed_block = window._document.blocks[grid_layer.cells["0,0"].block_key]
    assert placed_block.is_fpp is True

    # Canvas renders FPP labels (e.g. A1) for block-placed FPP patterns
    text_items = [
        it for it in window.canvas.scene().items() if isinstance(it, QGraphicsSimpleTextItem)
    ]
    assert any(it.text().startswith("A") for it in text_items)

    # Toggle FPP numbers hides/restores labels
    window.action_toggle_fpp_numbers.setChecked(False)
    text_items_hidden = [
        it
        for it in window.canvas.scene().items()
        if isinstance(it, QGraphicsSimpleTextItem) and it.text().startswith("A")
    ]
    assert len(text_items_hidden) == 0
    window.action_toggle_fpp_numbers.setChecked(True)

    # Rotate & Flip cell + Copy/Paste cell
    window._rotate_cell("0,0")
    assert grid_layer.cells["0,0"].rotation_deg == 90
    window._flip_cell("0,0", vertical=False)
    assert grid_layer.cells["0,0"].flip_h is True
    window.canvas.set_selected_cells(["0,0"])
    assert window.copy_selected_cells() is True
    pasted = window.paste_cells("1,0")
    assert "1,0" in pasted
    assert window._document.blocks[grid_layer.cells["1,0"].block_key].is_fpp is True

    # 3b. Modular Grid placement
    mod_layer = GridLayer(
        id="mod_fpp",
        name="Modular FPP",
        grid_spec=GridSpec(
            grid_type="modular",
            cols=1,
            rows=1,
            cell_width_in=window._document.width_in,
            cell_height_in=window._document.height_in,
        ),
    )
    window._document.add_layer(mod_layer)
    window.select_active_layer("mod_fpp")
    mod_fb = window.place_modular_block(18.0, 18.0, width_in=10.0, height_in=10.0)
    assert mod_fb is not None
    assert window._document.blocks[mod_fb.block_key].is_fpp is True

    # 3c. Freeform FloatingBlock placement
    ff_layer = window.add_freeform_layer("Freeform FPP")
    window.select_active_layer(ff_layer.id)
    ff_fb = window.place_floating_block(24.0, 24.0, size_in=8.0, rotation_deg=45.0)
    assert ff_fb is not None
    assert window._document.blocks[ff_fb.block_key].is_fpp is True

    # 3d. Pieced Border placement
    fpp_blk = block_from_fpp_pattern(pat)
    b_key = window._ensure_document_block_key(fpp_blk)
    border_layer = BorderLayer(
        id="border_fpp",
        name="FPP Border",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(0.0, 0.0, 48.0, 48.0),
            widths_in=BorderWidths.uniform(4.0),
            fill_mode="pieced",
            pieced_block_key=b_key,
            pieced_unit_length_in=4.0,
        ),
    )
    window._document.add_layer(border_layer)
    border_pieces = build_border_pieces(border_layer.border_spec, window._document)
    assert any(p.fpp_label for p in border_pieces)

    # Properties panel border combo includes FPP patterns
    combo_texts = [
        window.properties_panel.border_pieced_block_combo.itemText(i)
        for i in range(window.properties_panel.border_pieced_block_combo.count())
    ]
    assert any(f"{pat.name} [FPP]" == t for t in combo_texts)

    # 3e. Save & load .gracie round-trip preserves FPP-backed blocks
    gracie_path = tmp_path / "fpp_blocks.gracie"
    save_project(window._document, gracie_path)
    reloaded = load_project(gracie_path)
    reloaded_grid = reloaded.get_layer(grid_layer.id)
    assert isinstance(reloaded_grid, GridLayer)
    reloaded_blk = reloaded.blocks[reloaded_grid.cells["0,0"].block_key]
    assert reloaded_blk.is_fpp is True
    assert reloaded_blk.fpp_pattern is not None
    assert reloaded_blk.fpp_pattern.name == pat.name
    assert any(p.fpp_display_label() for p in reloaded_blk.patches)

    # 3f. ExportPdfDialog enables FPP mode & export_tiled_pdf writes 1:1 mirrored FPP PDF
    #     even with NO dedicated FPPLayer in the document
    assert not any(isinstance(lyr, FPPLayer) for lyr in window._document.layers)
    exp_dlg = ExportPdfDialog(window._document, default_fpp_mode=True, parent=window)
    assert exp_dlg.mode_combo.model().item(1).isEnabled() is True  # type: ignore[union-attr]
    exp_dlg.close()

    pdf_path = tmp_path / "placed_fpp.pdf"
    pages = export_tiled_pdf(
        window._document,
        pdf_path,
        fpp_mode=True,
        mirror_fpp=True,
        include_assembly_guide=True,
    )
    assert pages >= 2
    assert pdf_path.exists() and pdf_path.stat().st_size > 1000

    # 3g. Single placed FPP block PDF export & FPPLayer backward compatibility
    single_pdf = tmp_path / "single_cell_fpp.pdf"
    cell_pages = window.export_placed_fpp_block_pdf(
        grid_layer.cells["0,0"].block_key,
        width_in=12.0,
        height_in=12.0,
        slot_fabrics=grid_layer.cells["0,0"].slot_fabrics,
        path=single_pdf,
    )
    assert cell_pages >= 2
    assert single_pdf.exists() and single_pdf.stat().st_size > 1000

    # Legacy/pictorial FPPLayer placement still works
    fpp_layer = window.place_fpp_pattern_on_quilt(pat)
    assert isinstance(fpp_layer, FPPLayer)

    # Context menu for placed FPP grid cell exposes Edit FPP & Export 1:1 Mirrored FPP PDF
    ctx = window.build_canvas_context_menu(
        {
            "kind": "grid_cell",
            "layer_id": grid_layer.id,
            "cell_key": "0,0",
            "patch_index": 0,
        }
    )
    ctx_texts = [a.text() for a in ctx.actions() if not a.isSeparator()]
    assert any("Edit FPP Pattern in FPP Designer" in t for t in ctx_texts)
    assert any("Export 1:1 Mirrored FPP PDF" in t for t in ctx_texts)

    # ToolOptionsBar place_block_combo selects FPP patterns too
    window.tool_options.set_selected_fpp_name(pat.name)
    assert window.tool_options.place_block_combo.currentData() == f"fpp::{pat.name}"
    assert isinstance(FPPDesignerState.from_pattern(pat), FPPDesignerState)
    assert isinstance(window.canvas.active_tool, CanvasTool)


# ======================================================================
# 4. Dedicated Designers & Studios Toolbar
# ======================================================================


def test_designers_studios_toolbar_and_theme_icons(window: MainWindow) -> None:
    tb = window.studios_toolbar
    assert tb is not None
    assert tb.isMovable() is True
    assert tb.isFloatable() is True
    assert tb.allowedAreas() == Qt.ToolBarArea.AllToolBarAreas

    expected_actions = (
        window.action_design_block,
        window.action_fpp_designer,
        window.action_motif_designer,
        window.action_photo_to_quilt,
        window.action_stash_planner,
        window.action_hero_palette,
        window.action_colorways,
        window.action_yardage,
    )
    tb_actions = tb.actions()
    for act in expected_actions:
        assert act in tb_actions
        assert not act.icon().isNull()
        assert len(act.toolTip()) >= 10

    # Theme switching refreshes studio icons cleanly without losing non-null icons
    window.apply_theme("dark", save=False)
    for act in expected_actions:
        assert not act.icon().isNull()
    window.apply_theme("light", save=False)
    for act in expected_actions:
        assert not act.icon().isNull()
