# Gracie Blue

**Gracie Blue** is a cross-platform quilt design studio for planning traditional, modern, curved, appliqué, and Foundation Paper Pieced (FPP) quilts — complete with exact yardage, WOF cutting diagrams, personal stash planning, fussy cutting, photo conversion, and 1:1 printable templates.

Built for quilters and textile artists on **Windows, macOS, and Linux**.

---

## Key Features

- **Flexible Quilt Layouts:** Square grids with sashing & cornerstones, 45° On-Point settings (with automatic side/corner setting triangle math), Modular mixed-size snapping grids, English Paper Piecing (EPP) Hexagons, Diamonds, Triangles, and Double Wedding Ring tessellations.
- **Stacked Borders & Freeform Appliqué:** Multi-layer solid or pieced borders (butt, mitered, or cornerstone corners), custom polygon & motif appliqué layers, translucent reference tracing underlays, and non-destructive quilting stitch previews.
- **Block Designer Studio:** Draft straight and Bezier curved blocks with sub-unit stamps, 8 symmetry modes, SVG import, and live `2×2` / `3×3` quilt repeat previews.
- **Foundation Paper Piecing (FPP) Workshop:** Vector straight-line FPP drafting with **live zero-Y-seam validation**, automatic valid sewing order (`A1, A2…`), unmodified photo tracing with interactive Set & Crop, and 1:1 mirrored PDF templates with angled `1/4"` seam allowances.
- **Photo-to-Quilt & Photo-to-FPP Wizard:** Convert any photograph into a pixel/HST mosaic quilt or an organic non-grid zero-Y-seam geometric FPP pattern matched to your fabric library or personal stash.
- **Fabrics, Fussy Cutting & Color Harmony:** Calibrated patterned swatch import, interactive fussy cutting (drag/rotate/scale/mirror with `1/4"` seam guides), saved colorways, grayscale value checks, and hero-print palette extraction.
- **Sewing-Room Planning & Printing:** Exact yardage & cutting lists, visual 42" WOF cutting diagrams, interactive Cutting Mat Checklists, Personal Fabric Stash & Smart Stash Planner, Project Spec Cards, and PNG / SVG / Pattern Summary PDF / Tiled 1:1 Template PDF / Mirrored FPP PDF exports.
- **Bundled Starter Example Quilt:** Open via **File → Open Example Quilt…** to explore a clean starter layout right away.

---

## Download for Testers (Windows, macOS & Linux)

Grab the latest pre-built package from the **[Releases](../../releases)** page:

| Platform | Package | How to Run |
| --- | --- | --- |
| **Windows (x64)** | `GracieBlue-*-Windows-x64.zip` | Extract the ZIP and double-click `GracieBlue.exe`. |
| **macOS (Apple Silicon)** | `GracieBlue-*-macOS-arm64.dmg` | Open the DMG, drag **Gracie Blue** to Applications, then launch. |
| **Linux (x86_64)** | `GracieBlue-*-Linux-x86_64.AppImage` | Mark executable (`chmod +x GracieBlue-*.AppImage`) and run. *(A `.tar.gz` bundle is also provided.)* |

> **First-Run Note (Unsigned Beta Builds):**
> Because beta test builds are not yet signed with paid Apple/Microsoft certificates:
> - **Windows SmartScreen:** Click **More info → Run anyway**.
> - **macOS Gatekeeper:** Right-click **Gracie Blue.app → Open** (or run `xattr -cr "/Applications/Gracie Blue.app"` in Terminal if macOS reports the app is damaged/unverified).

---

## Documentation & Testing

- **In-App Help:** Press **`F1`** or open **Help → User Guide…** inside Gracie Blue.
- **User Guide:** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Tester Walkthrough & QA Checklist:** [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md)
- **Fabric Swatch Capture Guide:** [docs/SWATCH_CAPTURE_GUIDE.md](docs/SWATCH_CAPTURE_GUIDE.md)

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
uv run pytest -q
```

---

## License & Artist Rights

- **Software License:** Gracie Blue is licensed under the **[PolyForm Noncommercial License 1.0.0](LICENSE)** (`PolyForm-Noncommercial-1.0.0`). You are free to use, study, modify, and share the software for any non-commercial purpose (personal, hobbyist, educational, or nonprofit). Commercial sale, paid redistribution, or commercial hosting of the software itself is not permitted.
- **Your Quilts & Artwork Belong 100% to You:** See [NOTICE](NOTICE). Any quilts, `.gracie` project files, block designs, exported PNG/SVG artwork, and printed PDFs you create with Gracie Blue belong entirely to you — you may freely share, exhibit, teach with, or sell physical quilts and patterns you design yourself.
- **Third-Party Libraries:** See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for PySide6 (Qt / LGPLv3) and Pillow notices.

---

## Feedback & Contact

- **Bug Reports & Suggestions:** Please open an issue on the GitHub **Issues** tab.
- **Direct Contact:** [graciebluequiltstudio@proton.me](mailto:graciebluequiltstudio@proton.me)
