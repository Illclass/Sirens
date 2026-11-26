"""제·개정 법령 게시물과 신·구조문 상세 적재"""
from app.db.moel.law import save_law_document as save_revision

__all__ = ["save_revision", "upsert_publication"]


def upsert_publication(cur, content_id, article):
    details = article.get("publication_details")

    if not details:
        return

    cur.execute(
        """
        INSERT INTO public.legal_publication_items (
            content_id, item_order, publication_kind, target_name, legal_type,
            publication_number, promulgation_date, effective_date, amendment_type, before_text, after_text
        ) VALUES (
            %(content_id)s, 1, 'law_revision', %(target_name)s, %(legal_type)s,
            %(publication_number)s, %(promulgation_date)s, %(effective_date)s, %(amendment_type)s,
            %(before_text)s, %(after_text)s
        )
        ON CONFLICT (content_id, item_order) DO UPDATE SET
            target_name = EXCLUDED.target_name,
            legal_type = COALESCE(EXCLUDED.legal_type, legal_publication_items.legal_type),
            publication_number = COALESCE(EXCLUDED.publication_number, legal_publication_items.publication_number),
            promulgation_date = COALESCE(EXCLUDED.promulgation_date, legal_publication_items.promulgation_date),
            effective_date = COALESCE(EXCLUDED.effective_date, legal_publication_items.effective_date),
            amendment_type = COALESCE(EXCLUDED.amendment_type, legal_publication_items.amendment_type),
            before_text = EXCLUDED.before_text,
            after_text = EXCLUDED.after_text
        WHERE legal_publication_items.publication_kind = EXCLUDED.publication_kind
        """,
        {"content_id": content_id, **details},
    )
