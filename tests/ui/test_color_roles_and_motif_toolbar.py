from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry.applique_motif import build_preset_motif_piece
from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    FPPPiece,
    FPPSection,
    Patch,
    SlotSpec,
    make_sketch_fabric,
)
from gracie_blue.operations.slot_roles import (
    plan_slot_reduction,
    resolve_or_create_slot_for_fabric,
    smart_map_palette_to_slots,
)
from gracie_blue.storage import (
    CURRENT_LIBRARY_SCHEMA_VERSION,
    LibraryRepository,
    export_blocks_pack,
    export_fpp_pack,
    export_motif_pack,
    import_blocks_pack,
    import_fpp_pack,
    import_motif_pack,
)
from gracie_blue.ui.block_designer import BlockDesignerDialog
from gracie_blue.ui.fpp_designer import FPPDesignerDialog
from gracie_blue.ui.icons import (
    render_block_icon,
    render_motif_icon,
    render_tool_icon,
    render_ui_icon,
)
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.motif_designer import AppliqueMotifDesignerDialog


def _icon_has_visible_pixels(icon) -> bool:
    assert not icon.isNull()
    img = icon.pixmap(QSize(24, 24)).toImage()
    assert img.width() > 0 and img.height() > 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixelColor(x, y).alpha() > 0:
                return True
    return False


def test_motif_designer_toolbar_and_tool_rail_icons_non_blank(qapp: QApplication) -> None:
    # Verify newly added icons directly in light and dark mode
    for dark in (False, True):
        assert _icon_has_visible_pixels(render_tool_icon("motif_designer", size=24, dark_mode=dark))
        assert _icon_has_visible_pixels(render_ui_icon("edit_nodes", size=24, dark_mode=dark))

    dlg = AppliqueMotifDesignerDialog()
    try:
        for attr in (
            "btn_select",
            "btn_node",
            "btn_draw",
            "btn_paint",
            "btn_eyedropper",
            "btn_construction",
            "undo_btn",
            "redo_btn",
            "zoom_out_btn",
            "zoom_fit_btn",
            "zoom_in_btn",
        ):
            btn = getattr(dlg, attr)
            assert _icon_has_visible_pixels(btn.icon()), f"Blank icon on {attr}"
    finally:
        dlg.close()
        qapp.processEvents()


def test_main_window_studios_toolbar_has_motif_designer(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        assert win.action_motif_designer in win.studios_toolbar.actions()
        assert win.action_motif_designer.shortcut().toString() == "Ctrl+Alt+M"
        assert _icon_has_visible_pixels(win.action_motif_designer.icon())

        win.apply_theme("dark", save=False)
        assert _icon_has_visible_pixels(win.action_motif_designer.icon())
        win.apply_theme("light", save=False)
        assert _icon_has_visible_pixels(win.action_motif_designer.icon())
    finally:
        win._is_modified = False
        win.close()
        repo.close()
        qapp.processEvents()


def test_slot_role_helpers_auto_slot_reduction_and_smart_mapping() -> None:
    # 1. Paint-first auto-slot reuse & creation
    ruby = Fabric(name="Ruby Solid", color_hex="#B91C1C", source_library_id=1)
    sky = Fabric(name="Sky Solid", color_hex="#38BDF8", source_library_id=2)
    slot_map = {1: ruby}
    s_reuse, created_reuse = resolve_or_create_slot_for_fabric(slot_map, ruby)
    assert (s_reuse, created_reuse) == (1, False)
    s_new, created_new = resolve_or_create_slot_for_fabric(slot_map, sky)
    assert (s_new, created_new) == (2, True)
    # Sketch colors reuse by hex
    sketch_a = make_sketch_fabric("#112233", "Midnight A")
    sketch_b = make_sketch_fabric("#112233", "Midnight B")
    s_sk1, c_sk1 = resolve_or_create_slot_for_fabric(slot_map, sketch_a)
    s_sk2, c_sk2 = resolve_or_create_slot_for_fabric(slot_map, sketch_b)
    assert c_sk1 is True and c_sk2 is False and s_sk1 == s_sk2

    # 2. OKLab perceptual slot reduction merges the two near-identical blues
    remap = plan_slot_reduction(
        [1, 2, 3, 4],
        {
            1: "#DC2626",  # red
            2: "#2563EB",  # blue
            3: "#2865EE",  # nearly identical blue
            4: "#F8FAFC",  # off-white
        },
        target_count=3,
    )
    assert remap == {3: 2}

    # 3. Smart palette mapping assigns lightest fabric to Background role
    candidates = [
        Fabric(name="Deep Navy", color_hex="#0F172A"),
        Fabric(name="Pure Snow", color_hex="#FFFFFF"),
        Fabric(name="Crimson", color_hex="#DC2626"),
    ]
    specs = {
        1: SlotSpec(label="Background", default_hex="#F5F5F4"),
        2: SlotSpec(label="Berry", default_hex="#B91C1C"),
    }
    mapped = smart_map_palette_to_slots([1, 2], specs, candidates)
    assert mapped[1].name == "Pure Snow"
    assert mapped[2].name == "Crimson"


def test_motif_designer_unlimited_slots_merge_reduce_and_persistence(
    qapp: QApplication, tmp_path: Path
) -> None:
    fab_sage = Fabric(name="Studio Sage", color_hex="#7A9A7E")
    fab_plum = Fabric(name="Studio Plum", color_hex="#7E22CE")
    dlg = AppliqueMotifDesignerDialog(fabrics=[fab_sage, fab_plum])
    try:
        # Exceed old 6-slot cap cleanly
        s9 = dlg.add_color_slot(9)
        assert s9 == 9
        dlg.set_slot_fabric(9, fab_plum)
        dlg.rename_color_slot(9, "Petal Tip")
        p1 = build_preset_motif_piece("circle", color_slot=9, z_order=0)
        p2 = build_preset_motif_piece("leaf", color_slot=1, z_order=1)
        p3 = build_preset_motif_piece("petal", color_slot=2, z_order=2)
        dlg._pieces = [p1, p2, p3]
        dlg._sync_views()

        # Verify slot 9 wasn't clamped to 6
        assert dlg._active_slot == 9
        assert dlg.inspector.palette_widget.row_buttons[9].text().startswith("S9 · Petal Tip")

        # Undoable merge
        assert dlg.merge_color_slot(9, 2) is True
        assert {p.color_slot for p in dlg._pieces} == {1, 2}
        dlg.undo()
        assert {p.color_slot for p in dlg._pieces} == {1, 2, 9}

        # Undoable reduce
        remap = dlg.reduce_color_slots(2)
        assert remap
        assert len({p.color_slot for p in dlg._pieces}) == 2
        dlg.undo()
        assert {p.color_slot for p in dlg._pieces} == {1, 2, 9}

        built = dlg.build_motif_snapshot()
        assert 9 in built.slot_specs
        assert built.slot_specs[9].label == "Petal Tip"
        assert built.slot_specs[9].default_fabric_name == "Studio Plum"

        # SQLite v7 round-trip
        repo = LibraryRepository(tmp_path / "motifs.db")
        try:
            saved = repo.add_motif(built)
            reloaded = repo.get_motif(saved.source_library_id)  # type: ignore[arg-type]
            assert reloaded is not None
            assert reloaded.slot_specs[9].label == "Petal Tip"
            assert reloaded.slot_specs[9].default_fabric_name == "Studio Plum"
        finally:
            repo.close()

        # .graciemotif pack round-trip
        pack_path = tmp_path / "pack.graciemotif"
        export_motif_pack([built], pack_path)
        imported = import_motif_pack(pack_path)[0]
        assert imported.slot_specs[9].label == "Petal Tip"
        assert _icon_has_visible_pixels(render_motif_icon(imported, 36))

        # Reopening restores slot count, label & fabric
        dlg2 = AppliqueMotifDesignerDialog(initial_motif=imported, fabrics=[fab_sage, fab_plum])
        try:
            assert dlg2._slot_count == 9
            assert dlg2._slot_labels[9] == "Petal Tip"
            assert dlg2._slot_fabrics[9].name == "Studio Plum"
        finally:
            dlg2.close()
    finally:
        dlg.close()
        qapp.processEvents()


def test_block_and_fpp_slot_specs_persistence_and_reduce(
    qapp: QApplication, tmp_path: Path
) -> None:
    fab_bg = Fabric(name="Cream Background", color_hex="#FAF8F5")
    blk = Block(
        name="Role Block",
        patches=[
            Patch(0, [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0)], color_slot=1),
            Patch(1, [(0.5, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5, 1.0)], color_slot=2),
        ],
        slot_specs={
            1: SlotSpec(
                label="Background",
                default_hex="#FAF8F5",
                default_fabric_name="Cream Background",
            ),
            2: SlotSpec(label="Accent", default_hex="#B91C1C"),
        },
    )
    assert _icon_has_visible_pixels(render_block_icon(blk, 36))

    # BlockDesignerDialog hydrates & saves slot_specs + supports undoable merge
    bd = BlockDesignerDialog(initial_block=blk, fabrics=[fab_bg])
    try:
        assert bd._slot_labels[1] == "Background"
        assert bd._slot_fabrics[1].name == "Cream Background"
        assert bd.merge_color_slot(2, 1) is True
        assert {p.color_slot for p in bd.state.patches} == {1}
        bd.state.undo()
        assert {p.color_slot for p in bd.state.patches} == {1, 2}
        built_blk = bd.build_block()
        assert built_blk.slot_specs[1].label == "Background"
    finally:
        bd.close()

    # .gracieblock round-trip
    bpack = tmp_path / "blocks.gracieblock"
    export_blocks_pack([blk], bpack)
    loaded_blk = import_blocks_pack(bpack)[0]
    assert loaded_blk.slot_specs[1].label == "Background"

    # FPP pattern .graciefpp round-trip + FPPDesignerDialog merge/reduce
    pat = FPPPattern(
        name="Role FPP",
        width_in=6.0,
        height_in=6.0,
        sections=[
            FPPSection(
                id="sec_a",
                label="A",
                pieces=[
                    FPPPiece(1, [(0.0, 0.0), (3.0, 0.0), (3.0, 6.0), (0.0, 6.0)], color_slot=1),
                    FPPPiece(2, [(3.0, 0.0), (6.0, 0.0), (6.0, 6.0), (3.0, 6.0)], color_slot=3),
                ],
            )
        ],
        slot_specs={
            1: SlotSpec(label="Sky", default_hex="#38BDF8"),
            3: SlotSpec(label="Sun", default_hex="#FACC15"),
        },
    )
    fpack = tmp_path / "fpp.graciefpp"
    export_fpp_pack([pat], fpack)
    loaded_pat = import_fpp_pack(fpack)[0]
    assert loaded_pat.slot_specs[3].label == "Sun"

    fd = FPPDesignerDialog(initial_pattern=loaded_pat, fabrics=[fab_bg])
    try:
        assert fd._slot_labels[3] == "Sun"
        assert fd.merge_color_slot(3, 1) is True
        assert {p.color_slot for p in fd._state.pieces} == {1}
        fd._state.undo()
        assert {p.color_slot for p in fd._state.pieces} == {1, 3}
        built_pat = fd.build_pattern()
        assert built_pat.slot_specs[1].label == "Sky"
    finally:
        fd.close()
        qapp.processEvents()


def test_place_block_overflow_menu_for_more_than_six_slots(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog

    monkeypatch.setattr(
        FabricColorPickerDialog,
        "exec",
        lambda self: int(FabricColorPickerDialog.DialogCode.Rejected),
    )
    repo = LibraryRepository(tmp_path / "overflow.db")
    win = MainWindow(library_repo=repo)
    try:
        patches = [
            Patch(
                i,
                [(i / 8.0, 0.0), ((i + 1) / 8.0, 0.0), ((i + 1) / 8.0, 1.0), (i / 8.0, 1.0)],
                color_slot=i + 1,
            )
            for i in range(8)
        ]
        blk = Block(
            name="Eight Slot Rainbow",
            patches=patches,
            slot_specs={8: SlotSpec(label="Crown", default_hex="#9333EA")},
        )
        emitted: list[int] = []
        win.tool_options.place_slot_pick_requested.connect(emitted.append)
        win.tool_options.set_place_block_coloring(blk, {}, [])

        more_btn = win.tool_options.place_more_slots_button
        assert not more_btn.isHidden()
        assert more_btn.text() == "+2 ▾"
        menu = more_btn.menu()
        assert menu is not None
        actions = menu.actions()
        assert len(actions) == 2
        assert "Crown" in actions[1].text()
        actions[1].trigger()
        assert emitted == [8]
    finally:
        win._is_modified = False
        win.close()
        repo.close()
        qapp.processEvents()


def test_sqlite_v6_to_v7_migration_adds_slot_specs_json(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v6.db"
    # Create a v7 DB, downgrade tables by dropping slot_specs_json via rebuild for v6 simulation
    repo = LibraryRepository(db_path)
    repo.close()

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.execute(
        """
        CREATE TABLE blocks_v6 (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            geometry_family TEXT NOT NULL DEFAULT 'square',
            grid_cols INTEGER NOT NULL DEFAULT 3,
            grid_rows INTEGER NOT NULL DEFAULT 3,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            suggested_size_in REAL,
            min_size_in REAL,
            suggested_height_in REAL,
            min_height_in REAL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute("DROP TABLE blocks;")
    conn.execute("DELETE FROM block_patches;")
    conn.execute("ALTER TABLE blocks_v6 RENAME TO blocks;")
    conn.execute(
        """
        CREATE TABLE fpp_v6 (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            width_in REAL NOT NULL DEFAULT 12.0,
            height_in REAL NOT NULL DEFAULT 12.0,
            sections_json TEXT NOT NULL DEFAULT '[]',
            notes TEXT NOT NULL DEFAULT '',
            is_builtin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute("DROP TABLE fpp_patterns;")
    conn.execute("ALTER TABLE fpp_v6 RENAME TO fpp_patterns;")
    conn.execute(
        """
        CREATE TABLE motifs_v6 (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            default_width_in REAL NOT NULL DEFAULT 8.0,
            default_height_in REAL NOT NULL DEFAULT 8.0,
            symmetry_mode TEXT NOT NULL DEFAULT 'none',
            tags_json TEXT NOT NULL DEFAULT '[]',
            pieces_json TEXT NOT NULL DEFAULT '[]',
            is_builtin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute("DROP TABLE applique_motifs;")
    conn.execute("ALTER TABLE motifs_v6 RENAME TO applique_motifs;")
    conn.execute("PRAGMA user_version = 6;")
    conn.commit()
    conn.close()

    migrated = LibraryRepository(db_path)
    try:
        ver = int(migrated._conn.execute("PRAGMA user_version;").fetchone()[0])
        assert ver == CURRENT_LIBRARY_SCHEMA_VERSION == 7
        for tbl in ("blocks", "fpp_patterns", "applique_motifs"):
            cols = {
                r["name"]
                for r in migrated._conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            }
            assert "slot_specs_json" in cols
        saved_blk = migrated.add_block(
            Block(
                name="Migrated Role Block",
                patches=[
                    Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1)
                ],
                slot_specs={1: SlotSpec(label="Frame", default_hex="#334155")},
            )
        )
        assert saved_blk.slot_specs[1].label == "Frame"
    finally:
        migrated.close()


def test_light_mode_motif_designer_color_selection_text_contrast(qapp: QApplication) -> None:
    from gracie_blue.ui.theme import LIGHT_STUDIO, build_studio_stylesheet

    dlg = AppliqueMotifDesignerDialog()
    dlg.setStyleSheet(build_studio_stylesheet("light"))
    try:
        dlg.show()
        qapp.processEvents()
        dlg.set_active_slot(2)  # Slot 2: Snow (#F7F7F4)
        qapp.processEvents()

        chip = dlg.inspector.slot_buttons[2]
        row = dlg.inspector.palette_widget.row_buttons[2]
        assert chip.isChecked()
        assert row.isChecked()

        chip_qss = chip.styleSheet()
        assert "QPushButton:checked" in chip_qss
        assert "background-color: #F7F7F4; color: #111827;" in chip_qss

        row_qss = row.styleSheet()
        assert "QPushButton:checked" in row_qss
        assert f"background-color: {LIGHT_STUDIO.accent_soft};" in row_qss
        assert f"color: {LIGHT_STUDIO.text_primary};" in row_qss

        # Render checked row button to confirm dark text pixels actually paint on screen
        pm = row.grab()
        img = pm.toImage()
        w, h = img.width(), img.height()
        assert w > 40 and h > 16
        dark_text_pixels = 0
        # Inspect right-of-icon text region
        for y in range(2, h - 2):
            for x in range(min(30, w // 3), w - 4):
                c = img.pixelColor(x, y)
                if c.red() < 80 and c.green() < 80 and c.blue() < 80:
                    dark_text_pixels += 1
        assert dark_text_pixels > 20, f"Expected visible dark text pixels, got {dark_text_pixels}"
    finally:
        dlg.close()
        qapp.processEvents()
