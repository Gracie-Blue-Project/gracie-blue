from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    ProjectSpecCard,
    QuiltDocument,
    cutting_strip_key,
)
from gracie_blue.storage import (
    LibraryRepository,
    SwatchStore,
    deserialize_document,
    export_pattern_summary_pdf,
    load_project,
    save_project,
    serialize_document,
)
from gracie_blue.ui import MainWindow, ProjectSpecDialog, YardageDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    repo = LibraryRepository(tmp_path / "library.db")
    swatch_store = SwatchStore(tmp_path / "swatches")
    win = MainWindow(library_repo=repo, swatch_store=swatch_store)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def _make_sample_doc(tmp_path: Path) -> QuiltDocument:
    repo = LibraryRepository(tmp_path / "sample_lib.db")
    block = repo.get_block_by_name("Nine-Patch")
    assert block is not None
    doc = QuiltDocument(
        name="Clara Wedding Quilt",
        width_in=60.0,
        height_in=72.0,
        fabrics={
            "navy": Fabric(name="Kona Navy", color_hex="#1D3557", width_in=42.0),
            "cream": Fabric(name="Kona Cream", color_hex="#F7F5EE", width_in=42.0),
        },
        blocks={"np": block},
        layers=[
            GridLayer(
                id="g1",
                name="Main Top",
                grid_spec=GridSpec(cols=3, rows=3, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    f"{c},{r}": CellPlacement(
                        block_key="np", slot_fabrics={1: "navy", 2: "cream"}
                    )
                    for r in range(3)
                    for c in range(3)
                },
            )
        ],
    )
    repo.close()
    return doc


def test_project_spec_card_model_and_gracie_roundtrip(tmp_path: Path) -> None:
    doc = _make_sample_doc(tmp_path)
    assert not doc.project_spec.has_content()
    assert doc.project_spec.summary_pairs() == []

    # Backward compatibility: old JSON without project_spec / completed_cut_keys loads cleanly
    raw = serialize_document(doc)
    assert "project_spec" not in raw
    assert "completed_cut_keys" not in raw
    legacy_doc = deserialize_document(json.loads(json.dumps(raw)))
    assert not legacy_doc.project_spec.has_content()
    assert legacy_doc.completed_cut_keys == []

    # Populate Project Spec Card & completed cuts and verify full .gracie roundtrip
    doc.project_spec = ProjectSpecCard(
        recipient="Clara & Sam",
        occasion="Wedding Gift",
        maker="Gracie",
        batting="Warm & Natural 100% Cotton",
        thread="Aurifil 50wt #2021",
        backing_notes='108" Wideback Charcoal',
        start_date="2026-10-01",
        finish_date="2026-12-06",
        care_notes="Machine wash cold, gentle cycle",
        assembly_notes="Press seams toward Navy.",
    )
    assert doc.project_spec.has_content()
    pairs = dict(doc.project_spec.summary_pairs())
    assert pairs["Recipient"] == "Clara & Sam"
    assert pairs["Batting"] == "Warm & Natural 100% Cotton"

    label = doc.project_spec.quilt_label_text(doc.name, doc.width_in, doc.height_in)
    assert "Clara Wedding Quilt" in label
    assert "Made for Clara & Sam — Wedding Gift" in label
    assert "Quilted by Gracie" in label
    assert '60" × 72"' in label

    k1 = cutting_strip_key("navy", 1, 'Strip 1 (4.5" × 42" WOF)')
    assert doc.set_cut_completed(k1, True) is True
    assert doc.set_cut_completed(k1, True) is False  # Idempotent
    assert doc.is_cut_completed(k1) is True

    path = tmp_path / "wedding.gracie"
    save_project(doc, path)
    loaded = load_project(path)
    assert loaded.project_spec == doc.project_spec
    assert loaded.completed_cut_keys == [k1]

    assert loaded.reset_cutting_checklist() == 1
    assert loaded.completed_cut_keys == []


def test_project_spec_dialog_and_main_window_menu(
    window: MainWindow, qapp: QApplication
) -> None:
    assert hasattr(window, "action_project_spec")
    assert "Spec Card" in window.action_project_spec.text()

    dlg = ProjectSpecDialog(window.document, parent=window)
    qapp.processEvents()
    assert dlg.apply_to_document() is False  # Nothing changed yet

    dlg.recipient_edit.setText("Baby Milo")
    dlg.occasion_edit.setText("First Birthday")
    dlg.maker_edit.setText("Aunt Clara")
    dlg.batting_edit.setText("Quilters Dream Bamboo")
    dlg.thread_edit.setText("Aurifil 50wt Cream")
    dlg.care_notes_edit.setText("Wash cold with color catcher")
    dlg.assembly_notes_edit.setPlainText("Nest row seams alternately.")
    qapp.processEvents()

    assert "Made for Baby Milo — First Birthday" in dlg.label_preview.toPlainText()
    assert dlg.apply_to_document() is True
    assert window.document.project_spec.recipient == "Baby Milo"
    assert window.document.project_spec.batting == "Quilters Dream Bamboo"
    assert window.document.project_spec.assembly_notes == "Nest row seams alternately."
    dlg.close()


def test_interactive_cutting_mat_checklist_persistence_and_pdf(
    qapp: QApplication, tmp_path: Path
) -> None:
    doc = _make_sample_doc(tmp_path)
    doc.project_spec = ProjectSpecCard(
        recipient="Clara & Sam",
        batting="Warm & Natural Cotton",
        thread="Aurifil 50wt",
        care_notes="Machine wash cold",
    )

    dlg = YardageDialog(doc)
    qapp.processEvents()
    done, total = dlg.cutting_checklist_progress()
    assert total >= 2
    assert done == 0
    assert dlg.strip_list_widget.count() >= 1

    changed_events: list[bool] = []
    dlg.checklist_changed.connect(lambda: changed_events.append(True))

    # Check the first WOF strip item and confirm strikethrough + progress + persistence
    first_item = dlg.strip_list_widget.item(0)
    assert first_item is not None
    assert bool(first_item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
    first_item.setCheckState(Qt.CheckState.Checked)
    qapp.processEvents()

    assert len(changed_events) == 1
    assert first_item.font().strikeOut() is True
    done_after, total_after = dlg.cutting_checklist_progress()
    assert done_after == 1
    assert total_after == total
    assert f"1 / {total}" in dlg.checklist_progress_label.text()
    assert len(doc.completed_cut_keys) == 1

    # Save and reload project, then reopen YardageDialog and confirm checkbox stays checked
    proj_path = tmp_path / "cutting_progress.gracie"
    save_project(doc, proj_path)
    reloaded = load_project(proj_path)
    dlg.close()

    dlg2 = YardageDialog(reloaded)
    qapp.processEvents()
    assert dlg2.cutting_checklist_progress() == (1, total)
    reloaded_first = dlg2.strip_list_widget.item(0)
    assert reloaded_first is not None
    assert reloaded_first.checkState() == Qt.CheckState.Checked
    assert reloaded_first.font().strikeOut() is True

    # Export Pattern Summary PDF with Project Spec Card + partially-checked WOF checklist
    pdf_path = tmp_path / "pattern_with_spec_and_checklist.pdf"
    pages = export_pattern_summary_pdf(reloaded, pdf_path)
    assert pages >= 2
    assert pdf_path.exists() and pdf_path.stat().st_size > 1500

    # Test Mark Fabric Done and Reset Checklist buttons
    dlg2._on_mark_fabric_cut()
    qapp.processEvents()
    done_fab, _ = dlg2.cutting_checklist_progress()
    assert done_fab >= 1
    dlg2._on_reset_checklist()
    qapp.processEvents()
    assert dlg2.cutting_checklist_progress() == (0, total)
    assert reloaded.completed_cut_keys == []
    dlg2.close()
