"""Saved moments: the only things EchoRewind Pro writes to disk, and only when the user asks.

SQLite database in the user's data folder with:
* integrity check at start-up, automatic quarantine and restore from backup if damaged,
* daily backups (last 5 kept),
* soft delete so a deletion can be undone,
* migration of version-1 "pinned notes",
* optional audio (only if the user chose "save audio with this moment"), stored as
  16-bit mono at 24 kHz, compressed.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import sys
import threading
import time
import zlib
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np

from . import dsp
from .textclean import normalize_for_search

log = logging.getLogger(__name__)

SCHEMA_VERSION = 2
AUDIO_RATE = 24000
MAX_TITLE = 200
MAX_TEXT = 200_000
MAX_AUDIO_SECONDS = 15 * 60


@dataclass
class Moment:
    id: int
    created_at: str                 # ISO 8601 UTC
    title: str
    transcript: str
    segments: list[dict] = field(default_factory=list)   # [{"start", "end", "text"}]
    language: str = ""
    duration: float = 0.0
    quality: str = ""
    has_audio: bool = False

    @property
    def created_local(self) -> datetime:
        try:
            return datetime.fromisoformat(self.created_at).astimezone()
        except ValueError:
            return datetime.now().astimezone()


class StoreError(RuntimeError):
    pass


class MomentStore:
    def __init__(self, db_path: Path, backup_dir: Optional[Path] = None):
        self.path = Path(db_path)
        self.backup_dir = Path(backup_dir) if backup_dir else self.path.parent / "backups"
        self._lock = threading.RLock()
        self.recovery_note: Optional[str] = None     # set when the database had to be repaired
        self._conn: Optional[sqlite3.Connection] = None
        self._open()

    # ------------------------------------------------------------ open / repair
    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.Error:
            conn.close()
            raise
        return conn

    def _open(self) -> None:
        with self._lock:
            conn = None
            damaged = False
            try:
                conn = self._connect()
                damaged = conn.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                if not damaged:
                    self._conn = conn
                    self._migrate()
                    return
            except sqlite3.DatabaseError as exc:
                code = getattr(exc, "sqlite_errorcode", 0) & 255
                damaged = code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)
                if not damaged:
                    raise
                log.error("Database integrity failure: %s", exc)
            finally:
                if conn is not None and (damaged or sys.exc_info()[0] is not None):
                    conn.close()
                    self._conn = None
            self._recover()

    def _recover(self) -> None:
        stamp = str(time.time_ns())
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(self.path) + suffix)
            if p.exists():
                os.replace(p, p.with_name(p.name + f".damaged-{stamp}"))
        restored = False
        for backup in sorted(self.backup_dir.glob("moments-*.db"), reverse=True):
            try:
                with closing(sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)) as test:
                    if test.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        continue
                import shutil
                shutil.copyfile(backup, self.path)
                restored = True
                self.recovery_note = f"restored:{backup.name}"
                break
            except sqlite3.DatabaseError:
                continue
        if not restored:
            self.recovery_note = "reset"
        self._conn = self._connect()
        self._migrate()

    def _migrate(self) -> None:
        c = self._conn
        assert c is not None
        version = c.execute("PRAGMA user_version").fetchone()[0]
        if version < SCHEMA_VERSION:
            with c:
                c.execute("""
                    CREATE TABLE IF NOT EXISTS moments (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL,
                        title TEXT NOT NULL,
                        transcript TEXT NOT NULL,
                        segments TEXT NOT NULL DEFAULT '[]',
                        language TEXT NOT NULL DEFAULT '',
                        duration REAL NOT NULL DEFAULT 0,
                        quality TEXT NOT NULL DEFAULT '',
                        search TEXT NOT NULL DEFAULT '',
                        deleted_at REAL
                    )""")
                c.execute("""
                    CREATE TABLE IF NOT EXISTS moment_audio (
                        moment_id INTEGER PRIMARY KEY REFERENCES moments(id) ON DELETE CASCADE,
                        rate INTEGER NOT NULL,
                        pcm BLOB NOT NULL
                    )""")
                c.execute("CREATE INDEX IF NOT EXISTS ix_moments_created ON moments(created_at)")
                # Version 1 stored transcripts in "pinned_notes"
                has_v1 = c.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='pinned_notes'").fetchone()
                if has_v1:
                    rows = c.execute("SELECT created_at, duration_sec, title, transcript FROM pinned_notes").fetchall()
                    for r in rows:
                        created = _v1_time(r["created_at"])
                        title = (r["title"] or "").strip()[:MAX_TITLE] or "Saved moment"
                        text = (r["transcript"] or "").strip()[:MAX_TEXT]
                        if text.startswith("[") and "]\n" in text[:60]:
                            text = text.split("]\n", 1)[1]          # drop v1's "[detected language: xx]" line
                        c.execute(
                            "INSERT INTO moments(created_at,title,transcript,duration,search) VALUES (?,?,?,?,?)",
                            (created, title, text, float(r["duration_sec"] or 0),
                             normalize_for_search(title + " " + text)))
                    c.execute("ALTER TABLE pinned_notes RENAME TO pinned_notes_v1_migrated")
                    log.info("Migrated %d version-1 notes", len(rows))
                c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        # Purge items deleted more than a day ago
        with c:
            c.execute("DELETE FROM moments WHERE deleted_at IS NOT NULL AND deleted_at < ?", (time.time() - 86400,))

    # ------------------------------------------------------------ backups
    def backup_if_due(self, keep: int = 5, max_age_hours: float = 24.0) -> Optional[Path]:
        with self._lock:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            existing = sorted(self.backup_dir.glob("moments-*.db"))
            if existing:
                age = time.time() - existing[-1].stat().st_mtime
                if age < max_age_hours * 3600:
                    return None
            if self.count() == 0:
                return None
            return self.backup_now(keep)

    def backup_now(self, keep: int = 5) -> Path:
        with self._lock:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            target = self.backup_dir / f"moments-{time.strftime('%Y%m%d-%H%M%S')}.db"
            dest = sqlite3.connect(str(target))
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
            for old in sorted(self.backup_dir.glob("moments-*.db"))[:-keep]:
                try:
                    old.unlink()
                except OSError:
                    pass
            return target

    # ------------------------------------------------------------ CRUD
    def add(self, title: str, transcript: str, segments: list[dict] | None = None, language: str = "",
            duration: float = 0.0, quality: str = "", audio: Optional[np.ndarray] = None,
            audio_rate: int = 0) -> int:
        title = (title or "").strip()[:MAX_TITLE]
        transcript = (transcript or "").strip()[:MAX_TEXT]
        if not title:
            title = "Saved moment"
        segs = _clean_segments(segments)
        created = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO moments(created_at,title,transcript,segments,language,duration,quality,search)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (created, title, transcript, json.dumps(segs, ensure_ascii=False), language[:16],
                 float(max(0.0, duration)), quality[:16], normalize_for_search(title + " " + transcript)))
            mid = int(cur.lastrowid)
            if audio is not None and audio_rate > 0 and len(audio) > 0:
                self._conn.execute("INSERT INTO moment_audio(moment_id,rate,pcm) VALUES (?,?,?)",
                                   (mid, AUDIO_RATE, encode_audio(audio, audio_rate)))
            return mid

    def update(self, moment_id: int, *, title: Optional[str] = None, transcript: Optional[str] = None) -> None:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT title, transcript FROM moments WHERE id=?", (moment_id,)).fetchone()
            if row is None:
                raise StoreError("not_found")
            new_title = (title if title is not None else row["title"]).strip()[:MAX_TITLE] or row["title"]
            new_text = (transcript if transcript is not None else row["transcript"]).strip()[:MAX_TEXT]
            self._conn.execute("UPDATE moments SET title=?, transcript=?, search=? WHERE id=?",
                               (new_title, new_text, normalize_for_search(new_title + " " + new_text), moment_id))

    def delete(self, moment_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE moments SET deleted_at=? WHERE id=?", (time.time(), moment_id))

    def undelete(self, moment_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE moments SET deleted_at=NULL WHERE id=?", (moment_id,))

    def delete_all(self) -> int:
        with self._lock, self._conn:
            n = self._conn.execute("SELECT COUNT(*) FROM moments").fetchone()[0]
            self._conn.execute("DELETE FROM moment_audio")
            self._conn.execute("DELETE FROM moments")
        with self._lock:
            try:
                self._conn.execute("VACUUM")
            except sqlite3.DatabaseError:
                pass
        return int(n)

    def get(self, moment_id: int) -> Optional[Moment]:
        with self._lock:
            row = self._conn.execute(
                "SELECT m.*, (SELECT 1 FROM moment_audio a WHERE a.moment_id=m.id) AS has_audio "
                "FROM moments m WHERE id=? AND deleted_at IS NULL", (moment_id,)).fetchone()
            return _row_to_moment(row) if row else None

    def find(self, query: str = "", limit: int = 500) -> list[Moment]:
        q = normalize_for_search(query)
        with self._lock:
            sql = ("SELECT m.*, (SELECT 1 FROM moment_audio a WHERE a.moment_id=m.id) AS has_audio "
                   "FROM moments m WHERE deleted_at IS NULL")
            args: list = []
            for word in q.split()[:8]:
                sql += " AND search LIKE ? ESCAPE '\\'"
                args.append("%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
            sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
            args.append(int(limit))
            return [_row_to_moment(r) for r in self._conn.execute(sql, args).fetchall()]

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM moments WHERE deleted_at IS NULL").fetchone()[0])

    def audio(self, moment_id: int) -> Optional[tuple[np.ndarray, int]]:
        with self._lock:
            row = self._conn.execute("SELECT rate, pcm FROM moment_audio WHERE moment_id=?", (moment_id,)).fetchone()
        if row is None:
            return None
        try:
            return decode_audio(row["pcm"]), int(row["rate"])
        except Exception as exc:
            log.warning("Stored audio for moment %s unreadable: %s", moment_id, exc)
            return None

    def storage_bytes(self) -> int:
        total = 0
        for suffix in ("", "-wal"):
            p = Path(str(self.path) + suffix)
            if p.exists():
                total += p.stat().st_size
        return total

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.DatabaseError:
                    pass
                self._conn.close()
                self._conn = None


# ---------------------------------------------------------------- helpers
def encode_audio(audio: np.ndarray, rate: int) -> bytes:
    x = dsp.mono(np.asarray(audio, dtype=np.float32))
    x = x[: int(MAX_AUDIO_SECONDS * rate)]
    if rate != AUDIO_RATE:
        x = dsp.resample(x, rate, AUDIO_RATE)
    return zlib.compress(dsp.to_int16(x).tobytes(), 6)


def decode_audio(blob: bytes) -> np.ndarray:
    pcm = np.frombuffer(zlib.decompress(blob), dtype=np.int16)
    return dsp.to_float(pcm)


def _clean_segments(segments) -> list[dict]:
    out = []
    for s in segments or []:
        try:
            if isinstance(s, dict):
                start, end, text = s.get("start"), s.get("end"), s.get("text")
            else:
                start, end, text = s.start, s.end, s.text
            out.append({"start": round(float(start), 2), "end": round(float(end), 2), "text": str(text)[:5000]})
        except Exception:
            continue
    return out[:5000]


def _row_to_moment(row: sqlite3.Row) -> Moment:
    try:
        segs = json.loads(row["segments"] or "[]")
        if not isinstance(segs, list):
            segs = []
    except (ValueError, TypeError):
        segs = []
    return Moment(
        id=int(row["id"]), created_at=row["created_at"], title=row["title"], transcript=row["transcript"],
        segments=segs, language=row["language"] or "", duration=float(row["duration"] or 0),
        quality=row["quality"] or "", has_audio=bool(row["has_audio"]))


def _v1_time(text: str) -> str:
    try:
        local = datetime.strptime(text, "%Y-%m-%d %H:%M:%S").astimezone()
        return local.astimezone(timezone.utc).isoformat(timespec="seconds")
    except Exception:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
