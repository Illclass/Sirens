-- Apply once to the target PostgreSQL database before running the statistics loader.
CREATE TABLE IF NOT EXISTS moel_fatal_accident_statistics (
    statistics_kind text NOT NULL CHECK (statistics_kind IN ('provisional', 'final')),
    period_start date NOT NULL,
    period_end date NOT NULL,
    dimension text NOT NULL CHECK (dimension IN ('industry', 'accident_type', 'size', 'region')),
    scope text NOT NULL,
    category_code text NOT NULL,
    category_name text NOT NULL,
    is_total boolean NOT NULL CHECK (is_total = (category_code = '00')),
    accident_count integer NOT NULL CHECK (accident_count >= 0),
    fatality_count integer NOT NULL CHECK (fatality_count >= accident_count),
    source_url text NOT NULL,
    response_sha256 text NOT NULL CHECK (response_sha256 ~ '^[0-9a-f]{64}$'),
    collected_at timestamptz NOT NULL,
    PRIMARY KEY (statistics_kind, period_start, period_end, dimension, scope, category_code),
    CHECK (
        EXTRACT(YEAR FROM period_start) = EXTRACT(YEAR FROM period_end)
        AND to_char(period_start, 'MMDD') = '0101'
        AND (
            (statistics_kind = 'final' AND to_char(period_end, 'MMDD') = '1231')
            OR (statistics_kind = 'provisional' AND to_char(period_end, 'MMDD') IN ('0331', '0630', '0930', '1231'))
        )
    )
);
