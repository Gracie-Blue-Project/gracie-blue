# Gracie Blue — Architecture & Active Roadmap

Cross-platform desktop quilt design studio built with Python 3.13, PySide6 (`QGraphicsScene`/`QGraphicsView`), Pillow, and SQLite (`uv`, `ruff`, `pytest`).

For completed Milestones 1–23 & 26, SQLite schema (`library.db`), and `.gracie` JSON specs, see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md). For unpromoted ideas and testing notes, see [WISHLIST.md](WISHLIST.md).

---

## Core Architecture Summary
1. **Hybrid Storage:** Central SQLite asset library (`library.db` — fabrics, stash, blocks, FPP patterns) + self-contained `.gracie` JSON quilt files (snapshotting used assets with `source_library_id` so old files never break).
2. **Layer Stack:** Ordered polymorphic layers (`grid`, `border`, `freeform`, `reference`, `fpp`) stored in quilt inches (`display_units` switches `in`/`mm`).
3. **Normalized Blocks & 4-Scope Recoloring:** Block patches use `[0.0, 1.0]` coordinates and integer `color_slot`s; fabric lookup resolves `patch_overrides` → `slot_fabrics` → fallback swatch across `patch`, `block`, `layer`, and `all_layers`.
4. **Managed Swatch Store:** Deduplicated SHA-256 tiles (`tiles/<hash>`) + `128×128` thumbnails (`thumbs/<hash>`), FTS5 search, and personal stash tracking (`stash_items` / `stash_transactions`).

---

## Planned Work — Re-Prioritized Roadmap (Phases 5–6)

*All Phases 1–6 (Milestones 1–36) are complete; see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md) and Completed Reference below.*

### Tier 1 — Studio Polish, Visual Identity & Flagship Refinements (Phase 5A) *(Done)*

*Land shared theme tokens, semantic button roles, scrollbars, and flagship studio refinements first so every subsequent milestone inherits the upgraded studio shell without rework. Milestones 34, 35, and 36 are complete (see Completed Reference below).*

### Tier 2 — Core Quilting Layout & Palette Power (Phase 5B) *(Done)*

*Layer Relationships (M30), Strip Quilt Grids & Measurements (M31), Reusable Palettes & Expanded Colorways (M32), and the Shared Sequence, Symmetry & Scrappy Engine (M27) are all complete (see Completed Reference below).*

### Tier 3 — Workshops, Unified Pipeline & Manufacturing Exports (Phase 6) *(Done)*

*Milestones 25, 33, and 24 are all complete (see Completed Reference below).*

---

## Road to 1.0 — Refinement Track (Feature Freeze)

*No new features before `v1.0.0`. Milestones R1–R6 focus strictly on cross-platform reliability, workflow polish, performance, accuracy QA, documentation, and release readiness.*

- **R1 — Cross-Platform Layout, DPI & CI Reliability Pass *(Done)***: Fixed the Windows CI `FPPDesignerDialog` inspector overflow (`fpp_designer/inspector.py`, `sections_panel.py`, `dialog.py`), added shared DPI/layout helpers (`fit_dialog_to_screen`, `configure_compact_combo`, `configure_wrapping_label`, `apply_visibility_map` in `designer_common/chrome.py`), eliminated transient toolbar stretching and `1280×720` / `16px`-scaled scroll overflows across `PhotoToQuiltDialog`, `FabricManagerDialog` + `FabricCleanupWidget`, `BlockDesignerDialog`, `AppliqueMotifDesignerDialog`, `YardageDialog`, `StartScreenDialog`, and `MainWindow` docks (`properties_panel/`), and added `tests/ui/test_r1_cross_platform_layout_and_dpi.py`.
- **R2 — End-to-End Quilter Workflow & Ergonomics Audit *(Done)***: Restored grid/border fine-tuning visibility (`widgets.py`, `grid_section.py`), corrected geometry on 11 built-in quilt blocks (`starter_blocks_extra.py`), resolved the `Ctrl+Shift+F` shortcut collision (`FPP Designer` → `Ctrl+Alt+F`), prevented `Tab` from hijacking form inputs into Design Wall Mode, enabled `Esc` to exit Design Wall Mode, added guarded single-key shortcuts to `AppliqueMotifDesignerDialog`, synced `KEYBOARD_SHORTCUTS`, improved `PreflightCheckDialog` (DPI fit, dark badge contrast, double-click jump, copy confirmation, Jump-to-Layer forwarding through `YardageDialog`/`ExportCutterSheetsDialog`), made `rename_layer()` undoable with descriptive history labels across `layers.py`/`fpp.py`/`freeform.py`/`cells.py`, and added `tests/ui/test_r2_workflow_and_ergonomics.py`.
- **R3 — Performance & Responsiveness Pass (Large Quilts & Libraries) *(Done)***: Accelerated `build_nested_cut_plan()` (`cut_nesting.py`: cached shape variants, cached guard bboxes, rect fast-path, score pruning, `set_coordinates` fast translate — 3×–5.5× faster with 0 overlaps), debounced `ExportCutterSheetsDialog` packing while reusing plans on overlay toggles, vectorized Photo-to-Quilt `float32`/bincount OKLab smoothing & k-means (`color_ops.py`, `common.py`, `fpp_bsp.py`), added bbox pre-filtering to FPP seam validation (`polygon_ops.py`, `assembly.py` — 3.7× faster), cached `FabricColorMapCanvas` layout with O(1) spatial-hash de-overlap & scaled tile cache, bounded `ui/textures.py` LRU caches (`MAX_PIXMAP_CACHE_ENTRIES = 256`), and added in-place `update_painted_cell_fast()` + 150 ms debounced live stash meter during drag-painting (`canvas/render.py`, `main_window/cells.py`, `window.py`) (`tests/operations/test_r3_performance_and_responsiveness.py`).
- **R4 — Accuracy, Persistence & Export QA Hardening *(Done)***: Fixed `.gracie`/pack/session persistence round-trips (`Fabric` full metadata incl. `fabric_type="sketch"`, `ReferenceLayer.group_id`, colorway `modular_blocks` int keys, `Block.is_builtin`, `Block.fpp_pattern` + `Patch.fpp_*` in `.gracieblock`, `FPPPiece.fussy_cut` in `.graciefpp`, companion fields, portable ZIP colorway swatches + `ReferenceLayer` images + path-safety caps, atomic writes & `allow_nan=False`, corrupt autosave recovery). Hardened SQLite library & `SwatchStore` (explicit atomic migrations `_migrate_to_v2..v6`, future `user_version` rejection, blank-name backfill, `merge_fabrics` palette & stash-revert rewrite, Unicode FTS5 + wildcard-escaped `LIKE` fallback with tags, corrupt JSON guards, `Image.init()` WebP dedupe, atomic swatch writes, RGBA/16-bit normalization, resilient folder import). Fixed quilting math & nesting accuracy (zero-drop cutter nesting with calibration-square-safe anchors + wholecloth background skip, exact outward-offset cut sizes for HST/QST/60°/mitered shapes, ceil 1/8" rounding & zero-SA sliver guard, 45° diagonal binding join loss, 1/2" backing panel seam overlap, wholecloth orientation & `>WOF` panels, `build_wof_cutting_diagram` & `strip_cutting` parity, stash backing false-positive rejection, fractional-offset pieced borders & multi-row continuous corners, clipped on-point setting triangles). Fixed PNG/SVG/PDF/DXF physical-inch exports (PNG 300 DPI metadata, post-content 1"×1" scale box + `overlap_in` alignment marks, Shapely needle-turn appliqué offsets valid on all starter motifs, hole-safe labels, duplicate-vertex & non-convex FPP outlines, rotated Assembly Key, 2-row pieced FPP border sizing, DWR per-part counts, rectangular scalloped H+V repeat sheets, `outer_sil` clipping & overflow indicators, `QApplication`-safe `_ensure_gui_app`, R12 DXF `LTYPE`/Z/centered ASCII labels & collision-safe filenames). Added 4 R4 regression suites (`test_r4_persistence_roundtrip.py`, `test_r4_sqlite_and_swatches.py`, `test_r4_quilting_math_accuracy.py`, `test_r4_export_physical_scale.py`).
- **R5 — Documentation & In-App Help Sync *(Next)***: Refresh `docs/USER_GUIDE.md`, in-app keyboard shortcuts/help, and README feature summary to reflect Strips, Motifs, Palettes, Borders, Start Screen Archetypes, and FPP.
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate**: Split oversized `> 800`-line modules (`icons.py`, `project_io.py`, `main_window/layers.py`, `fabric_manager/dialog.py`, `main_window/freeform.py`, `swatch_importer/single_dialog.py`, `main_window/cells.py`, `canvas/input.py`), clear remaining polish items, verify 3-OS release bundles, and cut `v1.0.0-rc.1` / `v1.0.0`.

### Tier 4 — Post-1.0 / Exploratory

- **Plugin / Module System:** Allow user-authored modules/plugins once core layer, motif, palette, and grid registries stabilize.
- **Pantograph Designer & File Import/Export *(Low priority)*:** Edge-to-edge longarm quilting stitch pattern designer and file I/O beyond the Milestone 12 Quilting Preview Overlay.

---

### Completed Reference

24. **Milestone 24 — Laser Cutter & Digital Cutter Nested Cut-Sheet Export (SVG / DXF) *(Done)*:**
    - **2D Nested Cut-Sheet Engine (`operations/cut_nesting.py`):** Built on `collect_quilt_cut_pieces()` and `shapely` (`offset_cut_geometry()`, `build_nested_cut_plan()`), grouping quilt pieces by fabric across configurable sheet/mat presets (`CUTTER_BED_PRESETS`), seam allowances, kerf spacing, grain rotation locking (`locked_0_180`, `rot_90`, `free`), sharp tip dog-ear blunting, triangle interlocking, `1" × 1"` calibration guard, auto-pagination, and oversized strip handling.
    - **Color-Coded SVG & AutoCAD R12 DXF Exporters (`storage/export/cutter_export.py`, `ui/cutter_export_dialog.py`, `ui/main_window/`):** Export physical-inch SVGs (`#FF0000` cut outlines/holes, `#0000FF` dashed score seam lines, `#00AA00` 1" calibration square, piece ID labels) and standard AutoCAD R12 (`AC1009`) DXFs with distinct `CUT` / `SCORE` / `CALIBRATION` / `LABELS` layers, backed by `ExportCutterSheetsDialog` (`File → Export → Export Laser / Digital Cutter Cut-Sheets...`) (`tests/ui/test_milestone24_cutter_cut_sheets.py`).

33. **Milestone 33 — Unified Cut-Piece Pipeline, Quilt Pre-Flight Check & Start Screen Templates *(Done)*:**
    - **Unified Cut-Piece Collector (`operations/cut_pieces.py`):** Implemented `collect_quilt_cut_pieces()`, `CollectedCutPiece`, and `CollectedQuiltPieces` across Grid, Strip, Sashing, Modular, Solid/Pieced Border, Freeform Polygon (w/ holes), Freeform Block, FPP, and Whole-Piece Background layers, and refactored `estimate_yardage()` to consume it cleanly (`need_polygons=False` fast path + `need_polygons=True` geometry path).
    - **Quilt Pre-Flight Readiness Check (`operations/preflight.py`, `ui/preflight_dialog.py`, `ui/dialogs/yardage.py`, `ui/main_window/`):** Added non-blocking `run_quilt_preflight()` diagnostics (empty quilt, unassigned fabrics per layer, concept sketch colors, layer overlaps, pieced border whole-unit mismatches, tiny/sharp FPP pieces, blocks below recommended size, and Personal Stash shortfalls) surfaced in `PreflightCheckDialog` with layer jump, category filter, refresh, and report copy.
    - **Start Screen Quilt Archetypes (`operations/archetypes.py`, `ui/start_screen.py`):** Added 5 pre-built starter quilt archetypes (`Classic Sampler Quilt`, `Modern Negative-Space + Appliqué`, `Jelly-Roll Strip Quilt`, `On-Point Medallion`, `FPP Wall Hanging`) in `StartScreenDialog` alongside standard quilt sizes (`tests/ui/test_milestone33_cut_pieces_preflight_archetypes.py`).

25. **Milestone 25 — Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library *(Done)*:**
    - **Reusable `AppliqueMotif` Library & `MotifsDock`:** Added `BezierAnchor`, `MotifPiece`, and `AppliqueMotif` (`models/assets.py`), SQLite schema v6 (`storage/library/motifs.py`, 6 starter motifs in `starter_motifs.py`), `.graciemotif` pack I/O (`motif_io.py`), hole-aware `FreeformPolygon` serialization & rendering across Canvas/PNG/SVG/PDF (`OddEvenFill` / `fill-rule="evenodd"`), independent `MotifsDock` (`WINDOW_STATE_VERSION = 4`), and one-click canvas stamping (`ui/main_window/motifs.py`).
    - **Shapely-Powered Motif Designer Workshop (`ui/motif_designer/`, `geometry/applique_motif.py`):** Installed `shapely==2.2.0` (documented in `THIRD_PARTY_LICENSES.md`) and built interactive Bezier node/handle editing, preset shapes, color-slot painting, `4×`/`8×` radial symmetry stamping, Boolean Weld, Punch Hole, and Layered Underlap Bulk Trimming (`tests/ui/test_milestone25_applique_motif_studio.py`).

26. **Milestone 26 — Pieced Border Rotation, Symmetry & Whole-Unit Fitting *(Done)*:**
    - **Lock Unit Size & Fit Whole Units (Spacer Border Math):** Exact `pieced_unit_length_in`, live mismatch warning, and one-click **Fit Whole Units** spacer-border math.
    - **Unit Rotation, Symmetry, Overlap Order & Corner Modes:** Base/alternate/per-unit rotations, edge & around-quilt symmetry, butt-corner overlap orientations (`top_bottom_full`, `sides_full`, `pinwheel_*`), and `cornerstone` / `continuous` / `dedicated_corner` modes synced across canvas, exports, yardage, cutting checklist, and PDFs.

27. **Milestone 27 — Shared Layout Pattern, Symmetry & Scrappy Engine *(Done)*:**
    - **Unified Sequence, Symmetry & Scrappy Engine (`operations/pattern_engine.py`, `ui/pattern_layout_dialog.py`, `ui/main_window/pattern_fill.py`):** Added 9 sequence modes (`uniform`, `checkerboard`, `row_ab`, `col_ab`, `aab`, `abb`, `diagonal`, `brick`, `abc`), 7 symmetry modes (`pinwheel`, `mirror_h/v/4way`, `quilt_mirror_4way`, `alt_180`), and 4 deterministic/seeded scrappy cycle modes (`random`, `sequential`, `row_cycle`, `diagonal_cycle`) powered by M32 saved palettes & stash across full **Grid Layouts**, **Canvas Selections**, and **Pieced Borders** (`Edit → Layout Helpers`).
    - **Multi-Row Pieced Borders & Half-Unit Stagger (`BorderSpec.pieced_rows`, `geometry/border_pieced.py`, `ui/properties_panel/border_section.py`):** Stack 1–6 radial pieced border rows with per-row alternate rotation, radial mirroring, alternate-row half-unit stagger, center half-unit repeat offset, encoded row unit IDs (`encode_border_unit_index`), `.gracie` persistence, and **Scrappy Border Fabrics…** controls.

28. **Milestone 28 — Designer UX Consistency Pass & Shared Studio Shell *(Done)*:**
    - **Shared Designer Chrome (`ui/designer_common/`):** Extracted common tool rail, contextual options bar, resizable `QSplitter` inspector, zoom/pan controls, dynamic `> 6` color slots, Eyedropper (`I` / `Alt+Click`), `Hide Ref (H)`, spinbox-safe shortcut guard, and consistent **Save** / **Save As New** / **Save & Use/Place** footer semantics across Block Designer and FPP Designer.
    - **Code Modularity:** Split right-hand inspectors (`block_designer/inspector.py`, `fpp_designer/inspector.py`) so both designer dialogs stay under ~800 lines and are ready for Milestone 25 (Appliqué Motif Designer).

29. **Milestone 29 — Solid Color & Fabric Background Layers *(Done)*:**
    - **First-Class `BackgroundLayer`:** Polymorphic layer (`models/layers.py`, `BackgroundGraphicsItem`) supporting both Sketch solid colors and Library fabric swatches, `fit_to_canvas` (auto-tracking quilt dimensions) or custom rectangle bounds (for split backgrounds / medallion panels), `.gracie` persistence, canvas/PNG/SVG/PDF export, Colorways, Recolor (`BackgroundTarget`), and Duplicate Layer.
    - **Accurate Yardage Modes:** `yardage_mode` (`"whole_piece"` vs `"visual_only"`) so uncut appliqué/wholecloth backgrounds count full area in Yardage & Value Distribution while visual backdrops behind pieced grids never double-count fabric.

30. **Milestone 30 — Layer Relationships, Overlap Warnings & Grouping *(Done)*:**
    - **Grid-Bound Borders (`BorderSpec.target_layer_id`, `geometry/borders.py`):** Attach single or stacked `BorderLayer`s to a specific `GridLayer` (`sync_grid_bound_borders`) in `AddBorderDialog` and `PropertiesPanelWidget`, automatically following grid moves/resizes and detaching cleanly if the grid is deleted.
    - **Layer Grouping (`LayerGroup`, `operations/layer_relationships.py`, `ui/layers_panel*.py`):** Collapsible group folders in the Layers panel to move (z-order and spatial X/Y without double-shifting bound borders), hide/show, lock/unlock, rename, duplicate (remapping intra-group targets), or ungroup with full undo/redo and `.gracie` persistence.
    - **Non-Blocking Layer Overlap Warnings (`detect_layer_overlaps`):** Decomposes hollow borders into 4 edge strips so valid framing borders, `BackgroundLayer`, `ReferenceLayer`, and `FreeformLayer` never trigger false positives, while surfacing unexpected visible Grid/Border/FPP overlaps in a theme-aware banner and `Details ▾` quick-action menu.

31. **Milestone 31 — Strip Quilt Grids & Measurements *(Done)*:**
    - **Strip Quilt Geometry (`models/layers.py`, `geometry/grid/strip.py`, `storage/project_io.py`):** First-class `"strip"` grid (`StripGrid`) supporting 5 strip styles (`jelly_roll`, `brick`, `bargello`, `rail_fence`, `variable`), horizontal/vertical direction, precut presets (`1.5"` Honeybun, `2.5"` Jelly Roll, `3.5"`, `4.5"`, `5.0"`), variable widths/lengths, brick stagger, bargello amplitude, rail count, and 5 strip symmetry modes (`none`, `mirror_h`, `mirror_v`, `mirror_4way`, `wave_repeat`).
    - **WOF Strip Cutting & M32 Palette Fill (`operations/strip_cutting.py`, `operations/pattern_engine.py`, `operations/yardage.py`, `ui/`):** Added FFD Width-of-Fabric bin-packing (`compute_strip_cut_plan`) and Jelly Roll strip equivalents surfaced in `YardageDialog` & text reports, `fill_strip_grid_from_palette` powered by M32 saved `ColorPalette`s, symmetric click-painting, and strip controls in `NewQuiltDialog`, `AddGridLayerDialog`, `PropertiesPanelWidget`, and PNG/SVG export (`tests/ui/test_milestone31_strip_quilt_grids.py`).

32. **Milestone 32 — Reusable Color Palettes & Expanded Colorways *(Done)*:**
    - **Saved Color Palettes (`ColorPalette` / `ColorPaletteEntry`, SQLite schema v5 `storage/library/palettes.py`, `starter_catalog.py`):** First-class reusable palette assets with 5 curated starters, automatic Sketch Color fallback if linked fabrics are deleted, `PaletteBuilderDialog` (library, stash, quilt, photo, and 6 HSV/CIELAB harmony generators), and a sidebar `"Palettes"` tab (`SavedPalettesTabWidget`) supporting 1-click **Apply to Quilt / Selection** (`value_matched`, `slot_order`, `frequency`).
    - **Expanded Colorways Studio & Cross-Studio Capture (`operations/palettes.py`, `ui/colorways_studio.py`, `storage/export/image.py`):** Rebuilt `ColorwaysDialog` with swatch strip icons, thumbnail previews, rename/duplicate, palette-to-colorway generation (preserving `"Original"`), and a **Side-by-Side Compare** view with Grayscale Value Check (`render_colorway_thumbnail`), plus **Save as Palette…** hooks in Fabric Studio Compare Board, Hero Print Palette, and Photo-to-Quilt Studio v2.

34. **Milestone 34 — Studio Visual Identity, Theme Polish & Design Wall Mode *(Done)*:**
    - **Gracie Indigo Brand Theme & Chrome (`ui/theme.py`):** Warm cotton-linen / slate-charcoal palettes with Gracie Indigo accents (`#2B5B9E` / `#4F83CC`), neutral drafting surrounds, slim `QScrollBar` rules, typography/label roles (`muted`, `section`, `accent`, `numeric`), softer `QGroupBox` cards, `resolve_parent_palette()`, and `primary` / `danger` / `compact` button roles fixing compact button clipping (`100%`, WOF chips, `Full`).
    - **Canvas Drafting & Design Wall Mode (`Tab`):** 3-layer soft quilt drop-shadow (`canvas/render.py`), accent ruler hairline + floating `DesignWallOverlayBar` (`rulers.py`, `main_window/`) hiding docks/toolbars/rulers with Grayscale, Grid, Fit, Step Back (`~65%`), and Exit controls.
    - **Cross-Dialog Theme Consistency:** Migrated `PhotoToQuiltDialog`, `YardageDialog`, `SmartStashPlannerDialog`, `HeroPaletteDialog`, `StashManagerDialog`, `ExportPdfDialog`, `NewQuiltDialog`, `AddGridLayerDialog`, and `ScrappyRandomizeDialog` to `StudioPalette` tokens.

35. **Milestone 35 — Fabric Library Studio & Swatch Preview Refinement *(Done)*:**
    - **Resizable Full-Width Swatch Preview (`ui/swatch_importer/widgets.py`, `ui/fabric_manager/inspector.py`, `dialog.py`, `single_dialog.py`):** Full-width `SwatchTilePreviewWidget` with drag-to-pan, toggleable repeat seams, physical `swatch_scale_in` scale bar, double-click / `⤢` `SwatchLightboxDialog`, `QSettings`-persisted vertical `preview_splitter`, compact media strip, and live scale-bar sync across Fabric Studio & Swatch Import.
    - **Color Map & Compare Board Polish (`color_map.py`, `compare_board.py`):** Added drag-box/lasso multi-select (`select_in_rect` + Ctrl/Shift additive) and Dark/Medium/Light Value Distribution bar in Color & Value Map, plus slot badges and drag-to-reorder pinned fabrics (`reorder_pinned` / `order_changed`) in Compare & Audition.

36. **Milestone 36 — Photo-to-Quilt & Photo-to-FPP Studio v2 *(Done)*:**
    - **Perceptual OKLab, Prefix-Sum BSP & Focal Weighting (`operations/photo_quilt/color_ops.py`, `common.py`, `fpp_bsp.py`):** Added `numpy` dependency (also accelerating `storage/ruler_detect.py` FFT autocorrelation), perceptual OKLab color conversion & weighted k-means++ palette selection, vectorized sorted prefix-sum BSP sweeps across 10°/15° angles, and `FocusRegion` box/brush detail weighting.
    - **Expanded Mosaic Styles & Curation (`mosaic.py`, `fpp_bsp.py`):** Added Quarter-Square Triangle (`"qst"`), running-bond Brick (`"brick"`), and Hexagon (`"hex"`) mosaic styles alongside Square and HST, plus `locked_fabrics`, `excluded_fabrics`, `fabric_swaps`, `apply_mosaic_region_override`, and `apply_fpp_piece_override`.
    - **Modular Studio UI v2 (`ui/photo_quilt/`):** Replaced monolithic dialog with `QSplitter` studio shell (`dialog.py`, `controls_panel.py`), `PhotoCropFocusCanvas` (draggable crop, focus box/brush, live Brightness/Contrast/Saturation/bilateral Pre-Smooth), `PhotoResultPreviewCanvas` (real swatch textures via `build_fabric_brush`, Seam Lines, Grayscale Value Check, draggable Split Wipe, photo opacity overlay, click-to-reassign), `PaletteStripWidget` (Lock/Swap/Exclude + OKLab similarity picker), and cancelable `PhotoGenerationWorker` (`QThread`).
