# Gracie Blue — Architecture & Active Roadmap

Cross-platform desktop quilt design studio built with Python 3.13, PySide6 (`QGraphicsScene`/`QGraphicsView`), Pillow, and SQLite (`uv`, `ruff`, `pytest`).

For completed Milestones 1–23, SQLite schema (`library.db`), and `.gracie` JSON specs, see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md). For unpromoted ideas and testing notes, see [WISHLIST.md](WISHLIST.md).

---

## Core Architecture Summary
1. **Hybrid Storage:** Central SQLite asset library (`library.db` — fabrics, stash, blocks, FPP patterns) + self-contained `.gracie` JSON quilt files (snapshotting used assets with `source_library_id` so old files never break).
2. **Layer Stack:** Ordered polymorphic layers (`grid`, `border`, `freeform`, `reference`, `fpp`) stored in quilt inches (`display_units` switches `in`/`mm`).
3. **Normalized Blocks & 4-Scope Recoloring:** Block patches use `[0.0, 1.0]` coordinates and integer `color_slot`s; fabric lookup resolves `patch_overrides` → `slot_fabrics` → fallback swatch across `patch`, `block`, `layer`, and `all_layers`.
4. **Managed Swatch Store:** Deduplicated SHA-256 tiles (`tiles/<hash>`) + `128×128` thumbnails (`thumbs/<hash>`), FTS5 search, and personal stash tracking (`stash_items` / `stash_transactions`).

---

## Planned Work — Phase 5 (Milestones 24–27)

*Milestones 1–23 are complete; see [history/MILESTONES_DONE.md](history/MILESTONES_DONE.md).*

24. **Milestone 24 — Laser Cutter & Digital Cutter Nested Cut-Sheet Export (SVG / DXF) *(Planned)*:**
    - **2D Nested Cut-Sheet Engine:** Collect all quilt pieces grouped by fabric with configurable seam allowance and kerf spacing, and tightly 2D-nest polygons (squares, triangles, diamonds, hexagons, curves, appliqué, FPP pieces) onto user-specified bed/fabric sheet dimensions (auto-paginating across sheets).
    - **Grain Direction & Dog-Ear Controls:** Straight-of-grain locking (`0°/180°`), `90°` rotation, or free rotation for non-directional fabrics, plus optional dog-ear / sharp-tip blunting.
    - **Color-Coded Laser / Plotter SVG & DXF Output:** Hairline **Cut** outlines (`#FF0000`), optional **Score / Etch** seam-line guides (`#0000FF`), piece ID labels, and a `1"` calibration square in **SVG** and **DXF** (`File → Export → Export Laser / Digital Cutter Cut-Sheets…`).

25. **Milestone 25 — Dedicated Appliqué Motif Designer Workshop & Reusable Motifs Library *(Planned)*:**
    - **Reusable `AppliqueMotif` Library & Palette Tab:** Store multi-piece appliqué motifs as first-class assets in SQLite alongside Blocks and FPP Patterns, with a dedicated **Motifs** tab in the Library palette, starter motifs, `.graciemotif` pack import/export, and one-click stamping & recoloring onto Freeform layers.
    - **Appliqué Motif Designer Workshop:** Focused vector workshop dialog (matching Block Designer and FPP Designer) with Bezier curve handles, `4×` / `8×` radial wreath symmetry, Grouping/Ungrouping, Boolean Weld & Punch Hole, and optional underlap bulk-trimming.

26. **Milestone 26 — Pieced Border Rotation, Symmetry & Whole-Unit Fitting *(Planned)*:**
    - **Lock Unit Size & Fit Whole Units (Spacer Border Math):** Keep every unit at the exact `pieced_unit_length_in` on all edges, show a live mismatch warning, and provide one-click **Fit Whole Units** spacer-border math so both directions take exact whole units.
    - **Unit Rotation Controls:** Base Rotation (`0°/90°/180°/270°`), Alternate Rotation (every other unit `90°` or `180°`), and per-unit click-to-rotate overrides (`pieced_unit_overrides`).
    - **Symmetry Modes:** Edge Symmetry (`None`, `Mirror at Center Inward/Outward`, optional dedicated Center Unit) and Around-Quilt Symmetry (`Rotational` vs. `Mirror`).
    - **Butt-Corner Strip Orientation (Overlap Order):** `Top & Bottom Full Width` (current), `Sides Full Length`, and `Pinwheel / Partial Seam`, updating `.gracie`, canvas/export rendering, Yardage Estimator, Cutting Mat Checklist, and Pattern PDF.
    - **Corner-Turn Behavior:** `Cornerstone Block`, `Continuous`, and `Dedicated Corner Unit` with full rendering and yardage/cutting updates.

27. **Milestone 27 — Pieced Border Sequences, Scrappy Cycling & Multi-Row Borders *(Planned)*:**
    - **Repeat Sequences:** Alternate two or more Library blocks (`A-B`, `A-A-B`, etc.).
    - **Scrappy Fabric Cycling:** Per-slot fabric lists cycling sequentially or drawing seeded-randomly from a fabric set or personal stash.
    - **Multi-Row Pieced Borders & Half-Unit Offset:** Stack 2+ rows of units per border layer with per-row rotation/mirroring, plus half-unit repeat offset so units center on each edge.
