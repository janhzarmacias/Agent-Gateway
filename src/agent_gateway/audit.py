"""Append-only, hash-chained audit log (JSON Lines).

Every record embeds the hash of the previous one, so editing, deleting or
reordering a record breaks the chain and is detected by `verify()`.
This is tamper-*evident*, not tamper-proof: see docs/adr/0003.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64


def canonical_digest(value: Any) -> str:
    """Stable SHA-256 of any JSON-serialisable value."""
    blob = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _record_hash(record: dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return canonical_digest(body)


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    records: int
    first_bad_seq: int | None = None


class AuditLog:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._seq, self._last_hash = self._load_tail()
        # One descriptor kept open; O_APPEND keeps each record's write atomic.
        self._fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)

    def _load_tail(self) -> tuple[int, str]:
        if not self.path.exists():
            return 0, GENESIS_HASH
        last = None
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    last = line
        if last is None:
            return 0, GENESIS_HASH
        rec = json.loads(last)
        return rec["seq"], rec["hash"]

    def append(self, event: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            record: dict[str, Any] = {
                "seq": self._seq + 1,
                "ts": datetime.now(timezone.utc).isoformat(),
                "event": event,
                **fields,
                "prev_hash": self._last_hash,
            }
            record["hash"] = _record_hash(record)
            os.write(self._fd, (json.dumps(record, sort_keys=True) + "\n").encode("utf-8"))
            os.fsync(self._fd)  # still durable before we answer
            self._seq = record["seq"]
            self._last_hash = record["hash"]
            return record

    def head(self) -> tuple[int, str]:
        """Sequence number and hash of the latest record (for external anchoring)."""
        with self._lock:
            return self._seq, self._last_hash

    def verify(self) -> VerifyResult:
        prev = GENESIS_HASH
        expected_seq = 1
        count = 0
        if not self.path.exists():
            return VerifyResult(True, 0)
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    return VerifyResult(False, count, expected_seq)
                if (
                    rec.get("seq") != expected_seq
                    or rec.get("prev_hash") != prev
                    or rec.get("hash") != _record_hash(rec)
                ):
                    return VerifyResult(False, count, rec.get("seq", expected_seq))
                prev = rec["hash"]
                expected_seq += 1
                count += 1
        return VerifyResult(True, count)
