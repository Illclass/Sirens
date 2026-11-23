-- KOSHA 적재 코드 배포 후, 이전 버전의 적재 작업이 모두 종료된 상태에서 실행합니다.
ALTER TABLE public.source_feed DROP COLUMN IF EXISTS cursor RESTRICT;
