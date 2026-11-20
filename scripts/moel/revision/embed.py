"""제·개정 법령 청크의 임베딩 저장"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from dotenv import load_dotenv
from openai import APIError, OpenAI

from app.collectors.moel.revision import DEFAULT_ROOT
from app.collectors.moel.state import write_json
from app.paths import ENV_FILE


MODEL = "text-embedding-3-small"
DIMENSIONS = 1536
MAX_BATCH_INPUTS = 64
MAX_INPUT_BYTES = 8191


def valid_vector(vector):
    return (
        isinstance(vector, list) and len(vector) == DIMENSIONS
        and all(type(value) in (int, float) and math.isfinite(value) for value in vector)
    )


def read_saved(path, metadata, chunks, *, partial=False):
    """입력과 일치하는 벡터만 재사용"""

    if not path.is_file():
        return None

    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None

    if not isinstance(saved, dict) or any(saved.get(key) != value for key, value in metadata.items()):
        return None

    items = saved.get("embeddings")
    usage = saved.get("usage")

    if (not isinstance(items, list) or saved.get("chunk_count") != len(items)
            or not 0 < len(items) <= len(chunks) or (not partial and len(items) != len(chunks))
            or not isinstance(usage, dict) or type(usage.get("total_tokens")) is not int
            or usage["total_tokens"] < 0):
        return None

    for item, chunk in zip(items, chunks):
        if (not isinstance(item, dict) or item.get("chunk_id") != chunk["chunk_id"]
                or item.get("text") != chunk["text"] or not valid_vector(item.get("embedding"))):
            return None

    return saved


def embed_chunks(input_path: Path, output_path: Path, *, before_request=None) -> tuple[bool, int]:
    """요청 묶음마다 중간 결과 저장, 완료 후 최종 파일 교체"""

    raw = input_path.read_bytes()
    document = json.loads(raw)
    chunks = document["chunks"]

    if not isinstance(chunks, list) or not chunks or document["chunk_count"] != len(chunks):
        raise ValueError("청크 목록 또는 개수가 올바르지 않습니다.")

    seen = set()

    for chunk in chunks:
        key, text = chunk["chunk_id"], chunk["text"]

        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("청크 ID가 비어 있거나 중복됐습니다.")

        if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > MAX_INPUT_BYTES:
            raise ValueError("청크 텍스트가 비어 있거나 입력 길이 한도를 넘었습니다.")

        seen.add(key)

    if (document["external_id"] != input_path.parent.name
            or document["attachment_file_id"] != input_path.stem):
        raise ValueError("청크 JSON의 게시물 또는 첨부 ID가 경로와 다릅니다.")

    metadata = {
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "input_file_hash": hashlib.sha256(raw).hexdigest(),
        "external_id": document["external_id"],
        "attachment_file_id": document["attachment_file_id"],
        "chunk_version": document["chunk_version"],
        "input_hash": document["input_hash"],
    }
    checkpoint = output_path.with_suffix(".partial")

    if any(path.resolve() != path for path in (input_path, output_path, checkpoint)):
        raise ValueError("임베딩 입출력 경로에 심볼릭 링크가 포함되어 있습니다.")

    if read_saved(output_path, metadata, chunks):
        return True, 0

    saved = read_saved(checkpoint, metadata, chunks, partial=True)
    results = saved["embeddings"] if saved else []
    total_tokens = saved["usage"]["total_tokens"] if saved else 0
    new_tokens = 0

    if len(results) < len(chunks):
        if before_request is not None:
            before_request()

        load_dotenv(ENV_FILE)

        with OpenAI(timeout=30, max_retries=0) as client:
            for start in range(len(results), len(chunks), MAX_BATCH_INPUTS):
                batch = chunks[start:start + MAX_BATCH_INPUTS]
                response = client.embeddings.create(
                    model=MODEL, dimensions=DIMENSIONS, input=[chunk["text"] for chunk in batch],
                )
                vectors = sorted(response.data, key=lambda item: item.index)

                if [item.index for item in vectors] != list(range(len(batch))):
                    raise ValueError("임베딩 응답 인덱스가 올바르지 않습니다.")

                if not all(valid_vector(item.embedding) for item in vectors):
                    raise ValueError("임베딩 응답의 차원 또는 값이 올바르지 않습니다.")

                results.extend(
                    {"chunk_id": chunk["chunk_id"], "text": chunk["text"], "embedding": item.embedding}
                    for chunk, item in zip(batch, vectors)
                )
                new_tokens += response.usage.total_tokens
                write_json(checkpoint, {
                    **metadata, "chunk_count": len(results),
                    "usage": {"total_tokens": total_tokens + new_tokens},
                    "embeddings": results,
                })

    checkpoint.replace(output_path)

    return False, new_tokens


def run_embed(root: Path = DEFAULT_ROOT, post_id: str | None = None) -> dict:
    root = Path(root).resolve()

    if post_id is not None and not (post_id.isascii() and post_id.isdigit()):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    pattern = f"{post_id}/*.json" if post_id else "*/*.json"
    paths = sorted((root / "chunks").glob(pattern))

    if not paths:
        raise ValueError("첨부 청크 JSON이 없습니다.")

    result = {"processed": 0, "reused": 0, "failed": 0, "total_tokens": 0, "outputs": [], "errors": []}

    for path in paths:
        output = root / "embeddings" / path.parent.name / path.name

        try:
            if not all(key.isascii() and key.isdigit() for key in (path.parent.name, path.stem)):
                raise ValueError("청크 JSON 경로의 게시물 또는 첨부 ID가 올바르지 않습니다.")

            reused, tokens = embed_chunks(path, output)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, APIError) as error:
            # API 예외 원문 대신 유형만 기록
            detail = type(error).__name__

            if isinstance(error, APIError) and getattr(error, "status_code", None):
                detail += f" (HTTP {error.status_code})"

            result["failed"] += 1
            result["errors"].append({
                "post_id": path.parent.name, "attachment_file_id": path.stem, "error": detail,
            })
            continue

        result["reused" if reused else "processed"] += 1
        result["total_tokens"] += tokens
        result["outputs"].append(str(output))

    return result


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
