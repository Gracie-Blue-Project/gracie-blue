"""Generate the bundled simple starter example quilt in ``examples/``.

Run with:
    .venv/bin/python scripts/generate_examples.py
"""

from __future__ import annotations

from pathlib import Path

from gracie_blue.geometry import add_stacked_border_layer, sync_document_layout
from gracie_blue.models import (
    Block,
    BorderWidths,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    ProjectSpecCard,
    QuiltDocument,
)
from gracie_blue.storage import LibraryRepository, save_project


class _Catalog:
    """Lookup helper for built-in blocks and fabrics."""

    def __init__(self, repo: LibraryRepository) -> None:
        self.blocks: dict[str, Block] = {b.name: b for b in repo.list_blocks()}
        self.fabrics: dict[str, Fabric] = {f.name: f for f in repo.list_fabrics()}

    def add_fab(self, doc: QuiltDocument, name: str) -> str:
        return doc.ensure_library_fabric(self.fabrics[name])

    def add_blk(self, doc: QuiltDocument, name: str) -> str:
        return doc.ensure_library_block(self.blocks[name])


def _make_simple_sampler(cat: _Catalog) -> QuiltDocument:
    """Simple 3x3 starter quilt with classic blocks and a single solid border."""
    doc = QuiltDocument(
        name="Simple Sampler Quilt",
        width_in=36.0,
        height_in=36.0,
        project_spec=ProjectSpecCard(
            recipient="Studio Starter",
            occasion="Beginner Sampler",
            maker="Gracie Blue Studio",
            batting="Cotton Batting",
            thread="50wt Natural Cotton",
            backing_notes='Kona Wideback Snow (1.5 yds) + 2.5" Kona Indigo binding',
            care_notes="Machine wash cold, tumble dry low",
            assembly_notes=(
                "A simple 3×3 sampler combining a center Sawtooth Star with Four-Patch "
                "and Nine-Patch blocks, finished with a 3\" Kona Indigo border."
            ),
        ),
    )

    f_indigo = cat.add_fab(doc, "Kona Indigo")
    f_snow = cat.add_fab(doc, "Kona Snow")
    f_slate = cat.add_fab(doc, "Kona Slate")
    f_ochre = cat.add_fab(doc, "Kona Ochre")

    b_star = cat.add_blk(doc, "Sawtooth Star")
    b_four = cat.add_blk(doc, "Four-Patch")
    b_nine = cat.add_blk(doc, "Nine-Patch")

    grid = GridLayer(
        id="layer_blocks",
        name="Quilt Blocks",
        grid_spec=GridSpec(
            grid_type="square",
            cols=3,
            rows=3,
            cell_width_in=12.0,
            cell_height_in=12.0,
        ),
    )

    for r in range(3):
        for c in range(3):
            if (c, r) == (1, 1):
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_star,
                    slot_fabrics={1: f_indigo, 2: f_snow, 3: f_ochre},
                )
            elif (c + r) % 2 == 0:
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_four,
                    rotation_deg=90.0 if c == r else 0.0,
                    slot_fabrics={1: f_indigo, 2: f_snow},
                )
            else:
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_nine,
                    slot_fabrics={1: f_slate, 2: f_snow},
                )

    doc.add_layer(grid)
    sync_document_layout(doc)

    add_stacked_border_layer(
        doc,
        layer_id="border_outer",
        name="Outer Border",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="butt",
        edge_fabrics={e: f_indigo for e in ("top", "right", "bottom", "left")},
    )
    sync_document_layout(doc)
    return doc


def main() -> None:
    examples_dir = Path(__file__).resolve().parent.parent / "examples"
    examples_dir.mkdir(parents=True, exist_ok=True)
    for stale in examples_dir.glob("*.gracie"):
        stale.unlink()

    with LibraryRepository(":memory:") as repo:
        cat = _Catalog(repo)
        doc = _make_simple_sampler(cat)
        out = examples_dir / "simple_sampler.gracie"
        save_project(doc, out)
        print(
            f"  [OK] {out.name:<30} "
            f"{doc.width_in:4.1f}\" x {doc.height_in:4.1f}\"  "
            f"layers={len(doc.layers)}  fabrics={len(doc.fabrics)}"
        )


if __name__ == "__main__":
    main()
