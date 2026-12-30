from __future__ import annotations

import os
import sqlite3
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    BorderWidths,
    CanvasBackgroundSpec,
    ColorPalette,
    ColorPaletteEntry,
    Fabric,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    StashItem,
)
from gracie_blue.operations import (
    apply_palette_to_document,
    build_palette_from_document,
    build_palette_from_fabrics,
    build_palette_from_harmony,
    build_palette_from_image,
    build_palette_from_stash,
    create_colorway_from_palette,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.storage.export import render_colorway_thumbnail
from gracie_blue.storage.library import CURRENT_LIBRARY_SCHEMA_VERSION
from gracie_blue.ui import (
    ColorwaysDialog,
    HeroPaletteDialog,
    MainWindow,
    PaletteBuilderDialog,
    PhotoToQuiltDialog,
)
from gracie_blue.ui.fabric_manager import FabricManagerDialog, FabricManagerMode


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _make_window(tmp_path: Path, name: str = "m32.db") -> MainWindow:
    _app()
    repo = LibraryRepository(db_path=tmp_path / name)
    return MainWindow(library_repo=repo)


def _create_sample_photo(path: Path) -> Path:
    img = Image.new("RGB", (80, 80), "#2B4C7E")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 40, 40], fill="#F7F7F4")
    draw.rectangle([40, 40, 80, 80], fill="#C45B43")
    draw.ellipse([20, 20, 60, 60], fill="#F2D479")
    img.save(path, format="PNG")
    return path


def test_schema_v5_migration_starter_palettes_crud_and_fallback(tmp_path: Path) -> None:
    db_file = tmp_path / "palettes_v5.db"
    repo = LibraryRepository(db_file)

    ver = int(repo._conn.execute("PRAGMA user_version;").fetchone()[0])
    assert ver == CURRENT_LIBRARY_SCHEMA_VERSION >= 5

    starters = repo.list_color_palettes()
    assert len(starters) >= 5
    assert all(p.is_builtin for p in starters)
    indigo_starter = repo.get_color_palette_by_name("Gracie Indigo & Linen")
    assert indigo_starter is not None
    assert len(indigo_starter.entries) == 5
    assert all(e.fabric_library_id is not None for e in indigo_starter.entries)

    # Full CRUD + duplicate + delete
    custom_fab = repo.add_fabric(Fabric(name="Temp Berry", color_hex="#9D174D"))
    assert custom_fab.source_library_id is not None
    created = repo.add_color_palette(
        ColorPalette(
            name="Berry Studio",
            entries=[
                ColorPaletteEntry(
                    fabric_library_id=custom_fab.source_library_id,
                    color_hex=custom_fab.color_hex,
                    name=custom_fab.name,
                    role="Primary",
                ),
                ColorPaletteEntry(color_hex="#FAF5FF", name="Sketch Mist"),
            ],
            source="custom",
            notes="Test notes",
            tags=["berry", "contrast"],
        )
    )
    assert created.source_library_id is not None
    assert [e.color_hex for e in created.entries] == ["#9D174D", "#FAF5FF"]

    created.notes = "Updated notes"
    updated = repo.update_color_palette(created)
    assert updated.notes == "Updated notes"

    dup = repo.duplicate_color_palette(updated.source_library_id)
    assert dup.source_library_id != updated.source_library_id
    assert dup.name == "Berry Studio Copy"

    # Deleted linked fabric falls back gracefully to Sketch Color in resolve_palette_fabrics
    repo.delete_fabric(custom_fab.source_library_id)
    refetched = repo.get_color_palette(created.source_library_id)
    assert refetched is not None
    resolved = repo.resolve_palette_fabrics(refetched)
    assert len(resolved) == 2
    assert resolved[0].fabric_type == "sketch"
    assert resolved[0].color_hex == "#9D174D"

    assert repo.delete_color_palette(dup.source_library_id) is True
    repo.close()

    # Simulate pre-v5 database migration (user_version = 4, drop palette tables)
    conn = sqlite3.connect(str(db_file))
    conn.execute("DROP TABLE IF EXISTS color_palette_entries;")
    conn.execute("DROP TABLE IF EXISTS color_palettes;")
    conn.execute("DELETE FROM library_meta WHERE key = 'starter_palettes_seeded';")
    conn.execute("PRAGMA user_version = 4;")
    conn.commit()
    conn.close()

    migrated = LibraryRepository(db_file)
    ver2 = int(migrated._conn.execute("PRAGMA user_version;").fetchone()[0])
    assert ver2 == CURRENT_LIBRARY_SCHEMA_VERSION >= 5
    assert len(migrated.list_color_palettes()) >= 5
    migrated.close()


def test_all_five_palette_builders_and_mapping_modes(tmp_path: Path) -> None:
    win = _make_window(tmp_path, "builders.db")
    try:
        repo = win._library_repo
        fabs = repo.list_fabrics()
        blocks = repo.list_blocks()
        star = next(b for b in blocks if b.name == "Sawtooth Star")
        nine = next(b for b in blocks if b.name == "Nine-Patch")
        win.apply_alternating_layout(star, nine, only_empty=False)

        border = win.add_border_layer(name="Frame", widths_in=BorderWidths.uniform(3.0))
        grid = win.document.layers[0]
        assert isinstance(grid, GridLayer)
        win.document.canvas_background = CanvasBackgroundSpec(
            mode="fabric",
            fabric_id=next(iter(win.document.fabrics)),
        )
        ff = FreeformLayer(
            id="ff_1",
            name="Applique",
            polygons=[
                FreeformPolygon(
                    id="p1",
                    points=[(2.0, 2.0), (6.0, 2.0), (4.0, 6.0)],
                    fabric_id=next(iter(win.document.fabrics)),
                )
            ],
        )
        win.document.layers.append(ff)

        # 1. from_fabrics
        p1 = build_palette_from_fabrics("Manual Three", fabs[:3])
        assert len(p1.entries) == 3

        # 2. from_document
        doc_pal = build_palette_from_document(win.document, name="Sampler Look")
        assert doc_pal.source == "quilt"
        assert len(doc_pal.entries) >= 1

        # 3. from_stash
        for f in fabs[:4]:
            assert f.source_library_id is not None
            repo.add_stash_item(StashItem(fabric_id=f.source_library_id))
        stash_pal = build_palette_from_stash(fabs, repo.stash_fabric_ids(), max_colors=4)
        assert stash_pal.source == "stash"
        assert all(fid in repo.stash_fabric_ids() for fid in stash_pal.fabric_ids())

        # 4. from_harmony
        harm_pal = build_palette_from_harmony(fabs[0], fabs, rule="triadic", count=5)
        assert harm_pal.source == "harmony"
        assert len(harm_pal.entries) == 5

        # 5. from_image
        img_path = _create_sample_photo(tmp_path / "inspo.png")
        img_pal = build_palette_from_image(img_path, fabs, count=4)
        assert img_pal.source == "photo"
        assert len(img_pal.entries) == 4

        # Apply across quilt in slot_order, frequency, and value_matched modes
        fabs_slot = [
            repo.add_fabric(Fabric(name="Slot A", color_hex="#E11D48")),
            repo.add_fabric(Fabric(name="Slot B", color_hex="#0284C7")),
        ]
        fabs_freq = [
            repo.add_fabric(Fabric(name="Freq A", color_hex="#7C3AED")),
            repo.add_fabric(Fabric(name="Freq B", color_hex="#059669")),
        ]
        new_fabs = [
            repo.add_fabric(Fabric(name="Test Light", color_hex="#FAFAFA")),
            repo.add_fabric(Fabric(name="Test Mid", color_hex="#D97706")),
            repo.add_fabric(Fabric(name="Test Dark", color_hex="#1E1B4B")),
        ]
        for mode, targets in (
            ("slot_order", fabs_slot),
            ("frequency", fabs_freq),
            ("value_matched", new_fabs),
        ):
            res = apply_palette_to_document(
                win.document,
                targets,
                scope="quilt",
                mapping_mode=mode,  # type: ignore[arg-type]
            )
            assert res.changed_count > 0

        # Ensure background & border were mapped to new_fabs keys
        new_keys = {k for k, f in win.document.fabrics.items() if f.name.startswith("Test ")}
        assert border.border_spec.edge_fabrics["top"] in new_keys
        assert win.document.canvas_background.fabric_id in new_keys

        # Selection-only apply touches only selected cells on the active grid layer
        win.layers_panel.select_layer(grid.id)
        win.canvas.set_selected_cells(["0,0"])
        saved_p = repo.add_color_palette(
            build_palette_from_fabrics("Mint Pop", [Fabric(name="Mint Pop", color_hex="#10B981")])
        )
        assert saved_p.source_library_id is not None
        sel_res = win.apply_saved_palette(
            saved_p.source_library_id, scope="selection", mapping_mode="slot_order"
        )
        assert sel_res is not None and sel_res.changed_count > 0
        cell_00_vals = set(grid.cells["0,0"].slot_fabrics.values())
        cell_11_vals = set(grid.cells["1,1"].slot_fabrics.values())
        mint_key = next(k for k, f in win.document.fabrics.items() if f.name == "Mint Pop")
        assert cell_00_vals == {mint_key}
        assert mint_key not in cell_11_vals

        # Whole-quilt apply is undoable / redoable via MainWindow
        starter = repo.get_color_palette_by_name("Autumn Harvest")
        assert starter is not None and starter.source_library_id is not None
        win.apply_saved_palette(starter.source_library_id, scope="quilt", save_as_colorway=True)
        assert len(win.document.colorways) >= 2  # auto-preserved "Original" + new colorway
        live_grid = win.document.get_layer(grid.id)
        assert isinstance(live_grid, GridLayer)
        assert mint_key not in set(live_grid.cells["0,0"].slot_fabrics.values())
        win.undo()
        undo_grid = win.document.get_layer(grid.id)
        assert isinstance(undo_grid, GridLayer)
        assert mint_key in set(undo_grid.cells["0,0"].slot_fabrics.values())
        win.redo()
        redo_grid = win.document.get_layer(grid.id)
        assert isinstance(redo_grid, GridLayer)
        assert mint_key not in set(redo_grid.cells["0,0"].slot_fabrics.values())
    finally:
        win._is_modified = False
        win.close()


def test_colorways_studio_compare_view_and_palette_generation(tmp_path: Path) -> None:
    app = _app()
    win = _make_window(tmp_path, "compare.db")
    try:
        repo = win._library_repo
        star = next(b for b in repo.list_blocks() if b.name == "Sawtooth Star")
        nine = next(b for b in repo.list_blocks() if b.name == "Nine-Patch")
        win.apply_alternating_layout(star, nine, only_empty=False)

        starters = repo.list_color_palettes()
        pal_a = starters[0]
        pal_b = starters[1]

        cw1 = create_colorway_from_palette(
            win.document, pal_a, repo.resolve_palette_fabrics(pal_a), apply_immediately=False
        )
        assert [c.name for c in win.document.colorways][0] == "Original"
        cw2 = create_colorway_from_palette(
            win.document, pal_b, repo.resolve_palette_fabrics(pal_b), apply_immediately=False
        )
        assert len(win.document.colorways) == 3

        # Color & Grayscale thumbnail rendering
        qimg_color = render_colorway_thumbnail(win.document, cw1.id, max_px=160, grayscale=False)
        qimg_gray = render_colorway_thumbnail(win.document, cw2.id, max_px=160, grayscale=True)
        assert not qimg_color.isNull() and qimg_color.width() > 0
        assert not qimg_gray.isNull() and qimg_gray.isGrayscale()

        # Expanded ColorwaysDialog (Manage + Side-by-Side Compare + Dark theme)
        win.apply_theme("dark", save=False)
        dlg = ColorwaysDialog(win.document, library_repo=repo, initial_tab=0, parent=win)
        try:
            assert dlg.list_widget.count() == 3
            gen_cw = dlg.generate_colorway_from_selected_palette(apply_immediately=False)
            assert gen_cw is not None
            assert len(win.document.colorways) == 4

            # Rename & duplicate
            clone_id = dlg.duplicate_selected()
            assert clone_id is not None and len(win.document.colorways) == 5

            # Save colorway as reusable palette
            before_pals = len(repo.list_color_palettes())
            saved_pal = dlg.save_selected_as_palette("Colorway Exported")
            assert saved_pal is not None
            assert len(repo.list_color_palettes()) == before_pals + 1

            # Switch to Side-by-Side Compare tab and verify cards + grayscale + 1-click Apply
            dlg.tabs.setCurrentIndex(1)
            app.processEvents()
            cards = dlg.compare_widget.compare_cards()
            assert len(cards) >= 5
            dlg.compare_widget.grayscale_check.setChecked(True)
            app.processEvents()
            target_card = next(
                c for c in dlg.compare_widget.compare_cards() if c.colorway_id == cw2.id
            )
            target_card.apply_btn.click()
            app.processEvents()
            assert win.document.active_colorway_id == cw2.id
        finally:
            dlg.close()
    finally:
        win._is_modified = False
        win.close()


def test_palette_builder_sidebar_tab_and_cross_studio_hooks(tmp_path: Path) -> None:
    win = _make_window(tmp_path, "studios.db")
    try:
        repo = win._library_repo
        fabs = repo.list_fabrics()
        for f in fabs[:3]:
            assert f.source_library_id is not None
            repo.add_stash_item(StashItem(fabric_id=f.source_library_id))

        # 1. PaletteBuilderDialog programmatic generation + accept save
        builder = PaletteBuilderDialog(repo, document=win.document, parent=win)
        try:
            builder.generate_from_harmony()
            builder.generate_from_stash()
            photo = _create_sample_photo(tmp_path / "builder_photo.png")
            builder.generate_from_image(photo)
            builder.name_edit.setText("Builder Photo Pick")
            builder._on_save_accepted()
            saved = builder.saved_palette()
            assert saved is not None and saved.name == "Builder Photo Pick"
        finally:
            builder.close()

        win.refresh_saved_palettes()
        tab = win.palette.palettes_tab
        assert win.palette.lower_tabs.tabText(2) == "Palettes"
        tab.search_edit.setText("Builder Photo")
        assert tab.palette_list.count() == 1
        assert tab.selected_palette() is not None
        assert tab.selected_palette().name == "Builder Photo Pick"
        tab.search_edit.clear()

        assert saved.source_library_id is not None
        ctx_menu = tab.build_context_menu(saved.source_library_id)
        assert ctx_menu is not None
        ctx_texts = [a.text() for a in ctx_menu.actions() if not a.isSeparator()]
        assert "Apply Palette to Quilt" in ctx_texts
        assert "Create Colorway from Palette" in ctx_texts

        # 2. FabricManagerDialog Compare Board -> Save as Palette
        fm = FabricManagerDialog(
            repo,
            document=win.document,
            blocks=repo.list_blocks(),
            initial_mode=FabricManagerMode.COMPARE,
            parent=win,
        )
        try:
            assert not fm.btn_save_compare_palette.isHidden()
            assert fabs[0].source_library_id is not None and fabs[1].source_library_id is not None
            fm._pin_fabric_id(fabs[0].source_library_id)
            fm._pin_fabric_id(fabs[1].source_library_id)
            comp_pal = fm.save_compare_tray_as_palette("Compare Pair")
            assert comp_pal is not None and comp_pal.source == "compare_board"
            assert len(comp_pal.entries) == 2
        finally:
            fm.close()

        # 3. HeroPaletteDialog -> Save as Palette
        hp = HeroPaletteDialog(
            fabs[0],
            fabs,
            stash_ids=repo.stash_fabric_ids(),
            library_repo=repo,
            parent=win,
        )
        try:
            assert hp.save_palette_btn.isEnabled()
            hero_pal = hp.save_as_reusable_palette("Hero Exported")
            assert hero_pal is not None and hero_pal.source == "harmony"
        finally:
            hp.close()

        # 4. PhotoToQuiltDialog -> Save Palette
        pq = PhotoToQuiltDialog(
            library_fabrics=fabs,
            stash_ids=repo.stash_fabric_ids(),
            library_repo=repo,
            parent=win,
        )
        try:
            photo2 = _create_sample_photo(tmp_path / "studio_photo.png")
            assert pq.load_photo(str(photo2))
            assert pq.generate_preview(async_run=False)
            assert pq.save_palette_btn.isEnabled()
            pq_pal = pq.save_current_palette_to_library("Photo Exported")
            assert pq_pal is not None and pq_pal.source == "photo"
        finally:
            pq.close()

        # 5. Populate blocks on quilt then Save Current Quilt as Palette from MainWindow
        blocks = repo.list_blocks()
        star = next(b for b in blocks if b.name == "Sawtooth Star")
        nine = next(b for b in blocks if b.name == "Nine-Patch")
        win.apply_alternating_layout(star, nine, only_empty=False)
        win_pal = win.save_current_quilt_as_palette("Live Quilt Save")
        assert win_pal is not None and win_pal.source == "quilt"
    finally:
        win._is_modified = False
        win.close()
