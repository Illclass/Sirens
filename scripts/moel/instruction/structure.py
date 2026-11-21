"""수집된 훈령·예규·고시의 PDF·HWPX 첨부 구조화."""
from app.collectors.moel.instruction import DEFAULT_ROOT
from scripts.moel.law_cli import batch_main
from scripts.moel.law_structure import run_structure as run_batch


def run_structure(root=DEFAULT_ROOT, post_id=None):
    return run_batch(root, post_id, recover_table_geometry=True)


def main():
    return batch_main(run_structure, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
