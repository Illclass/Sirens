-- 새 적재 코드 배포 후, 이전 버전의 적재 작업이 모두 종료된 상태에서 실행합니다.
BEGIN;

ALTER TABLE public.source_document
    DROP COLUMN IF EXISTS retry_at RESTRICT,
    DROP COLUMN IF EXISTS last_error RESTRICT;

ALTER TABLE public.document_attachment
    DROP COLUMN IF EXISTS retry_at RESTRICT,
    DROP COLUMN IF EXISTS last_error RESTRICT;

COMMIT;
