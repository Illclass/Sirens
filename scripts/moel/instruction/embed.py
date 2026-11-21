"""훈령·예규·고시의 첨부 청크 임베딩."""
from app.collectors.moel.instruction import DEFAULT_ROOT
from scripts.moel.law_cli import batch_main
from scripts.moel.law_embeddings import run_embed as embed_documents


def run_embed(root=DEFAULT_ROOT, post_id=None):
    return embed_documents(root, post_id)


def main():
    return batch_main(run_embed, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
