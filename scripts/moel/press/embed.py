"""보도자료 첨부의 청크 JSON을 임베딩 JSON으로 변환."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv
from app.paths import ENV_FILE, PROJECT_ROOT as ROOT


MODEL = "text-embedding-3-small"
DIMENSIONS = 1536
MAX_BATCH_BYTES = 200_000
MAX_BATCH_INPUTS = 2048


INPUT = ROOT / "data/moel/press/chunks/20266/20261101187.json"
OUTPUT = ROOT / "data/moel/press/embeddings/20266/20261101187.json"


def embed_chunks(input_path: Path, output_path: Path) -> None:
    """청크 텍스트를 벡터로 변환해 JSON으로 저장"""

    load_dotenv(ENV_FILE)

    if not os.getenv("OPENAI_API_KEY"):
        raise ValueError("OPENAI_API_KEY 환경변수가 없습니다.")

    raw = input_path.read_bytes()
    input_hash = hashlib.sha256(raw).hexdigest()
    document = json.loads(raw)

    chunks = document["chunks"]

    if not chunks:
        raise ValueError("임베딩할 청크가 없습니다.")

    # 기존 임베딩 결과가 있으면 재사용
    if output_path.exists():
        existing = json.loads(output_path.read_text(encoding="utf-8"))

        if (
            existing.get("model") == MODEL
            and existing.get("dimensions") == DIMENSIONS
            and [
                (item.get("chunk_id"), item.get("text"))
                for item in existing.get("embeddings", [])
            ] == [(chunk["chunk_id"], chunk["text"]) for chunk in chunks]
        ):
            print("기존 임베딩 결과 재사용:", output_path)

            return

        raise FileExistsError(
            "기존 임베딩과 설정 또는 입력 데이터가 다릅니다. "
            "별도 출력 경로를 사용하세요."
        )

    texts = [chunk["text"] for chunk in chunks]

    if any(not text.strip() for text in texts):
        raise ValueError("빈 청크 텍스트가 있습니다.")

    client = OpenAI()

    # UTF-8 바이트 수를 보수적인 상한으로 사용해 큰 문서를 나눠 요청
    batches = []
    batch = []
    size = 0

    for chunk in chunks:
        length = len(chunk["text"].encode("utf-8"))

        if batch and (size + length > MAX_BATCH_BYTES or len(batch) >= MAX_BATCH_INPUTS):
            batches.append(batch)
            batch = []
            size = 0

        batch.append(chunk)
        size += length

    if batch:
        batches.append(batch)

    results = []
    total_tokens = 0

    for batch in batches:
        response = client.embeddings.create(
            model=MODEL, input=[chunk["text"] for chunk in batch], dimensions=DIMENSIONS,
        )

        vectors = sorted(response.data, key=lambda item: item.index)

        if len(vectors) != len(batch):
            raise ValueError("청크 수와 벡터 수가 일치하지 않습니다.")

        if [item.index for item in vectors] != list(range(len(batch))):
            raise ValueError("임베딩 응답 인덱스가 올바르지 않습니다.")

        for chunk, item in zip(batch, vectors):
            vector = item.embedding

            if len(vector) != DIMENSIONS:
                raise ValueError("임베딩 차원이 일치하지 않습니다.")

            results.append({"chunk_id": chunk["chunk_id"], "text": chunk["text"], "embedding": vector})

        total_tokens += response.usage.total_tokens

    output = {
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "input_file_hash": input_hash,
        "chunk_count": len(results),
        "usage": {
            "total_tokens": total_tokens,
        },
        "embeddings": results,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 중간 실패 시 불완전한 최종 파일이 남지 않도록 저장
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output_path.parent,
            prefix=output_path.name + ".", suffix=".tmp", delete=False,
        ) as file:
            temp_path = Path(file.name)
            json.dump(output, file, ensure_ascii=False)

        os.replace(temp_path, output_path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    print("저장 완료:", output_path)
    print("임베딩 개수:", len(results))
    print("벡터 차원:", DIMENSIONS)
    print("사용 토큰:", total_tokens)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_path", nargs="?", type=Path, help="첨부별 청크 JSON")
    parser.add_argument("output_path", nargs="?", type=Path, help="임베딩 JSON 저장 경로")
    args = parser.parse_args(argv)

    if (args.input_path is None) != (args.output_path is None):
        parser.error("입력과 출력 경로를 함께 지정하세요.")

    embed_chunks(args.input_path or INPUT, args.output_path or OUTPUT)


if __name__ == "__main__":
    main()
