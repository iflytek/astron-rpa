import os
from pathlib import Path
from unittest.mock import Mock

import pytest
from astronverse.word import FileExistenceType
from astronverse.word.core_win import WordDocumentCore
from astronverse.word.error import BaseException

OLD_CONTENT = b"old document \x00\xff"


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "a.docx"
    path.write_bytes(OLD_CONTENT)
    return path


def create_overwriting(monkeypatch, target, save):
    """Run WordDocumentCore.create with OVERWRITE, using `save` as the document's SaveAs."""
    doc = Mock()
    doc.SaveAs.side_effect = save
    word = Mock()
    word.Documents.Add.return_value = doc
    monkeypatch.setattr(WordDocumentCore, "word_application_instance", word)
    WordDocumentCore.create(str(target.parent), target.name, exist_handle_type=FileExistenceType.OVERWRITE)
    return doc


def save_new_content(**kwargs):
    Path(kwargs["FileName"]).write_bytes(b"new document")


def test_overwrite_replaces_the_existing_file(monkeypatch, target):
    doc = create_overwriting(monkeypatch, target, save_new_content)

    doc.SaveAs.assert_called_once_with(FileName=str(target))
    assert target.read_bytes() == b"new document"
    assert list(target.parent.iterdir()) == [target]


def test_failed_save_keeps_the_existing_file_byte_for_byte(monkeypatch, target):
    def fail(**kwargs):
        Path(kwargs["FileName"]).write_bytes(b"partial")
        raise OSError("disk full")

    with pytest.raises(RuntimeError):
        create_overwriting(monkeypatch, target, fail)

    assert target.read_bytes() == OLD_CONTENT
    assert list(target.parent.iterdir()) == [target]


def test_failed_restore_names_the_backup_that_holds_the_original(monkeypatch, target):
    def fail(**kwargs):
        Path(kwargs["FileName"]).write_bytes(b"partial")
        raise OSError("disk full")

    real_replace = os.replace

    def replace_then_target_locked(src, dst):
        # Moving the original aside works; moving it back finds the target locked.
        if str(dst) == str(target):
            raise PermissionError("The process cannot access the file")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace_then_target_locked)

    with pytest.raises(BaseException) as raised:
        create_overwriting(monkeypatch, target, fail)

    (backup,) = [p for p in target.parent.iterdir() if p != target]
    assert backup.read_bytes() == OLD_CONTENT
    assert str(backup) in raised.value.code.message
    # The save error stays attached, so the reason the save failed isn't lost
    assert "disk full" in str(raised.value.__cause__)


def test_file_in_use_is_kept_with_a_readable_error(monkeypatch, target):
    def replace_locked(_src, _dst):
        raise PermissionError("The process cannot access the file")

    monkeypatch.setattr(os, "replace", replace_locked)

    with pytest.raises(BaseException):
        create_overwriting(monkeypatch, target, save_new_content)

    assert target.read_bytes() == OLD_CONTENT
    assert list(target.parent.iterdir()) == [target]
