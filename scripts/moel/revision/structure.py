"""수집된 제·개정 법령의 PDF·HWPX 첨부 구조화"""
from functools import partial

from app.collectors.moel.revision import DEFAULT_ROOT
from app.documents.pdf.moel.revision import structure_revision_pdf
from scripts.moel.law_common.structure_attachment import process_attachment as structure_attachment
from scripts.moel.law_common.structure_batch import run_structure as run_batch
from scripts.moel.law_common.cli import batch_main


PDF_VERSION = "pdf-v1"
process_attachment = partial(structure_attachment, structure_pdf=structure_revision_pdf, pdf_version=PDF_VERSION)


def run_structure(root=DEFAULT_ROOT, post_id=None):
    return run_batch(root, post_id, process_attachment=process_attachment, board="revision")


def main():
    return batch_main(run_structure, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
