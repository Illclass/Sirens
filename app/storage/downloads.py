"""인가된 사용자에게 DB에 연결된 PDF 또는 XML 원본의 서명 URL을 발급."""
from app.collectors.moel.investigation import report_key
from app.collectors.moel.storage import validate_storage_key
from app.storage.law_original_keys import law_original_storage_key
from app.storage.s3_client import S3BucketSettings, create_s3_client


DOWNLOAD_TTL_SECONDS = 120


def _report_pdf(connection, document_id, attachment_id):
    row = connection.execute(
        """
        SELECT a.storage_key, d.external_id, a.external_file_key, a.sha256
        FROM public.document_attachment AS a
        JOIN public.source_document AS d USING (document_id)
        JOIN public.source_feed AS f USING (feed_id)
        WHERE d.document_id = %s AND a.attachment_id = %s AND f.code = 'MOEL_ACCIDENT_INVESTIGATION'
          AND d.document_kind = 'accident_investigation' AND a.mime_type = 'application/pdf'
          AND d.processing_status = 'processed' AND a.processing_status = 'processed'
          AND a.storage_key IS NOT NULL
        """,
        (document_id, attachment_id),
    ).fetchone()

    if row is None:
        raise FileNotFoundError("다운로드할 재해조사보고서 PDF가 없습니다.")

    key, post_id, file_id, digest = row

    if validate_storage_key(key, board="investigation") != report_key(post_id, file_id, digest):
        raise ValueError("재해조사보고서 PDF의 보관 정보가 일치하지 않습니다.")

    return key, "application/pdf"


def _statute_xml(connection, document_id):
    row = connection.execute(
        """
        SELECT d.metadata->>'original_storage_key', d.external_id, d.payload_hash
        FROM public.source_document AS d JOIN public.source_feed AS f USING (feed_id)
        WHERE d.document_id = %s AND f.code = 'LAW_GO_KR_STATUTES'
          AND d.document_kind = 'law_original' AND d.processing_status = 'processed'
          AND d.metadata->>'original_storage_key' IS NOT NULL
        """,
        (document_id,),
    ).fetchone()

    if row is None:
        raise FileNotFoundError("다운로드할 법령 원문 XML이 없습니다.")

    key, version, digest = row
    law_id, mst, effective = version.split(":")

    if key != law_original_storage_key(law_id, mst, effective, digest):
        raise ValueError("법령 원문 XML의 보관 정보가 일치하지 않습니다.")

    return key, "application/xml"


def issue_original_download(connection, document_id, *, principal, can_read, attachment_id=None,
                            settings=None, client=None):
    """백엔드가 인증한 사용자와 서버의 문서 열람 정책을 받는다."""
    if type(document_id) is not int or not 1 <= document_id <= 2**63 - 1:
        raise ValueError("문서 ID가 올바르지 않습니다.")

    if attachment_id is not None and (type(attachment_id) is not int or not 1 <= attachment_id <= 2**63 - 1):
        raise ValueError("첨부 ID가 올바르지 않습니다.")

    if principal is None or can_read(principal, document_id) is not True:
        raise PermissionError("이 원문을 다운로드할 권한이 없습니다.")

    if attachment_id is None:
        key, content_type = _statute_xml(connection, document_id)
    else:
        key, content_type = _report_pdf(connection, document_id, attachment_id)

    settings = settings or S3BucketSettings.from_environment()
    client = client if client is not None else create_s3_client(settings)
    url = client.generate_presigned_url(
        "get_object", Params={"Bucket": settings.bucket, "Key": key,
                              "ResponseContentDisposition": "attachment", "ResponseContentType": content_type},
        ExpiresIn=DOWNLOAD_TTL_SECONDS, HttpMethod="GET",
    )
    return {"url": url, "expires_in": DOWNLOAD_TTL_SECONDS}
