"""Registre chiffré local, propriétaire unique et témoin indépendant."""

import json
import os
import sqlite3
import stat
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes
from types import TracebackType
from typing import Self

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Registry:
    def __init__(self, path: Path, witness: Path, key: bytes, *, create: bool = False):
        self._stack = ExitStack()
        self._owner: bytes | None = None
        self._closed = False
        try:
            if len(key) != 32 or path.resolve().parent == witness.resolve().parent:
                raise ValueError
            self._cipher = AESGCM(key)
            self._data = self._open(path, create)
            self._anchor = self._open(witness, create)
            if create:
                self._data.execute(
                    "CREATE TABLE snapshots(slot INTEGER PRIMARY KEY, payload BLOB NOT NULL)"
                )
                self._anchor.execute(
                    "CREATE TABLE head(id INTEGER PRIMARY KEY, slot INTEGER NOT NULL, digest BLOB NOT NULL)"
                )
            self._new = create
        except Exception:  # noqa: BLE001 - ne jamais divulguer les chemins
            self.close()
            raise PermissionError from None

    def _open(self, path: Path, create: bool) -> sqlite3.Connection:
        parent = path.parent.stat()
        if parent.st_uid != os.getuid() or parent.st_mode & 0o077:
            raise PermissionError
        if create:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise PermissionError
        db = sqlite3.connect(
            path.resolve().as_uri() + "?mode=rw",
            uri=True,
            timeout=0,
            check_same_thread=False,
        )
        self._stack.callback(db.close)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA fullfsync=ON")
        db.execute("BEGIN EXCLUSIVE")
        db.commit()
        return db

    def check(self) -> None:
        if self._closed:
            raise PermissionError

    def _head(self) -> tuple[int, bytes]:
        slot, digest = self._anchor.execute(
            "SELECT slot,digest FROM head WHERE id=1"
        ).fetchone()
        payload = self._data.execute(
            "SELECT payload FROM snapshots WHERE slot=?", (slot,)
        ).fetchone()[0]
        if slot not in (0, 1) or sha256(payload).digest() != digest:
            raise PermissionError
        return slot, payload

    def claim(self, origin: str) -> dict[str, object] | None:
        self.check()
        if self._owner is not None:
            raise PermissionError
        self._owner = ("cortexidentity-web/v1/" + origin).encode()
        try:
            if self._new:
                return None
            pending = self._anchor.execute(
                "SELECT slot,digest FROM head WHERE id=2"
            ).fetchone()
            if pending is not None:
                staged = self._data.execute(
                    "SELECT payload FROM snapshots WHERE slot=?", (pending[0],)
                ).fetchone()
                if not staged or sha256(staged[0]).digest() != pending[1]:
                    raise PermissionError
                self._slot, payload = pending[0], staged[0]
            else:
                self._slot, payload = self._head()
            self._digest = sha256(payload).digest()
            state = json.loads(
                self._cipher.decrypt(payload[:12], payload[12:], self._owner)
            )
            if not isinstance(state, dict):
                raise PermissionError
            if pending is not None:
                self._promote()
            return state
        except Exception:  # noqa: BLE001 - refus uniforme
            self.close()
            raise PermissionError from None

    def _promote(self) -> None:
        with self._anchor:
            self._anchor.execute(
                "INSERT OR REPLACE INTO head SELECT 1,slot,digest FROM head WHERE id=2"
            )
            self._anchor.execute("DELETE FROM head WHERE id=2")

    def save(self, state: dict[str, object]) -> None:
        self.check()
        try:
            if self._owner is None:
                raise PermissionError
            slot = 0
            if not self._new:
                current, previous = self._head()
                if current != self._slot or sha256(previous).digest() != self._digest:
                    raise PermissionError
                slot = 1 - current
            nonce = token_bytes(12)
            payload = nonce + self._cipher.encrypt(
                nonce, json.dumps(state).encode(), self._owner
            )
            digest = sha256(payload).digest()
            # Interdire la reprise de l’ancienne génération dès l’intention durable.
            with self._anchor:
                self._anchor.execute("INSERT INTO head VALUES (2,?,?)", (slot, digest))
            with self._data:
                self._data.execute(
                    "INSERT OR REPLACE INTO snapshots VALUES (?,?)", (slot, payload)
                )
            self._promote()
            self._new = False
            self._slot, self._digest = slot, digest
        except Exception:  # noqa: BLE001 - suspension définitive de cette instance
            self.close()
            raise PermissionError from None

    def close(self) -> None:
        self._closed = True
        self._stack.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()
