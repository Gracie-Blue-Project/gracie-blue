from __future__ import annotations

from PySide6.QtCore import (
    QPoint,
    Qt,
)
from PySide6.QtGui import (
    QAction,
    QColor,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QListWidgetItem,
    QMenu,
)

from gracie_blue.geometry import block_from_fpp_pattern
from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    is_sketch_fabric,
    make_sketch_fabric,
    normalize_hex_color,
)
from gracie_blue.operations.color_harmony import SKETCH_COLOR_PALETTE
from gracie_blue.ui.icons import (
    render_block_icon,
    render_fabric_icon,
    render_fpp_pattern_icon,
)


class PaletteFilterMixin:
    """Palette filtering, selection accessors, and sketch-color helpers."""

    def _apply_block_filter(
        self,
        *_args: object,
        preserve_block_name: str | None = None,
    ) -> None:
        if preserve_block_name is None:
            cur = self.selected_block()
            preserve_block_name = cur.name if cur is not None else None
        query = self.block_search_edit.text().strip().lower()
        filt = str(self.block_filter_combo.currentData() or "all")
        sort_mode = str(self.block_sort_combo.currentData() or "default")

        curved_keywords = ("drunkard", "orange peel", "clamshell", "dresden", "curvy", "circle")
        visible: list[Block] = []
        for b in self._blocks:
            low = b.name.lower()
            if query and query not in low:
                continue
            if filt == "custom" and b.is_builtin:
                continue
            if filt == "rectangular" and not b.is_rectangular:
                continue
            if filt == "polygon" and not b.is_polygon_block:
                continue
            if filt == "curved" and not (
                any(k in low for k in curved_keywords)
                or any(len(p.points) > 8 for p in b.patches)
            ):
                continue
            if filt == "stars" and "star" not in low and "compass" not in low:
                continue
            if filt == "cg" and "(cg)" not in low:
                continue
            if filt == "simple" and len(b.patches) > 6:
                continue
            visible.append(b)

        if sort_mode == "name":
            visible.sort(key=lambda b: b.name.lower())
        elif sort_mode == "patches_asc":
            visible.sort(key=lambda b: (len(b.patches), b.name.lower()))
        elif sort_mode == "patches_desc":
            visible.sort(key=lambda b: (-len(b.patches), b.name.lower()))
        elif sort_mode == "custom_first":
            visible.sort(key=lambda b: (1 if b.is_builtin else 0, b.name.lower()))

        if len(visible) == len(self._blocks):
            self.blocks_header.setText(f"Blocks ({len(self._blocks)})")
        else:
            self.blocks_header.setText(f"Blocks ({len(visible)}/{len(self._blocks)})")

        icon_px = 52 if self.block_grid_mode_button.isChecked() else 44
        self.block_list.blockSignals(True)
        self.block_list.clear()
        selected_block_row = 0
        for idx, block in enumerate(visible):
            cache_key = (
                id(block),
                icon_px,
                block.grid_cols,
                block.grid_rows,
                block.geometry_family,
            )
            icon = self._block_icon_cache.get(cache_key)
            if icon is None:
                icon = render_block_icon(block, icon_px)
                self._block_icon_cache[cache_key] = icon
            item = QListWidgetItem(icon, block.name)
            item.setData(Qt.ItemDataRole.UserRole, block)
            ratio_note = (
                f", {block.aspect_label()}"
                if (block.is_rectangular or block.is_polygon_block)
                else ""
            )
            tip_parts = [f"{block.name} ({len(block.patches)} patches{ratio_note})"]
            eff_sugg = block.effective_suggested_size_in()
            eff_min = block.effective_min_size_in()

            def _fmt_sz(pair: tuple[float, float]) -> str:
                w, h = pair
                return f'{w:g}"' if abs(w - h) < 1e-4 else f'{w:g}" × {h:g}"'

            if eff_sugg is not None and eff_min is not None:
                tip_parts.append(
                    f"Suggested: {_fmt_sz(eff_sugg)} (Min: {_fmt_sz(eff_min)})"
                )
            elif eff_sugg is not None:
                tip_parts.append(f"Suggested: {_fmt_sz(eff_sugg)}")
            elif eff_min is not None:
                tip_parts.append(f"Min: {_fmt_sz(eff_min)}")
            item.setToolTip("  •  ".join(tip_parts))
            self.block_list.addItem(item)
            if preserve_block_name is not None and block.name == preserve_block_name:
                selected_block_row = idx
        if visible:
            self.block_list.setCurrentRow(selected_block_row)
        self.block_list.blockSignals(False)
        self._update_block_buttons()
        new_cur = self.selected_block()
        if new_cur is not None and new_cur.name != preserve_block_name:
            self.block_selected.emit(new_cur)

    def _apply_fpp_filter(
        self,
        *_args: object,
        preserve_name: str | None = None,
    ) -> None:
        if preserve_name is None:
            cur = self.selected_fpp_pattern()
            preserve_name = cur.name if cur is not None else None
        query = self.fpp_search_edit.text().strip().lower()
        filt = str(self.fpp_filter_combo.currentData() or "all")
        sort_mode = str(self.fpp_sort_combo.currentData() or "default")

        visible: list[FPPPattern] = []
        for p in self._fpp_patterns:
            if query and query not in p.name.lower() and query not in p.notes.lower():
                continue
            if filt == "custom" and p.is_builtin:
                continue
            if filt == "multi_section" and len(p.sections) < 2:
                continue
            if filt == "single_section" and len(p.sections) != 1:
                continue
            visible.append(p)

        if sort_mode == "name":
            visible.sort(key=lambda p: p.name.lower())
        elif sort_mode == "pieces_asc":
            visible.sort(key=lambda p: (p.total_piece_count, p.name.lower()))
        elif sort_mode == "pieces_desc":
            visible.sort(key=lambda p: (-p.total_piece_count, p.name.lower()))
        elif sort_mode == "custom_first":
            visible.sort(key=lambda p: (1 if p.is_builtin else 0, p.name.lower()))

        if len(visible) == len(self._fpp_patterns):
            self.fpp_header.setText(f"FPP Patterns ({len(self._fpp_patterns)})")
        else:
            self.fpp_header.setText(f"FPP Patterns ({len(visible)}/{len(self._fpp_patterns)})")

        icon_px = 52 if self.fpp_grid_mode_button.isChecked() else 44
        self.fpp_list.blockSignals(True)
        self.fpp_list.clear()
        sel_row = 0
        for idx, pat in enumerate(visible):
            sec_str = ", ".join(pat.section_labels) or "A"
            cache_key = (id(pat), icon_px)
            icon = self._fpp_icon_cache.get(cache_key)
            if icon is None:
                icon = render_fpp_pattern_icon(pat, icon_px)
                self._fpp_icon_cache[cache_key] = icon
            item = QListWidgetItem(icon, pat.name)
            item.setData(Qt.ItemDataRole.UserRole, pat)
            item.setToolTip(
                f'{pat.name} ({pat.width_in:g}" × {pat.height_in:g}", '
                f"{len(pat.sections)} section(s): {sec_str}, {pat.total_piece_count} pieces)\n"
                "Click to place like a Block, double-click to activate Place Block tool, "
                "or right-click for FPP options."
            )
            self.fpp_list.addItem(item)
            if preserve_name is not None and pat.name == preserve_name:
                sel_row = idx
        if visible:
            self.fpp_list.setCurrentRow(sel_row)
        self.fpp_list.blockSignals(False)
        self._update_fpp_buttons()

    def selected_fpp_pattern(self) -> FPPPattern | None:
        item = self.fpp_list.currentItem()
        if item is None:
            return None
        pat = item.data(Qt.ItemDataRole.UserRole)
        return pat if isinstance(pat, FPPPattern) else None

    def _update_fpp_buttons(self) -> None:
        pat = self.selected_fpp_pattern()
        self.edit_fpp_button.setEnabled(pat is not None)
        self.duplicate_fpp_button.setEnabled(pat is not None)
        self.place_fpp_button.setEnabled(pat is not None)
        self.delete_fpp_button.setEnabled(
            pat is not None and not pat.is_builtin and pat.source_library_id is not None
        )

    def _refresh_filter_dropdowns(self) -> None:
        self._syncing_filters = True
        try:
            prev_mfr = self.fabric_mfr_combo.currentData() or ""
            prev_tag = self.fabric_tag_combo.currentData() or ""

            if self._library_repo is not None:
                mfrs = self._library_repo.list_manufacturers()
                tags = self._library_repo.list_tags()
            else:
                mfrs = sorted(
                    {f.manufacturer for f in self._all_fabrics if f.manufacturer},
                    key=str.lower,
                )
                tags = sorted(
                    {t for f in self._all_fabrics for t in f.tags},
                    key=str.lower,
                )

            self.fabric_mfr_combo.clear()
            self.fabric_mfr_combo.addItem("All Brands", "")
            for m in mfrs:
                self.fabric_mfr_combo.addItem(m, m)
            m_idx = self.fabric_mfr_combo.findData(prev_mfr)
            self.fabric_mfr_combo.setCurrentIndex(m_idx if m_idx >= 0 else 0)

            self.fabric_tag_combo.clear()
            self.fabric_tag_combo.addItem("All Tags", "")
            for t in tags:
                self.fabric_tag_combo.addItem(f"#{t}", t)
            t_idx = self.fabric_tag_combo.findData(prev_tag)
            self.fabric_tag_combo.setCurrentIndex(t_idx if t_idx >= 0 else 0)
        finally:
            self._syncing_filters = False

    def _apply_fabric_filters(
        self,
        *_args: object,
        preserve_fabric_name: str | None = None,
    ) -> None:
        if self._syncing_filters:
            return
        if preserve_fabric_name is None:
            cur = self.selected_fabric()
            preserve_fabric_name = cur.name if cur is not None else None

        search = self.fabric_search_edit.text().strip()
        flt = str(self.fabric_filter_combo.currentData() or "all")
        sort_by = str(self.fabric_sort_combo.currentData() or "id")
        mfr = str(self.fabric_mfr_combo.currentData() or "") or None
        tag = str(self.fabric_tag_combo.currentData() or "") or None

        favorites_only = flt == "favorites"
        in_stash_only = flt == "in_stash"
        ftype = flt.split(":", 1)[1] if flt.startswith("type:") else None
        lib_ids = self._doc_fabric_lib_ids if flt == "in_quilt" else None

        if self._library_repo is not None:
            filtered = self._library_repo.query_fabrics(
                search=search,
                manufacturer=mfr,
                fabric_type=ftype,
                tag=tag,
                favorites_only=favorites_only,
                in_stash_only=in_stash_only,
                library_ids=lib_ids,
                sort_by=sort_by,
            )
        else:
            filtered = self._filter_in_memory(
                search=search,
                manufacturer=mfr,
                fabric_type=ftype,
                tag=tag,
                favorites_only=favorites_only,
                in_stash_only=in_stash_only,
                library_ids=lib_ids,
                sort_by=sort_by,
            )

        self.fabric_model.set_fabrics(filtered)
        total = (
            self._library_repo.count_fabrics()
            if self._library_repo is not None
            else len(self._all_fabrics)
        )
        if len(filtered) == total:
            self.fabrics_header.setText(f"Fabrics ({total})")
        else:
            self.fabrics_header.setText(f"Fabrics ({len(filtered)}/{total})")

        if filtered:
            target_row = 0
            if preserve_fabric_name is not None:
                found = self.fabric_model.find_row_by_name(preserve_fabric_name)
                if found >= 0:
                    target_row = found
            self.fabric_list.setCurrentIndex(self.fabric_model.index(target_row, 0))
        self._sync_favorite_button()

    def _filter_in_memory(
        self,
        *,
        search: str,
        manufacturer: str | None,
        fabric_type: str | None,
        tag: str | None,
        favorites_only: bool,
        in_stash_only: bool,
        library_ids: set[int] | None,
        sort_by: str,
    ) -> list[Fabric]:
        q = search.lower()
        out: list[Fabric] = []
        for f in self._all_fabrics:
            if manufacturer and f.manufacturer != manufacturer:
                continue
            if fabric_type and f.fabric_type != fabric_type:
                continue
            if favorites_only and not f.is_favorite:
                continue
            if in_stash_only and (
                f.source_library_id is None
                or self._stash_yards.get(f.source_library_id, 0.0) <= 1e-6
            ):
                continue
            if tag and not any(t.lower() == tag.lower() for t in f.tags):
                continue
            if library_ids is not None and f.source_library_id not in library_ids:
                continue
            if q:
                hay = " ".join(
                    [f.name, f.manufacturer or "", f.collection or "", f.notes or "", *f.tags]
                ).lower()
                if q not in hay:
                    continue
            out.append(f)

        if sort_by == "name":
            out.sort(key=lambda f: f.name.lower())
        elif sort_by == "hue":
            out.sort(key=lambda f: (f.color_hue or 0.0, -(f.color_value or 50.0), f.name.lower()))
        elif sort_by == "value_asc":
            out.sort(key=lambda f: (f.color_value or 50.0, f.name.lower()))
        elif sort_by == "value_desc":
            out.sort(key=lambda f: (-(f.color_value or 50.0), f.name.lower()))
        return out

    def selected_block(self) -> Block | None:
        item = self.block_list.currentItem()
        if item is None:
            return None
        block = item.data(Qt.ItemDataRole.UserRole)
        return block if isinstance(block, Block) else None

    def active_placeable_block(self) -> Block | None:
        """Return the active placeable Block (either the selected Block or FPP-backed Block)."""
        if self.upper_tabs.currentIndex() == 1:
            pat = self.selected_fpp_pattern()
            if pat is not None:
                return block_from_fpp_pattern(pat)
        return self.selected_block()

    def selected_fabric(self) -> Fabric | None:
        if self.lower_tabs.currentIndex() == 1:
            return self.selected_sketch_color()
        idx = self.fabric_list.currentIndex()
        if not idx.isValid():
            return None
        return self.fabric_model.fabric_at(idx.row())

    def selected_sketch_color(self) -> Fabric | None:
        item = self.sketch_color_list.currentItem()
        if item is None:
            return None
        fab = item.data(Qt.ItemDataRole.UserRole)
        return fab if isinstance(fab, Fabric) else None

    def _rebuild_sketch_color_list(self, *, select_hex: str | None = None) -> None:
        prev = self.selected_sketch_color()
        target_hex = (
            normalize_hex_color(select_hex)
            if select_hex
            else (prev.color_hex if prev is not None else None)
        )
        self.sketch_color_list.blockSignals(True)
        self.sketch_color_list.clear()
        seen_hex: set[str] = set()
        combined: list[Fabric] = []
        for custom in self._custom_sketch_colors:
            hx = normalize_hex_color(custom.color_hex)
            if hx not in seen_hex:
                seen_hex.add(hx)
                combined.append(custom)
        for cname, chex in SKETCH_COLOR_PALETTE:
            hx = normalize_hex_color(chex)
            if hx not in seen_hex:
                seen_hex.add(hx)
                combined.append(make_sketch_fabric(hx, f"Sketch: {cname}"))

        sel_row = 0
        for idx, fab in enumerate(combined):
            item = QListWidgetItem(render_fabric_icon(fab, 32), "")
            item.setToolTip(f"{fab.name} ({fab.color_hex}) — Sketch Color")
            item.setData(Qt.ItemDataRole.UserRole, fab)
            self.sketch_color_list.addItem(item)
            if target_hex is not None and fab.color_hex.upper() == target_hex.upper():
                sel_row = idx
        self.sketch_color_list.blockSignals(False)
        if combined:
            self.sketch_color_list.setCurrentRow(sel_row)

    def add_sketch_color(self, color_hex: str, name: str | None = None) -> Fabric:
        """Add (or select) a custom sketch color in the Colors tab."""
        fab = make_sketch_fabric(color_hex, name)
        norm = fab.color_hex.upper()
        self._custom_sketch_colors = [
            f for f in self._custom_sketch_colors if f.color_hex.upper() != norm
        ]
        self._custom_sketch_colors.insert(0, fab)
        self._rebuild_sketch_color_list(select_hex=norm)
        self.lower_tabs.setCurrentIndex(1)
        self.fabric_selected.emit(fab)
        return fab

    def _on_pick_custom_sketch_color(self) -> None:
        cur = self.selected_sketch_color()
        initial = QColor(cur.color_hex) if cur is not None else QColor("#2B4C7E")
        chosen = QColorDialog.getColor(initial, self, "Pick Sketch Color")
        if chosen.isValid():
            self.add_sketch_color(chosen.name())

    def _on_lower_tab_changed(self, _index: int) -> None:
        fab = self.selected_fabric()
        if fab is not None:
            self.fabric_selected.emit(fab)

    def _on_sketch_color_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is None or self.lower_tabs.currentIndex() != 1:
            return
        fab = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(fab, Fabric):
            self.fabric_selected.emit(fab)

    def _on_find_closest_sketch_clicked(self) -> None:
        fab = self.selected_sketch_color()
        if fab is not None:
            self.find_closest_fabric_requested.emit(fab)

    def _on_sketch_color_context_menu(self, pos: QPoint) -> None:
        item = self.sketch_color_list.itemAt(pos)
        if item is not None:
            self.sketch_color_list.setCurrentItem(item)
        fab = self.selected_sketch_color()
        if fab is None:
            return
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        match_act = QAction("Find Closest Real Fabric…", menu)
        match_act.setToolTip("Search your library and stash for the closest color match")
        match_act.triggered.connect(lambda: self.find_closest_fabric_requested.emit(fab))
        menu.addAction(match_act)
        if any(c.color_hex.upper() == fab.color_hex.upper() for c in self._custom_sketch_colors):
            menu.addSeparator()
            rem_act = QAction("Remove Custom Color", menu)
            rem_act.triggered.connect(lambda: self._remove_custom_sketch_color(fab.color_hex))
            menu.addAction(rem_act)
        menu.exec(self.sketch_color_list.viewport().mapToGlobal(pos))

    def _remove_custom_sketch_color(self, color_hex: str) -> None:
        norm = normalize_hex_color(color_hex).upper()
        self._custom_sketch_colors = [
            c for c in self._custom_sketch_colors if c.color_hex.upper() != norm
        ]
        self._rebuild_sketch_color_list()

    def select_block_by_name(self, name: str) -> bool:
        def _select_row(r: int, blk: Block) -> None:
            already = self.block_list.currentRow() == r
            self.block_list.setCurrentRow(r)
            if already:
                self.block_selected.emit(blk)

        for row in range(self.block_list.count()):
            item = self.block_list.item(row)
            block = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(block, Block) and block.name == name:
                _select_row(row, block)
                return True
        if self.block_search_edit.text() or self.block_filter_combo.currentIndex() != 0:
            self.block_search_edit.clear()
            self.block_filter_combo.setCurrentIndex(0)
            for row in range(self.block_list.count()):
                item = self.block_list.item(row)
                block = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(block, Block) and block.name == name:
                    _select_row(row, block)
                    return True
        return False

    def select_fpp_pattern_by_name(self, name: str) -> bool:
        def _select_row(r: int, pat: FPPPattern) -> None:
            already = self.fpp_list.currentRow() == r
            self.fpp_list.setCurrentRow(r)
            if already:
                self.fpp_pattern_selected.emit(pat)

        for row in range(self.fpp_list.count()):
            item = self.fpp_list.item(row)
            pat = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(pat, FPPPattern) and pat.name == name:
                _select_row(row, pat)
                return True
        if self.fpp_search_edit.text() or self.fpp_filter_combo.currentIndex() != 0:
            self.fpp_search_edit.clear()
            self.fpp_filter_combo.setCurrentIndex(0)
            for row in range(self.fpp_list.count()):
                item = self.fpp_list.item(row)
                pat = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(pat, FPPPattern) and pat.name == name:
                    _select_row(row, pat)
                    return True
        return False

    def select_fabric_by_name(self, name: str) -> bool:
        def _select_fabric_row(r: int) -> None:
            self.lower_tabs.setCurrentIndex(0)
            idx = self.fabric_model.index(r, 0)
            already = self.fabric_list.currentIndex().row() == r
            self.fabric_list.setCurrentIndex(idx)
            if already:
                fab_obj = self.fabric_model.fabric_at(r)
                if fab_obj is not None:
                    self.fabric_selected.emit(fab_obj)

        row = self.fabric_model.find_row_by_name(name)
        if row >= 0:
            _select_fabric_row(row)
            return True
        # Check Sketch Colors tab
        for srow in range(self.sketch_color_list.count()):
            item = self.sketch_color_list.item(srow)
            fab = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(fab, Fabric) and fab.name == name:
                already_s = self.sketch_color_list.currentRow() == srow
                self.lower_tabs.setCurrentIndex(1)
                self.sketch_color_list.setCurrentRow(srow)
                if already_s:
                    self.fabric_selected.emit(fab)
                return True
        # If hidden by active filter, clear filter and try once more
        if (
            self.fabric_search_edit.text()
            or self.fabric_filter_combo.currentIndex() != 0
            or self.fabric_mfr_combo.currentIndex() != 0
            or self.fabric_tag_combo.currentIndex() != 0
        ):
            self.clear_fabric_filters()
            row = self.fabric_model.find_row_by_name(name)
            if row >= 0:
                _select_fabric_row(row)
                return True
        return False

    def select_fabric(self, fabric: Fabric) -> bool:
        """Select a real fabric or sketch color (adding the sketch color if custom)."""
        if is_sketch_fabric(fabric):
            self.add_sketch_color(fabric.color_hex, fabric.name)
            return True
        return self.select_fabric_by_name(fabric.name)

    def clear_fabric_filters(self) -> None:
        self._syncing_filters = True
        try:
            self.fabric_search_edit.clear()
            self.fabric_filter_combo.setCurrentIndex(0)
            self.fabric_mfr_combo.setCurrentIndex(0)
            self.fabric_tag_combo.setCurrentIndex(0)
        finally:
            self._syncing_filters = False
        self._apply_fabric_filters()

    def all_fabrics(self) -> list[Fabric]:
        if self._all_fabrics:
            return list(self._all_fabrics)
        return self.fabric_model.fabrics()

    def visible_fabrics(self) -> list[Fabric]:
        return self.fabric_model.fabrics()

    def secondary_fabric(self) -> Fabric | None:
        """Pick a contrasting companion fabric for multi-slot block placement."""
        pool = self._all_fabrics or self.fabric_model.fabrics()
        primary = self.selected_fabric()
        if not pool:
            return None
        if primary is None:
            return pool[0]

        for fabric in pool:
            if fabric.name == "Kona Snow" and fabric.name != primary.name:
                return fabric
        for fabric in pool:
            if fabric.name != primary.name:
                return fabric
        return primary

    def _update_block_buttons(self) -> None:
        block = self.selected_block()
        self.edit_block_button.setEnabled(block is not None)
        self.delete_block_button.setEnabled(
            block is not None and not block.is_builtin and block.source_library_id is not None
        )
