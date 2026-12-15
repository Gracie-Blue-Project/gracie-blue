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

Gracie Blue is an independent, human-directed project developed heavily in collaboration with **AI coding agents**, using **Python 3.12+**, **PySide6 (Qt)**, **Pillow**, and **SQLite**.

It is important to be upfront about what that means today:

- **Fast breadth, active polish:** Using AI agents under human direction made it possible for a small effort to build a wide feature set quickly, backed by an automated `pytest` suite (330+ tests) and `ruff` linting.
- **Expect rough edges:** Gracie Blue is **early beta software**, not a decades-old commercial suite. UI ergonomics, dialogs, edge-case geometry, and specialty cutting math are still being refined as real people test them.
- **Verify before you cut:** Automated tests catch regressions in math and UI state, not every real-world quilting nuance. Always inspect printed 1:1 templates (with the ruler/calibration check) and double-check yardage/cutting counts before cutting expensive fabric.

Feedback, bug reports, and "this workflow feels clunky" notes from actual quilters are the most valuable contribution you can make right now.

---

## What's Built So Far (Current Beta Scope)

- **Layouts, Grids & Layers:** Square grids with sashing & cornerstones, 45° On-Point settings, Modular snapping grids, Hexagons, Diamonds, Triangles, and Double Wedding Ring tessellations; plus Background, Stacked Border (solid or pieced), Freeform/Appliqué, Reference Tracing, and FPP layers with visibility/solo/lock/opacity controls.
- **Dedicated Workshops:**
  - **Block Designer Studio:** Straight and Bezier curved drafting, sub-unit stamps, 8 symmetry modes, SVG import, and live `2×2` / `3×3` previews.
  - **FPP Designer Workshop:** Straight-line Foundation Paper Piecing with live zero-Y-seam checks, automatic valid sewing order (`A1, A2…`), reference photo tracing, and mirrored 1:1 PDF templates with seam allowances.
  - **Fabric Library Studio & Swatch Importer:** Local library (`library.db`) with brand/tag/stash search, swatch crop box, manual scale or automatic ruler detection & cropping, zoomable thumbnails and tile repeat previews, color/value map, and side-by-side 2×2 block auditioning.
- **Sewing-Room Tools & Exports:** Live yardage estimates, visual 42" WOF strip cutting diagrams, interactive Cutting Mat Checklists, Personal Stash tracking & Stash Planner, Photo-to-Quilt / Photo-to-FPP wizards, Colorways, History timeline with pinned named snapshots, and PNG / SVG / Summary PDF / Tiled 1:1 Template PDF / Mirrored FPP PDF exports.
- **Bundled Starter Example Quilt:** Open **File → Open Example Quilt…** to explore a working layout immediately.

---

## What's Still Rough or Planned

Some panels and workflows are actively being simplified, and several major capabilities are still ahead on [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/WISHLIST.md](docs/WISHLIST.md):

- **Layer Relationships & Grouping** (grid-bound borders, grouped transforms, overlap warnings)
- **Expanded Sequence/Symmetry & Strip Quilt Grids** (multi-row pieced borders, jelly-roll/bargello strip math)
- **Reusable Color Palettes & Palette-to-Colorway Comparisons**
- **Dedicated Appliqué Motif Designer**, **Pre-Flight Quilt Check**, and **Nested SVG/DXF Cut-Sheet Export**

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

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/):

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
- **Third-Party Libraries:** See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for PySide6 (Qt / LGPLv3) and Pillow notices.

---

## Feedback & Contact

- **Bug Reports & Suggestions:** Please open an issue on the GitHub **Issues** tab.
- **Direct Contact:** [graciebluequiltstudio@proton.me](mailto:graciebluequiltstudio@proton.me)
