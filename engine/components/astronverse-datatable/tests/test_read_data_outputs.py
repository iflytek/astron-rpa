import json
import sys
from pathlib import Path

import pytest

import astronverse.datatable.datatable as datatable_module
from astronverse.datatable import CopyType, ExportFileType, LoopType, ReadType
from astronverse.datatable.datatable import DataTable
from astronverse.datatable.openpyxl import OpenpyxlWrapper

REPO_ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def table(tmp_path, monkeypatch):
    wrapper = OpenpyxlWrapper(str(tmp_path / "table.xlsx"))
    wrapper.sheet.append(["A1", "B1", "C1"])
    wrapper.sheet.append(["A2", "B2", "C2"])
    wrapper.sheet.append(["A3", "B3", "C3"])
    monkeypatch.setattr(datatable_module, "PyxlWrapper", wrapper, raising=False)
    yield wrapper
    wrapper.close()


class _FakePyperclip:
    def __init__(self):
        self.copied = []

    def copy(self, text):
        self.copied.append(text)

    def paste(self):
        return self.copied[-1] if self.copied else ""


def test_read_data_returns_four_outputs_for_each_type(table):
    cell = DataTable.read_data(read_type=ReadType.CELL, row=1, col="A")
    assert cell == ("A1", None, None, None)

    row = DataTable.read_data(read_type=ReadType.ROW, row=2)
    assert row == (None, ["A2", "B2", "C2"], None, None)

    column = DataTable.read_data(read_type=ReadType.COLUMN, col="B")
    assert column == (None, None, ["B1", "B2", "B3"], None)

    area = DataTable.read_data(
        read_type=ReadType.AREA,
        start_row=1,
        start_col="A",
        end_row=2,
        end_col="B",
    )
    assert area == (None, None, None, [["A1", "B1"], ["A2", "B2"]])


def test_copy_data_returns_four_outputs_and_copies_selected_value(table, monkeypatch):
    fake_clipboard = _FakePyperclip()
    monkeypatch.setitem(sys.modules, "pyperclip", fake_clipboard)

    cell = DataTable.copy_data(copy_type=CopyType.CELL, row=1, col="B")
    assert cell == ("B1", None, None, None)
    assert fake_clipboard.copied[-1] == "B1"

    row = DataTable.copy_data(copy_type=CopyType.ROW, row=3)
    assert row == (None, ["A3", "B3", "C3"], None, None)
    assert fake_clipboard.copied[-1] == "['A3', 'B3', 'C3']"


def test_loop_data_table_yields_selected_output(table):
    yielded = dict(DataTable.loop_data_table(loop_type=LoopType.ROW, row=1))
    assert yielded == {0: "A1", 1: "B1", 2: "C1"}


def test_export_json_uses_area_output(table, tmp_path):
    target = DataTable.export_data_table_to_file(
        export_dest_path=str(tmp_path),
        export_file_name="exported",
        export_file_type=ExportFileType.JSON,
    )
    assert json.loads(Path(target).read_text(encoding="utf-8")) == [
        ["A1", "B1", "C1"],
        ["A2", "B2", "C2"],
        ["A3", "B3", "C3"],
    ]


def test_init_sql_drops_stale_atom_keys():
    init_sql = (REPO_ROOT / "docker/volumes/mysql/init_c_atom_meta_new_data.sql").read_text(encoding="utf-8")
    migration = (REPO_ROOT / "docker/migrations/20270101_remove_stale_atom_meta_rows.sql").read_text(encoding="utf-8")
    for stale_key in ("DataTable.sort_table", "Docx.open_document", "Docx.read_document_content"):
        assert f"'{stale_key}'" not in init_sql
        assert stale_key in migration
    for live_key in ("Docx.open_docx", "Docx.read_docx", "DataTable.read_data", "DataTable.copy_data"):
        assert f"'{live_key}'" in init_sql
