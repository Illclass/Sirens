"""이미지 키 갱신에 필요한 실제 DB 컬럼을 데이터 조회 없이 검사"""
from app.sirens.processing import RecordError


REQUIRED_COLUMNS = {
    "sirens": {"id", "content_id", "source_image_url", "image_key"},
    "document_attachment": {"attachment_id", "source_url", "storage_key"},
    "content_attachment": {"content_id", "attachment_id"},
}


def image_schema_report(connection):
    rows = connection.execute(
        """
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = ANY(%s)
        ORDER BY table_name, ordinal_position
        """,
        (list(REQUIRED_COLUMNS),),
    ).fetchall()
    columns = {table: [] for table in REQUIRED_COLUMNS}

    for table, column in rows:
        if table in columns:
            columns[table].append(column)

    missing = [f"{table}.{column}" for table, required in REQUIRED_COLUMNS.items()
               for column in sorted(required - set(columns[table]))]

    return {"status": "missing_columns" if missing else "ready", "columns": columns,
            "missing": missing}


def require_image_schema(connection):
    report = image_schema_report(connection)

    if report["missing"]:
        raise RecordError("이미지 DB 컬럼 불일치: " + ", ".join(report["missing"]) +
                          ". SQL 파일과 실제 연결 DB의 스키마를 대조하세요.")

    return report
