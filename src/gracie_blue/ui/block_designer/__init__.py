"""Block Designer Studio: interactive pieced block editor and repeat preview."""

from __future__ import annotations

from gracie_blue.ui.block_designer.canvas import BlockEditorCanvas as BlockEditorCanvas
from gracie_blue.ui.block_designer.dialog import BlockDesignerDialog as BlockDesignerDialog
from gracie_blue.ui.block_designer.repeat_preview import BlockRepeatPreview as BlockRepeatPreview
from gracie_blue.ui.block_designer.tools import BLOCK_CANVAS_SIZE as BLOCK_CANVAS_SIZE
from gracie_blue.ui.block_designer.tools import BLOCK_TOOL_TITLES as BLOCK_TOOL_TITLES
from gracie_blue.ui.block_designer.tools import MAX_CANVAS_ZOOM as MAX_CANVAS_ZOOM
from gracie_blue.ui.block_designer.tools import MIN_CANVAS_ZOOM as MIN_CANVAS_ZOOM
from gracie_blue.ui.block_designer.tools import SVG_FILE_FILTER as SVG_FILE_FILTER
from gracie_blue.ui.block_designer.tools import TOOL_HINTS as TOOL_HINTS
from gracie_blue.ui.block_designer.tools import BlockEditorTool as BlockEditorTool
