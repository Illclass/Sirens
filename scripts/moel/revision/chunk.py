"""제·개정 법령 구조화 JSON을 청크로 저장"""
from app.collectors.moel.revision import DEFAULT_ROOT
from app.documents.chunkers.revision import chunk_document
from scripts.moel.law_common.chunk_files import process_document as save_chunks
from scripts.moel.law_common.chunk_files import run_chunk as run_batch
from scripts.moel.law_common.cli import batch_main


def process_document(root, path, *, chunker=chunk_document):
    return save_chunks(root, path, chunker=chunker)


def run_chunk(root=DEFAULT_ROOT, post_id=None, *, chunker=chunk_document):
    return run_batch(root, post_id, chunker=chunker)


def main():
    return batch_main(run_chunk, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
