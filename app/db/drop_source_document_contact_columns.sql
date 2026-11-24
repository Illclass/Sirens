ALTER TABLE public.source_document
    DROP COLUMN IF EXISTS author_name RESTRICT,
    DROP COLUMN IF EXISTS contact_email RESTRICT;
