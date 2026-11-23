-- 연결된 사이렌 카드 첨부의 해시로 청크의 빈 원본 해시를 채웁니다.
UPDATE public.document_chunks AS chunk
SET source_sha256 = attachment.sha256
FROM public.document_attachment AS attachment
JOIN public.source_document AS document USING (document_id)
JOIN public.source_feed AS feed USING (feed_id)
WHERE feed.code = 'KOSHA_SIRENS'
  AND chunk.attachment_id = attachment.attachment_id
  AND chunk.document_id = attachment.document_id
  AND chunk.source_sha256 IS NULL
  AND attachment.sha256 ~ '^[0-9a-f]{64}$';
