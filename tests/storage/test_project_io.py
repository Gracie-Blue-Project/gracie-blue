from __future__ import annotations

import json
from pathlib import Path

import pytest

from gracie_blue.models import (
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    Patch,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.storage import (
    deserialize_document,
    document_from_json,
    load_project,
    save_project,
)

DESIGN_DOC_EXAMPLE_JSON = """
{
  "schema_version": 1,
  "quilt": {
    "name": "Gracie's First Quilt",
    "display_units": "in",
    "width_in": 56.0,
    "height_in": 56.0,
    "seam_allowance_in": 0.25
  },
  "fabrics": {
    "fab_1": {
      "source_library_id": 1,
      "name": "Kona Indigo",
      "color_hex": "#2B4C7E",
      "image_path": null,
      "swatch_scale_in": 4.0,
      "width_in": 42.0
    },
    "fab_2": {
      "source_library_id": 2,
      "name": "Kona Snow",
      "color_hex": "#F7F7F4",
      "image_path": null,
      "swatch_scale_in": 4.0,
      "width_in": 42.0
    },
    "fab_3": {
      "source_library_id": 3,
      "name": "Kona Ochre",
      "color_hex": "#C88A2B",
      "image_path": null,
      "swatch_scale_in": 4.0,
      "width_in": 42.0
    }
  },
  "blocks": {
    "blk_hst": {
      "source_library_id": 2,
      "name": "Half-Square Triangle",
      "geometry_family": "square",
      "patches": [
        {
          "patch_index": 0, "shape_type": "polygon",
          "points": [[0,0],[1,0],[0,1]], "color_slot": 1
        },
        {
          "patch_index": 1, "shape_type": "polygon",
          "points": [[1,0],[1,1],[0,1]], "color_slot": 2
        }
      ]
    }
  },
  "layers": [
    {
      "id": "layer_1",
      "name": "Main Grid",
      "type": "grid",
      "visible": true,
      "locked": false,
      "opacity": 1.0,
      "grid_spec": {
        "grid_type": "square",
        "cols": 4,
        "rows": 4,
        "cell_width_in": 12.0,
        "cell_height_in": 12.0,
        "origin_x_in": 4.0,
        "origin_y_in": 4.0
      },
      "cells": {
        "0,0": {
          "block_key": "blk_hst",
          "rotation_deg": 0,
          "flip_h": false,
          "flip_v": false,
          "slot_fabrics": { "1": "fab_1", "2": "fab_2" },
          "patch_overrides": {}
        }
      }
    },
    {
      "id": "layer_2",
      "name": "Outer Border",
      "type": "border",
      "visible": true,
      "locked": false,
      "opacity": 1.0,
      "border_spec": {
        "inner_bounds_in": { "x": 4.0, "y": 4.0, "width": 48.0, "height": 48.0 },
        "widths_in": { "top": 4.0, "right": 4.0, "bottom": 4.0, "left": 4.0 },
        "corner_style": "cornerstone",
        "fill_mode": "solid",
        "edge_fabrics": {
          "top": "fab_1",
          "right": "fab_1",
          "bottom": "fab_1",
          "left": "fab_1"
        },
        "cornerstone_fabrics": {
          "top_left": "fab_3",
          "top_right": "fab_3",
          "bottom_right": "fab_3",
          "bottom_left": "fab_3"
        }
      }
    }
  ]
}
"""


def test_parse_design_doc_example_verbatim() -> None:
    doc = document_from_json(DESIGN_DOC_EXAMPLE_JSON)

    assert doc.schema_version == 1
    assert doc.name == "Gracie's First Quilt"
    assert doc.display_units == "in"
    assert doc.width_in == 56.0
    assert doc.height_in == 56.0
    assert doc.seam_allowance_in == 0.25

    assert set(doc.fabrics) == {"fab_1", "fab_2", "fab_3"}
    assert doc.fabrics["fab_1"].name == "Kona Indigo"
    assert doc.fabrics["fab_1"].source_library_id == 1

    assert "blk_hst" in doc.blocks
    hst = doc.blocks["blk_hst"]
    assert len(hst.patches) == 2
    assert hst.patches[0].points == [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)]

    assert len(doc.layers) == 2
    grid_layer = doc.layers[0]
    border_layer = doc.layers[1]
    assert isinstance(grid_layer, GridLayer)
    assert isinstance(border_layer, BorderLayer)

    cell = grid_layer.cells["0,0"]
    assert cell.slot_fabrics == {1: "fab_1", 2: "fab_2"}
    assert cell.patch_overrides == {}

    assert border_layer.border_spec.corner_style == "cornerstone"
    assert border_layer.border_spec.cornerstone_fabrics["top_left"] == "fab_3"


def test_save_and_load_project_roundtrip(tmp_path: Path) -> None:
    doc = QuiltDocument(
        name="Roundtrip Quilt",
        width_in=60.0,
        height_in=72.0,
        display_units="mm",
        seam_allowance_in=0.25,
        fabrics={
            "fab_1": Fabric(
                name="Kona Indigo",
                manufacturer="Robert Kaufman",
                color_hex="#2B4C7E",
                notes="Background",
                source_library_id=1,
            ),
            "fab_2": Fabric(name="Kona Snow", color_hex="#F7F7F4", source_library_id=2),
            "fab_3": Fabric(name="Kona Ochre", color_hex="#C88A2B", source_library_id=3),
        },
        blocks={
            "blk_hst": Block(
                name="Half-Square Triangle",
                geometry_family="square",
                grid_cols=1,
                grid_rows=1,
                source_library_id=2,
                patches=[
                    Patch(0, [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], color_slot=1),
                    Patch(1, [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=2),
                ],
            )
        },
        layers=[
            GridLayer(
                id="layer_1",
                name="Main Grid",
                visible=True,
                locked=False,
                opacity=0.85,
                grid_spec=GridSpec(
                    grid_type="square",
                    cols=4,
                    rows=5,
                    cell_width_in=12.0,
                    cell_height_in=12.0,
                    origin_x_in=6.0,
                    origin_y_in=6.0,
                ),
                cells={
                    "0,0": CellPlacement(
                        block_key="blk_hst",
                        rotation_deg=90,
                        flip_h=True,
                        flip_v=False,
                        slot_fabrics={1: "fab_1", 2: "fab_2"},
                        patch_overrides={0: "fab_3"},
                    )
                },
            ),
            BorderLayer(
                id="layer_2",
                name="Mitered Border",
                visible=False,
                locked=True,
                opacity=1.0,
                border_spec=BorderSpec(
                    inner_bounds_in=RectBounds(x=6.0, y=6.0, width=48.0, height=60.0),
                    widths_in=BorderWidths(top=6.0, right=6.0, bottom=6.0, left=6.0),
                    corner_style="mitered",
                    fill_mode="solid",
                    edge_fabrics={
                        "top": "fab_1",
                        "right": "fab_2",
                        "bottom": "fab_1",
                        "left": "fab_2",
                    },
                ),
            ),
        ],
    )

    project_file = tmp_path / "nested" / "my_quilt.gracie"
    save_project(doc, project_file)
    assert project_file.exists()

    # Verify JSON has string keys for slot_fabrics and patch_overrides
    raw = json.loads(project_file.read_text(encoding="utf-8"))
    assert raw["layers"][0]["cells"]["0,0"]["slot_fabrics"] == {"1": "fab_1", "2": "fab_2"}
    assert raw["layers"][0]["cells"]["0,0"]["patch_overrides"] == {"0": "fab_3"}

    loaded = load_project(project_file)
    assert loaded == doc


def test_deserialize_errors() -> None:
    with pytest.raises(ValueError, match="Invalid .gracie JSON"):
        document_from_json("{not valid json")

    with pytest.raises(ValueError, match="Unsupported .gracie schema_version"):
        deserialize_document({"schema_version": 99, "quilt": {"name": "Future"}})

    with pytest.raises(ValueError, match="'quilt' metadata object"):
        deserialize_document({"schema_version": 1})

    with pytest.raises(ValueError, match="Unsupported layer type"):
        deserialize_document(
            {
                "schema_version": 1,
                "quilt": {"name": "Bad Layer", "width_in": 40.0, "height_in": 40.0},
                "layers": [{"id": "l1", "name": "Unknown", "type": "fpp_future"}],
            }
        )
