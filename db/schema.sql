-- Conqr prototype schema. Every table that holds document data carries org_id.
-- Filters on org_id are applied in code on every query; a model never writes SQL.

CREATE TABLE IF NOT EXISTS files (
    doc_id          TEXT PRIMARY KEY,          -- S3 key from the sample
    org_id          TEXT NOT NULL,
    source          TEXT NOT NULL,
    family          TEXT NOT NULL,
    kind            TEXT,                      -- document kind (path label or classifier)
    role            TEXT,                      -- document | metadata-companion | alternate-rendition | supporting-document
    ext             TEXT,
    size_bytes      BIGINT,
    is_primary      BOOLEAN NOT NULL DEFAULT FALSE,
    split           TEXT,                      -- dev | test
    sha256          TEXT,
    status          TEXT NOT NULL DEFAULT 'new',   -- new | parsed | partial | needs_ocr | failed | deleted
    version         INT NOT NULL DEFAULT 0,        -- latest version created
    active_version  INT,                           -- version served by search; NULL = not searchable
    deleted         BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS files_org_idx    ON files (org_id);
CREATE INDEX IF NOT EXISTS files_family_idx ON files (org_id, family);
CREATE INDEX IF NOT EXISTS files_status_idx ON files (status);

CREATE TABLE IF NOT EXISTS file_versions (
    doc_id            TEXT NOT NULL REFERENCES files(doc_id),
    version           INT NOT NULL,
    org_id            TEXT NOT NULL,
    content_hash      TEXT NOT NULL,
    pipeline_version  TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'processing', -- processing | ready | failed
    parsed_path       TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (doc_id, version)
);

-- Idempotency: org + file SHA-256 + pipeline version seen once.
CREATE TABLE IF NOT EXISTS idempotency_keys (
    idem_key    TEXT PRIMARY KEY,
    org_id      TEXT NOT NULL,
    doc_id      TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Stand-in for Step Functions run state: one row per file per stage per run.
CREATE TABLE IF NOT EXISTS run_state (
    run_id      TEXT NOT NULL,
    child_id    INT NOT NULL,
    doc_id      TEXT NOT NULL,
    org_id      TEXT NOT NULL,
    stage       TEXT NOT NULL,                 -- parse | classify | extract | index
    status      TEXT NOT NULL,                 -- pending | running | done | temporary_error | permanent_error | skipped
    attempts    INT NOT NULL DEFAULT 0,
    error       TEXT,
    started_at  TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    PRIMARY KEY (run_id, doc_id, stage)
);
CREATE INDEX IF NOT EXISTS run_state_status_idx ON run_state (run_id, stage, status);

-- Stand-in for SQS: two lanes so bulk backfills never block small updates.
CREATE TABLE IF NOT EXISTS ingest_queue (
    id          BIGSERIAL PRIMARY KEY,
    org_id      TEXT NOT NULL,
    doc_id      TEXT NOT NULL,
    event       TEXT NOT NULL,                 -- new | changed | deleted | moved
    lane        TEXT NOT NULL DEFAULT 'backfill', -- fast | backfill
    payload     JSONB,
    status      TEXT NOT NULL DEFAULT 'waiting',  -- waiting | claimed | done | failed
    enqueued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    claimed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ingest_queue_wait_idx ON ingest_queue (status, lane, enqueued_at);

-- Pages that failed the text-layer test, waiting for paid OCR (page level: OCR is billed per page).
CREATE TABLE IF NOT EXISTS ocr_queue (
    org_id       TEXT NOT NULL,
    doc_id       TEXT NOT NULL,
    version      INT NOT NULL,
    page_no      INT NOT NULL,
    reason       TEXT NOT NULL,                -- no_text | too_short | junk | low_words
    char_count   INT,
    junk_ratio   REAL,
    word_ratio   REAL,
    cached_path  TEXT,                         -- local copy of the raw file (links expire)
    status       TEXT NOT NULL DEFAULT 'pending', -- pending | submitted | done | review
    ocr_method   TEXT,
    ocr_confidence REAL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (doc_id, version, page_no)
);
CREATE INDEX IF NOT EXISTS ocr_queue_status_idx ON ocr_queue (status);

-- Metadata files (legislation manifests, UKSC case pages): stored, not indexed as documents.
CREATE TABLE IF NOT EXISTS companion_metadata (
    doc_id      TEXT PRIMARY KEY,
    org_id      TEXT NOT NULL,
    family      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    data        JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Versioned schema registry. The model only writes drafts; code publishes.
CREATE TABLE IF NOT EXISTS schemas (
    schema_id   TEXT NOT NULL,                 -- e.g. judgment, contract, judgment.ecourts-order
    version     INT NOT NULL,
    layer       TEXT NOT NULL,                 -- core | family | type
    parent_id   TEXT,
    fields      JSONB NOT NULL,
    status      TEXT NOT NULL DEFAULT 'draft', -- draft | published | retired
    approved_by TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (schema_id, version)
);

CREATE TABLE IF NOT EXISTS metadata_values (
    org_id             TEXT NOT NULL,
    doc_id             TEXT NOT NULL,
    version            INT NOT NULL,
    field              TEXT NOT NULL,
    value              TEXT,
    quote              TEXT,
    page               INT,
    status             TEXT NOT NULL,          -- ok | absent | pending | review
    source             TEXT,                   -- publisher | model | model_retry
    schema_version     TEXT NOT NULL,
    extraction_version TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (doc_id, version, field)
);
CREATE INDEX IF NOT EXISTS metadata_values_lookup_idx ON metadata_values (org_id, field, value);

CREATE TABLE IF NOT EXISTS metadata_snapshots (
    org_id     TEXT NOT NULL,
    doc_id     TEXT NOT NULL,
    version    INT NOT NULL,
    snapshot   JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (doc_id, version)
);

CREATE TABLE IF NOT EXISTS review_queue (
    id         BIGSERIAL PRIMARY KEY,
    org_id     TEXT NOT NULL,
    doc_id     TEXT NOT NULL,
    stage      TEXT NOT NULL,
    reason     TEXT NOT NULL,
    detail     JSONB,
    status     TEXT NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS answer_cache (
    cache_key     TEXT PRIMARY KEY,            -- hash(org + query + filters + index version)
    org_id        TEXT NOT NULL,
    index_version TEXT NOT NULL,
    cited_docs    JSONB NOT NULL,              -- [{doc_id, version}] so a flip can drop stale answers
    answer        JSONB NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS answer_cache_org_idx ON answer_cache (org_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id         BIGSERIAL PRIMARY KEY,
    org_id     TEXT,
    actor      TEXT NOT NULL,                  -- pipeline | api | schema_agent | user
    action     TEXT NOT NULL,
    doc_id     TEXT,
    detail     JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cost_log (
    id         BIGSERIAL PRIMARY KEY,
    org_id     TEXT,
    stage      TEXT NOT NULL,
    doc_id     TEXT,
    provider   TEXT NOT NULL,
    model      TEXT NOT NULL,
    units      JSONB,                          -- tokens in/out, pages
    cost_usd   NUMERIC(12, 6) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cost_log_stage_idx ON cost_log (stage);

-- Latest Stage 1 outcome per file (parse_results.csv is exported from here).
CREATE TABLE IF NOT EXISTS parse_results (
    doc_id      TEXT PRIMARY KEY,
    org_id      TEXT NOT NULL,
    family      TEXT NOT NULL,
    status      TEXT NOT NULL,                 -- pass | temporary_error | permanent_error | skipped
    lane        TEXT,
    real_type   TEXT,
    is_primary  BOOLEAN NOT NULL,
    n_pages     INT,
    ocr_pages   INT,
    n_blocks    INT,
    n_chars     BIGINT,
    error       TEXT,
    run_id      TEXT,
    ms          INT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
