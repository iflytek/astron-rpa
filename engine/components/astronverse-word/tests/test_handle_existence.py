import os

import pytest
from astronverse.word import FileExistenceType
from astronverse.word.core import IDocumentCore
from astronverse.word.error import BaseException


def test_overwrite_removes_the_existing_file(tmp_path):
    existing = tmp_path / "a.docx"
    existing.write_text("old")

    path = IDocumentCore.handle_existence(str(existing), FileExistenceType.OVERWRITE)

    assert path == str(existing)
    assert not existing.exists()


def test_overwrite_reports_a_file_it_cannot_remove(tmp_path, monkeypatch):
    existing = tmp_path / "a.docx"
    existing.write_text("old")

    def remove_locked(_path):
        raise PermissionError("The process cannot access the file")

    monkeypatch.setattr(os, "remove", remove_locked)

    with pytest.raises(BaseException):
        IDocumentCore.handle_existence(str(existing), FileExistenceType.OVERWRITE)


def test_overwrite_without_an_existing_file_returns_the_path(tmp_path):
    path = tmp_path / "a.docx"

    assert IDocumentCore.handle_existence(str(path), FileExistenceType.OVERWRITE) == str(path)
