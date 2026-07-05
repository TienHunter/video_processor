PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS processing_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    youtube_video_id TEXT NULL,
    channel_id TEXT NULL,
    title TEXT NULL,
    source_path TEXT NOT NULL,
    source_size INTEGER NOT NULL,
    source_mtime REAL NOT NULL,
    duration_ms INTEGER NULL,
    source_language TEXT NULL,
    target_language TEXT NOT NULL DEFAULT 'vi',
    subtitle_enabled INTEGER NOT NULL DEFAULT 1 CHECK (subtitle_enabled IN (0, 1)),
    translate_enabled INTEGER NOT NULL DEFAULT 1 CHECK (translate_enabled IN (0, 1)),
    split_enabled INTEGER NOT NULL DEFAULT 1 CHECK (split_enabled IN (0, 1)),
    segment_target_seconds INTEGER NOT NULL DEFAULT 60,
    cut_mode TEXT NOT NULL DEFAULT 'fixed',
    subtitle_mode TEXT NOT NULL DEFAULT 'both',
    status TEXT NOT NULL DEFAULT 'queued',
    current_step TEXT NULL,
    progress_percent REAL NOT NULL DEFAULT 0,
    error_message TEXT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NULL,
    output_dir TEXT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at TEXT NULL,
    completed_at TEXT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pipeline_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    step_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    progress_percent REAL NOT NULL DEFAULT 0,
    artifact_path TEXT NULL,
    error_message TEXT NULL,
    started_at TEXT NULL,
    completed_at TEXT NULL,
    UNIQUE(project_id, step_name),
    FOREIGN KEY(project_id) REFERENCES processing_projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transcript_cues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    cue_index INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    original_text TEXT NOT NULL,
    translated_text TEXT NULL,
    confidence REAL NULL,
    UNIQUE(project_id, cue_index),
    FOREIGN KEY(project_id) REFERENCES processing_projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS video_segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    segment_index INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    raw_path TEXT NULL,
    rendered_path TEXT NULL,
    error_message TEXT NULL,
    UNIQUE(project_id, segment_index),
    FOREIGN KEY(project_id) REFERENCES processing_projects(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_projects_queue
ON processing_projects(status, next_attempt_at, created_at);
CREATE INDEX IF NOT EXISTS idx_steps_project ON pipeline_steps(project_id);
CREATE INDEX IF NOT EXISTS idx_cues_project ON transcript_cues(project_id);
CREATE INDEX IF NOT EXISTS idx_segments_project ON video_segments(project_id);
