from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import (
    QObject,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QIcon,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSlider,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    AppliqueMotif,
    Block,
    ColorPalette,
    Fabric,
    FPPPattern,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.designer_common import configure_compact_combo
from gracie_blue.ui.icons import (
    render_ui_icon,
)
from gracie_blue.ui.palette.actions import PaletteActionsMixin
from gracie_blue.ui.palette.fabric_model import (
    FabricListModel,
    _SmoothPaletteListWidget,
    _VirtualizedFabricView,
)
from gracie_blue.ui.palette.filters import PaletteFilterMixin
from gracie_blue.ui.palette.motifs_tab import MotifsTabWidget
from gracie_blue.ui.palette.palettes_tab import SavedPalettesTabWidget
from gracie_blue.ui.theme import ThemeName


class _DockTabGroupProxy(QObject):
    """Lightweight QTabWidget-compatible facade backed by independent QDockWidgets."""

    currentChanged = Signal(int)

    def __init__(self, labels: Sequence[str], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._labels: list[str] = list(labels)
        self._docks: list[QDockWidget] = []
        self._current_index: int = 0
        self._syncing: bool = False

    def count(self) -> int:
        return len(self._labels)

    def tabText(self, idx: int) -> str:
        if 0 <= idx < len(self._labels):
            return self._labels[idx]
        return ""

    def currentIndex(self) -> int:
        return self._current_index

    def mark_active(self, idx: int, *, emit_signal: bool = True) -> None:
        """Update logical active panel index without forcibly raising its dock."""
        if not (0 <= idx < len(self._labels)):
            return
        changed = self._current_index != idx
        self._current_index = idx
        if changed and emit_signal:
            self.currentChanged.emit(idx)

    def setCurrentIndex(self, idx: int) -> None:
        if not (0 <= idx < len(self._labels)):
            return
        changed = self._current_index != idx
        self._current_index = idx
        if 0 <= idx < len(self._docks):
            dock = self._docks[idx]
            self._syncing = True
            try:
                if not dock.isVisible():
                    dock.show()
                dock.raise_()
            finally:
                self._syncing = False
        if changed:
            self.currentChanged.emit(idx)

    def bind_docks(self, docks: Sequence[QDockWidget]) -> None:
        self._docks = list(docks)
        for idx, dock in enumerate(self._docks):
            dock.visibilityChanged.connect(
                lambda visible, i=idx: self._on_dock_visibility_changed(i, visible)
            )

    def _on_dock_visibility_changed(self, idx: int, visible: bool) -> None:
        if self._syncing or not visible:
            return
        # When tabbed in a QDockWidget tab group, becoming visible means the user switched tabs
        if self._current_index != idx:
            self._current_index = idx
            self.currentChanged.emit(idx)


class AssetPaletteWidget(PaletteFilterMixin, PaletteActionsMixin, QWidget):
    """Sidebar palette for selecting block templates and high-volume fabric swatches."""

    block_selected = Signal(object)  # Block
    fabric_selected = Signal(object)  # Fabric
    add_fabric_requested = Signal()
    batch_import_requested = Signal()
    manage_stash_requested = Signal(object)  # Fabric | None
    quick_stash_add_requested = Signal(
        object, str, float, float, int
    )  # Fabric, cut_kind, width_in, length_in, qty
    extract_palette_requested = Signal(object)  # Fabric
    find_closest_fabric_requested = Signal(object)  # Fabric
    match_quilt_sketch_colors_requested = Signal()
    fabric_favorite_toggled = Signal(object, bool)  # Fabric, is_favorite
    delete_fabric_requested = Signal(object)  # Fabric
    manage_fabrics_requested = Signal(object)  # Fabric | None
    edit_fabric_requested = Signal(object)  # Fabric
    duplicate_fabric_requested = Signal(object)  # Fabric
    design_block_requested = Signal()
    edit_block_requested = Signal(object)  # Block
    delete_block_requested = Signal(object)  # Block
    use_block_requested = Signal(object)  # Block
    fill_with_block_requested = Signal(object)  # Block
    export_block_requested = Signal(object)  # Block
    fpp_pattern_selected = Signal(object)  # FPPPattern
    design_fpp_requested = Signal()
    edit_fpp_requested = Signal(object)  # FPPPattern
    duplicate_fpp_requested = Signal(object)  # FPPPattern
    rename_fpp_requested = Signal(object)  # FPPPattern
    delete_fpp_requested = Signal(object)  # FPPPattern
    use_fpp_requested = Signal(object)  # FPPPattern
    fill_with_fpp_requested = Signal(object)  # FPPPattern
    place_fpp_requested = Signal(object)  # FPPPattern
    export_fpp_pack_single_requested = Signal(object)  # FPPPattern
    export_fpp_pdf_requested = Signal(object)  # FPPPattern
    active_placeable_changed = Signal()
    palette_apply_quilt_requested = Signal(int, str)  # palette_id, mapping_mode
    palette_apply_selection_requested = Signal(int, str)  # palette_id, mapping_mode
    palette_create_colorway_requested = Signal(int, str)  # palette_id, mapping_mode
    palette_new_requested = Signal()
    palette_save_from_quilt_requested = Signal()
    palette_edit_requested = Signal(int)  # palette_id
    palette_duplicate_requested = Signal(int)  # palette_id
    palette_delete_requested = Signal(int)  # palette_id

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        detached_panels: bool = False,
    ) -> None:
        super().__init__(parent)
        self._detached_panels: bool = detached_panels
        self._blocks: list[Block] = []
        self._fpp_patterns: list[FPPPattern] = []
        self._all_fabrics: list[Fabric] = []
        self._library_repo: LibraryRepository | None = None
        self._doc_fabric_lib_ids: set[int] = set()
        self._stash_yards: dict[int, float] = {}
        self._syncing_filters: bool = False
        self._dark_mode: bool = False
        self._block_icon_cache: dict[tuple[int, int], QIcon] = {}
        self._fpp_icon_cache: dict[tuple[int, int], QIcon] = {}
        self._custom_sketch_colors: list[Fabric] = []

        # Blocks section
        blocks_container = QWidget()
        blocks_layout = QVBoxLayout(blocks_container)
        blocks_layout.setContentsMargins(6, 6, 6, 4)
        blocks_layout.setSpacing(4)

        blocks_header_row = QHBoxLayout()
        blocks_header_row.setContentsMargins(0, 0, 0, 0)
        blocks_header_row.setSpacing(3)
        self.blocks_header = QLabel("Blocks")
        self.blocks_header.setStyleSheet("font-weight: 600;")

        self.block_grid_mode_button = self._make_icon_button(
            "Toggle Block View — switch between visual block grid and compact list",
            checkable=True,
        )
        self.block_grid_mode_button.toggled.connect(self._on_block_grid_mode_toggled)

        self.design_block_button = self._make_icon_button(
            "Design New Block (Ctrl+B) — open the Block Designer to create a custom block"
        )
        self.design_block_button.clicked.connect(self.design_block_requested.emit)

        self.edit_block_button = self._make_icon_button(
            "Edit / Duplicate Block — open the selected block in the Block Designer"
        )
        self.edit_block_button.clicked.connect(self._on_edit_block_clicked)

        self.delete_block_button = self._make_icon_button(
            "Delete Custom Block — remove the selected custom block from your library"
        )
        self.delete_block_button.clicked.connect(self._on_delete_block_clicked)

        blocks_header_row.addWidget(self.blocks_header)
        blocks_header_row.addStretch(1)
        blocks_header_row.addWidget(self.block_grid_mode_button)
        blocks_header_row.addWidget(self.design_block_button)
        blocks_header_row.addWidget(self.edit_block_button)
        blocks_header_row.addWidget(self.delete_block_button)

        self.block_search_edit = QLineEdit()
        self.block_search_edit.setPlaceholderText("Search blocks (e.g. star, log cabin)…")
        self.block_search_edit.setToolTip("Filter blocks by name")
        self.block_search_edit.setClearButtonEnabled(True)
        self.block_search_edit.textChanged.connect(self._apply_block_filter)

        block_controls_row = QHBoxLayout()
        block_controls_row.setContentsMargins(0, 0, 0, 0)
        block_controls_row.setSpacing(4)

        self.block_filter_combo = QComboBox()
        configure_compact_combo(self.block_filter_combo, min_chars=7)
        self.block_filter_combo.setToolTip(
            "Filter blocks by type (Custom, Curved, Stars, or Simple)"
        )
        self.block_filter_combo.addItem("All Blocks", "all")
        self.block_filter_combo.addItem("Custom Blocks", "custom")
        self.block_filter_combo.addItem("Rectangular Blocks", "rectangular")
        self.block_filter_combo.addItem("Polygon (Hex / 60°)", "polygon")
        self.block_filter_combo.addItem("Curved Blocks", "curved")
        self.block_filter_combo.addItem("Stars", "stars")
        self.block_filter_combo.addItem("Creative Grids (CG)", "cg")
        self.block_filter_combo.addItem("Simple (≤ 6 Patches)", "simple")
        self.block_filter_combo.currentIndexChanged.connect(self._apply_block_filter)

        self.block_sort_combo = QComboBox()
        configure_compact_combo(self.block_sort_combo, min_chars=7)
        self.block_sort_combo.setToolTip(
            "Sort visible blocks by name, patch count, or custom first"
        )
        self.block_sort_combo.addItem("Sort: Default", "default")
        self.block_sort_combo.addItem("Sort: Name (A–Z)", "name")
        self.block_sort_combo.addItem("Sort: Simple → Detailed", "patches_asc")
        self.block_sort_combo.addItem("Sort: Detailed → Simple", "patches_desc")
        self.block_sort_combo.addItem("Sort: Custom First", "custom_first")
        self.block_sort_combo.currentIndexChanged.connect(self._apply_block_filter)

        block_controls_row.addWidget(self.block_filter_combo, 1)
        block_controls_row.addWidget(self.block_sort_combo, 1)

        self.block_list = _SmoothPaletteListWidget()
        self.block_list.setIconSize(QSize(44, 44))
        self.block_list.setSpacing(2)
        self.block_list.setUniformItemSizes(True)
        self.block_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.block_list.customContextMenuRequested.connect(self._on_block_context_menu)
        blocks_layout.addLayout(blocks_header_row)
        blocks_layout.addWidget(self.block_search_edit)
        blocks_layout.addLayout(block_controls_row)
        blocks_layout.addWidget(self.block_list)

        # FPP Library tab (parallel to Blocks tab)
        fpp_container = QWidget()
        fpp_layout = QVBoxLayout(fpp_container)
        fpp_layout.setContentsMargins(6, 6, 6, 4)
        fpp_layout.setSpacing(4)

        fpp_header_row = QHBoxLayout()
        fpp_header_row.setContentsMargins(0, 0, 0, 0)
        fpp_header_row.setSpacing(3)
        self.fpp_header = QLabel("FPP Patterns")
        self.fpp_header.setStyleSheet("font-weight: 600;")

        self.fpp_grid_mode_button = self._make_icon_button(
            "Toggle FPP View — switch between visual FPP grid and compact list",
            checkable=True,
        )
        self.fpp_grid_mode_button.toggled.connect(self._on_fpp_grid_mode_toggled)

        self.design_fpp_button = self._make_icon_button(
            "New FPP Pattern — open the FPP Designer Workshop to draft a paper-pieced design"
        )
        self.design_fpp_button.clicked.connect(self.design_fpp_requested.emit)

        self.edit_fpp_button = self._make_icon_button(
            "Edit FPP Pattern — open the selected FPP pattern in the FPP Designer Workshop"
        )
        self.edit_fpp_button.clicked.connect(self._on_edit_fpp_clicked)

        self.duplicate_fpp_button = self._make_icon_button(
            "Duplicate FPP Pattern — create an editable copy in your FPP Library"
        )
        self.duplicate_fpp_button.clicked.connect(self._on_duplicate_fpp_clicked)

        self.place_fpp_button = self._make_icon_button(
            "Place as FPP Layer — add as a standalone whole-quilt or pictorial FPP layer"
        )
        self.place_fpp_button.clicked.connect(self._on_place_fpp_clicked)

        self.delete_fpp_button = self._make_icon_button(
            "Delete Custom FPP Pattern — remove the selected custom FPP pattern from your library"
        )
        self.delete_fpp_button.clicked.connect(self._on_delete_fpp_clicked)

        fpp_header_row.addWidget(self.fpp_header)
        fpp_header_row.addStretch(1)
        fpp_header_row.addWidget(self.fpp_grid_mode_button)
        fpp_header_row.addWidget(self.design_fpp_button)
        fpp_header_row.addWidget(self.edit_fpp_button)
        fpp_header_row.addWidget(self.duplicate_fpp_button)
        fpp_header_row.addWidget(self.place_fpp_button)
        fpp_header_row.addWidget(self.delete_fpp_button)

        self.fpp_search_edit = QLineEdit()
        self.fpp_search_edit.setPlaceholderText("Search FPP patterns (e.g. geese, heart, tree)…")
        self.fpp_search_edit.setToolTip("Filter Foundation Paper Piecing patterns by name")
        self.fpp_search_edit.setClearButtonEnabled(True)
        self.fpp_search_edit.textChanged.connect(self._apply_fpp_filter)

        fpp_controls_row = QHBoxLayout()
        fpp_controls_row.setContentsMargins(0, 0, 0, 0)
        fpp_controls_row.setSpacing(4)

        self.fpp_filter_combo = QComboBox()
        configure_compact_combo(self.fpp_filter_combo, min_chars=7)
        self.fpp_filter_combo.setToolTip(
            "Filter FPP patterns by custom status or section count"
        )
        self.fpp_filter_combo.addItem("All Patterns", "all")
        self.fpp_filter_combo.addItem("Custom Patterns", "custom")
        self.fpp_filter_combo.addItem("Multi-Section", "multi_section")
        self.fpp_filter_combo.addItem("Single-Section", "single_section")
        self.fpp_filter_combo.currentIndexChanged.connect(self._apply_fpp_filter)

        self.fpp_sort_combo = QComboBox()
        configure_compact_combo(self.fpp_sort_combo, min_chars=7)
        self.fpp_sort_combo.setToolTip(
            "Sort visible FPP patterns by name, piece count, or custom first"
        )
        self.fpp_sort_combo.addItem("Sort: Default", "default")
        self.fpp_sort_combo.addItem("Sort: Name (A–Z)", "name")
        self.fpp_sort_combo.addItem("Sort: Few → Many Pieces", "pieces_asc")
        self.fpp_sort_combo.addItem("Sort: Many → Few Pieces", "pieces_desc")
        self.fpp_sort_combo.addItem("Sort: Custom First", "custom_first")
        self.fpp_sort_combo.currentIndexChanged.connect(self._apply_fpp_filter)

        fpp_controls_row.addWidget(self.fpp_filter_combo, 1)
        fpp_controls_row.addWidget(self.fpp_sort_combo, 1)

        self.fpp_list = _SmoothPaletteListWidget()
        self.fpp_list.setIconSize(QSize(44, 44))
        self.fpp_list.setSpacing(2)
        self.fpp_list.setUniformItemSizes(True)
        self.fpp_list.itemDoubleClicked.connect(lambda _it: self._on_use_fpp_clicked())
        self.fpp_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.fpp_list.customContextMenuRequested.connect(self._on_fpp_context_menu)
        fpp_layout.addLayout(fpp_header_row)
        fpp_layout.addWidget(self.fpp_search_edit)
        fpp_layout.addLayout(fpp_controls_row)
        fpp_layout.addWidget(self.fpp_list)

        # Fabrics section (virtualized high-volume list/grid + instant FTS5 search & sort)
        fabrics_container = QWidget()
        fabrics_layout = QVBoxLayout(fabrics_container)
        fabrics_layout.setContentsMargins(6, 4, 6, 6)
        fabrics_layout.setSpacing(4)

        fabrics_header_row = QHBoxLayout()
        fabrics_header_row.setContentsMargins(0, 0, 0, 0)
        fabrics_header_row.setSpacing(2)
        self.fabrics_header = QLabel("Fabrics")
        self.fabrics_header.setStyleSheet("font-weight: 600;")

        self.favorite_button = self._make_icon_button(
            "Toggle Favorite — star or unstar the selected fabric for quick filtering",
            checkable=True,
        )
        self.favorite_button.clicked.connect(self._on_favorite_clicked)

        self.grid_mode_button = self._make_icon_button(
            "Toggle Swatch View — switch between visual swatch grid and compact list",
            checkable=True,
        )
        self.grid_mode_button.toggled.connect(self._on_grid_mode_toggled)

        self.manage_fabrics_button = self._make_icon_button(
            "Fabric Library Studio (Ctrl+Shift+L) — edit, organize, compare, and delete fabrics"
        )
        self.manage_fabrics_button.clicked.connect(
            lambda: self.manage_fabrics_requested.emit(self.selected_fabric())
        )

        self.add_fabric_button = self._make_icon_button(
            "Add Fabric Swatch — create a solid fabric or import and calibrate a swatch image"
        )
        self.add_fabric_button.clicked.connect(self.add_fabric_requested.emit)

        self.batch_import_button = self._make_icon_button(
            "Batch Import Fabrics — import a folder of swatches or a solids CSV/JSON color card"
        )
        self.batch_import_button.clicked.connect(self.batch_import_requested.emit)

        self.stash_button = self._make_icon_button(
            "Personal Fabric Stash — view and manage owned yardage, pre-cuts, and remnants"
        )
        self.stash_button.clicked.connect(
            lambda: self.manage_stash_requested.emit(self.selected_fabric())
        )

        self.delete_fabric_button = self._make_icon_button(
            "Delete Fabric — remove the selected fabric from your library"
        )
        self.delete_fabric_button.clicked.connect(self._on_delete_fabric_clicked)
        self._refresh_icons()

        fabrics_header_row.addWidget(self.fabrics_header)
        fabrics_header_row.addStretch(1)
        fabrics_header_row.addWidget(self.favorite_button)
        fabrics_header_row.addWidget(self.grid_mode_button)
        fabrics_header_row.addWidget(self.manage_fabrics_button)
        fabrics_header_row.addWidget(self.stash_button)
        fabrics_header_row.addWidget(self.add_fabric_button)
        fabrics_header_row.addWidget(self.batch_import_button)
        fabrics_header_row.addWidget(self.delete_fabric_button)

        # Search input
        self.fabric_search_edit = QLineEdit()
        self.fabric_search_edit.setPlaceholderText("Search fabrics, brands, tags…")
        self.fabric_search_edit.setToolTip(
            "Search fabrics by name, manufacturer, collection, notes, or tags"
        )
        self.fabric_search_edit.setClearButtonEnabled(True)
        self.fabric_search_edit.textChanged.connect(self._apply_fabric_filters)

        # Filter + Sort row
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(4)

        self.fabric_filter_combo = QComboBox()
        configure_compact_combo(self.fabric_filter_combo, min_chars=7)
        self.fabric_filter_combo.setToolTip(
            "Filter fabrics by stash status, favorites, quilt usage, or fabric type"
        )
        self.fabric_filter_combo.addItem("All Fabrics", "all")
        self.fabric_filter_combo.addItem("In My Stash", "in_stash")
        self.fabric_filter_combo.addItem("★ Favorites", "favorites")
        self.fabric_filter_combo.addItem("Used in Quilt", "in_quilt")
        self.fabric_filter_combo.addItem("Solids", "type:solid")
        self.fabric_filter_combo.addItem("Prints", "type:print")
        self.fabric_filter_combo.addItem("Batiks", "type:batik")
        self.fabric_filter_combo.addItem("Blenders", "type:blender")
        self.fabric_filter_combo.addItem("Widebacks", "type:wideback")
        self.fabric_filter_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        self.fabric_sort_combo = QComboBox()
        configure_compact_combo(self.fabric_sort_combo, min_chars=7)
        self.fabric_sort_combo.setToolTip("Sort visible fabrics by name, color hue, or brightness")
        self.fabric_sort_combo.addItem("Sort: Default", "id")
        self.fabric_sort_combo.addItem("Sort: Name", "name")
        self.fabric_sort_combo.addItem("Sort: Hue", "hue")
        self.fabric_sort_combo.addItem("Sort: Light → Dark", "value_desc")
        self.fabric_sort_combo.addItem("Sort: Dark → Light", "value_asc")
        self.fabric_sort_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        filter_row.addWidget(self.fabric_filter_combo, 1)
        filter_row.addWidget(self.fabric_sort_combo, 1)

        # Secondary Tag / Brand filter row
        meta_filter_row = QHBoxLayout()
        meta_filter_row.setContentsMargins(0, 0, 0, 0)
        meta_filter_row.setSpacing(4)

        self.fabric_mfr_combo = QComboBox()
        configure_compact_combo(self.fabric_mfr_combo, min_chars=7)
        self.fabric_mfr_combo.setToolTip("Filter fabrics by manufacturer or brand")
        self.fabric_mfr_combo.addItem("All Brands", "")
        self.fabric_mfr_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        self.fabric_tag_combo = QComboBox()
        configure_compact_combo(self.fabric_tag_combo, min_chars=7)
        self.fabric_tag_combo.setToolTip("Filter fabrics by tag")
        self.fabric_tag_combo.addItem("All Tags", "")
        self.fabric_tag_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        meta_filter_row.addWidget(self.fabric_mfr_combo, 1)
        meta_filter_row.addWidget(self.fabric_tag_combo, 1)

        self.fabric_model = FabricListModel(self, icon_size=28)
        self.fabric_list = _VirtualizedFabricView(self)
        self.fabric_list.setModel(self.fabric_model)
        self.fabric_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.fabric_list.customContextMenuRequested.connect(self._on_fabric_context_menu)
        self.fabric_list.delete_pressed.connect(self._on_delete_fabric_clicked)
        self.fabric_list.zoom_step_requested.connect(self._on_fabric_zoom_step)

        zoom_row = QHBoxLayout()
        zoom_row.setContentsMargins(0, 0, 0, 0)
        zoom_row.setSpacing(6)
        zoom_caption = QLabel("Thumb:")
        zoom_caption.setStyleSheet("font-size: 11px;")
        self.fabric_zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.fabric_zoom_slider.setRange(24, 96)
        self.fabric_zoom_slider.setSingleStep(4)
        self.fabric_zoom_slider.setPageStep(12)
        self.fabric_zoom_slider.setValue(28)
        self.fabric_zoom_slider.setToolTip(
            "Scale fabric thumbnail size (24–96 px) or Ctrl+Scroll over list"
        )
        self.fabric_zoom_slider.valueChanged.connect(self._on_fabric_zoom_changed)
        self.fabric_zoom_label = QLabel("28px")
        self.fabric_zoom_label.setMinimumWidth(34)
        self.fabric_zoom_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.fabric_zoom_label.setStyleSheet("font-size: 11px;")
        zoom_row.addWidget(zoom_caption)
        zoom_row.addWidget(self.fabric_zoom_slider, 1)
        zoom_row.addWidget(self.fabric_zoom_label)

        fabrics_layout.addLayout(fabrics_header_row)
        fabrics_layout.addWidget(self.fabric_search_edit)
        fabrics_layout.addLayout(filter_row)
        fabrics_layout.addLayout(meta_filter_row)
        fabrics_layout.addLayout(zoom_row)
        fabrics_layout.addWidget(self.fabric_list)

        # Sketch Colors tab (parallel to Fabrics tab in the lower fills dock)
        colors_container = QWidget()
        colors_layout = QVBoxLayout(colors_container)
        colors_layout.setContentsMargins(6, 6, 6, 6)
        colors_layout.setSpacing(5)

        colors_header_row = QHBoxLayout()
        colors_header_row.setContentsMargins(0, 0, 0, 0)
        colors_header_row.setSpacing(4)
        self.colors_header = QLabel("Sketch Colors")
        self.colors_header.setStyleSheet("font-weight: 600;")
        self.pick_sketch_color_button = QPushButton("+ Pick Color…")
        self.pick_sketch_color_button.setToolTip(
            "Pick any custom ideal color from the color wheel to add to your Sketch Palette"
        )
        self.pick_sketch_color_button.clicked.connect(self._on_pick_custom_sketch_color)
        colors_header_row.addWidget(self.colors_header)
        colors_header_row.addStretch(1)
        colors_header_row.addWidget(self.pick_sketch_color_button)

        self.sketch_color_list = _SmoothPaletteListWidget()
        self.sketch_color_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.sketch_color_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.sketch_color_list.setMovement(QListWidget.Movement.Static)
        self.sketch_color_list.setWrapping(True)
        self.sketch_color_list.setUniformItemSizes(True)
        self.sketch_color_list.setIconSize(QSize(32, 32))
        self.sketch_color_list.setGridSize(QSize(44, 42))
        self.sketch_color_list.setSpacing(2)
        self.sketch_color_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.sketch_color_list.verticalScrollBar().setSingleStep(40)
        self.sketch_color_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sketch_color_list.customContextMenuRequested.connect(
            self._on_sketch_color_context_menu
        )
        self.sketch_color_list.currentItemChanged.connect(self._on_sketch_color_changed)

        sketch_actions_row = QHBoxLayout()
        sketch_actions_row.setContentsMargins(0, 0, 0, 0)
        sketch_actions_row.setSpacing(4)
        self.find_closest_color_button = QPushButton("Find Closest Fabric…")
        self.find_closest_color_button.setToolTip(
            "Find the closest matching real library or stash fabric for the selected sketch color"
        )
        self.find_closest_color_button.clicked.connect(self._on_find_closest_sketch_clicked)
        self.match_all_sketch_button = QPushButton("Match Quilt…")
        self.match_all_sketch_button.setToolTip(
            "Match every sketch color currently used on the quilt to real library or stash fabrics"
        )
        self.match_all_sketch_button.clicked.connect(
            self.match_quilt_sketch_colors_requested.emit
        )
        sketch_actions_row.addWidget(self.find_closest_color_button, 1)
        sketch_actions_row.addWidget(self.match_all_sketch_button)

        colors_layout.addLayout(colors_header_row)
        colors_layout.addWidget(self.sketch_color_list, 1)
        colors_layout.addLayout(sketch_actions_row)

        self.palettes_tab = SavedPalettesTabWidget(self)
        self.palettes_tab.apply_quilt_requested.connect(self.palette_apply_quilt_requested.emit)
        self.palettes_tab.apply_selection_requested.connect(
            self.palette_apply_selection_requested.emit
        )
        self.palettes_tab.create_colorway_requested.connect(
            self.palette_create_colorway_requested.emit
        )
        self.palettes_tab.new_palette_requested.connect(self.palette_new_requested.emit)
        self.palettes_tab.save_from_quilt_requested.connect(
            self.palette_save_from_quilt_requested.emit
        )
        self.palettes_tab.edit_palette_requested.connect(self.palette_edit_requested.emit)
        self.palettes_tab.duplicate_palette_requested.connect(
            self.palette_duplicate_requested.emit
        )
        self.palettes_tab.delete_palette_requested.connect(self.palette_delete_requested.emit)

        self.motifs_tab = MotifsTabWidget(self)
        self.motifs_panel = self.motifs_tab

        self.blocks_panel = blocks_container
        self.fpp_panel = fpp_container
        self.fabrics_panel = fabrics_container
        self.colors_panel = colors_container
        self.palettes_panel = self.palettes_tab

        if self._detached_panels:
            for hdr in (
                self.blocks_header,
                self.fpp_header,
                self.fabrics_header,
                self.colors_header,
            ):
                hdr.setVisible(False)
            self.upper_tabs: QTabWidget | _DockTabGroupProxy = _DockTabGroupProxy(
                ["Blocks", "FPP"], self
            )
            self.lower_tabs: QTabWidget | _DockTabGroupProxy = _DockTabGroupProxy(
                ["Fabrics", "Colors", "Palettes"], self
            )
            self.upper_tabs.currentChanged.connect(
                lambda _idx: self.active_placeable_changed.emit()
            )
            self.lower_tabs.currentChanged.connect(self._on_lower_tab_changed)
        else:
            self.upper_tabs = QTabWidget()
            self.upper_tabs.setDocumentMode(True)
            self.upper_tabs.addTab(blocks_container, "Blocks")
            self.upper_tabs.addTab(fpp_container, "FPP")
            self.upper_tabs.currentChanged.connect(
                lambda _idx: self.active_placeable_changed.emit()
            )

            self.lower_tabs = QTabWidget()
            self.lower_tabs.setDocumentMode(True)
            self.lower_tabs.addTab(fabrics_container, "Fabrics")
            self.lower_tabs.addTab(colors_container, "Colors")
            self.lower_tabs.addTab(self.palettes_tab, "Palettes")
            self.lower_tabs.currentChanged.connect(self._on_lower_tab_changed)

            splitter = QSplitter(Qt.Orientation.Vertical)
            splitter.addWidget(self.upper_tabs)
            splitter.addWidget(self.lower_tabs)
            splitter.setStretchFactor(0, 1)
            splitter.setStretchFactor(1, 2)

            root_layout = QVBoxLayout(self)
            root_layout.setContentsMargins(0, 0, 0, 0)
            root_layout.addWidget(splitter)

        self._rebuild_sketch_color_list()

        self.block_list.currentItemChanged.connect(self._on_block_changed)
        self.block_list.itemClicked.connect(self._on_block_clicked)
        self.fpp_list.currentItemChanged.connect(self._on_fpp_changed)
        self.fpp_list.itemClicked.connect(self._on_fpp_clicked)
        self.fabric_list.selectionModel().currentChanged.connect(self._on_fabric_row_changed)
        self.fabric_list.clicked.connect(self._on_fabric_index_clicked)
        self.sketch_color_list.itemClicked.connect(self._on_sketch_color_clicked)

    def bind_panel_docks(
        self,
        *,
        blocks_dock: QDockWidget,
        fpp_dock: QDockWidget,
        fabrics_dock: QDockWidget,
        colors_dock: QDockWidget,
        palettes_dock: QDockWidget,
    ) -> None:
        """Bind detached QDockWidgets so tab proxies track and raise panels smoothly."""
        if isinstance(self.upper_tabs, _DockTabGroupProxy):
            self.upper_tabs.bind_docks([blocks_dock, fpp_dock])
        if isinstance(self.lower_tabs, _DockTabGroupProxy):
            self.lower_tabs.bind_docks([fabrics_dock, colors_dock, palettes_dock])

    def set_library_context(
        self,
        repo: LibraryRepository | None,
        *,
        document_fabric_ids: set[int] | None = None,
    ) -> None:
        """Bind SQLite LibraryRepository for instant FTS5 filtering on 5,000+ fabrics."""
        self._library_repo = repo
        self._doc_fabric_lib_ids = set(document_fabric_ids or ())
        self._refresh_filter_dropdowns()

    def set_document_fabric_ids(self, document_fabric_ids: set[int]) -> None:
        self._doc_fabric_lib_ids = set(document_fabric_ids)
        if self.fabric_filter_combo.currentData() == "in_quilt":
            self._apply_fabric_filters()

    def set_applique_motifs(self, motifs: list[AppliqueMotif]) -> None:
        """Populate the Motifs dock list with library motifs."""
        self.motifs_tab.set_motifs(motifs)

    def selected_applique_motif(self) -> AppliqueMotif | None:
        """Return the currently selected AppliqueMotif in the Motifs dock."""
        return self.motifs_tab.selected_motif()

    def set_stash_summary(self, stash_yards: dict[int, float]) -> None:
        """Update inline stash badges and refresh if Design-From-Stash filter is active."""
        self._stash_yards = dict(stash_yards)
        self.fabric_model.set_stash_summary(self._stash_yards)
        if self.fabric_filter_combo.currentData() == "in_stash":
            self._apply_fabric_filters()

    def set_assets(self, blocks: list[Block], fabrics: list[Fabric]) -> None:
        prev_block_name = self.selected_block().name if self.selected_block() else None
        prev_fabric_name = self.selected_fabric().name if self.selected_fabric() else None

        self._blocks = list(blocks)
        self._all_fabrics = list(fabrics)
        self._block_icon_cache.clear()

        self._apply_block_filter(preserve_block_name=prev_block_name)

        self._refresh_filter_dropdowns()
        self._apply_fabric_filters(preserve_fabric_name=prev_fabric_name)

    def set_fpp_patterns(self, patterns: list[FPPPattern]) -> None:
        prev_name = self.selected_fpp_pattern().name if self.selected_fpp_pattern() else None
        self._fpp_patterns = list(patterns)
        self._fpp_icon_cache.clear()
        self._apply_fpp_filter(preserve_name=prev_name)

    def set_color_palettes(self, palettes: list[ColorPalette]) -> None:
        """Refresh the Saved Palettes tab."""
        self.palettes_tab.set_palettes(palettes, self._library_repo)

    @staticmethod
    def _make_icon_button(tooltip: str, *, checkable: bool = False) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setCheckable(checkable)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors when switching Light or Dark Studio themes."""
        self._dark_mode = theme == "dark"
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.design_block_button.setIcon(render_ui_icon("plus", size=16, dark_mode=dm))
        self.edit_block_button.setIcon(render_ui_icon("edit", size=16, dark_mode=dm))
        self.delete_block_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.design_fpp_button.setIcon(render_ui_icon("plus", size=16, dark_mode=dm))
        self.edit_fpp_button.setIcon(render_ui_icon("edit", size=16, dark_mode=dm))
        self.duplicate_fpp_button.setIcon(render_ui_icon("copy", size=16, dark_mode=dm))
        self.place_fpp_button.setIcon(render_ui_icon("add_layer", size=16, dark_mode=dm))
        self.delete_fpp_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.stash_button.setIcon(render_ui_icon("stash", size=16, dark_mode=dm))
        self.manage_fabrics_button.setIcon(render_ui_icon("edit", size=16, dark_mode=dm))
        self.add_fabric_button.setIcon(render_ui_icon("plus", size=16, dark_mode=dm))
        self.batch_import_button.setIcon(render_ui_icon("batch_folder", size=16, dark_mode=dm))
        self.delete_fabric_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self._refresh_toggle_icons()

    def _refresh_toggle_icons(self) -> None:
        dm = self._dark_mode
        star_icon = "star_filled" if self.favorite_button.isChecked() else "star_outline"
        self.favorite_button.setIcon(render_ui_icon(star_icon, size=16, dark_mode=dm))
        view_icon = "list_view" if self.grid_mode_button.isChecked() else "grid_view"
        self.grid_mode_button.setIcon(render_ui_icon(view_icon, size=16, dark_mode=dm))
        blk_icon = "list_view" if self.block_grid_mode_button.isChecked() else "grid_view"
        self.block_grid_mode_button.setIcon(render_ui_icon(blk_icon, size=16, dark_mode=dm))
        fpp_icon = "list_view" if self.fpp_grid_mode_button.isChecked() else "grid_view"
        self.fpp_grid_mode_button.setIcon(render_ui_icon(fpp_icon, size=16, dark_mode=dm))
