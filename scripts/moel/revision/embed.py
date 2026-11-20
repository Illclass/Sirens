"""제·개정 법령 청크의 임베딩 저장"""
import argparse
import json
from pathlib import Path

from app.collectors.moel.revision import DEFAULT_ROOT
from scripts.moel.law_embeddings import DIMENSIONS, MODEL, embed_chunks, read_saved
from scripts.moel.law_embeddings import run_embed as embed_documents


def run_embed(root: Path = DEFAULT_ROOT, post_id: str | None = None) -> dict:
    return embed_documents(root, post_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 전체 첨부의 청크 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()

    try:
        result = run_embed(args.data_dir, args.post_id)
    except ValueError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
