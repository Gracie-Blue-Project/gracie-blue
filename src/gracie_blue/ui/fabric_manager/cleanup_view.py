from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.designer_common import configure_wrapping_label
from gracie_blue.ui.icons import render_fabric_icon


class FabricCleanupWidget(QWidget):
    """Duplicate Finder, Tag Manager, Library Health Stats & Starter Restore workspace."""

    library_mutated = Signal()
    stash_mutated = Signal()
    fabric_selected = Signal(int)

    def __init__(self, library_repo: LibraryRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._repo = library_repo
        self._clusters: list[list[Fabric]] = []
        self._keep_ids_by_cluster: dict[int, int] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # ---- Left Column: Duplicate Finder & Merger ----
        dup_group = QGroupBox("Duplicate Fabric Finder && Merger")
        dup_layout = QVBoxLayout(dup_group)
        dup_layout.setSpacing(6)

        scan_row = QHBoxLayout()
        scan_row.addWidget(QLabel("Color ΔE ≤"))
        self.delta_e_spin = QDoubleSpinBox()
        self.delta_e_spin.setRange(0.5, 10.0)
        self.delta_e_spin.setDecimals(1)
        self.delta_e_spin.setSingleStep(0.5)
        self.delta_e_spin.setValue(2.0)
        self.delta_e_spin.setToolTip(
            "Threshold for grouping near-identical solids from the same brand"
        )
        self.scan_btn = QPushButton("Scan Library")
        self.scan_btn.setProperty("compact", True)
        self.scan_btn.clicked.connect(self.scan_duplicates)
        self.dup_summary_label = QLabel("Click Scan Library to find duplicates")
        configure_wrapping_label(self.dup_summary_label)
        scan_row.addWidget(self.delta_e_spin)
        scan_row.addWidget(self.scan_btn)
        scan_row.addWidget(self.dup_summary_label, 1)
        dup_layout.addLayout(scan_row)

        self.dup_tree = QTreeWidget()
        self.dup_tree.setHeaderLabels(["Fabric / Cluster", "Brand", "Hex", "Stash", "Role"])
        self.dup_tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.dup_tree.itemClicked.connect(self._on_tree_item_clicked)
        self.dup_tree.itemDoubleClicked.connect(self._on_tree_item_double_clicked)
        hdr = self.dup_tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        dup_layout.addWidget(self.dup_tree, 1)

        dup_btn_row1 = QHBoxLayout()
        dup_btn_row1.setSpacing(4)
        self.set_keep_btn = QPushButton("Mark Selected as Keep")
        self.set_keep_btn.setProperty("compact", True)
        self.set_keep_btn.clicked.connect(self._on_mark_selected_keep)
        self.merge_group_btn = QPushButton("Merge Cluster into Keep")
        self.merge_group_btn.setProperty("compact", True)
        self.merge_group_btn.setToolTip(
            "Combine tags, favorites, and stash history onto the Keep fabric and remove duplicates"
        )
        self.merge_group_btn.clicked.connect(self.merge_selected_cluster)
        dup_btn_row1.addWidget(self.set_keep_btn)
        dup_btn_row1.addWidget(self.merge_group_btn)
        dup_btn_row1.addStretch(1)

        dup_btn_row2 = QHBoxLayout()
        dup_btn_row2.setSpacing(4)
        self.delete_dups_btn = QPushButton("Delete Non-Keep")
        self.delete_dups_btn.setProperty("compact", True)
        self.delete_dups_btn.clicked.connect(self.delete_non_keep_in_cluster)
        dup_btn_row2.addWidget(self.delete_dups_btn)
        dup_btn_row2.addStretch(1)
        dup_layout.addLayout(dup_btn_row1)
        dup_layout.addLayout(dup_btn_row2)

        # ---- Right Column: Library Health & Tag Manager ----
        right_panel = QWidget()
        right_col = QVBoxLayout(right_panel)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(10)

        stats_group = QGroupBox("Library Health")
        stats_layout = QVBoxLayout(stats_group)
        self.stats_label = QLabel()
        configure_wrapping_label(self.stats_label)
        self.restore_starters_btn = QPushButton("Restore Missing Starter Fabrics")
        self.restore_starters_btn.setProperty("compact", True)
        self.restore_starters_btn.setToolTip(
            "Re-add any built-in starter solids or blenders that were previously deleted"
        )
        self.restore_starters_btn.clicked.connect(self._on_restore_starters)
        stats_layout.addWidget(self.stats_label)
        stats_layout.addWidget(self.restore_starters_btn)

        tag_group = QGroupBox("Tag Manager")
        tag_layout = QVBoxLayout(tag_group)
        self.tag_table = QTableWidget(0, 2)
        self.tag_table.setHorizontalHeaderLabels(["Tag", "Fabrics"])
        self.tag_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tag_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tag_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tag_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tag_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        tag_layout.addWidget(self.tag_table, 1)

        tag_btn_row = QHBoxLayout()
        tag_btn_row.setSpacing(4)
        self.rename_tag_btn = QPushButton("Rename / Merge Tag…")
        self.rename_tag_btn.setProperty("compact", True)
        self.rename_tag_btn.clicked.connect(self._on_rename_tag_clicked)
        self.delete_tag_btn = QPushButton("Delete Tag")
        self.delete_tag_btn.setProperty("compact", True)
        self.delete_tag_btn.clicked.connect(self._on_delete_tag_clicked)
        tag_btn_row.addWidget(self.rename_tag_btn)
        tag_btn_row.addWidget(self.delete_tag_btn)
        tag_layout.addLayout(tag_btn_row)

        right_col.addWidget(stats_group)
        right_col.addWidget(tag_group, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(dup_group)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

    def refresh(self) -> None:
        self._refresh_stats()
        self._refresh_tags()
        self.scan_duplicates()

    def _refresh_stats(self) -> None:
        st = self._repo.library_fabric_stats()
        self.stats_label.setText(
            f"<b>{st['total']}</b> fabrics ({st['image_swatches']} swatches, "
            f"{st['solids']} solids)<br>"
            f"<b>{st['favorites']}</b> favorites · "
            f"<b>{st['in_stash']}</b> in stash ({st['total_stash_yards']:.2f} total yd)<br>"
            f"<b>{st['manufacturers']}</b> brands · "
            f"<b>{st['collections']}</b> collections · "
            f"<b>{st['tags']}</b> tags"
        )

    def _refresh_tags(self) -> None:
        counts = self._repo.list_tag_counts()
        self.tag_table.setRowCount(len(counts))
        for row, (tag_name, cnt) in enumerate(counts):
            self.tag_table.setItem(row, 0, QTableWidgetItem(tag_name))
            cnt_item = QTableWidgetItem(str(cnt))
            cnt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tag_table.setItem(row, 1, cnt_item)

    def scan_duplicates(self) -> list[list[Fabric]]:
        threshold = self.delta_e_spin.value()
        self._clusters = self._repo.find_duplicate_fabrics(delta_e_threshold=threshold)
        self._keep_ids_by_cluster.clear()
        stash_map = self._repo.stash_summary_by_fabric()

        self.dup_tree.clear()
        for idx, cluster in enumerate(self._clusters):
            # Prefer keeping the fabric with stash yardage, image swatch, or earliest ID
            default_keep = max(
                cluster,
                key=lambda f: (
                    1
                    if (f.source_library_id and stash_map.get(f.source_library_id, 0.0) > 0)
                    else 0,
                    1 if f.image_path else 0,
                    1 if f.is_favorite else 0,
                    -(f.source_library_id or 0),
                ),
            )
            if default_keep.source_library_id is not None:
                self._keep_ids_by_cluster[idx] = default_keep.source_library_id

            parent_item = QTreeWidgetItem(
                [f"Cluster {idx + 1}: {cluster[0].name} ({len(cluster)} fabrics)", "", "", "", ""]
            )
            parent_item.setData(0, Qt.ItemDataRole.UserRole, ("cluster", idx))
            self.dup_tree.addTopLevelItem(parent_item)
            for fab in cluster:
                fid = fab.source_library_id or -1
                yds = stash_map.get(fid, 0.0)
                role = "KEEP" if fid == self._keep_ids_by_cluster.get(idx) else "Duplicate"
                child = QTreeWidgetItem(
                    [
                        fab.name,
                        fab.manufacturer or "—",
                        fab.color_hex,
                        f"{yds:.2f} yd" if yds > 1e-6 else "—",
                        role,
                    ]
                )
                child.setIcon(0, render_fabric_icon(fab, size=20))
                child.setData(0, Qt.ItemDataRole.UserRole, ("fabric", idx, fid))
                parent_item.addChild(child)
            parent_item.setExpanded(True)

        if self._clusters:
            self.dup_summary_label.setText(f"{len(self._clusters)} duplicate cluster(s) found")
        else:
            self.dup_summary_label.setText("No duplicate clusters found")
        return self._clusters

    def _selected_cluster_and_fabric(self) -> tuple[int | None, int | None]:
        item = self.dup_tree.currentItem()
        if item is None:
            if self._clusters:
                return (0, self._keep_ids_by_cluster.get(0))
            return (None, None)
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple):
            return (None, None)
        if data[0] == "cluster":
            cidx = int(data[1])
            return (cidx, self._keep_ids_by_cluster.get(cidx))
        if data[0] == "fabric":
            return (int(data[1]), int(data[2]))
        return (None, None)

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and data[0] == "fabric" and int(data[2]) > 0:
            self.fabric_selected.emit(int(data[2]))

    def _on_tree_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and data[0] == "fabric":
            self.set_cluster_keep(int(data[1]), int(data[2]))

    def _on_mark_selected_keep(self) -> None:
        cidx, fid = self._selected_cluster_and_fabric()
        if cidx is not None and fid is not None and fid > 0:
            self.set_cluster_keep(cidx, fid)

    def set_cluster_keep(self, cluster_idx: int, fabric_id: int) -> None:
        if not (0 <= cluster_idx < len(self._clusters)):
            return
        self._keep_ids_by_cluster[cluster_idx] = fabric_id
        top = self.dup_tree.topLevelItem(cluster_idx)
        if top is not None:
            for i in range(top.childCount()):
                ch = top.child(i)
                data = ch.data(0, Qt.ItemDataRole.UserRole)
                if isinstance(data, tuple) and data[0] == "fabric":
                    ch.setText(4, "KEEP" if int(data[2]) == fabric_id else "Duplicate")

    def merge_selected_cluster(self, *, cluster_idx: int | None = None) -> int:
        cidx = cluster_idx
        if cidx is None:
            cidx, _ = self._selected_cluster_and_fabric()
        if cidx is None or not (0 <= cidx < len(self._clusters)):
            return 0
        cluster = self._clusters[cidx]
        keep_id = self._keep_ids_by_cluster.get(cidx)
        if keep_id is None and cluster and cluster[0].source_library_id is not None:
            keep_id = cluster[0].source_library_id
        if keep_id is None:
            return 0
        merge_ids = [
            f.source_library_id
            for f in cluster
            if f.source_library_id is not None and f.source_library_id != keep_id
        ]
        merged = self._repo.merge_fabrics(keep_id, merge_ids)
        if merged > 0:
            self.refresh()
            self.library_mutated.emit()
            self.stash_mutated.emit()
        return merged

    def delete_non_keep_in_cluster(self, *, cluster_idx: int | None = None) -> int:
        cidx = cluster_idx
        if cidx is None:
            cidx, _ = self._selected_cluster_and_fabric()
        if cidx is None or not (0 <= cidx < len(self._clusters)):
            return 0
        cluster = self._clusters[cidx]
        keep_id = self._keep_ids_by_cluster.get(cidx)
        del_ids = [
            f.source_library_id
            for f in cluster
            if f.source_library_id is not None and f.source_library_id != keep_id
        ]
        if not del_ids:
            return 0
        deleted = self._repo.delete_fabrics_bulk(del_ids)
        if deleted > 0:
            self.refresh()
            self.library_mutated.emit()
            self.stash_mutated.emit()
        return deleted

    def selected_tag_name(self) -> str | None:
        row = self.tag_table.currentRow()
        if row < 0:
            return None
        item = self.tag_table.item(row, 0)
        return item.text() if item is not None else None

    def rename_tag_direct(self, old_tag: str, new_tag: str) -> int:
        affected = self._repo.rename_tag(old_tag, new_tag)
        self._refresh_stats()
        self._refresh_tags()
        self.library_mutated.emit()
        return affected

    def delete_tag_direct(self, tag_name: str) -> bool:
        ok = self._repo.delete_tag(tag_name)
        if ok:
            self._refresh_stats()
            self._refresh_tags()
            self.library_mutated.emit()
        return ok

    def _on_rename_tag_clicked(self) -> None:
        old_tag = self.selected_tag_name()
        if not old_tag:
            return
        new_tag, ok = QInputDialog.getText(
            self,
            "Rename / Merge Tag",
            f"Rename tag '#{old_tag}' to (enter an existing tag name to merge):",
            text=old_tag,
        )
        if ok and new_tag.strip() and new_tag.strip() != old_tag:
            self.rename_tag_direct(old_tag, new_tag.strip())

    def _on_delete_tag_clicked(self) -> None:
        tag_name = self.selected_tag_name()
        if not tag_name:
            return
        reply = QMessageBox.question(
            self,
            "Delete Tag",
            f"Remove tag '#{tag_name}' from all fabrics in your library?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.delete_tag_direct(tag_name)

    def restore_starters_direct(self) -> int:
        restored = self._repo.restore_starter_fabrics()
        if restored > 0:
            self.refresh()
            self.library_mutated.emit()
        return restored

    def _on_restore_starters(self) -> None:
        restored = self.restore_starters_direct()
        if restored > 0:
            self.dup_summary_label.setText(f"Restored {restored} starter fabric(s)")
        else:
            self.dup_summary_label.setText("All built-in starter fabrics are already present")
