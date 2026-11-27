BEGIN;

ALTER TABLE public.content_law_article ADD COLUMN IF NOT EXISTS relation_basis text
    CHECK (relation_basis IN ('source_citation', 'related_work'));

COMMENT ON COLUMN public.content_law_article.relation_basis IS
    '사이렌 연결 근거. source_citation은 원문 직접 인용, related_work는 작업 기준 예방 참고.';

CREATE TABLE IF NOT EXISTS public.siren_law_link_queue (
    siren_id uuid PRIMARY KEY REFERENCES public.sirens(id) ON DELETE CASCADE,
    reference_date date NOT NULL DEFAULT ((CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Seoul')::date),
    next_attempt_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_siren_law_link_pending
    ON public.siren_law_link_queue (next_attempt_at, siren_id);

CREATE OR REPLACE FUNCTION public.queue_siren_law_links()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.siren_law_link_queue (siren_id) VALUES (NEW.id)
    ON CONFLICT (siren_id) DO NOTHING;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER queue_siren_law_links
    AFTER INSERT ON public.sirens
    FOR EACH ROW EXECUTE FUNCTION public.queue_siren_law_links();

COMMIT;
