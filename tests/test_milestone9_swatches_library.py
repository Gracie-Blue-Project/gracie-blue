from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest
from PIL import Image

from gracie_blue.models import CellPlacement, Fabric, GridLayer, GridSpec, QuiltDocument
from gracie_blue.storage import (
    CURRENT_LIBRARY_SCHEMA_VERSION,
    LibraryRepository,
    SwatchStore,
    analyze_hex_color,
    builtin_starter_blocks,
    import_fabric_folder,
    import_solids_file,
    is_portable_project,
    load_project,
    parse_solids_csv,
    parse_solids_json,
    prepare_swatch_image,
    save_portable_project,
    swatch_scale_from_ruler,
)


def _make_vignetted_photo(size: int = 160) -> Image.Image:
    """Create a synthetic fabric photo with bright center and dark corners."""
    img = Image.new("RGB", (size, size))
    px = img.load()
    assert px is not None
    half = size / 2.0
    for y in range(size):
        for x in range(size):
            dist = (((x - half) / half) ** 2 + ((y - half) / half) ** 2) ** 0.5
            shade = max(0.35, 1.0 - 0.55 * min(1.0, dist))
            px[x, y] = (round(180 * shade), round(90 * shade), round(70 * shade))
    return img


def test_swatch_store_normalization_deduplication_and_calibration(tmp_path: Path) -> None:
    # Wide rectangular oversized source image (1600x1200)
    src_a = tmp_path / "floral_a.png"
    src_b = tmp_path / "floral_copy.png"
    img = Image.new("RGB", (1600, 1200), (45, 95, 165))
    img.save(src_a)
    img.save(src_b)

    store = SwatchStore(tmp_path / "swatches")
    ing1 = store.ingest_image(src_a, square_crop=True, max_tile_px=1024, thumb_px=128)
    assert ing1.deduplicated is False
    assert ing1.tile_path.is_file()
    assert ing1.thumb_path.is_file()
    assert (ing1.tile_width_px, ing1.tile_height_px) == (1024, 1024)
    with Image.open(ing1.thumb_path) as thumb:
        assert thumb.size == (128, 128)

    # Identical image deduplicates cleanly via SHA-256
    ing2 = store.ingest_image(src_b, square_crop=True, max_tile_px=1024, thumb_px=128)
    assert ing2.deduplicated is True
    assert ing2.swatch_hash == ing1.swatch_hash
    assert ing2.tile_path == ing1.tile_path

    # Ruler scale calibration math
    assert swatch_scale_from_ruler(200.0, 1.0, 800.0) == pytest.approx(4.0)
    assert swatch_scale_from_ruler(250.0, 2.0, 1000.0) == pytest.approx(8.0)

    # Lighting leveling reduces corner-to-center illumination disparity
    vignetted = _make_vignetted_photo(160)
    leveled = prepare_swatch_image(vignetted, square_crop=True, level_lighting=True)
    orig_diff = abs(vignetted.getpixel((80, 80))[0] - vignetted.getpixel((4, 4))[0])
    new_diff = abs(leveled.getpixel((80, 80))[0] - leveled.getpixel((4, 4))[0])
    assert new_diff < orig_diff


def test_batch_folder_and_solids_csv_json_import(tmp_path: Path) -> None:
    folder = tmp_path / "prints"
    folder.mkdir()
    Image.new("RGB", (200, 200), (200, 60, 60)).save(folder / "ruby_blossom.png")
    Image.new("RGB", (200, 200), (40, 130, 90)).save(folder / "meadow-leaf.jpg")
    (folder / "notes.txt").write_text("ignore me", encoding="utf-8")

    store = SwatchStore(tmp_path / "swatches")
    folder_fabrics = import_fabric_folder(
        folder,
        store,
        manufacturer="Moda",
        collection="Spring Garden",
        swatch_scale_in=6.0,
        tags=["floral", "spring"],
    )
    assert len(folder_fabrics) == 2
    assert {f.name for f in folder_fabrics} == {"ruby blossom", "meadow leaf"}
    assert all(f.thumb_path and Path(f.thumb_path).is_file() for f in folder_fabrics)
    assert all(f.collection == "Spring Garden" for f in folder_fabrics)

    csv_text = (
        "name,color_hex,manufacturer,collection,tags\n"
        "Kona Cobalt,#1A4B8C,Robert Kaufman,Kona Solids,\"blue,bold\"\n"
        "Kona Blush,F4C2C2,Robert Kaufman,Kona Solids,pink\n"
    )
    csv_fabrics = parse_solids_csv(csv_text)
    assert len(csv_fabrics) == 2
    assert csv_fabrics[0].color_hex == "#1A4B8C"
    assert csv_fabrics[1].color_hex == "#F4C2C2"
    assert "blue" in csv_fabrics[0].tags

    json_file = tmp_path / "solids.json"
    json_file.write_text(
        '{"fabrics": [{"name": "Bella Snow", "hex": "#FAFAFA", "tags": ["white"]}]}',
        encoding="utf-8",
    )
    json_fabrics = import_solids_file(json_file, default_manufacturer="Moda")
    assert len(json_fabrics) == 1
    assert json_fabrics[0].manufacturer == "Moda"
    assert json_fabrics[0].color_value > 95.0
    assert parse_solids_json('[{"name": "Jet", "hex": "111111"}]')[0].color_value < 15.0


def test_sqlite_v1_to_v2_migration_preserves_legacy_fabrics(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE fabrics (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            manufacturer TEXT,
            color_hex TEXT NOT NULL DEFAULT '#CCCCCC',
            image_path TEXT,
            swatch_scale_in REAL NOT NULL DEFAULT 4.0,
            width_in REAL NOT NULL DEFAULT 42.0,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO fabrics (name, manufacturer, color_hex)
        VALUES ('Legacy Indigo', 'Vintage Mill', '#1B365D');
        """
    )
    conn.commit()
    conn.close()

    with LibraryRepository(db_path, seed=False) as repo:
        ver = int(repo._conn.execute("PRAGMA user_version;").fetchone()[0])
        assert ver == CURRENT_LIBRARY_SCHEMA_VERSION
        fabs = repo.query_fabrics(search="Legacy")
        assert len(fabs) == 1
        assert fabs[0].name == "Legacy Indigo"
        expected_hue, expected_val = analyze_hex_color("#1B365D")
        assert fabs[0].color_hue == pytest.approx(expected_hue)
        assert fabs[0].color_value == pytest.approx(expected_val)


def test_high_volume_5000_fabrics_fts5_filtering_and_sorting() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        palette_hexes = [
            "#B91C1C",
            "#EA580C",
            "#CA8A04",
            "#15803D",
            "#0F766E",
            "#1D4ED8",
            "#7E22CE",
            "#F8FAFC",
            "#111827",
        ]
        mfrs = ["Robert Kaufman", "Moda", "Art Gallery", "Riley Blake", "FreeSpirit"]
        bulk: list[Fabric] = []
        for idx in range(5000):
            hx = palette_hexes[idx % len(palette_hexes)]
            bulk.append(
                Fabric(
                    name=f"Swatch {idx:04d}" + (" Cobalt Blossom" if idx == 4321 else ""),
                    color_hex=hx,
                    manufacturer=mfrs[idx % len(mfrs)],
                    collection=f"Line {idx % 20}",
                    fabric_type="print" if idx % 3 == 0 else "solid",
                    is_favorite=(idx % 250 == 0),
                    tags=["floral"] if idx in (100, 4321) else [],
                )
            )

        t0 = time.perf_counter()
        inserted = repo.add_fabrics_bulk(bulk)
        insert_elapsed = time.perf_counter() - t0
        assert inserted == 5000
        assert repo.count_fabrics() == 5000
        assert insert_elapsed < 5.0

        # Sub-50ms FTS5 search across 5,000 rows
        t1 = time.perf_counter()
        hits = repo.query_fabrics(search="cobalt blossom")
        search_elapsed = time.perf_counter() - t1
        assert len(hits) == 1
        assert hits[0].name == "Swatch 4321 Cobalt Blossom"
        assert search_elapsed < 0.5

        # Tag + Manufacturer + Favorite filtering
        floral_hits = repo.query_fabrics(tag="floral")
        assert len(floral_hits) == 2
        fav_hits = repo.query_fabrics(favorites_only=True)
        assert len(fav_hits) == 20
        moda_prints = repo.query_fabrics(manufacturer="Moda", fabric_type="print")
        assert len(moda_prints) > 0
        assert all(f.manufacturer == "Moda" and f.fabric_type == "print" for f in moda_prints)

        # Value & Hue sort order check
        by_val = repo.query_fabrics(sort_by="value_desc", limit=50)
        assert by_val[0].color_value >= by_val[-1].color_value
        by_hue = repo.query_fabrics(sort_by="hue", limit=50)
        assert by_hue[0].color_hue <= by_hue[-1].color_hue


def test_portable_gracie_zip_bundle_roundtrip(tmp_path: Path) -> None:
    store = SwatchStore(tmp_path / "swatches")
    src = tmp_path / "original.png"
    Image.new("RGB", (128, 128), (190, 80, 40)).save(src)
    ingested = store.ingest_image(src)

    blocks = {b.name: b for b in builtin_starter_blocks()}
    hst = blocks["Half-Square Triangle"]
    hst.is_builtin = False

    doc = QuiltDocument(
        name="Portable Quilt",
        width_in=24.0,
        height_in=24.0,
        fabrics={
            "fab_print": Fabric(
                name="Terracotta Print",
                color_hex=ingested.color_hex,
                image_path=str(ingested.tile_path),
                swatch_scale_in=4.0,
            )
        },
        blocks={"hst": hst},
        layers=[
            GridLayer(
                id="grid_1",
                name="Main",
                grid_spec=GridSpec(cols=2, rows=2, cell_width_in=12.0, cell_height_in=12.0),
                cells={"0,0": CellPlacement(block_key="hst", slot_fabrics={1: "fab_print"})},
            )
        ],
    )

    bundle_path = tmp_path / "shared_quilt.gracie"
    save_portable_project(doc, bundle_path)
    assert is_portable_project(bundle_path) is True

    # Delete original managed swatch to prove bundle is 100% self-contained!
    ingested.tile_path.unlink()
    assert not ingested.tile_path.exists()

    extracted_dir = tmp_path / "extracted_swatches"
    loaded = load_project(bundle_path, extract_swatches_dir=extracted_dir)
    assert loaded.name == "Portable Quilt"
    loaded_img_path = loaded.fabrics["fab_print"].image_path
    assert loaded_img_path is not None
    assert Path(loaded_img_path).is_file()
    with Image.open(loaded_img_path) as loaded_img:
        assert loaded_img.size == (128, 128)
