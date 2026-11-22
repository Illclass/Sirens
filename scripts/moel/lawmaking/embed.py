"""입법·행정예고 청크의 임베딩 저장"""
from pathlib import Path

from app.collectors.moel.lawmaking import DEFAULT_ROOT
from scripts.moel.law_common.embed_chunks import run_embed as embed_documents
from scripts.moel.law_common.cli import batch_main


def run_embed(root: Path = DEFAULT_ROOT, post_id: str | None = None) -> dict:
    return embed_documents(root, post_id)


def main():
    return batch_main(run_embed, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
