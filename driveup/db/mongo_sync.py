"""MongoDB persistence for DriveUp (plans, logins, Drive OAuth, channel IDs).

When `MONGODB_URI` is set, this module:
  1. Restores the SQLite database from MongoDB on boot if the local file is
     missing or empty (e.g. after a Render redeploy without a persistent disk).
  2. Periodically (every 60s) and on clean shutdown:
     - Checkpoints SQLite WAL and uploads a gzipped snapshot to `db_snapshots`.
     - Mirrors `users`, `drive_accounts`, `plans`, and `channel_bindings` as
       readable documents in MongoDB collections so they can be inspected
       directly in MongoDB Atlas.

When `MONGODB_URI` is not set, all methods are safe no-ops.
"""
from __future__ import annotations

import asyncio
import gzip
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("driveup.mongo")

MIRROR_TABLES: list[tuple[str, str]] = [
    ("users", "user_id"),
    ("drive_accounts", "user_id"),
    ("plans", "id"),
    ("channel_bindings", "user_id"),
]


class MongoSync:
    def __init__(self, uri: str, db_name: str, sqlite_path: str) -> None:
        self.uri = (uri or "").strip()
        self.db_name = (db_name or "driveup").strip()
        self.sqlite_path = Path(sqlite_path)
        self._client: Any = None
        self._db: Any = None
        self._last_hash: bytes = b""

    @property
    def enabled(self) -> bool:
        return bool(self.uri)

    def _connect_sync(self):
        if self._db is not None:
            return self._db
        from pymongo import MongoClient
        self._client = MongoClient(self.uri, serverSelectionTimeoutMS=8000)
        self._client.admin.command("ping")
        self._db = self._client[self.db_name]
        return self._db

    def _restore_sync(self) -> bool:
        if not self.enabled:
            return False
        if self.sqlite_path.exists() and self.sqlite_path.stat().st_size > 0:
            return False
        db = self._connect_sync()
        doc = db["db_snapshots"].find_one({"_id": "primary"})
        if not doc or not doc.get("data"):
            log.info("MongoDB connected (%s) — no prior snapshot yet, starting fresh", self.db_name)
            return False
        raw = gzip.decompress(bytes(doc["data"]))
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.sqlite_path.with_suffix(".restore.tmp")
        tmp.write_bytes(raw)
        tmp.replace(self.sqlite_path)
        log.info("Restored SQLite database from MongoDB (%s bytes)", len(raw))
        return True

    def _backup_sync(self) -> bool:
        if not self.enabled or not self.sqlite_path.exists():
            return False
        db = self._connect_sync()
        # Use sqlite3's online backup API to get a consistent snapshot even in WAL mode.
        tmp = self.sqlite_path.with_suffix(".backup.tmp")
        src = sqlite3.connect(str(self.sqlite_path), timeout=10)
        try:
            dst = sqlite3.connect(str(tmp))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()

        raw = tmp.read_bytes()
        try:
            import hashlib
            digest = hashlib.sha256(raw).digest()
            if digest == self._last_hash:
                return False
            compressed = gzip.compress(raw, compresslevel=6)
            db["db_snapshots"].replace_one(
                {"_id": "primary"},
                {
                    "_id": "primary",
                    "updated_at": time.time(),
                    "size": len(raw),
                    "data": compressed,
                },
                upsert=True,
            )
            self._mirror_tables_sync(db, tmp)
            self._last_hash = digest
            log.debug("Synced SQLite snapshot + key tables to MongoDB (%s bytes compressed)", len(compressed))
            return True
        finally:
            tmp.unlink(missing_ok=True)

    def _mirror_tables_sync(self, mongo_db, sqlite_file: Path) -> None:
        """Mirror users, drive_accounts, plans, and channel_bindings into MongoDB."""
        conn = sqlite3.connect(str(sqlite_file))
        conn.row_factory = sqlite3.Row
        try:
            for table, pk in MIRROR_TABLES:
                try:
                    rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                except sqlite3.OperationalError:
                    continue
                col = mongo_db[table]
                keep_ids = []
                for r in rows:
                    doc = dict(r)
                    doc_id = doc.get(pk)
                    if doc_id is None:
                        continue
                    doc["_id"] = doc_id
                    keep_ids.append(doc_id)
                    col.replace_one({"_id": doc_id}, doc, upsert=True)
                if keep_ids:
                    col.delete_many({"_id": {"$nin": keep_ids}})
        finally:
            conn.close()

    async def restore_if_needed(self) -> bool:
        if not self.enabled:
            return False
        try:
            return await asyncio.to_thread(self._restore_sync)
        except Exception as e:                             # noqa: BLE001
            log.warning("MongoDB restore failed (continuing with local disk): %s", e)
            return False

    async def backup_now(self) -> bool:
        if not self.enabled:
            return False
        try:
            return await asyncio.to_thread(self._backup_sync)
        except Exception as e:                             # noqa: BLE001
            log.warning("MongoDB backup failed: %s", e)
            return False

    async def loop(self, interval: float = 60.0) -> None:
        if not self.enabled:
            return
        while True:
            try:
                await asyncio.sleep(interval)
                await self.backup_now()
            except asyncio.CancelledError:
                return
            except Exception as e:                         # noqa: BLE001
                log.warning("MongoDB sync loop error: %s", e)

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:                              # noqa: BLE001
                pass
            self._client = None
            self._db = None
