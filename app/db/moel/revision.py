"""제·개정 법령 게시물과 첨부 청크 적재"""
from app.db.moel.law import save_law_document as save_revision

__all__ = ["save_revision"]
