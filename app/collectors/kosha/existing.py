"""Read-only duplicate evidence; no import of the existing DB loader."""
import json
import os
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.paths import ENV_FILE
from app.collectors.kosha.client import CollectionError


def normalized_name(value: str) -> str:
    return unicodedata.normalize('NFC', value).casefold()


def attachment_key(url: str | None) -> str | None:
    if not url:
        return None
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc != 'portal.kosha.or.kr':
        return None
    q = parse_qs(p.query)
    try:
        file_id, seq = q['atcflNo'][0], int(q['atcflSeq'][0])
        return f'{file_id}:{seq}' if file_id and seq > 0 else None
    except (KeyError, ValueError, IndexError):
        return None


def read_db_snapshot() -> list[dict]:
    """Use a dedicated read-only connection; return only duplicate-check columns."""
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE)
    if not os.getenv('DATABASE_URL'):
        raise CollectionError('db_not_configured')
    try:
        import psycopg
        with psycopg.connect(
            os.environ['DATABASE_URL'], connect_timeout=5,
            options='-c default_transaction_read_only=on -c statement_timeout=5000',
        ) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT id, title, source_image_url, published_date FROM public.sirens')
                return [dict(zip(('id', 'title', 'source_image_url', 'published_date'), row))
                        for row in cur.fetchall()]
    except Exception:
        # Driver exceptions may include DSNs/passwords; never persist or expose them.
        raise CollectionError('db_unavailable') from None


@dataclass
class ExistingIndex:
    keys: set = field(default_factory=set)
    urls: set = field(default_factory=set)
    titles: set = field(default_factory=set)
    latest_date: date | None = None

    @classmethod
    def load(cls, json_path: Path, db_rows: list[dict]):
        records = json.loads(json_path.read_text(encoding='utf-8'))
        if (not isinstance(records, list) or not isinstance(db_rows, list)
                or any(not isinstance(row, dict) for row in records + db_rows)):
            raise CollectionError('invalid_existing_json')
        index = cls()
        for row in records + db_rows:
            source = row.get('source_image_url') or row.get('이미지링크')
            if source:
                index.urls.add(source)
                key = attachment_key(source)
                if key:
                    index.keys.add(key)
            title = row.get('title') or row.get('제목')
            if title:
                index.titles.add(normalized_name(title))
            raw = row.get('published_date') or row.get('배포날짜')
            try:
                published = raw if type(raw) is date else date.fromisoformat(str(raw))
            except ValueError:
                continue
            index.latest_date = max(index.latest_date or published, published)
        return index
