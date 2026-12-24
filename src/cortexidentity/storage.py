"""Single-owner SQLite registry with an independently retained recovery witness."""

import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Lock
from types import TracebackType
from typing import Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from .registry import RegistrySnapshot
from .revocation import Revocations


class StorageError(RuntimeError):
    """The host must stop serving and verify the authoritative registry."""


class _State(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    registry: RegistrySnapshot
    retired: tuple[str, ...]
    revocations: Revocations = Revocations()


def _reserve(path: Path) -> None:
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(
        path.absolute().as_uri() + "?mode=rw",
        uri=True,
        timeout=0,
        check_same_thread=False,
    )
    try:
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN EXCLUSIVE")
        db.commit()
        return db
    except Exception:
        db.close()
        raise


def _digest(revision: str, payload: str) -> str:
    return sha256((revision + ":" + payload).encode()).hexdigest()


class RegistryStore:
    """One store per authority. Restore only the main file, never its witness."""

    def __init__(self, path: Path, witness: Path, *, create: bool = False) -> None:
        self._path = path.absolute()
        self._witness_path = witness.absolute()
        self._lock = Lock()
        self._closed = False
        self._claimed = False
        if create:
            _reserve(path)
            _reserve(witness)
        try:
            self._db = _connect(path)
            try:
                self._witness = _connect(witness)
            except sqlite3.Error:
                self._db.close()
                raise
        except sqlite3.Error:
            raise StorageError("Registry files missing, damaged or busy") from None
        try:
            if create:
                self._initialize()
            revision, payload = self._db.execute(
                "SELECT revision, payload FROM registry WHERE id=1"
            ).fetchone()
            expected = self._witness.execute(
                "SELECT digest FROM witness WHERE id=1"
            ).fetchone()
            if expected != (_digest(revision, payload),):
                raise StorageError("Registry does not match recovery witness")
            self._state = _State.model_validate_json(payload)
            self._write("startup", None, True)
        except (sqlite3.Error, ValueError, TypeError, StorageError):
            self.close()
            raise StorageError("Registry unavailable or stale") from None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _initialize(self) -> None:
        self._db.executescript("""
            CREATE TABLE registry(id INTEGER PRIMARY KEY CHECK(id=1), revision TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE audit(event TEXT PRIMARY KEY, at_utc TEXT NOT NULL, device TEXT,
                               operation TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL);
            CREATE INDEX audit_time ON audit(at_utc);
        """)
        self._witness.execute(
            "CREATE TABLE witness(id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL)"
        )
        empty = RegistrySnapshot(schema_version=1, devices=(), persons=())
        with self._db:
            self._save(_State(registry=empty, retired=()))

    def _save(self, state: _State) -> None:
        revision = uuid4().hex
        payload = state.model_dump_json()
        self._db.execute(
            "INSERT OR REPLACE INTO registry VALUES (1,?,?)", (revision, payload)
        )
        # Advance the independent witness first. A crash between commits denies restart.
        with self._witness:
            self._witness.execute(
                "INSERT OR REPLACE INTO witness VALUES (1,?)",
                (_digest(revision, payload),),
            )

    def _claim(self) -> tuple[RegistrySnapshot, set[str], Revocations]:
        with self._lock:
            if self._closed or self._claimed:
                raise StorageError("Store unavailable")
            self._claimed = True
            return (
                self._state.registry,
                set(self._state.retired),
                self._state.revocations,
            )

    def _write(
        self,
        operation: str,
        device: str | None,
        allowed: bool,
        state: _State | None = None,
    ) -> None:
        now = datetime.now(UTC)
        with self._db:
            self._db.execute(
                "DELETE FROM audit WHERE at_utc <= ?",
                ((now - timedelta(days=30)).isoformat(),),
            )
            self._db.execute(
                "INSERT INTO audit VALUES (?,?,?,?,?,?)",
                (
                    uuid4().hex,
                    now.isoformat(),
                    device,
                    operation,
                    "allow" if allowed else "deny",
                    "ok" if allowed else "rejected",
                ),
            )
            if state is not None and state != self._state:
                self._save(state)
        if state is not None:
            self._state = state

    def _record(
        self,
        operation: str,
        device: str | None,
        allowed: bool,
        registry: RegistrySnapshot,
        retired: set[str],
        revocations: Revocations,
    ) -> None:
        with self._lock:
            if self._closed:
                raise StorageError("Store closed")
            try:
                self._write(
                    operation,
                    device,
                    allowed,
                    _State(
                        registry=registry,
                        retired=tuple(sorted(retired)),
                        revocations=revocations,
                    ),
                )
            except (sqlite3.Error, ValueError, OSError):
                self._shutdown()
                raise StorageError("Registry commit failed") from None

    def has_pending_revocations(self) -> bool:
        with self._lock:
            if self._closed:
                raise StorageError("Store closed")
            return bool(self._state.revocations.pending)

    def recovery_paths(self) -> tuple[Path, Path]:
        """Trusted maintenance only. Never copy the second path into a backup."""
        return self._path, self._witness_path

    def snapshot_bytes(self) -> bytes:
        """Consistent in-memory SQLite image for immediate authenticated encryption."""
        with self._lock:
            if self._closed:
                raise StorageError("Store closed")
            with closing(sqlite3.connect(":memory:")) as target:
                self._db.backup(target)
                return target.serialize()

    def backup(self, destination: Path) -> None:
        """Create a consistent copy without overwriting an existing file."""
        with self._lock:
            if self._closed:
                raise StorageError("Store closed")
            _reserve(destination)
            target = sqlite3.connect(destination)
            try:
                self._db.backup(target)
            finally:
                target.close()

    def _shutdown(self) -> None:
        self._closed = True
        self._db.close()
        self._witness.close()

    def close(self) -> None:
        with self._lock:
            self._shutdown()
