import os
import re
import json
import time
import shutil
import sqlite3
import tarfile
import asyncio
import secrets
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

router = APIRouter()

DB_PATH = "/app/data/ops.db"
RUSTDESK_DB_PATH = "/app/rustdesk.sqlite3"
LC_MEDIA_DIR = "/app/data/lc_media"
WA_MEDIA_DIR = "/app/data/wa_media"
BACKUP_DIR = "/app/data/backups"
BACKUP_REQ_DIR = "/app/data/backups/.requests"
BACKUP_TMP_DIR = "/app/data/backups/.tmp"


class BackupJobPayload(BaseModel):
    name: str
    enabled: bool = True
    schedule_type: str = "daily"  # manual | daily | weekly | interval
    schedule_time: str = "03:00"  # HH:MM (Europe/London)
    schedule_day: int = 6         # 0=Mon .. 6=Sun (for weekly)
    interval_hours: int = 24      # 1..168 (for interval)
    include_full_server: bool = True
    include_ops_db: bool = True
    include_rustdesk_db: bool = True
    include_lc_media: bool = True
    include_wa_media: bool = True
    include_assets: bool = True
    retention_count: int = 7


def _last_sunday(year: int, month: int) -> int:
    d = datetime(year, month, 31, tzinfo=timezone.utc)
    return 31 - ((d.weekday() + 1) % 7)


def _get_uk_now() -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("Europe/London"))
        except Exception:
            pass
    now_utc = datetime.now(timezone.utc)
    bst_start = datetime(now_utc.year, 3, _last_sunday(now_utc.year, 3), 1, 0, tzinfo=timezone.utc)
    bst_end = datetime(now_utc.year, 10, _last_sunday(now_utc.year, 10), 1, 0, tzinfo=timezone.utc)
    return now_utc + timedelta(hours=1) if (bst_start <= now_utc < bst_end) else now_utc


def _parse_hhmm(val: str, default_min: int = 180) -> int:
    try:
        parts = str(val or "").strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        pass
    return default_min


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "backup").strip()).strip("_").lower()
    return (s or "backup")[:36]


def _require_backup_role(sess: Dict[str, Any]):
    if sess.get("role") not in ("full", "mid"):
        raise HTTPException(status_code=403, detail="Backup Manager requires Full or Mid admin permissions.")


def _hot_backup_sqlite(src_path: str, dst_path: str, read_only: bool = False):
    if read_only:
        try:
            src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True, timeout=10.0)
            dst = sqlite3.connect(dst_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            return
        except Exception:
            shutil.copy2(src_path, dst_path)
            return

    src = sqlite3.connect(src_path, timeout=15.0)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _build_in_container_backup_sync(job: Dict[str, Any]) -> Dict[str, Any]:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.makedirs(BACKUP_TMP_DIR, exist_ok=True)

    t0 = time.monotonic()
    uk_now = _get_uk_now()
    stamp = uk_now.strftime("%Y%m%d_%H%M%S")
    slug = _slugify(job["name"])
    filename = f"{slug}_{stamp}_{secrets.token_hex(3)}.tar.gz"
    archive_path = os.path.join(BACKUP_DIR, filename)
    stage_dir = os.path.join(BACKUP_TMP_DIR, f"stage_{stamp}_{secrets.token_hex(4)}")
    os.makedirs(stage_dir, exist_ok=True)

    included: List[str] = []
    try:
        if job.get("include_ops_db") and os.path.isfile(DB_PATH):
            _hot_backup_sqlite(DB_PATH, os.path.join(stage_dir, "ops.db"), read_only=False)
            included.append("ops.db")

        if job.get("include_rustdesk_db") and os.path.isfile(RUSTDESK_DB_PATH):
            _hot_backup_sqlite(RUSTDESK_DB_PATH, os.path.join(stage_dir, "rustdesk.sqlite3"), read_only=True)
            included.append("rustdesk.sqlite3")

        if job.get("include_lc_media") and os.path.isdir(LC_MEDIA_DIR):
            shutil.copytree(LC_MEDIA_DIR, os.path.join(stage_dir, "lc_media"), dirs_exist_ok=True)
            included.append("lc_media")

        if job.get("include_wa_media") and os.path.isdir(WA_MEDIA_DIR):
            shutil.copytree(WA_MEDIA_DIR, os.path.join(stage_dir, "wa_media"), dirs_exist_ok=True)
            included.append("wa_media")

        if job.get("include_assets"):
            assets_dir = os.path.join(stage_dir, "assets")
            found_assets = 0
            for fname in ("LogoIcon.png", "livechat-notify.mp3", "livechat-notify.wav", "livechat-notify.ogg", "livechat-notify.m4a"):
                fpath = os.path.join("/app/data", fname)
                if os.path.isfile(fpath):
                    os.makedirs(assets_dir, exist_ok=True)
                    shutil.copy2(fpath, os.path.join(assets_dir, fname))
                    found_assets += 1
            if found_assets:
                included.append(f"assets ({found_assets})")

        if not included:
            raise RuntimeError("No selected backup targets were found on disk.")

        with tarfile.open(archive_path, "w:gz") as tar:
            for item in os.listdir(stage_dir):
                tar.add(os.path.join(stage_dir, item), arcname=item)

        size_bytes = os.path.getsize(archive_path)
        duration_ms = int((time.monotonic() - t0) * 1000)
        return {
            "filename": filename,
            "size_bytes": size_bytes,
            "duration_ms": duration_ms,
            "items_summary": ", ".join(included),
        }
    except Exception:
        if os.path.isfile(archive_path):
            try:
                os.remove(archive_path)
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


async def _run_host_full_backup(job: Dict[str, Any]) -> Dict[str, Any]:
    os.makedirs(BACKUP_REQ_DIR, exist_ok=True)
    req_id = f"bkp_{int(time.time())}_{secrets.token_hex(4)}"
    req_tmp = os.path.join(BACKUP_REQ_DIR, f".{req_id}.tmp")
    req_path = os.path.join(BACKUP_REQ_DIR, f"{req_id}.req")
    ack_path = os.path.join(BACKUP_REQ_DIR, f"{req_id}.ack")
    res_path = os.path.join(BACKUP_REQ_DIR, f"{req_id}.res")

    with open(req_tmp, "w", encoding="utf-8") as f:
        json.dump(job, f)
    os.replace(req_tmp, req_path)

    # Wait up to 8s for host systemd runner to acknowledge pickup
    acked = False
    for _ in range(16):
        if os.path.isfile(ack_path) or os.path.isfile(res_path):
            acked = True
            break
        await asyncio.sleep(0.5)

    if not acked:
        for p in (req_path, ack_path, res_path):
            if os.path.isfile(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
        raise RuntimeError(
            "Host backup runner did not respond. Verify 'systemctl status monster-backup-runner.path' on the server."
        )

    # Wait up to 300s for archive completion
    for _ in range(600):
        if os.path.isfile(res_path):
            with open(res_path, "r", encoding="utf-8") as f:
                result = json.load(f)
            for p in (ack_path, res_path):
                if os.path.isfile(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            if result.get("status") != "success":
                raise RuntimeError(result.get("error") or "Host backup runner failed.")
            return result
        await asyncio.sleep(0.5)

    raise RuntimeError("Full server backup timed out after 5 minutes.")


def register_backups(app, get_db, require_session):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.makedirs(BACKUP_REQ_DIR, exist_ok=True)
    backup_lock = asyncio.Lock()
    scheduler_task: Optional[asyncio.Task] = None

    def _ensure_tables():
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS backup_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    schedule_type TEXT DEFAULT 'daily',
                    schedule_time TEXT DEFAULT '03:00',
                    schedule_day INTEGER DEFAULT 6,
                    interval_hours INTEGER DEFAULT 24,
                    include_full_server INTEGER DEFAULT 1,
                    include_ops_db INTEGER DEFAULT 1,
                    include_rustdesk_db INTEGER DEFAULT 1,
                    include_lc_media INTEGER DEFAULT 1,
                    include_wa_media INTEGER DEFAULT 1,
                    include_assets INTEGER DEFAULT 1,
                    retention_count INTEGER DEFAULT 7,
                    last_run_ts INTEGER DEFAULT 0,
                    last_status TEXT DEFAULT '',
                    last_error TEXT DEFAULT '',
                    last_file TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                )
            """)
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(backup_jobs)").fetchall()}
            if "include_full_server" not in cols:
                conn.execute("ALTER TABLE backup_jobs ADD COLUMN include_full_server INTEGER DEFAULT 1")
                conn.execute("UPDATE backup_jobs SET include_full_server=1, include_lc_media=1, include_wa_media=1")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS backup_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER,
                    job_name TEXT NOT NULL,
                    trigger_type TEXT DEFAULT 'manual',
                    triggered_by TEXT DEFAULT 'system',
                    status TEXT NOT NULL,
                    filename TEXT DEFAULT '',
                    size_bytes INTEGER DEFAULT 0,
                    duration_ms INTEGER DEFAULT 0,
                    items_summary TEXT DEFAULT '',
                    error_text TEXT DEFAULT '',
                    created_at INTEGER NOT NULL
                )
            """)
            cnt = conn.execute("SELECT COUNT(*) AS c FROM backup_jobs").fetchone()["c"]
            if cnt == 0:
                conn.execute(
                    """INSERT INTO backup_jobs
                       (name, enabled, schedule_type, schedule_time, schedule_day, interval_hours,
                        include_full_server, include_ops_db, include_rustdesk_db, include_lc_media,
                        include_wa_media, include_assets, retention_count, created_at)
                       VALUES ('Daily Full Server Disaster Recovery', 1, 'daily', '03:00', 6, 24, 1, 1, 1, 1, 1, 1, 7, ?)""",
                    (int(time.time()),)
                )
            conn.commit()
        finally:
            conn.close()

    _ensure_tables()

    def _prune_job_retention(conn, job_id: int, retention_count: int):
        keep = max(1, int(retention_count or 7))
        rows = conn.execute(
            """SELECT id, filename FROM backup_runs
               WHERE job_id=? AND status='success' AND filename != ''
               ORDER BY created_at DESC, id DESC""",
            (job_id,)
        ).fetchall()
        for old in rows[keep:]:
            fname = os.path.basename(old["filename"] or "")
            if fname:
                fpath = os.path.join(BACKUP_DIR, fname)
                if os.path.isfile(fpath):
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
            conn.execute("UPDATE backup_runs SET filename='' WHERE id=?", (old["id"],))

    async def _execute_job(job_id: int, trigger_type: str, triggered_by: str) -> Dict[str, Any]:
        async with backup_lock:
            conn = get_db()
            try:
                row = conn.execute("SELECT * FROM backup_jobs WHERE id=?", (job_id,)).fetchone()
                if not row:
                    raise HTTPException(status_code=404, detail="Backup job not found")
                job = dict(row)
            finally:
                conn.close()

            now_ts = int(time.time())
            try:
                if job.get("include_full_server"):
                    res = await _run_host_full_backup(job)
                else:
                    res = await asyncio.to_thread(_build_in_container_backup_sync, job)

                conn = get_db()
                try:
                    conn.execute(
                        """INSERT INTO backup_runs
                           (job_id, job_name, trigger_type, triggered_by, status, filename, size_bytes, duration_ms, items_summary, error_text, created_at)
                           VALUES (?, ?, ?, ?, 'success', ?, ?, ?, ?, '', ?)""",
                        (
                            job_id, job["name"], trigger_type, triggered_by,
                            res["filename"], res["size_bytes"], res["duration_ms"], res["items_summary"], now_ts
                        )
                    )
                    conn.execute(
                        "UPDATE backup_jobs SET last_run_ts=?, last_status='success', last_error='', last_file=? WHERE id=?",
                        (now_ts, res["filename"], job_id)
                    )
                    _prune_job_retention(conn, job_id, job.get("retention_count", 7))
                    conn.commit()
                finally:
                    conn.close()
                return {"status": "success", **res}
            except Exception as e:
                err_msg = str(e)[:400]
                conn = get_db()
                try:
                    conn.execute(
                        """INSERT INTO backup_runs
                           (job_id, job_name, trigger_type, triggered_by, status, filename, size_bytes, duration_ms, items_summary, error_text, created_at)
                           VALUES (?, ?, ?, ?, 'failed', '', 0, 0, '', ?, ?)""",
                        (job_id, job["name"], trigger_type, triggered_by, err_msg, now_ts)
                    )
                    conn.execute(
                        "UPDATE backup_jobs SET last_run_ts=?, last_status='failed', last_error=? WHERE id=?",
                        (now_ts, err_msg, job_id)
                    )
                    conn.commit()
                finally:
                    conn.close()
                raise HTTPException(status_code=500, detail=f"Backup failed: {err_msg}")

    def _is_job_due(job: Dict[str, Any], uk_now: datetime, now_ts: int) -> bool:
        if not job.get("enabled"):
            return False
        stype = (job.get("schedule_type") or "manual").lower()
        if stype == "manual":
            return False

        last_ts = int(job.get("last_run_ts") or 0)
        if stype == "interval":
            hours = max(1, int(job.get("interval_hours") or 24))
            return (now_ts - last_ts) >= (hours * 3600)

        sched_min = _parse_hhmm(job.get("schedule_time") or "03:00", 180)
        cur_min = uk_now.hour * 60 + uk_now.minute
        if not (sched_min <= cur_min < sched_min + 15):
            return False

        if stype == "weekly" and uk_now.weekday() != int(job.get("schedule_day") or 6):
            return False

        if last_ts > 0:
            try:
                last_dt = datetime.fromtimestamp(last_ts, tz=uk_now.tzinfo or timezone.utc)
                if last_dt.date() == uk_now.date():
                    return False
            except Exception:
                if (now_ts - last_ts) < 3600:
                    return False
        return True

    async def _scheduler_loop():
        await asyncio.sleep(10)
        while True:
            try:
                uk_now = _get_uk_now()
                now_ts = int(time.time())
                conn = get_db()
                try:
                    jobs = [dict(r) for r in conn.execute("SELECT * FROM backup_jobs WHERE enabled=1").fetchall()]
                finally:
                    conn.close()

                for job in jobs:
                    if _is_job_due(job, uk_now, now_ts):
                        try:
                            await _execute_job(job["id"], "scheduled", "scheduler")
                        except Exception as e:
                            print(f"[backup-scheduler] Job {job['id']} failed: {e}")
            except Exception as e:
                print(f"[backup-scheduler] Loop error: {e}")
            await asyncio.sleep(30)

    @app.on_event("startup")
    async def _start_backup_scheduler():
        nonlocal scheduler_task
        if scheduler_task is None or scheduler_task.done():
            scheduler_task = asyncio.create_task(_scheduler_loop())

    @app.on_event("shutdown")
    async def _stop_backup_scheduler():
        if scheduler_task is not None and not scheduler_task.done():
            scheduler_task.cancel()

    @router.get("/api/backups/overview")
    async def get_backups_overview(sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        conn = get_db()
        try:
            jobs = [dict(r) for r in conn.execute("SELECT * FROM backup_jobs ORDER BY id ASC").fetchall()]
            runs = [dict(r) for r in conn.execute("SELECT * FROM backup_runs ORDER BY created_at DESC, id DESC LIMIT 50").fetchall()]
        finally:
            conn.close()

        disk_files = {}
        total_bytes = 0
        if os.path.isdir(BACKUP_DIR):
            for fname in os.listdir(BACKUP_DIR):
                if not fname.endswith(".tar.gz"):
                    continue
                fpath = os.path.join(BACKUP_DIR, fname)
                if os.path.isfile(fpath):
                    sz = os.path.getsize(fpath)
                    disk_files[fname] = sz
                    total_bytes += sz

        for r in runs:
            fname = os.path.basename(r.get("filename") or "")
            r["file_exists"] = bool(fname and fname in disk_files)

        uk_now = _get_uk_now()
        return {
            "server_time_uk": uk_now.strftime("%a %d %b %H:%M UK"),
            "archive_count": len(disk_files),
            "total_size_bytes": total_bytes,
            "jobs": jobs,
            "runs": runs,
        }

    @router.post("/api/backups/jobs")
    async def create_backup_job(req: BackupJobPayload, sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        name = (req.name or "").strip()[:120]
        if not name:
            raise HTTPException(status_code=400, detail="Routine name is required.")
        if not any([req.include_full_server, req.include_ops_db, req.include_rustdesk_db, req.include_lc_media, req.include_wa_media, req.include_assets]):
            raise HTTPException(status_code=400, detail="Select at least one backup target.")
        stype = req.schedule_type if req.schedule_type in ("manual", "daily", "weekly", "interval") else "daily"
        stime = req.schedule_time.strip() if len(req.schedule_time.strip()) == 5 else "03:00"
        sday = max(0, min(6, int(req.schedule_day)))
        ihours = max(1, min(168, int(req.interval_hours or 24)))
        ret = max(1, min(90, int(req.retention_count or 7)))

        conn = get_db()
        try:
            cur = conn.execute(
                """INSERT INTO backup_jobs
                   (name, enabled, schedule_type, schedule_time, schedule_day, interval_hours,
                    include_full_server, include_ops_db, include_rustdesk_db, include_lc_media,
                    include_wa_media, include_assets, retention_count, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    name, 1 if req.enabled else 0, stype, stime, sday, ihours,
                    1 if req.include_full_server else 0,
                    1 if req.include_ops_db else 0,
                    1 if req.include_rustdesk_db else 0,
                    1 if req.include_lc_media else 0,
                    1 if req.include_wa_media else 0,
                    1 if req.include_assets else 0,
                    ret, int(time.time())
                )
            )
            conn.commit()
            return {"status": "created", "id": cur.lastrowid}
        finally:
            conn.close()

    @router.put("/api/backups/jobs/{job_id}")
    async def update_backup_job(job_id: int, req: BackupJobPayload, sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        name = (req.name or "").strip()[:120]
        if not name:
            raise HTTPException(status_code=400, detail="Routine name is required.")
        if not any([req.include_full_server, req.include_ops_db, req.include_rustdesk_db, req.include_lc_media, req.include_wa_media, req.include_assets]):
            raise HTTPException(status_code=400, detail="Select at least one backup target.")
        stype = req.schedule_type if req.schedule_type in ("manual", "daily", "weekly", "interval") else "daily"
        stime = req.schedule_time.strip() if len(req.schedule_time.strip()) == 5 else "03:00"
        sday = max(0, min(6, int(req.schedule_day)))
        ihours = max(1, min(168, int(req.interval_hours or 24)))
        ret = max(1, min(90, int(req.retention_count or 7)))

        conn = get_db()
        try:
            cur = conn.execute(
                """UPDATE backup_jobs
                   SET name=?, enabled=?, schedule_type=?, schedule_time=?, schedule_day=?, interval_hours=?,
                       include_full_server=?, include_ops_db=?, include_rustdesk_db=?, include_lc_media=?,
                       include_wa_media=?, include_assets=?, retention_count=?
                   WHERE id=?""",
                (
                    name, 1 if req.enabled else 0, stype, stime, sday, ihours,
                    1 if req.include_full_server else 0,
                    1 if req.include_ops_db else 0,
                    1 if req.include_rustdesk_db else 0,
                    1 if req.include_lc_media else 0,
                    1 if req.include_wa_media else 0,
                    1 if req.include_assets else 0,
                    ret, job_id
                )
            )
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Backup job not found")
            conn.commit()
            return {"status": "updated"}
        finally:
            conn.close()

    @router.delete("/api/backups/jobs/{job_id}")
    async def delete_backup_job(job_id: int, sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        conn = get_db()
        try:
            conn.execute("DELETE FROM backup_jobs WHERE id=?", (job_id,))
            conn.commit()
        finally:
            conn.close()
        return {"status": "deleted"}

    @router.post("/api/backups/jobs/{job_id}/run")
    async def run_backup_job_now(job_id: int, sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        return await _execute_job(job_id, "manual", sess["username"])

    @router.get("/api/backups/files/{filename}")
    async def download_backup_archive(filename: str, sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        safe = os.path.basename(filename)
        if not safe.endswith(".tar.gz"):
            raise HTTPException(status_code=400, detail="Invalid archive name")
        fpath = os.path.join(BACKUP_DIR, safe)
        if not os.path.isfile(fpath):
            raise HTTPException(status_code=404, detail="Backup archive not found on disk")
        return FileResponse(fpath, media_type="application/gzip", filename=safe)

    @router.delete("/api/backups/runs/{run_id}")
    async def delete_backup_run(run_id: int, sess: Dict = Depends(require_session)):
        _require_backup_role(sess)
        conn = get_db()
        try:
            row = conn.execute("SELECT filename FROM backup_runs WHERE id=?", (run_id,)).fetchone()
            if row and row["filename"]:
                safe = os.path.basename(row["filename"])
                fpath = os.path.join(BACKUP_DIR, safe)
                if os.path.isfile(fpath):
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
            conn.execute("DELETE FROM backup_runs WHERE id=?", (run_id,))
            conn.commit()
        finally:
            conn.close()
        return {"status": "deleted"}

    app.include_router(router)
