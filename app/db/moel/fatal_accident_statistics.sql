-- Apply once to the target PostgreSQL database before running the statistics loader.
CREATE TABLE public.moel_fatal_accident_statistics (
    statistics_kind varchar(50) NOT NULL CHECK (statistics_kind IN ('provisional', 'final')),
    period_start date NOT NULL,
    period_end date NOT NULL,
    dimension varchar(50) NOT NULL,
    scope varchar(100) NOT NULL,
    category_code varchar(100) NOT NULL CHECK (btrim(category_code) <> ''),
    category_name varchar(200) NOT NULL CHECK (btrim(category_name) <> ''),
    is_total boolean NOT NULL CHECK (is_total = (category_code = '00')),
    accident_count integer NOT NULL CHECK (accident_count >= 0),
    fatality_count integer NOT NULL CHECK (fatality_count >= accident_count),
    source_url text NOT NULL,
    response_sha256 varchar(64) NOT NULL CHECK (response_sha256 ~ '^[0-9a-f]{64}$'),
    collected_at timestamptz NOT NULL,
    PRIMARY KEY (statistics_kind, period_start, period_end, dimension, scope, category_code),
    CHECK (
        (dimension, scope) IN (
            ('industry', 'accident_industry'), ('industry', 'economic_activity'),
            ('accident_type', 'all'), ('accident_type', 'construction'),
            ('accident_type', 'manufacturing'), ('accident_type', 'other'),
            ('size', 'construction_contract_amount'), ('size', 'construction_employee_count'),
            ('size', 'manufacturing_employee_count'), ('size', 'other_employee_count'),
            ('region', 'province')
        )
    ),
    CHECK (
        isfinite(period_start) AND isfinite(period_end)
        AND period_start >= DATE '2022-01-01'
        AND EXTRACT(YEAR FROM period_start) = EXTRACT(YEAR FROM period_end)
        AND to_char(period_start, 'MMDD') = '0101'
        AND (
            (statistics_kind = 'final' AND to_char(period_end, 'MMDD') = '1231')
            OR (statistics_kind = 'provisional' AND to_char(period_end, 'MMDD') IN ('0331', '0630', '0930', '1231'))
        )
    )
);
