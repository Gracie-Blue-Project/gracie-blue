# Gracie Blue — Wishlist, Rough Edges & Testing Notes

A living scratchpad for bugs, rough edges, UX tweaks, and future feature ideas discovered while using **Gracie Blue**.
Referenced by [ROADMAP.md](ROADMAP.md).

---

## Rough Edges & Bugs
*Jot down anything that feels clunky, breaks, or doesn't behave the way you expected.*

- [ ] *(Add new items here as you test!)*
- [x] **Selection Tool / Clear Cell:** Right-clicking and selecting 'Clear Cell' does not clear FPP blocks. *(Fixed in Tier 1.1)*
- [x] **Layers Panel Lock Checkbox Missing Until Locked:** In the Layers panel, the lock checkbox only appears after a layer is locked in Properties; make the lock checkbox always visible for every layer row. *(Fixed in studio dock redesign)*
- [x] **Yardage Overestimates Borders (Assumes Unpieced Strips):** Border yardage assumes each long border strip is cut as one continuous length (e.g. ~8 yd for a single fabric). Default to piecing long border strips (and same-fabric strips in Strip grid layers) from WOF strips joined end-to-end, with an option to choose continuous-length (unpieced) cuts per border/layer. *(Implemented: pieced WOF default + continuous option on Border & Strip layers)*
- [x] **Built-in block names verification:** Double check the names of the new built-in blocks as they may be incorrect. *(Fixed in R2: visually audited all 52 blocks and corrected geometry for 11 blocks — `Cat's Cradle (CG)`, `Hunter's Star (CG)`, `Corner Pop Star (CG)`, `Square in a Square`, `Bear Paw`, `Card Trick`, `Evening Star`, `Jacob's Ladder`, `Maple Leaf`, `Snail's Trail`, and `Disappearing Nine-Patch`)*
- [x] **Grid fine-tuning options restoration:** Restore manual grid size setting, offsets, and other fine-tuning options that appear to have gone away. *(Fixed in R2: fixed `sync_form_row_enabled()` so hidden rows restore properly and kept `Origin X/Y` and `Fill Width/Height` visible)*

---

## Questions

- [ ] *(Add new questions here as you test!)*

---

## UX & Workflow Tweaks
*Small quality-of-life improvements, shortcuts, labels, or layout adjustments.*

- [ ] *(Add new UX tweaks here as you test!)*
- [x] **Fabric Thumbnail Zoom:** Add ability to zoom/scale fabric thumbnails and previews
- [x] **Layers & Properties Panel Polish:** Clean up the whole layers / properties area on the UI/UX to make it less clunky.
- [x] **Clickable Grid Color Swatch in Layers Panel:** Always show the grid line color indicator in the Layers panel and allow clicking it directly to change the grid color. *(Fixed in studio dock redesign)*
- [x] **Layers Panel Action Bar Button Heights:** Make the buttons below the Layers panel (Add Layer, Duplicate, Group, Move Up/Down, Rename, Delete) a consistent height. *(Fixed in studio dock redesign)*

---

## Feature Wishlist & Exploratory R&D
*Bigger features and future capabilities to consider beyond Phases 5–6. Note: Designer UX Consistency, Solid Background Layers, Layer Relationships & Grouping, Strip Quilt Grids, Reusable Color Palettes, Expanded Grid Rotations/Symmetries, Studio Theme Polish, Fabric Library Refinement, and Photo-to-Quilt v2 have been promoted to [ROADMAP.md](ROADMAP.md) (Milestones 27–36).*

- [ ] *(Add new exploratory ideas here!)*
- [ ] **Plugin / module system:** Allow users to write and load custom modules/plugins for Gracie Blue once core layer, motif, palette, and grid APIs stabilize.
- [ ] **Pantograph Designer *(Low priority)*:** A designer for creating pantograph (edge-to-edge) quilting stitch patterns. This goes beyond the preset Quilting / Stitching Preview Overlay from Milestone 12.
- [ ] **Import / Export Pantograph Files *(Low priority)*:** Load and save pantograph stitch pattern files.
- [x] **Common History Features:** Add standard history/undo/redo and revision features for design steps.
- [x] **Built-in Quilt Blocks Library:** Add comprehensive standard traditional and modern quilt blocks, including designs that correlate to Creative Grids templates *(Implemented: 52 built-in blocks including 12 Creative Grids (CG) correlated blocks + CG filter)*

---

## Notes & Ideas Scratchpad
*Freeform notes while designing quilts.*

- 

---

---

*Completed, answered, and promoted items are archived in [history/WISHLIST_ARCHIVE.md](history/WISHLIST_ARCHIVE.md).*
