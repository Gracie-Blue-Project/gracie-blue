# Gracie Blue

**Gracie Blue** is an early-beta (`v0.1.0-beta`), cross-platform desktop quilt design studio for **Windows, macOS, and Linux**.

It aims to be a practical, free, open-source workshop for designing traditional, modern, curved, appliqué, and Foundation Paper Pieced (FPP) quilts — without locking your designs, fabric stash data, or patterns behind a proprietary format or subscription.

![Gracie Blue Screenshot](assets/Gracie%20Blue%20Screenshot.png)

---

## Project Goals & Why It Exists

Quilters have plenty of mobile apps and a few expensive legacy desktop tools, yet very little software that works natively across **Linux, macOS, and Windows** with modern layer workflows, real fabric swatch scaling, FPP drafting, and transparent file formats.

Gracie Blue's goals are simple:

1. **Be genuinely useful at the cutting table:** Help plan quilt layouts, track real fabric swatches and yardage stash, test colors/value contrast, draft blocks and zero-Y-seam FPP templates, and generate cutting charts and 1:1 printable PDFs.
2. **Respect your work and data:** Store projects in plain, self-contained JSON (`.gracie`) alongside a local SQLite library (`library.db`) on your own machine — no cloud lock-in, accounts, or telemetry.
3. **Keep artist rights unambiguous:** Gracie Blue is open source under GNU GPLv3 (free for personal and commercial quilting alike), while every quilt, block, PDF, and image you create belongs **100% to you**.

---

## How It Was Built (Honest Development Notes)

Gracie Blue is an independent, human-directed project developed heavily in collaboration with **AI coding agents**, using **Python 3.13**, **PySide6 (Qt / QtPdf)**, **Pillow**, **NumPy**, **Shapely**, **OpenCV (`opencv-python-headless`)**, and **SQLite**.

It is important to be upfront about what that means today:

- **Fast breadth, active polish:** Using AI agents under human direction made it possible for a small effort to build a wide feature set quickly, backed by an automated `pytest` suite (460+ tests) and `ruff` linting.
- **Expect rough edges:** Gracie Blue is **early beta software**, not a decades-old commercial suite. UI ergonomics, dialogs, edge-case geometry, and specialty cutting math are still being refined as real people test them.
- **Verify before you cut:** Automated tests catch regressions in math and UI state, not every real-world quilting nuance. Always inspect printed 1:1 templates (with the ruler/calibration check) and double-check yardage/cutting counts before cutting expensive fabric.

Feedback, bug reports, and "this workflow feels clunky" notes from actual quilters are the most valuable contribution you can make right now.

---

## What's Built So Far (Current Beta Scope)

- **Start Screen & Quilt Archetypes:** Quick-start templates for Traditional Grid, Medallion, Strip/Bargello, Modern Appliqué, Photo Quilt, and more, plus bundled example quilts (**File → Open Example Quilt…**).
- **Layouts, Grids & Layers:** Square grids with sashing & cornerstones, 45° On-Point settings, Modular snapping grids, **Strip Quilt grids** (Jelly Roll / Bargello strip math), Hexagons, Diamonds, Triangles, and Double Wedding Ring tessellations; plus **Document Canvas Background** (display color or optional wholecloth fabric), Stacked & **Multi-Row Pieced/Shaped Borders** (grid-bound), Freeform/Appliqué, Reference Tracing, and FPP layers with **Layer Groups**, overlap warnings, and visibility/solo/lock/opacity controls.
- **Dedicated Workshops:**
  - **Block Designer Studio:** Straight and Bezier curved drafting, **5 precision drafting grids** (Rectangular, Physical Inch, 45° Octagonal, Polar, 60° Isometric), **layered magnetic snaps** (vertices, intersections, midpoints/thirds, ruler guides, construction lines & compass circles, `Alt` suspend, `Shift` angle lock, numeric type-while-dragging HUD), vertex editing & parallel seam offset, sub-unit stamps (`HST`, `QST`, `FG`, Square-in-Square, Hourglass, Strip Set) with span drag, 8 symmetry modes, sewability warning overlay, SVG import, and live `2×2` / `3×3` previews.
  - **FPP Designer Workshop:** Straight-line Foundation Paper Piecing with live zero-Y-seam checks, automatic & **manual click-to-order sewing sequence**, **5 precision drafting grids**, layered snaps, construction lines/circles, parallel seam offset & zero-Y-seam parallel seam sliding, one-click section splitting, `Rotate 4` & `8-Way Oct` symmetry, reference photo tracing with **Sobel edge-detection overlay**, and mirrored 1:1 PDF templates with seam allowances.
  - **Appliqué Motif Designer:** Precision vector cubic-Bezier motif studio with **5 drafting grids**, layered magnetic snaps, construction lines/circles, live inch HUD, Space/middle-mouse panning, bounding-box scale/rotate handles, Flip/Mirror/Radial symmetry, Duplicate/Align/Distribute, live click-drag Bezier handles, smooth/corner & insert/delete nodes, **needle-turn seam allowance preview (`3/16"` / `1/4"`)**, **photo/PDF reference tracing with Sobel edges**, **SVG shape import**, **real fabric swatch auditioning + Eyedropper**, and **Save / Save As New / Save & Stamp**.
  - **Fabric Library Studio & Swatch Importer:** Local library (`library.db`) with brand/tag/stash search, swatch crop box, manual scale, automatic ruler detection & cropping, **OpenCV Auto-Flatten** (cutting-mat grid & 4-corner perspective unwarp), zoomable thumbnails and tile repeat previews, color/value map, side-by-side 2×2 block auditioning, **126-swatch Studio Solid Color Cards & CSV/JSON importer**, and **Reusable Color Palettes & Palette-to-Colorway comparisons**.
- **Signature Quilter Workflow & Realism:** **Fabric & Seam Visual Realism** (`Ctrl+Shift+T` cotton weave texture, pressed-seam bevels, running/continuous/triple-bean stitch styles & dimple shadows), **Main-Canvas Smart Guides** with physical-inch distance callouts and single-item align-to-canvas, **Interactive On-Canvas Fussy-Cut Loupe** (hover print ring, drag pan, wheel scale / `Shift+Wheel` rotate, 4×/6×/8× kaleidoscope preview), **1-Click Sketch-to-Fabric Matcher** (OKLab ΔE ranking, stash sufficiency filter & shopping list), and **Direct Multi-Page PDF Pattern Import** (`QtPdf` at exact `1:1` physical scale into Reference Tracing Layers, FPP Designer, and Block Designer).
- **Sewing-Room Tools & Exports:** Live yardage estimates with **Smart Rotary Sub-Cut Math** (2-at-a-time HST / Magic 8, 4-at-a-time No-Waste Flying Geese, Hourglass QST & WOF strip-sets), visual 42" WOF strip cutting diagrams, interactive Cutting Mat Checklists, Personal Stash tracking & Stash Planner, **Pre-Flight Quilt Check**, Photo-to-Quilt / Photo-to-FPP wizards, Colorways, History timeline with pinned named snapshots, and **PNG / SVG / Summary PDF / Tiled 1:1 Template PDF / Mirrored FPP PDF / Nested SVG & DXF Cut-Sheet** exports (for Cricut, Silhouette, and laser cutters).

---

## What's Next (Road to 1.0)

Core features are now frozen as Gracie Blue finishes refinement toward `v1.0.0` (see [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/WISHLIST.md](docs/WISHLIST.md)):

- **R5 — Documentation, Examples & In-App Help Sync** (`docs/USER_GUIDE.md`, keyboard shortcuts, updated example quilts)
- **R6 — Code Health, Final Bug Bash & `v1.0.0` Release Candidate** (module cleanup, cross-platform bundle verification, `v1.0.0`)
- **Post-1.0 Exploratory** (Plugin / module system, Pantograph designer & I/O, and remaining items in [docs/WISHLIST.md](docs/WISHLIST.md))

---

## Download for Testers (Windows, macOS & Linux)

Grab the latest pre-built package from the **[Releases](../../releases)** page:

| Platform | Package | How to Run |
| --- | --- | --- |
| **Windows (x64)** | `GracieBlue-*-Windows-x64.zip` | Extract the ZIP and double-click `GracieBlue.exe`. |
| **macOS (Apple Silicon)** | `GracieBlue-*-macOS-arm64.dmg` | Open the DMG, drag **Gracie Blue** to Applications, then launch. |
| **Linux (x86_64)** | `GracieBlue-*-Linux-x86_64.AppImage` | Mark executable (`chmod +x GracieBlue-*.AppImage`) and run. *(A `.tar.gz` bundle is also provided.)* |

> **First-Run Note (Unsigned Beta Builds):**
> Beta test builds are not signed with paid Apple or Microsoft developer certificates yet:
> - **Windows SmartScreen:** Click **More info → Run anyway**.
> - **macOS Gatekeeper:** Right-click **Gracie Blue.app → Open** (or run `xattr -cr "/Applications/Gracie Blue.app"` in Terminal if macOS reports the app is damaged or unverified).

---

## Documentation & Testing

- **In-App Help:** Press **`F1`** or open **Help → User Guide…** inside Gracie Blue.
- **User Guide:** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Tester Walkthrough & QA Checklist:** [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md)
- **Fabric Swatch Capture Guide:** [docs/SWATCH_CAPTURE_GUIDE.md](docs/SWATCH_CAPTURE_GUIDE.md)
- **Roadmap & Wishlist:** [docs/ROADMAP.md](docs/ROADMAP.md) · [docs/WISHLIST.md](docs/WISHLIST.md)

---

## Running From Source (Developers)

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run gracie-blue
```

Run lint and the automated test suite:

```bash
uv run ruff check .
QT_QPA_PLATFORM=offscreen uv run pytest -q
```

---

## License & Artist Rights

- **Software License:** Gracie Blue is licensed under the **[GNU General Public License v3.0](LICENSE)** (`GPL-3.0-or-later`). You may use Gracie Blue freely for personal, educational, or commercial quilting work. Any distributed modifications or derivative software must remain open source under the same GPLv3 terms so improvements stay free for everyone.
- **Your Quilts & Artwork Belong 100% to You:** See [NOTICE](NOTICE). Any quilts, `.gracie` project files, block designs, exported PNG/SVG artwork, and printed PDFs you create with Gracie Blue belong entirely to you — you may freely share, exhibit, teach with, or sell physical quilts and patterns you design yourself.
- **Third-Party Libraries:** See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for PySide6 (Qt / QtPdf / LGPLv3), Pillow, NumPy, Shapely, and OpenCV notices.

---

## Feedback & Contact

- **Bug Reports & Suggestions:** Please open an issue on the GitHub **Issues** tab.
- **Direct Contact:** [graciebluequiltstudio@proton.me](mailto:graciebluequiltstudio@proton.me)
