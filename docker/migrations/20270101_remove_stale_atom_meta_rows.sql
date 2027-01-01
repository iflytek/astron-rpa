-- Remove stale atom dictionary rows whose implementation methods do not exist.
-- Docx.open_document / Docx.read_document_content are superseded by Docx.open_docx /
-- Docx.read_docx, and DataTable.sort_table has no implementation at all. Flows that
-- dragged these keys failed with AttributeError at runtime (issue #916).
-- Idempotent: safe to apply to databases initialized before or after this change.
START TRANSACTION;

DELETE FROM rpa.c_atom_meta_new
WHERE atom_key IN ('DataTable.sort_table', 'Docx.open_document', 'Docx.read_document_content');

COMMIT;
