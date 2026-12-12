"""投喂作业：扫页、窗外拒止、窗内入卷、隔离记账。

页头序号越窗的处置口径（单选，落地为甲）：

- 甲 · 无状态丢弃：页头序号跌出当前解码有效窗的过期页流当场丢弃；
  窗内正式段卷维持原貌，零增零改；隔离廊不保存旧页载荷，只留页号、
  序号与拒止原因；窗外拒止计数单调递增。
- 乙 · 越窗争议版本留档：**未采用**。本实验台禁绝甲乙并用。

窗内新页按序号单调推进写入正式行账；窗内已入卷的重复序号同样拒覆。
窗外旧页即便晚到也无法再盖掉窗内新账。
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

from walseg.journal.window import (
    ALREADY_APPLIED,
    IN_WINDOW,
    WindowState,
    classify_page,
)
from walseg.store.repos import (
    IngestRepo,
    JournalRepo,
    QuarantineRepo,
    ReplayCommitRepo,
    SegmentRepo,
    VolumeRepo,
    WindowRejectRepo,
)
from walseg.store.sqlite_store import SqliteStore
from walseg.wal.page_codec import summarize_records
from walseg.wal.segment_scan import scan_segment_bytes


@dataclass(slots=True)
class IngestOutcome:
    job_key: str
    good_pages: int
    bad_pages: int
    state: str
    window_accepted: int = 0
    window_rejected: int = 0
    already_applied: int = 0
    reject_total: int = 0
    formal_pages_unchanged: bool = True
    commit_lsns: list[int] = field(default_factory=list)


class IngestPipeline:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store
        self.jobs = IngestRepo(store)
        self.volumes = VolumeRepo(store)
        self.segments = SegmentRepo(store)
        self.journal = JournalRepo(store)
        self.quarantine = QuarantineRepo(store)
        self.commits = ReplayCommitRepo(store)
        self.rejects = WindowRejectRepo(store)

    def _window(self, volume_id: int) -> WindowState:
        lo, hi, n = self.commits.bounds(volume_id)
        stat = self.rejects.stat(volume_id)
        return WindowState(floor_lsn=lo if n else 0, head_lsn=hi, reject_count=stat["reject_count"])

    def run(
        self,
        operator_id: int,
        vol_key: str,
        source_name: str,
        raw: bytes,
        strict_crc: bool = True,
    ) -> IngestOutcome:
        volume = self.volumes.by_key(vol_key)
        if volume is None:
            raise ValueError("段卷不存在")
        volume_id = int(volume["id"])
        job_key = f"ing-{secrets.token_hex(6)}"

        # 页级编解码先离线完成，避免把解码耗时包进写事务。
        rows = scan_segment_bytes(raw, strict_crc=strict_crc)

        with self.store.transaction() as tx:
            jobs = IngestRepo(tx)
            commits = ReplayCommitRepo(tx)
            rejects = WindowRejectRepo(tx)
            volumes = VolumeRepo(tx)
            segments = SegmentRepo(tx)
            journal = JournalRepo(tx)
            quarantine = QuarantineRepo(tx)

            # 写事务内重读窗界，串行化争用下同窗行的判定以持锁后视图为准。
            lo, hi, n = commits.bounds(volume_id)
            state = WindowState(floor_lsn=lo if n else 0, head_lsn=hi, reject_count=rejects.stat(volume_id)["reject_count"])

            job_id = jobs.create_job(job_key, operator_id, volume_id, source_name)
            good = 0
            bad = 0
            accepted = 0
            rejected = 0
            dup = 0
            max_epoch = 0
            max_lsn = 0
            commit_lsns: list[int] = []
            accepted_page_types: list[tuple[int, int, int]] = []  # (page_index, epoch, lsn)

            for row in rows:
                if not (row.ok and row.page is not None):
                    bad += 1
                    code = row.code or "UNKNOWN"
                    jobs.add_page_row(job_id, row.index, None, "reject", code, [])
                    chunk = raw[row.offset : row.offset + 512] if row.offset + 512 <= len(raw) else b""
                    quarantine.add(volume_id, row.index, code, chunk.hex())
                    continue

                good += 1
                header = row.page.header
                max_epoch = max(max_epoch, header.epoch)
                max_lsn = max(max_lsn, header.lsn)
                verdict = classify_page(state, row.index, header.lsn)
                preview = summarize_records(row.page.records)

                if verdict.verdict != IN_WINDOW:
                    # 甲：过期/重复页当场无状态丢弃，不落旧页载荷。
                    rejected += 1
                    if verdict.verdict == ALREADY_APPLIED:
                        dup += 1
                    jobs.add_page_row(job_id, row.index, header.lsn, "reject", verdict.verdict, preview)
                    rejects.add(volume_id, row.index, header.lsn, verdict.verdict, job_id)
                    continue

                if commits.already_applied(volume_id, header.lsn):
                    dup += 1
                    rejected += 1
                    jobs.add_page_row(job_id, row.index, header.lsn, "reject", ALREADY_APPLIED, preview)
                    rejects.add(volume_id, row.index, header.lsn, ALREADY_APPLIED, job_id)
                    continue

                commits.commit(volume_id, header.lsn, 0, header.epoch, job_id, source_name)
                accepted += 1
                commit_lsns.append(header.lsn)
                accepted_page_types.append((row.index, header.epoch, header.lsn))
                jobs.add_page_row(job_id, row.index, header.lsn, "accept", None, preview)
                state.head_lsn = max(state.head_lsn, header.lsn)

            if rejected:
                rejects.bump_stat(volume_id, rejected)

            if accepted:
                formal_status = "formal" if (bad == 0 and rejected == 0) else "mixed"
                segments.upsert_segment(
                    volume_id,
                    seg_no=max_epoch or 1,
                    epoch=max_epoch or 1,
                    path_label=source_name,
                    byte_size=len(raw),
                    page_count=good + bad,
                    formal_status=formal_status,
                )
            # 纯越窗旧页的作业不得新建/改写段文件行：窗内正式段卷维持原貌。
            volumes.bump_used_pages(volume_id, accepted)

            total_rejects = rejects.stat(volume_id)["reject_count"]
            outcome_state = "done"
            if bad or rejected:
                outcome_state = "done_with_rejects"
            jobs.finish_job(job_id, outcome_state, good, bad)
            journal.append(
                volume_id,
                max_epoch or 1,
                max_lsn,
                "ingest",
                f"{source_name}:{accepted}/{good + bad} win+{accepted} rej+{rejected}",
            )

        return IngestOutcome(
            job_key=job_key,
            good_pages=good,
            bad_pages=bad,
            state=outcome_state,
            window_accepted=accepted,
            window_rejected=rejected,
            already_applied=dup,
            reject_total=total_rejects,
            formal_pages_unchanged=(accepted == 0),
            commit_lsns=commit_lsns,
        )
