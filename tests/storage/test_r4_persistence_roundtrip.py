from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path

import pytest

from gracie_blue.models.assets import (
    AppliqueMotif,
    BezierAnchor,
    Block,
    Fabric,
    MotifPiece,
    Patch,
)
from gracie_blue.models.document import (
    ColorwayVariation,
    ProjectSpecCard,
    QuiltDocument,
    QuiltingOverlaySpec,
)
from gracie_blue.models.layers import (
    BackgroundLayer,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    FloatingBlock,
    FPPLayer,
    FPPPattern,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    FussyCutTransform,
    GridLayer,
    GridSpec,
    LayerGroup,
    RectBounds,
    ReferenceLayer,
)
from gracie_blue.storage.block_io import (
    export_blocks_pack,
    extract_blocks_from_project,
    import_blocks_pack,
)
from gracie_blue.storage.fpp_io import export_fpp_pack, import_fpp_pack
from gracie_blue.storage.motif_io import export_motif_pack, import_motif_pack
from gracie_blue.storage.project_io import (
    deserialize_document,
    document_from_json,
    document_to_json,
    load_project,
    save_portable_project,
    save_project,
)
from gracie_blue.storage.session import AutosaveManager


def _make_kitchen_sink_document(tmp_path: Path) -> QuiltDocument:
    swatch_a = tmp_path / "indigo.png"
    swatch_b = tmp_path / "cream.png"
    ref_img = tmp_path / "sketch.png"
    swatch_a.write_bytes(b"\x89PNG\r\n\x1a\nfake-indigo")
    swatch_b.write_bytes(b"\x89PNG\r\n\x1a\nfake-cream")
    ref_img.write_bytes(b"\x89PNG\r\n\x1a\nfake-ref")

    fpp_fc = FussyCutTransform(
        offset_x_in=0.5,
        offset_y_in=-0.25,
        rotation_deg=15.0,
        scale=1.2,
        flip_h=True,
    )
    fpp_pat = FPPPattern(
        name="Star Section",
        width_in=12.0,
        height_in=12.0,
        notes="Press seams open",
        assembly_steps=["Join A to B", "Square up"],
        is_builtin=True,
        source_library_id=7,
        sections=[
            FPPSection(
                id="sec_a",
                label="A",
                x_in=0.0,
                y_in=0.0,
                width_in=6.0,
                height_in=6.0,
                rotation_deg=90.0,
                pieces=[
                    FPPPiece(
                        piece_number=1,
                        points=[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)],
                        color_slot=1,
                        fabric_id="fab_print",
                        label="A1",
                        fussy_cut=fpp_fc,
                    ),
                    FPPPiece(
                        piece_number=2,
                        points=[(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                        color_slot=2,
                        fabric_id="fab_sketch",
                        label="A2",
                    ),
                ],
            )
        ],
    )

    fpp_block = Block(
        name="FPP Star Block",
        geometry_family="square",
        grid_cols=2,
        grid_rows=2,
        is_builtin=True,
        source_library_id=12,
        suggested_size_in=12.0,
        min_size_in=6.0,
        suggested_height_in=12.0,
        min_height_in=6.0,
        patches=[
            Patch(
                patch_index=0,
                points=[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)],
                color_slot=1,
                fpp_section_label="A",
                fpp_piece_number=1,
                fpp_label="A1",
            ),
            Patch(
                patch_index=1,
                points=[(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                color_slot=2,
                fpp_section_label="A",
                fpp_piece_number=2,
                fpp_label="A2",
            ),
        ],
        fpp_pattern=fpp_pat,
    )

    fab_sketch = Fabric(
        name="Ideal Ocean",
        color_hex="#2B5B9E",
        manufacturer="Sketch Palette",
        fabric_type="sketch",
        collection="Concepts",
        color_hue=215.5,
        color_value=39.2,
        is_favorite=True,
        tags=["concept", "blue"],
        notes="Match later",
    )
    fab_print = Fabric(
        name="Indigo Print",
        color_hex="#23395D",
        manufacturer="Maker",
        image_path=str(swatch_a),
        swatch_scale_in=6.0,
        width_in=44.0,
        fabric_type="print",
        collection="Autumn",
        swatch_hash="abc123def456",
        thumb_path="/tmp/thumb.png",
        color_hue=217.1,
        color_value=24.8,
        is_favorite=False,
        tags=["floral", "indigo"],
    )
    fab_wide = Fabric(
        name="Cream Wideback",
        color_hex="#F5F0E1",
        image_path=str(swatch_b),
        width_in=108.0,
        fabric_type="wideback",
        tags=["backing"],
    )

    grid_layer = GridLayer(
        id="grid_1",
        name="Main Grid",
        group_id="grp_top",
        grid_spec=GridSpec(
            grid_type="square",
            cols=2,
            rows=2,
            cell_width_in=12.0,
            cell_height_in=12.0,
            origin_x_in=4.0,
            origin_y_in=4.0,
            sashing_width_in=0.0,
            sashing_fabric_id="fab_sketch",
            sashing_cornerstones=True,
            sashing_cornerstone_fabric_id="fab_print",
            sashing_outer_edges=True,
            strip_width_in=2.5,
            strip_segment_length_in=14.0,
            strip_variable_widths_in=[1.5, 2.5],
            strip_variable_lengths_in=[8.0, 12.0],
            strip_stagger_ratio=0.25,
            strip_bargello_amplitude=4,
            strip_rail_count=5,
            strip_symmetry_mode="mirror_h",
            strip_cut_mode="continuous",
        ),
        cells={
            "0,0": CellPlacement(
                block_key="blk_fpp",
                rotation_deg=90,
                flip_h=True,
                flip_v=False,
                slot_fabrics={1: "fab_print", 2: "fab_sketch"},
                patch_overrides={0: "fab_wide"},
                fussy_cuts={0: fpp_fc},
                custom_width_in=12.0,
                custom_height_in=12.0,
                offset_x_in=0.25,
                offset_y_in=-0.5,
                free_rotation_deg=0.0,
            )
        },
        modular_blocks=[
            FloatingBlock(
                id="mblk_1",
                name="Mod Star",
                block_key="blk_fpp",
                x_in=2.0,
                y_in=3.0,
                width_in=10.0,
                height_in=10.0,
                scale=1.1,
                rotation_deg=15.0,
                flip_h=True,
                slot_fabrics={1: "fab_print"},
                patch_overrides={0: "fab_sketch"},
                fussy_cuts={0: fpp_fc},
            )
        ],
    )

    border_layer = BorderLayer(
        id="border_1",
        name="Pieced Border",
        group_id="grp_top",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(4.0, 4.0, 24.0, 24.0),
            widths_in=BorderWidths(4.0, 4.0, 4.0, 4.0),
            corner_style="butt",
            fill_mode="pieced",
            edge_fabrics={"top": "fab_print"},
            cornerstone_fabrics={"top_left": "fab_wide"},
            pieced_block_key="blk_fpp",
            pieced_unit_length_in=4.0,
            pieced_slot_fabrics={1: "fab_print", 2: "fab_sketch"},
            pieced_lock_unit_size=True,
            pieced_base_rotation_deg=90,
            pieced_alternate_rotation_deg=180,
            pieced_edge_symmetry="mirror_inward",
            pieced_quilt_symmetry="mirror",
            pieced_corner_mode="dedicated_corner",
            pieced_unit_overrides={"top": {0: 270}},
            pieced_style="block",
            pieced_start_offset_in=1.0,
            pieced_patch_overrides={"top:0:0": "fab_wide"},
            pieced_rows=2,
            pieced_row_alt_rotation_deg=180,
            pieced_row_mirror=True,
            pieced_row_half_offset=True,
            pieced_center_half_offset=True,
            edge_shape="straight",
            edge_repeat_in=8.0,
            edge_depth_in=2.0,
            target_layer_id="grid_1",
            strip_cut_mode="continuous",
        ),
    )

    free_layer = FreeformLayer(
        id="free_1",
        name="Applique",
        polygons=[
            FreeformPolygon(
                id="poly_1",
                name="Ring",
                points=[(0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)],
                holes=[[(2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0)]],
                x_in=10.0,
                y_in=10.0,
                scale=1.0,
                rotation_deg=0.0,
                fabric_id="fab_print",
                motif_group_id="motif_1",
                fussy_cut=fpp_fc,
            )
        ],
        blocks=[
            FloatingBlock(
                id="fblk_1",
                name="Floater",
                block_key="blk_fpp",
                x_in=5.0,
                y_in=5.0,
                width_in=8.0,
                height_in=8.0,
                slot_fabrics={1: "fab_sketch"},
                patch_overrides={1: "fab_print"},
                fussy_cuts={1: fpp_fc},
            )
        ],
    )

    bg_layer = BackgroundLayer(
        id="bg_1",
        name="Back Drop",
        fabric_id="fab_wide",
        fit_to_canvas=False,
        x_in=1.0,
        y_in=2.0,
        width_in=30.0,
        height_in=30.0,
        yardage_mode="visual_only",
    )

    ref_layer = ReferenceLayer(
        id="ref_1",
        name="Reference",
        group_id="grp_top",
        image_path=str(ref_img),
        x_in=0.0,
        y_in=0.0,
        width_in=32.0,
        height_in=32.0,
        rotation_deg=5.0,
        opacity=0.5,
        locked=True,
    )

    fpp_layer = FPPLayer(
        id="fpp_1",
        name="FPP Layer",
        show_numbers=False,
        sections=fpp_pat.sections,
    )

    cw = ColorwayVariation(
        id="cw_alt",
        name="Alt Colorway",
        fabrics={"fab_sketch": fab_sketch, "fab_alt": fab_print},
        layer_fabric_state={
            "grid_1": {
                "cells": {
                    "0,0": {
                        "slot_fabrics": {1: "fab_alt"},
                        "patch_overrides": {0: "fab_alt"},
                    }
                },
                "modular_blocks": {
                    "mblk_1": {
                        "slot_fabrics": {1: "fab_alt"},
                        "patch_overrides": {0: "fab_sketch"},
                    }
                },
            },
            "border_1": {"pieced_slot_fabrics": {1: "fab_alt"}},
            "free_1": {
                "blocks": {
                    "fblk_1": {
                        "slot_fabrics": {1: "fab_alt"},
                        "patch_overrides": {1: "fab_sketch"},
                    }
                }
            },
            "fpp_1": {"sections": {"sec_a": {1: "fab_alt", 2: None}}},
        },
    )

    return QuiltDocument(
        name="Kitchen Sink Quilt",
        width_in=32.0,
        height_in=32.0,
        seam_allowance_in=0.25,
        fabrics={"fab_sketch": fab_sketch, "fab_print": fab_print, "fab_wide": fab_wide},
        blocks={"blk_fpp": fpp_block},
        layers=[bg_layer, ref_layer, grid_layer, border_layer, free_layer, fpp_layer],
        colorways=[cw],
        active_colorway_id="cw_alt",
        quilting_overlay=QuiltingOverlaySpec(
            enabled=True,
            pattern="stipple",
            spacing_in=1.5,
            thread_color_hex="#AABBCC",
            opacity=0.8,
            angle_deg=30.0,
        ),
        project_spec=ProjectSpecCard(
            recipient="Gracie",
            maker="Studio",
            batting="80/20",
            assembly_notes="Test notes",
        ),
        completed_cut_keys=["cut_1", "cut_2"],
        layer_groups=[
            LayerGroup(id="grp_top", name="Quilt Top", collapsed=True, color_hex="#336699")
        ],
    )


def test_kitchen_sink_gracie_roundtrip_equality(tmp_path: Path) -> None:
    doc = _make_kitchen_sink_document(tmp_path)
    out = tmp_path / "kitchen_sink.gracie"
    save_project(doc, out)
    loaded = load_project(out)

    assert loaded == doc
    assert loaded.fabrics["fab_sketch"].fabric_type == "sketch"
    assert loaded.fabrics["fab_print"].fabric_type == "print"
    assert loaded.fabrics["fab_print"].tags == ["floral", "indigo"]
    assert loaded.fabrics["fab_print"].swatch_hash == "abc123def456"
    assert loaded.fabrics["fab_wide"].fabric_type == "wideback"
    assert loaded.blocks["blk_fpp"].is_builtin is True
    assert loaded.blocks["blk_fpp"].fpp_pattern is not None
    assert loaded.blocks["blk_fpp"].fpp_pattern.sections[0].pieces[0].fussy_cut is not None

    ref = next(ly for ly in loaded.layers if isinstance(ly, ReferenceLayer))
    assert ref.group_id == "grp_top"

    mod_state = loaded.colorways[0].layer_fabric_state["grid_1"]["modular_blocks"]["mblk_1"]
    assert list(mod_state["slot_fabrics"].keys()) == [1]
    assert list(mod_state["patch_overrides"].keys()) == [0]

    grid = next(ly for ly in loaded.layers if isinstance(ly, GridLayer))
    assert grid.grid_spec.sashing_fabric_id == "fab_sketch"
    assert grid.grid_spec.strip_width_in == 2.5
    assert grid.cells["0,0"].free_rotation_deg == 0.0

    border = next(ly for ly in loaded.layers if isinstance(ly, BorderLayer))
    assert border.border_spec.edge_repeat_in == 8.0
    assert border.border_spec.edge_depth_in == 2.0


def test_portable_bundle_embeds_colorway_swatches_and_reference(tmp_path: Path) -> None:
    doc = _make_kitchen_sink_document(tmp_path)
    archive = tmp_path / "bundle.gracie"
    save_portable_project(doc, archive)

    with zipfile.ZipFile(archive, "r") as zf:
        names = zf.namelist()
    assert any(n.startswith("swatches/") for n in names)
    assert any(n.startswith("references/") for n in names)

    # Remove original files to confirm extraction works offline
    for p in (tmp_path / "indigo.png", tmp_path / "cream.png", tmp_path / "sketch.png"):
        p.unlink()

    extract_dir = tmp_path / "extracted"
    loaded = load_project(archive, extract_swatches_dir=extract_dir)
    assert loaded.fabrics["fab_print"].image_path
    assert Path(loaded.fabrics["fab_print"].image_path).is_file()
    assert loaded.colorways[0].fabrics["fab_alt"].image_path
    assert Path(loaded.colorways[0].fabrics["fab_alt"].image_path).is_file()
    ref = next(ly for ly in loaded.layers if isinstance(ly, ReferenceLayer))
    assert ref.image_path and Path(ref.image_path).is_file()


def test_portable_bundle_missing_member_and_path_traversal(tmp_path: Path) -> None:
    doc = _make_kitchen_sink_document(tmp_path)
    bad_missing = tmp_path / "missing_member.gracie"
    raw = json.loads(document_to_json(doc))
    raw["fabrics"]["fab_print"]["image_path"] = "swatches/does_not_exist.png"
    with zipfile.ZipFile(bad_missing, "w") as zf:
        zf.writestr("quilt.json", json.dumps(raw))
    loaded = load_project(bad_missing, extract_swatches_dir=tmp_path / "ext1")
    assert loaded.fabrics["fab_print"].image_path is None

    traversal = tmp_path / "traversal.gracie"
    raw["fabrics"]["fab_print"]["image_path"] = "swatches/../../evil.png"
    with zipfile.ZipFile(traversal, "w") as zf:
        zf.writestr("quilt.json", json.dumps(raw))
        zf.writestr("swatches/../../evil.png", b"bad")
    with pytest.raises(ValueError, match="Unsafe archive"):
        load_project(traversal, extract_swatches_dir=tmp_path / "ext2")

    corrupt_zip = tmp_path / "corrupt.gracie"
    corrupt_zip.write_bytes(b"PK\x03\x04not-a-valid-zip")
    with pytest.raises(ValueError):
        load_project(corrupt_zip)


def test_pack_roundtrips_and_fpp_fussy_cut(tmp_path: Path) -> None:
    doc = _make_kitchen_sink_document(tmp_path)
    blk = doc.blocks["blk_fpp"]

    # .gracieblock pack round-trip preserves fpp_pattern & Patch.fpp_*
    bpath = tmp_path / "blocks.gracieblock"
    export_blocks_pack([blk], bpath)
    imported_blks = import_blocks_pack(bpath)
    assert len(imported_blks) == 1
    assert imported_blks[0].fpp_pattern is not None
    assert imported_blks[0].fpp_pattern.sections[0].pieces[0].fussy_cut is not None
    assert imported_blks[0].patches[0].fpp_label == "A1"
    assert imported_blks[0].patches[0].fpp_piece_number == 1

    # extract_blocks_from_project preserves fpp_pattern & Patch.fpp_*
    ppath = tmp_path / "proj.gracie"
    save_project(doc, ppath)
    extracted = extract_blocks_from_project(ppath)
    assert extracted[0].fpp_pattern is not None
    assert extracted[0].patches[0].fpp_label == "A1"

    # .graciefpp pack round-trip preserves FPPPiece.fussy_cut
    fpath = tmp_path / "pat.graciefpp"
    export_fpp_pack([blk.fpp_pattern], fpath)
    imported_fpp = import_fpp_pack(fpath)
    assert imported_fpp[0].sections[0].pieces[0].fussy_cut is not None
    assert imported_fpp[0].sections[0].pieces[0].fussy_cut.flip_h is True

    # .graciemotif pack round-trip
    motif = AppliqueMotif(
        name="Leaf",
        default_width_in=6.0,
        default_height_in=4.0,
        symmetry_mode="4way",
        tags=["botanical"],
        pieces=[
            MotifPiece(
                id="p1",
                name="Outer",
                anchors=[BezierAnchor(0.0, 0.0, out_dx=0.2), BezierAnchor(1.0, 0.5)],
                points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)],
                holes=[[(0.3, 0.3), (0.6, 0.3), (0.5, 0.6)]],
                color_slot=2,
                group_id="g1",
                z_order=1,
            )
        ],
    )
    mpath = tmp_path / "leaf.graciemotif"
    export_motif_pack([motif], mpath)
    imported_motifs = import_motif_pack(mpath)
    assert len(imported_motifs) == 1
    assert imported_motifs[0].name == "Leaf"
    assert imported_motifs[0].pieces[0].holes == motif.pieces[0].holes

    # Corrupt packs raise ValueError
    bad_pack = tmp_path / "bad.json"
    bad_pack.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        import_fpp_pack(bad_pack)
    with pytest.raises(ValueError):
        import_motif_pack(bad_pack)
    with pytest.raises(ValueError):
        import_blocks_pack(bad_pack)


def test_session_recovery_corrupt_meta_and_malformed_json(tmp_path: Path) -> None:
    mgr = AutosaveManager(autosave_dir=tmp_path / "autosave")
    doc = QuiltDocument(name="Safe Quilt", width_in=20.0, height_in=20.0)
    mgr.write_recovery(doc)
    # Write non-dict valid JSON into recovery.meta.json
    (tmp_path / "autosave" / "recovery.meta.json").write_text("[]", encoding="utf-8")
    meta = mgr.recovery_metadata()
    assert meta == {"quilt_name": None, "source_path": None, "saved_at": None}

    # Malformed .gracie matrix raises ValueError (not KeyError/TypeError/AttributeError)
    for bad in (
        {"schema_version": "bad", "quilt": {"name": "X", "width_in": 10, "height_in": 10}},
        {"schema_version": 1, "quilt": {"width_in": 10, "height_in": 10}},
        {
            "schema_version": 1,
            "quilt": {"name": "X", "width_in": 10, "height_in": 10},
            "fabrics": None,
        },
        {
            "schema_version": 1,
            "quilt": {"name": "X", "width_in": 10, "height_in": 10},
            "layers": None,
        },
    ):
        with pytest.raises(ValueError):
            deserialize_document(bad)

    # Reject NaN / Infinity on serialization
    nan_doc = QuiltDocument(name="NaN", width_in=20.0, height_in=20.0)
    nan_doc.fabrics["f"] = Fabric(name="Bad", color_hue=math.nan)
    with pytest.raises(ValueError):
        document_to_json(nan_doc)

    # Reject invalid JSON syntax
    with pytest.raises(ValueError):
        document_from_json("{invalid")
