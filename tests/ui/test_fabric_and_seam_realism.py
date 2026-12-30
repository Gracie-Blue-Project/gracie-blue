from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    Block,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    Patch,
    QuiltDocument,
    QuiltingOverlaySpec,
)
from gracie_blue.storage import deserialize_document, serialize_document
from gracie_blue.storage.export.image import export_quilt_png
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.canvas.realism import build_cotton_weave_pixmap
from gracie_blue.ui.main_window import MainWindow


def test_cotton_weave_pixmap_has_subtle_texture_variance(qapp: QApplication) -> None:
    _ = qapp
    pm = build_cotton_weave_pixmap(QColor("#2B5B9E"), tile_px=64)
    img = pm.toImage()
    vals = {img.pixelColor(x, y).red() for x in range(16) for y in range(16)}
    # Woven threads produce subtle shade variation (not flat single color)
    assert len(vals) >= 4
    assert max(vals) - min(vals) <= 32


def test_quilting_overlay_stitch_style_persistence_roundtrip() -> None:
    doc = QuiltDocument(
        name="Stitch Style",
        width_in=20.0,
        height_in=20.0,
        quilting_overlay=QuiltingOverlaySpec(
            enabled=True,
            pattern="crosshatch",
            stitch_style="triple_bean",
            show_stitch_shadow=True,
        ),
    )
    loaded = deserialize_document(serialize_document(doc))
    assert loaded.quilting_overlay.stitch_style == "triple_bean"
    assert loaded.quilting_overlay.show_stitch_shadow is True


def test_canvas_realism_toggle_design_wall_sync_and_png_export(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "realism.db")
    win = MainWindow(library_repo=repo)
    win.show()
    qapp.processEvents()

    try:
        assert win.canvas.fabric_realism is False
        win.action_toggle_realism.setChecked(True)
        qapp.processEvents()
        assert win.canvas.fabric_realism is True
        assert win.canvas_container.design_wall_bar.realism_btn.isChecked() is True

        # Export PNG with realism vs flat and confirm non-identical textured output
        doc = QuiltDocument(
            name="Realism PNG",
            width_in=8.0,
            height_in=8.0,
            fabrics={"f": Fabric(name="Indigo", color_hex="#2B5B9E")},
            blocks={
                "sq": Block(
                    name="Sq",
                    patches=[Patch(0, [(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1)],
                )
            },
            quilting_overlay=QuiltingOverlaySpec(
                enabled=True, pattern="crosshatch", spacing_in=2.0, stitch_style="triple_bean"
            ),
            layers=[
                GridLayer(
                    id="g",
                    name="Grid",
                    grid_spec=GridSpec(
                        grid_type="square", cols=2, rows=2, cell_width_in=4.0, cell_height_in=4.0
                    ),
                    cells={
                        f"{c},{r}": CellPlacement(block_key="sq", slot_fabrics={1: "f"})
                        for r in range(2)
                        for c in range(2)
                    },
                )
            ],
        )
        p_flat = tmp_path / "flat.png"
        p_real = tmp_path / "real.png"
        export_quilt_png(doc, p_flat, dpi=72, fabric_realism=False)
        export_quilt_png(doc, p_real, dpi=72, fabric_realism=True)
        with Image.open(p_flat) as im_f, Image.open(p_real) as im_r:
            assert im_f.tobytes() != im_r.tobytes()
    finally:
        win._is_modified = False
        win.close()
