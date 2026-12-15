# Gracie Blue — Tester Guide & Walkthrough Checklist

Welcome! This guide is designed so you can test **Gracie Blue** either with a quick **5-minute sanity check** or by working through individual areas at your own pace.

- **Don't feel pressured to test everything at once.** Pick the sections you care about most (or just run the 5-Minute Smoke Test after a new beta build).
- **Check off boxes (`[x]`)** as you go and note anything broken, slow, or confusing using the short template at the bottom.

---

## How to Launch

- **Pre-built Beta Package:**
  - **Windows:** Extract the `.zip` and double-click `GracieBlue.exe` (*More info → Run anyway* if SmartScreen prompts).
  - **macOS:** Open the `.dmg`, drag **Gracie Blue** to Applications, then Right-click → **Open** on first run.
  - **Linux:** `chmod +x GracieBlue-*.AppImage && ./GracieBlue-*.AppImage`
- **From Source (Developers):**
  ```bash
  uv run gracie-blue          # Full quilt design studio
  uv run gracie-blue --fpp    # Launch directly into FPP Designer Workshop
  ```

---

## Quick Smoke Test (5 Minutes)

Run these 8 quick steps first to confirm basic stability on your system:

1. **Startup & Example Quilt:** Launch Gracie Blue. On the Welcome screen, open the starter example quilt (or choose **File → Open Example Quilt…**). Verify blocks, borders, and fabrics render crisply.
2. **Place, Recolor & Undo:** Press `B` (Place Block), click a cell to stamp a block, press `G` (Recolor), click a patch to change fabric, then press `Ctrl+Z` / `Ctrl+Shift+Z`.
3. **Theme & Units:** Switch **Settings → Theme → Dark Studio** and back to **Light Studio**, then switch **Settings → Display Units** (`in` / `cm` / `mm`). Confirm rulers and icons stay readable.
4. **Layers & Properties:** Lock the active grid layer in the **Layers** panel, confirm the amber **Unlock** banner appears in **Properties**, and click **Unlock**. Try right-clicking a layer → **Solo Layer**.
5. **History Snapshot:** Make two edits, press `Ctrl+Alt+S` (**Edit → Save History Snapshot…**), make another edit, then double-click your pinned snapshot in the **History** tab (behind **Layers**) to restore it.
6. **Fabric Zoom & Library Studio:** Drag the **Thumb** slider (`24–96 px`) on the **Fabrics** tab, then press `Ctrl+Shift+L` to open **Fabric Library Studio** and browse Gallery / Color Map / Compare modes.
7. **Yardage & Export:** Open **Pattern → Planning & Calculators → Yardage & Cutting List…**, check the yardage summary and **WOF Cutting Diagrams**, then export one **PNG Image** (`File → Export`).
8. **Save & Reopen:** Save to a `.gracie` file (`Ctrl+S`), close and reopen it (`Ctrl+O`), and verify your layers and fabrics load identically.

If all 8 steps work cleanly, the build is healthy for everyday testing.

---

## Feature-by-Feature Checklists

### 1. Canvas Navigation, Workspaces & Help
- [ ] **Zoom & Pan:** Mouse wheel zooms smoothly; `Space + Drag` or middle-mouse pans; `Ctrl+0` fits quilt to view.
- [ ] **Rulers & Status Bar:** Rulers track cursor coordinates accurately in `in`, `cm`, and `mm`; bottom status bar shows `L / M / D` Value Bar and live `Stash` coverage pill.
- [ ] **Workspaces:** Try **View → Workspace → Color & Value Check** (switches to grayscale) and **Canvas Focus (`Tab`)** to hide docks; press `Tab` again to restore.
- [ ] **In-App Help:** Open **Help → User Guide… (`F1`)** and **Help → Keyboard Shortcuts… (`?`)**; search for `"fussy cut"` and test Light/Dark readability.

### 2. Quilt Grids, Modular Layout & Curved Tessellations
- [ ] **Square Grid & Sashing:** Create a quilt (`Ctrl+N`), fill a few cells (`B`), press `R` (Rotate) or `E` (Clear Cell), and expand **Sashing & Cornerstones** in **Properties**.
- [ ] **On-Point (`45°`) Grid:** Add/create an On-Point grid and check **Yardage & Cutting List…** for **On-Point Setting & Corner Triangles** cutting square dimensions.
- [ ] **Modular Snapping Layout:** Create a **Modular** grid (`Layer → Add Custom Grid Layer…`), place mixed sizes (e.g. `12"` next to `6"`), confirm seam-to-seam snapping, toggle **Snap Together**, and test **Layer → Convert Square Grid to Modular Layout** on a square grid.
- [ ] **Fabric-First Tessellations:** Test **Hexagon (EPP)**, **60° Triangle**, **60° Diamond**, and **Double Wedding Ring** (drag-paint fabrics with `B`, try Region recoloring with `G`).
- [ ] **Curved Grids:** Create **Clamshell**, **Apple Core**, or **Tumbler**; drag-paint fabrics, test **Fill Alternating**, and export **1:1 Curved & Shaped Grid Templates (PDF)** (`File → Export`).

### 3. Layers, Backgrounds, Borders & Properties Panel
- [ ] **Keyboard Shortcuts in Layers Tree:** Select a layer row and press `Space` (toggle visibility), `F2` (rename), and `Delete` (remove when > 1 layer remains).
- [ ] **Context Menu Bulk Controls:** Right-click a layer → test **Solo Layer (Toggle Others)** (runs once to isolate, again to restore), **Show All Layers**, and **Unlock All Layers**.
- [ ] **Background Layers (`Layer → Add Background Layer`):** Pick a Solid or Fabric swatch, test **Fit to Quilt Canvas** vs. custom rectangle bounds, and switch between **Whole Piece** vs. **Visual Only** yardage mode.
- [ ] **Stacked & Shaped Borders (`Layer → Add Border Layer…`):** Test **Butt**, **Mitered**, **Cornerstone**, and **Pieced** borders; try **Scalloped** or **Sawtooth** outer edges and inspect exports.
- [ ] **Properties Panel Ergonomics:** Check compact **Canvas Size (`W × H`)** + live dimensions summary in the **Quilt Canvas** header, and verify the **Locked** banner's 1-click **Unlock** button works reliably.

### 4. History Timeline & Pinned Snapshots
- [ ] **Navigation & Tooltips:** Make 4–5 edits, open the **History** tab (tabbed behind **Layers**), hover steps to verify timestamps, and click any row to jump directly.
- [ ] **Step Filter:** Type in `"Filter history steps…"` and click a filtered row — verify it still jumps to the exact underlying step index cleanly.
- [ ] **Right-Click Step Actions:** Right-click a step row → test **Jump to This State**, **Save Snapshot Here…**, **Rename Step…**, and **Delete States After This**.
- [ ] **Pinned Snapshots (`Ctrl+Alt+S`):** Save 2 named snapshots, undo back to step 1 and make a new branching edit — confirm your **Pinned Snapshots** section stays intact and double-clicking a snapshot restores it as a new undoable edit.
- [ ] **Initial State & Clear History:** Click **Jump to Initial State** and **Clear History** (`Edit → Clear History`) and confirm pinned snapshots remain preserved.

### 5. Fabric Palette, Thumbnail Zoom, Swatch Crop & Ruler Calibration
- [ ] **Palette Search, Filters & View:** Search fabrics, sort by Name / Hue / Light → Dark, filter by Favorites / Stash / Brand / Tags, and switch between **List** and **Grid** view.
- [ ] **Thumbnail Zoom:** Drag the **Thumb** slider (`24–96 px`) or press **`Ctrl+Scroll`** over the fabric list in both List and Grid view.
- [ ] **Swatch Importer Crop & Lighting (`Library → Fabrics & Swatches → Import / Add Fabric Swatch…`):**
  - Open or paste (`Ctrl+V`) a fabric image.
  - Drag the **8-handle Crop Box**; test **1:1 Square** lock on and off.
  - Try **4-Corner Perspective Straighten**, **White-Balance Eyedropper**, and **Level uneven lighting**.
- [ ] **Ruler Calibration & Repeat Preview Zoom:**
  - Load a swatch photo with a quilting ruler along one edge and test **Auto-Detect Ruler** + **Crop Ruler Out** (plus manual `in`/`cm` width entry).
  - Zoom the live **`3×3` Tile Repeat Preview** (`0.5×–3.0×`) via scroll wheel or `−` / `100%` / `+` buttons to verify seamless tiling and motif scale.

### 6. Fabric Library Studio (`Ctrl+Shift+L`) & Personal Stash
- [ ] **Library Studio Modes:** Open **Fabric Library Studio** (`Ctrl+Shift+L` or header button) and test all 5 rail modes (`Gallery`, `Color & Value Map`, `Compare & Audition`, `Stash View`, `Cleanup & Tags`).
- [ ] **Gallery & Stash Zoom:** Use the Gallery **Tile** slider (`48–180 px`) and `Ctrl+Scroll` in Gallery and Stash View; zoom the inspector's live preview (`−` / `100%` / `+`) and test **Crop & Scale…** on an existing fabric.
- [ ] **Delete & Restore Starter Fabrics:** Delete a test fabric from **Library Studio** or sidebar palette (`Delete` / right-click), reopen the app or inspect **Cleanup & Tags**, confirm it stays deleted, and test **Restore Starter Fabrics**.
- [ ] **Compare & ΔE Contrast:** Pin 2–4 fabrics to **Compare**, switch between audition blocks, and check grayscale contrast readability.
- [ ] **Personal Stash (`Library → Personal Fabric Stash…`):** Add yardage using shorthand (e.g. `2.5 yd 44" bin A3 prewashed` or `3 fq bin B1`), test precut bundles, CSV import/export, and the **Smart Stash Matcher & Planner (`Ctrl+Shift+M`)**.

### 7. Block Designer (`Ctrl+B`) & FPP Designer Workshop (`Ctrl+Shift+F`)
- [ ] **Block Designer (`Ctrl+B`):** Draw straight seams (`S`), curved Bezier seams (`C`), stamp sub-units (`U`), erase seams (`E`), paint slots (`P`), sample with Eyedropper (`I` / `Alt+Click`), test symmetry modes (`Mirror`, `4-Way Rotate`, `8-Way`) and `2×2` / `3×3` repeat preview, then **Save** and **Save & Use**.
- [ ] **Rectangular & Polygon Blocks:** Draft a non-square block (`2×1` or `3×4`) or Hexagon/Triangle block and stamp it onto matching grids.
- [ ] **FPP Designer (`Ctrl+Shift+F` or `--fpp`):**
  - Load a reference photo (**Adjust Photo (`M`)** → **Set & Crop Photo**, toggle **Hide Ref (`H`)**).
  - Draw **Split Lines (`S`)**, assign sections (`A` / keys `1`–`6`), deliberately create a 3-way Y-seam inside one section to verify the **red Y-Seam warning**, fix it by splitting sections, paint fabrics (`P`), step through sewing order, and export **Mirrored FPP PDF…**.

### 8. Photo-to-Quilt & Photo-to-FPP Studio
- [ ] **Open Studio (`Pattern → Photo-to-Quilt Studio…`):** Load a colorful photo.
- [ ] **Mosaic Tab:** Test **Pixel Squares** vs. **HST** with dithering and **Personal Stash Only** matching; click **Create Mosaic Quilt**.
- [ ] **Geometric FPP Tab:** Test **Organic Shapes (Auto-Angles)** and **Regular Grid Sections** (up to `8×8`); confirm `✓ Zero Y-seams`, adjust **Min Piece Size**, export FPP PDF, and try **Open in FPP Designer…**.

### 9. Freeform Appliqué, Fussy Cutting & Colorways
- [ ] **Freeform Appliqué (`P`):** Add a Freeform layer, stamp preset shapes, trace a polygon (with **Smooth Curve**), test **Import SVG** and **Add Text / Monogram**, drag/scale/rotate with `V`, and double-click to edit nodes (**Edit Points**).
- [ ] **Fussy Cutting (`Shift+F` or Right-Click):** Shift/rotate/scale/mirror a patterned swatch inside a patch, check dashed `1/4"` seam allowance & crosshair guides, and apply to **Matching Blocks**.
- [ ] **Color Harmony (`Pattern → Color & Fabric Tools`):** Test **Saved Colorways…** + **A/B Toggle Next Colorway (`Ctrl+Shift+C`)**, **Extract Palette From Hero Print…**, and **Match Sketch Colors to Real Fabrics…**.

### 10. Yardage, Cutting Checklist, Spec Card & Exports
- [ ] **Project Spec Card (`File → Project Spec Card…`):** Fill out quilt metadata and check **Quilt Label Preview**.
- [ ] **Yardage & Cutting Mat Checklist (`Pattern → Planning & Calculators → Yardage & Cutting List…`):** Inspect `1/8 yd` totals, WOF bolt packing diagrams, check off several cut strips, test **Deduct from Stash**, save/reopen `.gracie` and verify checked strips persist.
- [ ] **All Exports (`File → Export`):** Test **PNG Image**, **SVG Vector**, **Summary & Cutting PDF**, **1:1 Tiled Printable PDF (`Ctrl+P`)**, **1:1 Appliqué Templates PDF**, **Mirrored FPP Templates PDF**, and **Portable Project Bundle (`.gracie`)**.

---

## Quick Bug / Feedback Report Template

Copy and fill this out for any issue or rough edge (submit via GitHub **Issues** or email `graciebluequiltstudio@proton.me`):

```text
OS & Version:        (e.g., Linux Ubuntu 24.04 / Windows 11 / macOS 15 arm64)
App Version / Commit: (shown in Help -> About Gracie Blue)
Area / Section:      (e.g., Section 5 - Ruler Calibration)
Severity:            [ ] Bug / Crash   [ ] Wrong Math   [ ] UI / UX Clunky   [ ] Idea

Steps to Reproduce:
1.
2.
3.

What Happened:

What You Expected:
```
