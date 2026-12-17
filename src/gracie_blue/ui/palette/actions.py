from __future__ import annotations

from PySide6.QtCore import (
    QModelIndex,
    QPoint,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QAction,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QMenu,
)

from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
)


class PaletteActionsMixin:
    """Grid mode toggles, context menus, and row selection signals."""

    @staticmethod
    def _configure_list_widget_grid_mode(widget: QListWidget, enabled: bool) -> None:
        if enabled:
            widget.setViewMode(QListWidget.ViewMode.IconMode)
            widget.setResizeMode(QListWidget.ResizeMode.Adjust)
            widget.setMovement(QListWidget.Movement.Static)
            widget.setWrapping(True)
            widget.setWordWrap(True)
            widget.setIconSize(QSize(52, 52))
            widget.setGridSize(QSize(84, 82))
            widget.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            widget.verticalScrollBar().setSingleStep(40)
        else:
            widget.setViewMode(QListWidget.ViewMode.ListMode)
            widget.setWrapping(False)
            widget.setWordWrap(False)
            widget.setIconSize(QSize(44, 44))
            widget.setGridSize(QSize())
            widget.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            widget.verticalScrollBar().setSingleStep(28)

    def set_block_grid_mode(self, enabled: bool) -> None:
        self.block_grid_mode_button.setChecked(bool(enabled))

    def set_fpp_grid_mode(self, enabled: bool) -> None:
        self.fpp_grid_mode_button.setChecked(bool(enabled))

    def _on_block_grid_mode_toggled(self, enabled: bool) -> None:
        self._configure_list_widget_grid_mode(self.block_list, enabled)
        self._apply_block_filter()
        self._refresh_toggle_icons()

    def _on_fpp_grid_mode_toggled(self, enabled: bool) -> None:
        self._configure_list_widget_grid_mode(self.fpp_list, enabled)
        self._apply_fpp_filter()
        self._refresh_toggle_icons()

    def _sync_favorite_button(self) -> None:
        fab = self.selected_fabric()
        has_lib_id = fab is not None and fab.source_library_id is not None
        self.favorite_button.blockSignals(True)
        self.favorite_button.setEnabled(has_lib_id)
        self.favorite_button.setChecked(bool(fab.is_favorite) if fab is not None else False)
        self.favorite_button.blockSignals(False)
        self.delete_fabric_button.setEnabled(has_lib_id)
        self._refresh_toggle_icons()

    def _on_delete_fabric_clicked(self) -> None:
        fab = self.selected_fabric()
        if fab is not None and fab.source_library_id is not None:
            self.delete_fabric_requested.emit(fab)

    def _on_favorite_clicked(self, checked: bool) -> None:
        self._refresh_toggle_icons()
        fab = self.selected_fabric()
        if fab is not None and fab.source_library_id is not None:
            self.fabric_favorite_toggled.emit(fab, checked)

    def _on_grid_mode_toggled(self, enabled: bool) -> None:
        default_px = 44 if enabled else 28
        current_px = self.fabric_zoom_slider.value()
        # Keep manual zoom if user customized it, otherwise snap between List/Grid defaults
        if (enabled and current_px == 28) or (not enabled and current_px == 44):
            self.fabric_zoom_slider.blockSignals(True)
            self.fabric_zoom_slider.setValue(default_px)
            self.fabric_zoom_slider.blockSignals(False)
            current_px = default_px
        self._apply_fabric_zoom(current_px, grid_mode=enabled)
        self._refresh_toggle_icons()

    def _on_fabric_zoom_changed(self, px: int) -> None:
        self._apply_fabric_zoom(px, grid_mode=self.grid_mode_button.isChecked())

    def _on_fabric_zoom_step(self, step: int) -> None:
        self.set_fabric_zoom(self.fabric_zoom_slider.value() + int(step) * 8)

    def set_fabric_zoom(self, px: int) -> None:
        clamped = max(self.fabric_zoom_slider.minimum(), min(self.fabric_zoom_slider.maximum(), px))
        self.fabric_zoom_slider.setValue(clamped)

    def _apply_fabric_zoom(self, px: int, *, grid_mode: bool | None = None) -> None:
        self.fabric_zoom_label.setText(f"{int(px)}px")
        self.fabric_list.set_icon_scale(px, grid_mode=grid_mode)
        self.fabric_model.set_icon_size(px)

    def _on_edit_block_clicked(self) -> None:
        block = self.selected_block()
        if block is not None:
            self.edit_block_requested.emit(block)

    def _on_delete_block_clicked(self) -> None:
        block = self.selected_block()
        if block is not None and not block.is_builtin:
            self.delete_block_requested.emit(block)

    def _on_edit_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None:
            self.edit_fpp_requested.emit(pat)

    def _on_duplicate_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None:
            self.duplicate_fpp_requested.emit(pat)

    def _on_use_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None:
            self.use_fpp_requested.emit(pat)

    def _on_place_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None:
            self.place_fpp_requested.emit(pat)

    def _on_delete_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None and not pat.is_builtin:
            self.delete_fpp_requested.emit(pat)

    def build_block_context_menu(self, block: Block) -> QMenu:
        """Build the right-click context menu for a Block item in the Blocks palette."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        use_act = QAction("Place / Select Block", menu)
        use_act.triggered.connect(lambda: self.use_block_requested.emit(block))
        menu.addAction(use_act)

        fill_act = QAction("Fill Quilt / Empty Cells with Block", menu)
        fill_act.triggered.connect(lambda: self.fill_with_block_requested.emit(block))
        menu.addAction(fill_act)

        menu.addSeparator()
        edit_label = (
            "Customize Copy in Block Designer…"
            if block.is_builtin
            else "Edit in Block Designer…"
        )
        edit_act = QAction(edit_label, menu)
        edit_act.triggered.connect(lambda: self.edit_block_requested.emit(block))
        menu.addAction(edit_act)

        export_act = QAction("Export Block (.gracieblock)…", menu)
        export_act.triggered.connect(lambda: self.export_block_requested.emit(block))
        menu.addAction(export_act)

        if not block.is_builtin and block.source_library_id is not None:
            menu.addSeparator()
            del_act = QAction("Delete Custom Block", menu)
            del_act.triggered.connect(lambda: self.delete_block_requested.emit(block))
            menu.addAction(del_act)
        return menu

    def _on_block_context_menu(self, pos: QPoint) -> None:
        item = self.block_list.itemAt(pos)
        if item is not None:
            self.block_list.setCurrentItem(item)
        block = self.selected_block()
        if block is None:
            return
        menu = self.build_block_context_menu(block)
        menu.exec(self.block_list.viewport().mapToGlobal(pos))

    def build_fpp_context_menu(self, pat: FPPPattern) -> QMenu:
        """Build the right-click context menu for an FPPPattern item in the FPP palette."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        use_act = QAction("Place / Select as Block", menu)
        use_act.setToolTip("Select this FPP pattern to place in Grid cells, Modular, or Freeform")
        use_act.triggered.connect(lambda: self.use_fpp_requested.emit(pat))
        menu.addAction(use_act)

        fill_act = QAction("Fill Quilt / Empty Cells with FPP Pattern", menu)
        fill_act.triggered.connect(lambda: self.fill_with_fpp_requested.emit(pat))
        menu.addAction(fill_act)

        place_act = QAction("Place as Standalone FPP Layer (Pictorial)", menu)
        place_act.setToolTip("Add as a dedicated FPPLayer for whole-quilt/pictorial layouts")
        place_act.triggered.connect(lambda: self.place_fpp_requested.emit(pat))
        menu.addAction(place_act)

        menu.addSeparator()
        edit_label = (
            "Customize Copy in FPP Designer…"
            if pat.is_builtin
            else "Edit in FPP Designer…"
        )
        edit_act = QAction(edit_label, menu)
        edit_act.triggered.connect(lambda: self.edit_fpp_requested.emit(pat))
        menu.addAction(edit_act)

        dup_act = QAction("Duplicate FPP Pattern", menu)
        dup_act.triggered.connect(lambda: self.duplicate_fpp_requested.emit(pat))
        menu.addAction(dup_act)

        if not pat.is_builtin and pat.source_library_id is not None:
            ren_act = QAction("Rename Custom FPP Pattern…", menu)
            ren_act.triggered.connect(lambda: self.rename_fpp_requested.emit(pat))
            menu.addAction(ren_act)

        exp_pack_act = QAction("Export FPP Pattern (.graciefpp)…", menu)
        exp_pack_act.triggered.connect(lambda: self.export_fpp_pack_single_requested.emit(pat))
        menu.addAction(exp_pack_act)

        pdf_act = QAction("Export FPP PDF (Assembly Key + Tiled Templates)…", menu)
        pdf_act.triggered.connect(lambda: self.export_fpp_pdf_requested.emit(pat))
        menu.addAction(pdf_act)

        if not pat.is_builtin and pat.source_library_id is not None:
            menu.addSeparator()
            del_act = QAction("Delete Custom FPP Pattern", menu)
            del_act.triggered.connect(lambda: self.delete_fpp_requested.emit(pat))
            menu.addAction(del_act)
        return menu

    def _on_fpp_context_menu(self, pos: QPoint) -> None:
        item = self.fpp_list.itemAt(pos)
        if item is not None:
            self.fpp_list.setCurrentItem(item)
        pat = self.selected_fpp_pattern()
        if pat is None:
            return
        menu = self.build_fpp_context_menu(pat)
        menu.exec(self.fpp_list.viewport().mapToGlobal(pos))

    def _on_fpp_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        self._update_fpp_buttons()
        if current is None:
            return
        pat = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(pat, FPPPattern):
            self.fpp_pattern_selected.emit(pat)

    def _on_fpp_clicked(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        if hasattr(self.upper_tabs, "mark_active"):
            self.upper_tabs.mark_active(1, emit_signal=False)
        pat = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(pat, FPPPattern):
            self.fpp_pattern_selected.emit(pat)

    def _on_block_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        self._update_block_buttons()
        if current is None:
            return
        block = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(block, Block):
            self.block_selected.emit(block)

    def _on_block_clicked(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        if hasattr(self.upper_tabs, "mark_active"):
            self.upper_tabs.mark_active(0, emit_signal=False)
        block = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(block, Block):
            self.block_selected.emit(block)

    def _on_fabric_row_changed(
        self,
        current: QModelIndex,
        _previous: QModelIndex,
    ) -> None:
        self._sync_favorite_button()
        if not current.isValid():
            return
        fabric = self.fabric_model.fabric_at(current.row())
        if fabric is not None:
            self.fabric_selected.emit(fabric)

    def _on_fabric_index_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        if hasattr(self.lower_tabs, "mark_active"):
            self.lower_tabs.mark_active(0, emit_signal=False)
        fabric = self.fabric_model.fabric_at(index.row())
        if fabric is not None:
            self.fabric_selected.emit(fabric)

    def _on_sketch_color_clicked(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        if hasattr(self.lower_tabs, "mark_active"):
            self.lower_tabs.mark_active(1, emit_signal=False)
        elif self.lower_tabs.currentIndex() != 1:
            return
        fab = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(fab, Fabric):
            self.fabric_selected.emit(fab)

    def _on_fabric_context_menu(self, pos: QPoint) -> None:
        idx = self.fabric_list.indexAt(pos)
        if idx.isValid():
            self.fabric_list.setCurrentIndex(idx)
        fabric = self.selected_fabric()
        if fabric is None or fabric.source_library_id is None:
            return
        wof = max(20.0, fabric.width_in)
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        edit_act = QAction("Edit in Fabric Manager…", menu)
        edit_act.triggered.connect(lambda: self.edit_fabric_requested.emit(fabric))
        menu.addAction(edit_act)
        dup_act = QAction("Duplicate Fabric", menu)
        dup_act.triggered.connect(lambda: self.duplicate_fabric_requested.emit(fabric))
        menu.addAction(dup_act)
        menu.addSeparator()
        for label, kind, w, length in (
            ('+ Add Fat Quarter (18" × 22")', "fat_quarter", 22.0, 18.0),
            (f'+ Add ½ Yard ({wof:.0f}" WOF)', "half_yard", wof, 18.0),
            (f'+ Add 1 Yard ({wof:.0f}" WOF)', "yardage", wof, 36.0),
            (f'+ Add 2 Yards ({wof:.0f}" WOF)', "yardage", wof, 72.0),
        ):
            act = QAction(label, menu)
            act.triggered.connect(
                lambda _c=False, f=fabric, k=kind, ww=w, ll=length: (
                    self.quick_stash_add_requested.emit(f, k, ww, ll, 1)
                )
            )
            menu.addAction(act)
        menu.addSeparator()
        manage_act = QAction("Open in Stash Manager…", menu)
        manage_act.triggered.connect(lambda: self.manage_stash_requested.emit(fabric))
        menu.addAction(manage_act)
        pal_act = QAction("Extract Matching Palette…", menu)
        pal_act.setToolTip("Extract dominant colors and suggest coordinating library/stash solids")
        pal_act.triggered.connect(lambda: self.extract_palette_requested.emit(fabric))
        menu.addAction(pal_act)
        closest_act = QAction("Find Closest Fabrics…", menu)
        closest_act.setToolTip(
            "Find the closest color-matched fabrics in your library or personal stash"
        )
        closest_act.triggered.connect(lambda: self.find_closest_fabric_requested.emit(fabric))
        menu.addAction(closest_act)
        fav_label = "Remove from Favorites" if fabric.is_favorite else "Add to Favorites"
        fav_act = QAction(fav_label, menu)
        fav_act.triggered.connect(
            lambda: self.fabric_favorite_toggled.emit(fabric, not fabric.is_favorite)
        )
        menu.addAction(fav_act)
        menu.addSeparator()
        del_act = QAction("Delete Fabric…", menu)
        del_act.triggered.connect(lambda: self.delete_fabric_requested.emit(fabric))
        menu.addAction(del_act)
        menu.exec(self.fabric_list.viewport().mapToGlobal(pos))
