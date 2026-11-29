"""훈령·예규·고시의 첨부 청크 임베딩."""
import hashlib
from functools import partial
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.instruction import CHUNKED_FORMATS, DEFAULT_ROOT
from app.collectors.moel.law_board import validate_collection_manifest
from app.collectors.moel.state import locked, read_state
from app.collectors.moel.storage import prepare_original
from scripts.moel.instruction.load import BOARD, expected_chunks
from scripts.moel.law_common.cli import batch_main, print_result
from scripts.moel.embed_chunks import run_embed as embed_documents
from scripts.moel.law_common.load_post import read_post, read_verified_chunks


def run_embed(root=DEFAULT_ROOT, post_id=None):
    root = Path(root).resolve()
    with locked(root / "pipeline" / "state.json"), locked(root / "collection" / "state.json"):
        collected = read_state(root / "collection" / "state.json", board=BOARD)["posts"]

        def validate_input(path):
            key, file_id = path.parent.name, path.stem
            post, payload = read_post(root / "structured" / f"{key}.json")
            validate_collection_manifest(post, hashlib.sha256(payload).hexdigest(), collected.get(key))
            matches = [item for item in post["attachments"] if item["file_id"] == file_id]

            if len(matches) != 1:
                raise ValueError("현재 첨부 목록에 청크의 첨부 ID가 없습니다.")

            attachment, = matches
            source, suffix, _ = prepare_original(root, key, attachment, board=BOARD)

            if suffix not in CHUNKED_FORMATS:
                raise ValueError("현재 첨부는 임베딩 지원 형식이 아닙니다.")

            read_verified_chunks(
                root, post, attachment, partial(expected_chunks, post=post), source=source, suffix=suffix,
            )

        return embed_documents(root, post_id, validate_input=validate_input)


def main():
    try:
        return batch_main(run_embed, DEFAULT_ROOT, __doc__)
    except (CollectionError, OSError) as error:
        print_result({"error": str(error) if isinstance(error, CollectionError) else type(error).__name__})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
