"""수집된 훈령·예규·고시의 PDF·HWPX·HWP·XLSX 첨부 구조화."""
from functools import partial

from app.collectors.moel.instruction import CHUNKED_FORMATS, DEFAULT_ROOT
from app.documents.instruction_legacy import LEGACY_EXTRACTION_VERSIONS, extract_legacy
from app.documents.pdf.moel.instruction import structure_instruction_pdf
from scripts.moel.law_common.structure_attachment import process_attachment as structure_attachment
from scripts.moel.law_common.cli import batch_main
from scripts.moel.law_common.structure_batch import run_structure as run_batch


PDF_VERSION = "pdf-table-geometry-v1"
process_attachment = partial(structure_attachment, structure_pdf=structure_instruction_pdf, pdf_version=PDF_VERSION,
                             legacy_versions=LEGACY_EXTRACTION_VERSIONS, structure_legacy=extract_legacy)


def run_structure(root=DEFAULT_ROOT, post_id=None, *, restore_missing=True):
    return run_batch(root, post_id, process_attachment=process_attachment, formats=CHUNKED_FORMATS,
                     board="instruction" if restore_missing else None)


def main():
    return batch_main(run_structure, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
