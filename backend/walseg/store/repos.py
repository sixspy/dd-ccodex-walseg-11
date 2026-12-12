"""仓储读写。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from walseg.store.sqlite_store import SqliteStore


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class OperatorRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def by_login(self, login: str):
        return self.store.fetchone("SELECT * FROM operators WHERE login = ?", (login,))

    def insert(self, login: str, display_name: str, password_hash: str, role: str = "loader") -> int:
        self.store.execute(
            "INSERT INTO operators(login, display_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (login, display_name, password_hash, role, utc_now()),
        )
        row = self.store.fetchone("SELECT id FROM operators WHERE login = ?", (login,))
        return int(row["id"]) if row else 0


class SessionRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def save(self, token: str, operator_id: int, expires_at: str) -> None:
        self.store.execute(
            "INSERT OR REPLACE INTO sessions(token, operator_id, expires_at) VALUES (?,?,?)",
            (token, operator_id, expires_at),
        )

    def get(self, token: str):
        return self.store.fetchone("SELECT * FROM sessions WHERE token = ?", (token,))


class VolumeRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def list_volumes(self) -> list[dict[str, Any]]:
        rows = self.store.fetchall("SELECT * FROM segment_volumes ORDER BY vol_key")
        return [dict(row) for row in rows]

    def by_key(self, vol_key: str):
        return self.store.fetchone("SELECT * FROM segment_volumes WHERE vol_key = ?", (vol_key,))

    def bump_used_pages(self, volume_id: int, delta: int) -> None:
        self.store.execute(
            "UPDATE segment_volumes SET used_pages = used_pages + ? WHERE id = ?",
            (delta, volume_id),
        )


class SegmentRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def list_for_volume(self, volume_id: int) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM segment_files WHERE volume_id = ? ORDER BY seg_no",
            (volume_id,),
        )
        return [dict(row) for row in rows]

    def upsert_segment(
        self,
        volume_id: int,
        seg_no: int,
        epoch: int,
        path_label: str,
        byte_size: int,
        page_count: int,
        formal_status: str,
    ) -> None:
        self.store.execute(
            """
            INSERT INTO segment_files(volume_id, seg_no, epoch, path_label, byte_size, page_count, formal_status)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(volume_id, seg_no) DO UPDATE SET
                epoch=excluded.epoch,
                path_label=excluded.path_label,
                byte_size=excluded.byte_size,
                page_count=excluded.page_count,
                formal_status=excluded.formal_status
            """,
            (volume_id, seg_no, epoch, path_label, byte_size, page_count, formal_status),
        )


class IngestRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def create_job(self, job_key: str, operator_id: int, volume_id: int, source_name: str) -> int:
        self.store.execute(
            """
            INSERT INTO ingest_jobs(job_key, operator_id, volume_id, source_name, state, created_at)
            VALUES (?,?,?,?,'running',?)
            """,
            (job_key, operator_id, volume_id, source_name, utc_now()),
        )
        row = self.store.fetchone("SELECT id FROM ingest_jobs WHERE job_key = ?", (job_key,))
        return int(row["id"]) if row else 0

    def finish_job(self, job_id: int, state: str, good: int, bad: int) -> None:
        self.store.execute(
            """
            UPDATE ingest_jobs
            SET state = ?, good_pages = ?, bad_pages = ?, finished_at = ?
            WHERE id = ?
            """,
            (state, good, bad, utc_now(), job_id),
        )

    def add_page_row(
        self,
        job_id: int,
        page_index: int,
        lsn: int | None,
        verdict: str,
        error_code: str | None,
        preview: list[dict],
    ) -> None:
        self.store.execute(
            """
            INSERT INTO ingest_page_rows(job_id, page_index, lsn, verdict, error_code, preview_json)
            VALUES (?,?,?,?,?,?)
            """,
            (job_id, page_index, lsn, verdict, error_code, json.dumps(preview, ensure_ascii=False)),
        )

    def job_detail(self, job_key: str) -> dict[str, Any] | None:
        job = self.store.fetchone("SELECT * FROM ingest_jobs WHERE job_key = ?", (job_key,))
        if job is None:
            return None
        pages = self.store.fetchall(
            "SELECT * FROM ingest_page_rows WHERE job_id = ? ORDER BY page_index",
            (job["id"],),
        )
        payload = dict(job)
        payload["pages"] = [dict(row) for row in pages]
        return payload


class JournalRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def append(self, volume_id: int, seg_no: int, lsn: int, action: str, detail: str = "") -> None:
        self.store.execute(
            """
            INSERT INTO journal_entries(volume_id, seg_no, lsn, action, detail, created_at)
            VALUES (?,?,?,?,?,?)
            """,
            (volume_id, seg_no, lsn, action, detail, utc_now()),
        )

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM journal_entries ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in rows]


class QuarantineRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def add(self, volume_id: int, page_index: int, error_code: str, raw_hex: str) -> None:
        self.store.execute(
            """
            INSERT INTO quarantine_rows(volume_id, page_index, error_code, raw_hex, created_at)
            VALUES (?,?,?,?,?)
            """,
            (volume_id, page_index, error_code, raw_hex, utc_now()),
        )

    def list_for_volume(self, volume_id: int) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM quarantine_rows WHERE volume_id = ? ORDER BY id DESC",
            (volume_id,),
        )
        return [dict(row) for row in rows]


class ReplayCommitRepo:
    """窗内正式行账。

    窗上下界只从这里推导：floor 取已入卷最大序号之前仍被保留的检查点下沿，
    head 取已入卷最大序号。写入以 (volume_id, lsn) 唯一约束兜底。
    """

    def __init__(self, store) -> None:
        self.store = store

    def bounds(self, volume_id: int) -> tuple[int, int, int]:
        row = self.store.fetchone(
            "SELECT MIN(lsn) AS lo, MAX(lsn) AS hi, COUNT(*) AS n FROM replay_commits WHERE volume_id = ?",
            (volume_id,),
        )
        if row is None or not row["n"]:
            return 0, 0, 0
        return int(row["lo"]), int(row["hi"]), int(row["n"])

    def already_applied(self, volume_id: int, lsn: int) -> bool:
        row = self.store.fetchone(
            "SELECT 1 AS hit FROM replay_commits WHERE volume_id = ? AND lsn = ?",
            (volume_id, lsn),
        )
        return row is not None

    def commit(self, volume_id: int, lsn: int, seg_no: int, epoch: int, job_id: int, source_name: str) -> None:
        self.store.execute(
            """
            INSERT INTO replay_commits(volume_id, lsn, seg_no, epoch, job_id, source_name, created_at)
            VALUES (?,?,?,?,?,?,?)
            """,
            (volume_id, lsn, seg_no, epoch, job_id, source_name, utc_now()),
        )

    def list_for_volume(self, volume_id: int) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM replay_commits WHERE volume_id = ? ORDER BY lsn",
            (volume_id,),
        )
        return [dict(row) for row in rows]


class WindowRejectRepo:
    """窗外拒止廊：只记页号、序号与原因，不落旧页载荷。"""

    def __init__(self, store) -> None:
        self.store = store

    def add(self, volume_id: int, page_index: int, lsn: int | None, reason: str, job_id: int) -> None:
        self.store.execute(
            """
            INSERT INTO window_reject_rows(volume_id, page_index, lsn, reason, job_id, created_at)
            VALUES (?,?,?,?,?,?)
            """,
            (volume_id, page_index, lsn, reason, job_id, utc_now()),
        )

    def list_for_volume(self, volume_id: int) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM window_reject_rows WHERE volume_id = ? ORDER BY id DESC",
            (volume_id,),
        )
        return [dict(row) for row in rows]

    def bump_stat(self, volume_id: int, delta: int) -> None:
        self.store.execute(
            """
            INSERT INTO replay_window_stats(volume_id, reject_count, updated_at)
            VALUES (?,?,?)
            ON CONFLICT(volume_id) DO UPDATE SET
                reject_count = reject_count + excluded.reject_count,
                updated_at = excluded.updated_at
            """,
            (volume_id, delta, utc_now()),
        )

    def stat(self, volume_id: int) -> dict[str, Any]:
        row = self.store.fetchone(
            "SELECT reject_count, updated_at FROM replay_window_stats WHERE volume_id = ?",
            (volume_id,),
        )
        if row is None:
            return {"reject_count": 0, "updated_at": None}
        return {"reject_count": int(row["reject_count"]), "updated_at": row["updated_at"]}
