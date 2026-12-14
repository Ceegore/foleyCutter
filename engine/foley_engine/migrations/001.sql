-- Migration 001: Grundschema P1a (Projekt, Receipts, Requests, Assignments,
-- Jobs/Attempts, Kandidaten/Revisionen, Review, Events, Settings, Exporte).
-- Zeitstempel UTC ISO-8601, IDs UUIDv4, Hashes SHA-256 lowercase hex.

CREATE TABLE project (
    id TEXT PRIMARY KEY,
    schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    created_at TEXT NOT NULL
);

CREATE TABLE project_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE mutation_receipt (
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    token TEXT NOT NULL,
    method TEXT NOT NULL,
    payload_hash TEXT NOT NULL CHECK (length(payload_hash) = 64),
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, token)
);

CREATE TABLE source (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    original_basename TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('copy','reference')),
    local_ref TEXT,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    import_order INTEGER NOT NULL CHECK (import_order >= 0),
    status TEXT NOT NULL CHECK (status IN
        ('imported','copied','referenced','probed','decode_failed','missing')),
    probe_json TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, sha256)
);

CREATE TABLE source_alias (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
    observed_basename TEXT NOT NULL,
    authorized_local_ref TEXT,
    alias_key TEXT NOT NULL,
    import_order INTEGER NOT NULL CHECK (import_order >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (source_id, alias_key)
);

CREATE TABLE request (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    external_key TEXT NOT NULL,
    label TEXT NOT NULL,
    base_name TEXT NOT NULL,
    expected_count INTEGER CHECK (expected_count IS NULL OR expected_count >= 0),
    target_description TEXT,
    prompt_text TEXT,
    loop_requested INTEGER NOT NULL CHECK (loop_requested IN (0,1)),
    input_ref TEXT,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    created_at TEXT NOT NULL,
    UNIQUE (project_id, external_key, revision)
);

CREATE TABLE assignment (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    source_id TEXT NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
    source_alias_id TEXT REFERENCES source_alias(id) ON DELETE RESTRICT,
    request_id TEXT REFERENCES request(id) ON DELETE RESTRICT,
    stream_index INTEGER CHECK (stream_index IS NULL OR stream_index >= 0),
    logical_key TEXT NOT NULL,
    override_json TEXT,
    order_index INTEGER NOT NULL CHECK (order_index >= 0),
    state_version INTEGER NOT NULL CHECK (state_version >= 0),
    exception_code TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, logical_key)
);

CREATE TABLE batch (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    snapshot_json TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL CHECK (length(snapshot_hash) = 64),
    policy TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN
        ('draft','queued','running','paused','pausing','cancelling',
         'completed','completed_with_issues','cancelled','interrupted')),
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE batch_item (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES batch(id) ON DELETE RESTRICT,
    assignment_id TEXT NOT NULL REFERENCES assignment(id) ON DELETE RESTRICT,
    config_hash TEXT NOT NULL CHECK (length(config_hash) = 64),
    item_order INTEGER NOT NULL CHECK (item_order >= 0),
    state TEXT NOT NULL CHECK (state IN
        ('queued','running','succeeded','failed','cancelled','interrupted')),
    error_code TEXT,
    UNIQUE (batch_id, assignment_id)
);

CREATE TABLE track (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
    parent_track_id TEXT REFERENCES track(id) ON DELETE RESTRICT,
    artifact_id TEXT,
    sample_rate INTEGER NOT NULL CHECK (sample_rate > 0),
    channel_count INTEGER NOT NULL CHECK (channel_count BETWEEN 1 AND 32),
    channel_layout TEXT,
    frame_count INTEGER NOT NULL CHECK (frame_count >= 0),
    stream_index INTEGER NOT NULL CHECK (stream_index >= 0),
    axis_mapping_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE job (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    batch_item_id TEXT REFERENCES batch_item(id) ON DELETE RESTRICT,
    role TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (stage IN
        ('probe','decode','analyze','render','qc','publish','export')),
    idempotency_key TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN
        ('queued','running','succeeded','failed','cancelled','interrupted')),
    next_retry_at TEXT,
    checkpoint_json TEXT,
    error_code TEXT,
    attempt_no INTEGER NOT NULL DEFAULT 0 CHECK (attempt_no >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (idempotency_key)
);

CREATE TABLE job_attempt (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES job(id) ON DELETE RESTRICT,
    attempt_no INTEGER NOT NULL CHECK (attempt_no >= 1),
    attempt_uuid TEXT NOT NULL,
    controller_epoch INTEGER NOT NULL CHECK (controller_epoch >= 1),
    state TEXT NOT NULL CHECK (state IN
        ('running','succeeded','failed','cancelled','interrupted')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    result_json TEXT,
    UNIQUE (attempt_uuid),
    UNIQUE (job_id, attempt_no)
);
CREATE UNIQUE INDEX job_attempt_running ON job_attempt(job_id) WHERE state='running';

CREATE TABLE job_dependency (
    consumer_job_id TEXT NOT NULL REFERENCES job(id) ON DELETE RESTRICT,
    prerequisite_job_id TEXT NOT NULL REFERENCES job(id) ON DELETE RESTRICT,
    CHECK (consumer_job_id <> prerequisite_job_id),
    PRIMARY KEY (consumer_job_id, prerequisite_job_id)
);

CREATE TABLE candidate (
    id TEXT PRIMARY KEY,
    assignment_id TEXT NOT NULL REFERENCES assignment(id) ON DELETE RESTRICT,
    name_namespace TEXT NOT NULL,
    variant_no INTEGER NOT NULL CHECK (variant_no >= 1),
    current_revision_id TEXT,
    lifecycle TEXT NOT NULL CHECK (lifecycle IN ('active','retired')),
    state_version INTEGER NOT NULL CHECK (state_version >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (name_namespace, variant_no),
    FOREIGN KEY (current_revision_id) REFERENCES revision(id) DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE revision (
    id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
    revision_no INTEGER NOT NULL CHECK (revision_no >= 1),
    parent_revision_id TEXT REFERENCES revision(id) ON DELETE RESTRICT,
    track_id TEXT NOT NULL REFERENCES track(id) ON DELETE RESTRICT,
    start_frame INTEGER NOT NULL CHECK (start_frame >= 0),
    end_frame_exclusive INTEGER NOT NULL CHECK (end_frame_exclusive > start_frame),
    recipe_json TEXT NOT NULL,
    recipe_hash TEXT NOT NULL CHECK (length(recipe_hash) = 64),
    origin TEXT NOT NULL CHECK (origin IN
        ('auto','editor','ml','loop','import','reanalyze','manual')),
    created_at TEXT NOT NULL,
    UNIQUE (candidate_id, revision_no)
);

CREATE TABLE proposal (
    id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
    revision_id TEXT NOT NULL REFERENCES revision(id) ON DELETE RESTRICT,
    base_revision_id TEXT REFERENCES revision(id) ON DELETE RESTRICT,
    state TEXT NOT NULL CHECK (state IN
        ('pending','rendering','ready','failed','cancelled','adopted',
         'dismissed','stale')),
    state_version INTEGER NOT NULL CHECK (state_version >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (revision_id)
);

CREATE TABLE artifact (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN
        ('revision','candidate','track','export_copy')),
    owner_id TEXT NOT NULL,
    artifact_role TEXT NOT NULL CHECK (artifact_role IN
        ('pcm_master','review','preview','derived','export_copy')),
    format_fingerprint TEXT NOT NULL,
    relative_audio_path TEXT NOT NULL UNIQUE,
    relative_sidecar_path TEXT NOT NULL UNIQUE,
    audio_hash TEXT NOT NULL CHECK (length(audio_hash) = 64),
    sidecar_hash TEXT NOT NULL CHECK (length(sidecar_hash) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    tech_json TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN
        ('pending','published','retired','failed')),
    created_at TEXT NOT NULL
);

CREATE TABLE step (
    artifact_id TEXT NOT NULL REFERENCES artifact(id) ON DELETE RESTRICT,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    operation_json TEXT NOT NULL,
    PRIMARY KEY (artifact_id, ordinal)
);

CREATE TABLE qc_result (
    id TEXT PRIMARY KEY,
    revision_id TEXT NOT NULL REFERENCES revision(id) ON DELETE RESTRICT,
    artifact_id TEXT REFERENCES artifact(id) ON DELETE RESTRICT,
    stage TEXT NOT NULL,
    profile_hash TEXT NOT NULL CHECK (length(profile_hash) = 64),
    engine_hash TEXT NOT NULL CHECK (length(engine_hash) = 64),
    severity TEXT NOT NULL CHECK (severity IN ('hard','review','info','not_checked')),
    code TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    checked_at TEXT NOT NULL
);
CREATE INDEX qc_result_by_revision_stage ON qc_result(revision_id, stage);

CREATE TABLE review_decision (
    id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
    revision_id TEXT NOT NULL REFERENCES revision(id) ON DELETE RESTRICT,
    decision_no INTEGER NOT NULL CHECK (decision_no >= 1),
    decision TEXT NOT NULL CHECK (decision IN
        ('accepted','rejected','deferred','undone')),
    acknowledged_warning_ids_json TEXT NOT NULL,
    batch_action_id TEXT,
    batch_action_undo_for TEXT REFERENCES review_decision(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL,
    UNIQUE (candidate_id, decision_no)
);
CREATE INDEX review_decision_by_revision ON review_decision(revision_id);

CREATE TABLE editor_draft (
    id TEXT PRIMARY KEY,
    assignment_id TEXT NOT NULL REFERENCES assignment(id) ON DELETE RESTRICT,
    candidate_id TEXT REFERENCES candidate(id) ON DELETE RESTRICT,
    base_revision_id TEXT REFERENCES revision(id) ON DELETE RESTRICT,
    track_id TEXT NOT NULL REFERENCES track(id) ON DELETE RESTRICT,
    start_frame INTEGER NOT NULL CHECK (start_frame >= 0),
    end_frame_exclusive INTEGER NOT NULL CHECK (end_frame_exclusive > start_frame),
    loop_json TEXT,
    state_version INTEGER NOT NULL CHECK (state_version >= 0),
    updated_at TEXT NOT NULL
);

CREATE TABLE name_reservation (
    id TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    variant_no INTEGER NOT NULL CHECK (variant_no >= 1),
    candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
    canonical_name_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (namespace, variant_no),
    UNIQUE (canonical_name_key)
);

CREATE TABLE batch_action (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    kind TEXT NOT NULL,
    scope_snapshot_json TEXT NOT NULL,
    before_after_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE profile (
    profile_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    effective_json TEXT NOT NULL,
    hash TEXT NOT NULL CHECK (length(hash) = 64),
    calibration_ref TEXT,
    PRIMARY KEY (profile_id, revision),
    UNIQUE (hash)
);

CREATE TABLE calibration (
    id TEXT PRIMARY KEY,
    profile_hash TEXT NOT NULL CHECK (length(profile_hash) = 64),
    engine_hash TEXT NOT NULL CHECK (length(engine_hash) = 64),
    corpus_hash TEXT NOT NULL CHECK (length(corpus_hash) = 64),
    report_json TEXT NOT NULL,
    valid INTEGER NOT NULL CHECK (valid IN (0,1)),
    created_at TEXT NOT NULL
);

CREATE TABLE export_target (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    canonical_root_ref TEXT NOT NULL,
    logical_target_id TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, logical_target_id)
);

CREATE TABLE export_run (
    id TEXT PRIMARY KEY,
    target_id TEXT NOT NULL REFERENCES export_target(id) ON DELETE RESTRICT,
    scope_json TEXT NOT NULL,
    mode TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL CHECK (length(snapshot_hash) = 64),
    state TEXT NOT NULL CHECK (state IN
        ('planned','preparing','running','published','verified','failed',
         'cancelled','interrupted')),
    journal_ref TEXT,
    report_json TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE export_entry (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES export_run(id) ON DELETE RESTRICT,
    candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
    revision_id TEXT NOT NULL REFERENCES revision(id) ON DELETE RESTRICT,
    format_hash TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    physical_run_ref TEXT NOT NULL,
    audio_sha TEXT NOT NULL CHECK (length(audio_sha) = 64),
    sidecar_sha TEXT NOT NULL CHECK (length(sidecar_sha) = 64),
    stable_fingerprint TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('created','updated','skipped','conflict')),
    state TEXT NOT NULL CHECK (state IN ('planned','published','verified','failed'))
);
CREATE INDEX export_entry_by_run_state ON export_entry(run_id, state);

CREATE TABLE export_delivery (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES export_run(id) ON DELETE RESTRICT,
    delivery_kind TEXT NOT NULL CHECK (delivery_kind IN ('folder','zip')),
    state TEXT NOT NULL CHECK (state IN
        ('planned','staged','published','verified','failed','interrupted')),
    physical_ref TEXT NOT NULL,
    manifest_sha TEXT NOT NULL CHECK (length(manifest_sha) = 64),
    package_sha TEXT CHECK (package_sha IS NULL OR length(package_sha) = 64),
    verified_at TEXT,
    UNIQUE (run_id, delivery_kind)
);

CREATE TABLE export_ledger (
    id TEXT PRIMARY KEY,
    target_id TEXT NOT NULL REFERENCES export_target(id) ON DELETE RESTRICT,
    candidate_id TEXT NOT NULL REFERENCES candidate(id) ON DELETE RESTRICT,
    format_hash TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    path_key TEXT NOT NULL,
    physical_run_ref TEXT NOT NULL,
    revision_id TEXT NOT NULL REFERENCES revision(id) ON DELETE RESTRICT,
    audio_sha TEXT NOT NULL CHECK (length(audio_sha) = 64),
    sidecar_sha TEXT NOT NULL CHECK (length(sidecar_sha) = 64),
    stable_fingerprint TEXT NOT NULL,
    last_committed_run TEXT REFERENCES export_run(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN
        ('current','stale','withdrawn','conflict','failed')),
    updated_at TEXT NOT NULL,
    UNIQUE (target_id, path_key)
);
CREATE UNIQUE INDEX export_ledger_active_per_target_candidate_format
    ON export_ledger(target_id, candidate_id, format_hash)
    WHERE status = 'current';

CREATE TABLE settings (
    scope TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (scope, key)
);

CREATE TABLE event (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES project(id) ON DELETE RESTRICT,
    controller_epoch INTEGER NOT NULL CHECK (controller_epoch >= 1),
    seq INTEGER NOT NULL CHECK (seq >= 1),
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, controller_epoch, seq)
);
CREATE INDEX event_by_epoch_seq ON event(project_id, controller_epoch, seq);

CREATE INDEX job_by_state_next_retry ON job(state, next_retry_at);
CREATE INDEX batch_item_by_batch_state ON batch_item(batch_id, state);
CREATE INDEX candidate_by_assignment_variant ON candidate(assignment_id, variant_no);
CREATE INDEX revision_by_candidate_revision ON revision(candidate_id, revision_no);
