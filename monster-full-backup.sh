#!/usr/bin/env python3
import os
import re
import sys
import json
import time
import shutil
import sqlite3
import tarfile
import secrets
import socket
import argparse
from datetime import datetime, timezone, timedelta

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

OPS_DIR = "/opt/monster-ops"
DATA_DIR = "/opt/monster-ops/data"
BACKUP_DIR = "/opt/monster-ops/data/backups"
REQ_DIR = "/opt/monster-ops/data/backups/.requests"
TMP_DIR = "/opt/monster-ops/data/backups/.tmp_host"
RUSTDESK_DIR = "/var/lib/rustdesk-server"
WAHA_DIR = "/opt/monster-ops/waha_sessions"
WWW_HELP_DIR = "/var/www/rustdesk-help"
CONTAINER_UID = 10001
CONTAINER_GID = 10001


def uk_now() -> datetime:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("Europe/London"))
        except Exception:
            pass
    return datetime.now(timezone.utc)


def slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "full_server").strip()).strip("_").lower()
    return (s or "full_server")[:36]


def hot_backup_sqlite(src_path: str, dst_path: str):
    src = sqlite3.connect(src_path, timeout=20.0)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def add_dir_filtered(tar: tarfile.TarFile, src_dir: str, arc_prefix: str, exclude_names=()):
    if not os.path.isdir(src_dir):
        return False
    excl = set(exclude_names)
    for root, dirs, files in os.walk(src_dir, followlinks=False):
        dirs[:] = [d for d in dirs if d not in excl]
        rel_root = os.path.relpath(root, src_dir)
        arc_root = arc_prefix if rel_root == "." else os.path.join(arc_prefix, rel_root)
        if rel_root != ".":
            tar.add(root, arcname=arc_root, recursive=False)
        for f in files:
            if f in excl:
                continue
            full_path = os.path.join(root, f)
            tar.add(full_path, arcname=os.path.join(arc_root, f), recursive=False)
    return True


def run_backup(job: dict) -> dict:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.makedirs(TMP_DIR, exist_ok=True)

    t0 = time.monotonic()
    now_dt = uk_now()
    stamp = now_dt.strftime("%Y%m%d_%H%M%S")
    slug = slugify(job.get("name", "full_server"))
    filename = f"{slug}_{stamp}_{secrets.token_hex(3)}.tar.gz"
    archive_path = os.path.join(BACKUP_DIR, filename)
    stage_dir = os.path.join(TMP_DIR, f"stage_{stamp}_{secrets.token_hex(4)}")
    os.makedirs(stage_dir, exist_ok=True)

    full = bool(job.get("include_full_server", True))
    inc_ops = bool(job.get("include_ops_db", True)) or full
    inc_rd = bool(job.get("include_rustdesk_db", True)) or full
    inc_assets = bool(job.get("include_assets", True)) or full
    inc_lc = bool(job.get("include_lc_media", False)) or full
    inc_wa = bool(job.get("include_wa_media", False)) or full

    included = []
    try:
        with tarfile.open(archive_path, "w:gz") as tar:
            # 1. Monster Ops SQLite DB (hot online backup)
            ops_db = os.path.join(DATA_DIR, "ops.db")
            if inc_ops and os.path.isfile(ops_db):
                staged_ops = os.path.join(stage_dir, "ops.db")
                hot_backup_sqlite(ops_db, staged_ops)
                tar.add(staged_ops, arcname="data/ops.db")
                included.append("ops.db")

            # 2. RustDesk DB + Server Keys (id_ed25519 / id_ed25519.pub)
            if inc_rd and os.path.isdir(RUSTDESK_DIR):
                rd_db = os.path.join(RUSTDESK_DIR, "db.sqlite3")
                if os.path.isfile(rd_db):
                    staged_rd = os.path.join(stage_dir, "db.sqlite3")
                    hot_backup_sqlite(rd_db, staged_rd)
                    tar.add(staged_rd, arcname="rustdesk/db.sqlite3")
                for item in os.listdir(RUSTDESK_DIR):
                    if item in ("db.sqlite3", "db.sqlite3-wal", "db.sqlite3-shm"):
                        continue
                    full_p = os.path.join(RUSTDESK_DIR, item)
                    if os.path.isfile(full_p) or os.path.islink(full_p):
                        tar.add(full_p, arcname=f"rustdesk/{item}", recursive=False)
                included.append("RustDesk DB & Keys")

            # 3. Assets (LogoIcon & notification sounds)
            if inc_assets and os.path.isdir(os.path.join(DATA_DIR, "branding")):
                add_dir_filtered(tar, os.path.join(DATA_DIR, "branding"), "data/branding")
                included.append("branding")

            if inc_assets:
                found = 0
                for fname in ("LogoIcon.png", "livechat-notify.mp3", "livechat-notify.wav", "livechat-notify.ogg", "livechat-notify.m4a"):
                    fpath = os.path.join(DATA_DIR, fname)
                    if os.path.isfile(fpath):
                        tar.add(fpath, arcname=f"data/{fname}")
                        found += 1
                if found:
                    included.append(f"assets ({found})")

            # 4. Live Chat & WhatsApp Media
            if inc_lc and os.path.isdir(os.path.join(DATA_DIR, "lc_media")):
                add_dir_filtered(tar, os.path.join(DATA_DIR, "lc_media"), "data/lc_media")
                included.append("lc_media")

            if inc_wa and os.path.isdir(os.path.join(DATA_DIR, "wa_media")):
                add_dir_filtered(tar, os.path.join(DATA_DIR, "wa_media"), "data/wa_media")
                included.append("wa_media")

            # 5. Full Server Components
            if full:
                # Application code & Docker configs
                if os.path.isdir(OPS_DIR):
                    add_dir_filtered(
                        tar, OPS_DIR, "ops_app",
                        exclude_names=("data", "waha_sessions", "__pycache__", ".git")
                    )
                    included.append("Monster Ops Code")

                # WAHA WhatsApp sessions
                if os.path.isdir(WAHA_DIR):
                    add_dir_filtered(tar, WAHA_DIR, "waha_sessions")
                    included.append("WAHA Sessions")

                # Nginx configs
                nginx_added = False
                for sub in ("sites-available", "sites-enabled", "conf.d"):
                    p = os.path.join("/etc/nginx", sub)
                    if os.path.isdir(p):
                        add_dir_filtered(tar, p, f"nginx/{sub}")
                        nginx_added = True
                if nginx_added:
                    included.append("Nginx")

                # Let's Encrypt SSL certificates
                if os.path.isdir("/etc/letsencrypt"):
                    add_dir_filtered(tar, "/etc/letsencrypt", "letsencrypt")
                    included.append("SSL Certs")

                # Hosted installers/APKs (/var/www/rustdesk-help)
                if os.path.isdir(WWW_HELP_DIR):
                    add_dir_filtered(tar, WWW_HELP_DIR, "www_help")
                    included.append("Hosted Downloads")

                # Custom systemd services (RustDesk + backup watcher)
                sys_dir = "/etc/systemd/system"
                if os.path.isdir(sys_dir):
                    for fname in os.listdir(sys_dir):
                        if any(fname.startswith(p) for p in ("rustdesk", "hbbs", "hbbr", "monster-backup")):
                            fpath = os.path.join(sys_dir, fname)
                            if os.path.isfile(fpath):
                                tar.add(fpath, arcname=f"systemd/{fname}", recursive=False)
                    included.append("Systemd Units")

            # Write manifest.json inside archive
            manifest = {
                "format": "monster-ops-full-v1" if full else "monster-ops-data-v1",
                "created_at": now_dt.isoformat(),
                "hostname": socket.gethostname(),
                "job_name": job.get("name", "Manual Full Backup"),
                "included": included,
            }
            manifest_path = os.path.join(stage_dir, "manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, indent=2)
            tar.add(manifest_path, arcname="manifest.json")

        os.chown(archive_path, CONTAINER_UID, CONTAINER_GID)
        os.chmod(archive_path, 0o640)
        size_bytes = os.path.getsize(archive_path)
        duration_ms = int((time.monotonic() - t0) * 1000)
        return {
            "status": "success",
            "filename": filename,
            "size_bytes": size_bytes,
            "duration_ms": duration_ms,
            "items_summary": ", ".join(included),
        }
    except Exception as e:
        if os.path.isfile(archive_path):
            try:
                os.remove(archive_path)
            except OSError:
                pass
        return {"status": "failed", "error": str(e)}
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def process_queue():
    os.makedirs(REQ_DIR, exist_ok=True)
    for fname in sorted(os.listdir(REQ_DIR)):
        if not fname.endswith(".req"):
            continue
        req_path = os.path.join(REQ_DIR, fname)
        req_id = fname[:-4]
        ack_path = os.path.join(REQ_DIR, f"{req_id}.ack")
        res_tmp = os.path.join(REQ_DIR, f".{req_id}.res.tmp")
        res_path = os.path.join(REQ_DIR, f"{req_id}.res")

        try:
            with open(req_path, "r", encoding="utf-8") as f:
                job = json.load(f)
        except Exception as e:
            job = None
            result = {"status": "failed", "error": f"Invalid request JSON: {e}"}

        # Acknowledge receipt immediately so UI knows host runner is active
        try:
            with open(ack_path, "w", encoding="utf-8") as af:
                af.write(str(int(time.time())))
            os.chown(ack_path, CONTAINER_UID, CONTAINER_GID)
        except Exception:
            pass

        try:
            os.remove(req_path)
        except OSError:
            pass

        if job is not None:
            result = run_backup(job)

        with open(res_tmp, "w", encoding="utf-8") as rf:
            json.dump(result, rf)
        os.chown(res_tmp, CONTAINER_UID, CONTAINER_GID)
        os.chmod(res_tmp, 0o640)
        os.replace(res_tmp, res_path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Monster IT Full Server Backup Runner")
    parser.add_argument("--process-queue", action="store_true", help="Process pending web UI backup requests")
    parser.add_argument("--manual", action="store_true", help="Run a full server backup immediately from CLI")
    args = parser.parse_args()

    if args.process_queue:
        process_queue()
    else:
        res = run_backup({"name": "Full_Server_CLI", "include_full_server": True})
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("status") == "success" else 1)
