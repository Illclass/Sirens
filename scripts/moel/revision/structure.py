"""수집된 제·개정 법령의 PDF·HWPX 첨부 구조화"""
from app.collectors.moel.revision import DEFAULT_ROOT
from scripts.moel.law_attachments import HWPX_VERSION, PDF_VERSION, process_attachment
from scripts.moel.law_structure import run_structure as run_batch
from scripts.moel.law_cli import batch_main


def run_structure(root=DEFAULT_ROOT, post_id=None, *, recover_table_geometry=False):
    return run_batch(root, post_id, recover_table_geometry=recover_table_geometry)


def main():
    return batch_main(run_structure, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
