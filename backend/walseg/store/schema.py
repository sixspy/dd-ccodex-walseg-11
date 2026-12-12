"""建表语句。"""

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS operators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'loader',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    operator_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY(operator_id) REFERENCES operators(id)
);

CREATE TABLE IF NOT EXISTS segment_volumes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vol_key TEXT NOT NULL UNIQUE,
    shard_id INTEGER NOT NULL,
    quota_pages INTEGER NOT NULL,
    used_pages INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS segment_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    volume_id INTEGER NOT NULL,
    seg_no INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    path_label TEXT NOT NULL,
    byte_size INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 0,
    formal_status TEXT NOT NULL DEFAULT 'draft',
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id),
    UNIQUE(volume_id, seg_no)
);

CREATE TABLE IF NOT EXISTS ingest_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_key TEXT NOT NULL UNIQUE,
    operator_id INTEGER NOT NULL,
    volume_id INTEGER NOT NULL,
    source_name TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued',
    good_pages INTEGER NOT NULL DEFAULT 0,
    bad_pages INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    FOREIGN KEY(operator_id) REFERENCES operators(id),
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id)
);

CREATE TABLE IF NOT EXISTS ingest_page_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    page_index INTEGER NOT NULL,
    lsn INTEGER,
    verdict TEXT NOT NULL,
    error_code TEXT,
    preview_json TEXT NOT NULL DEFAULT '[]',
    FOREIGN KEY(job_id) REFERENCES ingest_jobs(id)
);

CREATE TABLE IF NOT EXISTS journal_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    volume_id INTEGER NOT NULL,
    seg_no INTEGER NOT NULL,
    lsn INTEGER NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id)
);

CREATE TABLE IF NOT EXISTS quarantine_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    volume_id INTEGER NOT NULL,
    page_index INTEGER NOT NULL,
    error_code TEXT NOT NULL,
    raw_hex TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id)
);

-- 窗内正式行账：只有页头序号落在当前解码有效窗内、且尚未入卷的页才写入。
-- 窗上下界直接由此表 min/max lsn 推导，避免窗状态与正式账两处漂移。
CREATE TABLE IF NOT EXISTS replay_commits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    volume_id INTEGER NOT NULL,
    lsn INTEGER NOT NULL,
    seg_no INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    job_id INTEGER NOT NULL,
    source_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id),
    UNIQUE(volume_id, lsn)
);

-- 窗外拒止廊：只留页号与序号，不存旧页原始字节（甲路径：无状态丢弃）。
CREATE TABLE IF NOT EXISTS window_reject_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    volume_id INTEGER NOT NULL,
    page_index INTEGER NOT NULL,
    lsn INTEGER,
    reason TEXT NOT NULL,
    job_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id)
);

-- 窗外拒止计数：单调递增，窗内正式段被拒止时也不回落。
CREATE TABLE IF NOT EXISTS replay_window_stats (
    volume_id INTEGER PRIMARY KEY,
    reject_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(volume_id) REFERENCES segment_volumes(id)
);
"""
