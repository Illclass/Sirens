BEGIN;

CREATE TABLE IF NOT EXISTS public.siren_news_search (
    siren_id uuid PRIMARY KEY REFERENCES public.sirens(id) ON DELETE CASCADE,
    queued_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    outcome text
);

ALTER TABLE public.siren_news_search
    ADD COLUMN IF NOT EXISTS next_attempt_at timestamptz,
    ADD COLUMN IF NOT EXISTS review_retries smallint NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_siren_news_search_pending
    ON public.siren_news_search (queued_at, siren_id)
    WHERE finished_at IS NULL;

-- 기존 DB는 사고마다 대표 기사 한 건을 남긴 뒤 이 제약을 적용합니다.
CREATE UNIQUE INDEX IF NOT EXISTS idx_content_relation_one_verified_news
    ON public.content_relation (source_content_id)
    WHERE relation_type IN ('RELATED_NEWS', 'REPRESENTATIVE_NEWS');

CREATE OR REPLACE FUNCTION public.queue_siren_news_search()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.siren_news_search (siren_id) VALUES (NEW.id)
    ON CONFLICT (siren_id) DO NOTHING;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER queue_siren_news_search
    AFTER INSERT ON public.sirens
    FOR EACH ROW EXECUTE FUNCTION public.queue_siren_news_search();

COMMIT;
