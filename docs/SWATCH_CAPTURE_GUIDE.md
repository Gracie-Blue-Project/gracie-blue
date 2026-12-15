# Gracie Blue — Fabric Swatch Capture Guide

A practical field guide for capturing color-accurate, true-to-scale fabric swatches for **Gracie Blue** using a flatbed scanner, a phone camera + cutting mat, or online shop images.

---

## Which Capture Method Should You Use?

| Fabric Type | Best Method | Why |
|---|---|---|
| **Solids** (Kona, Moda Bella, Art Gallery, etc.) | **Official Hex / CSV Color Card** | Camera auto-white-balance shifts solids easily; vendor hex cards stay consistent across lights. |
| **Prints, Batiks, Plaids & Wovens (Owned)** | **Flatbed Scanner** *(best)* or **Phone + Cutting Mat** *(fastest)* | Preserves true print motif scale and texture. |
| **New Online Orders** | **Shop Swatch Copy/Save** | Already flat, evenly lit, and usually scaled to `4"×4"`, `6"×6"`, or `8"×8"`. |

---

## Method 1: Flatbed Scanner *(Gold Standard for Prints)*

1. **Resolution:** Scan at **150 DPI** or **300 DPI** (JPEG or PNG). Keep DPI embedded in the file — it encodes exact physical inches automatically.
2. **Backing Sheet:** Place a sheet of **dark/black cardstock** behind light or thin quilting cotton before closing the scanner lid. This prevents bright lid bleed-through and keeps light prints from looking washed out.
3. **Press Flat & Align Grain:** Line the fabric's straight of grain (or stripes/plaid) parallel to the scanner glass edge so tiles repeat cleanly on quilt blocks.
4. **Batch Tip (Multi-Swatch Scanning):** Fold **4–6 fabrics** to roughly `4"×4"` squares and place them on the glass with a small gap between each fabric to capture multiple swatches per scan.
5. **Recommended Crop Size:**
   - **Small prints / blenders / calicos:** `4" × 4"` (`1200 × 1200 px` at 300 DPI)
   - **Medium florals / novelty prints:** `6" × 6"` (`1800 × 1800 px` at 300 DPI)
   - **Large-scale prints / panels:** `8" × 8"` or larger

---

## Method 2: Phone Camera + Cutting Mat *(Fastest for Large Stashes)*

### Quick 1-Minute Capture Station
- **Lighting:** Shoot near a window in **indirect natural daylight** (turn off warm yellow overhead bulbs, which tint whites yellow and dull blues).
- **Scale Frame:** Lay the fabric flat on your cutting mat and place a **6" × 6" clear acrylic quilting ruler** — *or* cut a **4" × 4" / 6" × 6" square window** in a scrap piece of neutral cardstock — directly on top of the fabric.
  - This gives you an exact physical scale in every photo and makes framing repeatable.
- **White-Balance Reference (Optional but Great):** Keep a small strip of **plain white printer paper** (or an 18% gray card) visible right at the outer edge of the shot so colors stay true when cropping/correcting.

### Shooting Tips
1. Hold the phone **parallel to the cutting mat** (turn on your camera app's level/grid overlay!) about **15–20 inches** above the fabric to minimize lens distortion and shadows.
2. Tap to lock focus on the fabric weave. Avoid using flash (flash creates glare hotspots in the center).
3. Shoot one **collection, color family, or storage bin** at a time — it makes batch importing into Gracie Blue super fast because they all share the same manufacturer, scale, or bin!

### Fast Phone → Linux Transfer (No Cables)
- **KDE Connect:** Select your batch of fabric photos on your phone → *Share → KDE Connect* straight into `~/Pictures/FabricInbox/`.
- **Syncthing:** Sync a dedicated phone album (`GracieSwatches`) automatically to `~/Pictures/FabricInbox/` on your Linux desktop.

---

## Method 3: Online Quilt Shop Swatches

1. Check the product listing for the stated swatch tile size (most quilt shops shoot at **`4"×4"`**, **`6"×6"`**, or **`8"×8"`** — look for a ruler bar along the bottom if shown).
2. Save images into a collection folder named cleanly (e.g., `Moda_RubyStar_Starry/`), ideally with meaningful filenames (`RubyStar_Starry_Indigo.jpg`), since **Batch Import** uses filenames as fabric names automatically.
3. If the shop swatch has white borders or a printed ruler at the bottom, crop strictly inside the fabric area during import so it tiles cleanly without white seams.

---

## Importing Into Gracie Blue Today

- **Single Swatch (with Crop, Auto-Ruler Calibration & Repeat Zoom):** Click **`+`** in the Fabric Palette (or **Library → Fabrics & Swatches → Import / Add Fabric Swatch…**), drag an image in, or paste from clipboard (`Ctrl+V`):
  1. Drag the **8-handle Crop Box** inside your fabric area (toggle **1:1 Square** lock for square swatch tiles or uncheck for freeform rectangular crops).
  2. Toggle **Level uneven lighting** if it was a phone photo with slight shadows, or use **4-Corner Perspective** / **White-Balance Eyedropper** if needed.
  3. Set physical scale using any of three methods:
     - **Auto-Detect Ruler:** If a quilting ruler appears beside your fabric, click **Auto-Detect Ruler** to detect tick spacing (`in` or `cm`) automatically, calibrate scale, and click **Crop Ruler Out** to trim the ruler away.
     - **Manual Ruler Span:** Draw a calibration line across a known `in` or `cm` distance on a ruler/mat in the image.
     - **Direct Repeat Width:** Enter the cropped swatch width directly (`4.0"`, `6.0"`, etc.).
  4. Inspect seams and motif size in the **Live `3×3` Tile Repeat Preview** (scroll wheel or `−` / `100%` / `+` zooms `0.5×–3.0×`), then click **Save**.
- **Edit or Re-Calibrate Existing Fabrics:** Open **Fabric Library Studio (`Ctrl+Shift+L`)**, select any fabric, click **Crop & Scale…** to refine crop or scale later, or use **Gallery** (`48–180 px` tiles) and **Compare (`2×2` Block Audition)** to evaluate print scale side by side.
- **Folder Batch Import:** Click **Batch Import** in the Fabric Palette (or **Library → Fabrics & Swatches → Batch Import Fabrics…**) to import an entire folder of cropped swatches at once with shared **Manufacturer**, **Collection**, **Fabric Type**, **WOF (`42"` / `44"` / `108"`)**, **Swatch Scale**, and optional **Auto Lighting Level**.

> **Storage Note:** Gracie Blue copies, deduplicates (by SHA-256 hash), and stores normalized tiles + fast thumbnails in your app data folder (`~/.local/share/gracie-blue/swatches/` on Linux, `%LOCALAPPDATA%\gracie-blue\swatches\` on Windows, `~/Library/Application Support/gracie-blue/swatches/` on macOS). Once imported, you can safely move or delete the temporary inbox photos without breaking any quilts.
