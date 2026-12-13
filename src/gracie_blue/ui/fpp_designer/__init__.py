"""FPP Designer Workshop: interactive FPP pattern editor and section validator."""

from __future__ import annotations

from gracie_blue.ui.fpp_designer.canvas import FPPEditorCanvas as FPPEditorCanvas
from gracie_blue.ui.fpp_designer.dialog import FPPDesignerDialog as FPPDesignerDialog
from gracie_blue.ui.fpp_designer.sections_panel import (
    FPPSectionsPanelWidget as FPPSectionsPanelWidget,
)
from gracie_blue.ui.fpp_designer.tools import FPP_CANVAS_PX as FPP_CANVAS_PX
from gracie_blue.ui.fpp_designer.tools import FPP_TOOL_HINTS as FPP_TOOL_HINTS
from gracie_blue.ui.fpp_designer.tools import FPP_TOOL_TITLES as FPP_TOOL_TITLES
from gracie_blue.ui.fpp_designer.tools import MAX_FPP_ZOOM as MAX_FPP_ZOOM
from gracie_blue.ui.fpp_designer.tools import MIN_FPP_ZOOM as MIN_FPP_ZOOM
from gracie_blue.ui.fpp_designer.tools import SECTION_ACCENT_COLORS as SECTION_ACCENT_COLORS
from gracie_blue.ui.fpp_designer.tools import (
    SECTION_ACCENT_PALETTE as SECTION_ACCENT_PALETTE,
)
from gracie_blue.ui.fpp_designer.tools import FPPEditorTool as FPPEditorTool
from gracie_blue.ui.fpp_designer.tools import section_accent_hex as section_accent_hex
from gracie_blue.ui.fpp_designer.tools import section_accent_qcolor as section_accent_qcolor
