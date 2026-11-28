"""Append-only JSON Lines event log.

* One JSON object per line, UTF-8, ``\\n`` line endings on every platform.
* A single lock serialises appends, pruning and resets inside the server process; the data-folder
  lock already guarantees that only one server process uses the folder.
* Event IDs already in the file are remembered, so a retried or reloaded submission is stored once.
* Readers tolerate damaged lines (for example a line cut short by a power failure): they are counted
  and reported, never silently dropped, and never break the reader.
* Each append is flushed to the operating system; it isn't ``fsync``-ed, so a machine crash can lose
  the last few events. Searches are never slowed down by a disk sync.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.storage import atomic_write_text


class EventLogError(RuntimeError):
    """The event could not be written. The search itself is unaffected."""


def parse_timestamp(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else None


class EventLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._ids: set | None = None
        self.write_failures = 0
        self.last_error: str | None = None

    # -- reading ---------------------------------------------------------------
    def read_lines(self) -> list[str]:
        with self._lock:
            return self._read_lines()

    def _read_lines(self) -> list[str]:
        if not self.path.is_file():
            return []
        with self.path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            return [line.rstrip("\r\n") for line in fh if line.strip()]

    def read_events(self) -> tuple[list[dict], int]:
        """``(events, damaged_line_count)``. Validation beyond "is a JSON object" is the analysis layer's job."""
        events, damaged = [], 0
        for line in self.read_lines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                damaged += 1
                continue
            if isinstance(obj, dict):
                events.append(obj)
            else:
                damaged += 1
        return events, damaged

    def _known_ids(self) -> set:
        if self._ids is None:
            ids = set()
            for line in self._read_lines():
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and isinstance(obj.get("event_id"), str):
                    ids.add(obj["event_id"])
            self._ids = ids
        return self._ids

    def contains(self, event_id: str) -> bool:
        with self._lock:
            return event_id in self._known_ids()

    def stats(self) -> dict:
        with self._lock:
            if not self.path.is_file():
                return {"events": 0, "bytes": 0, "updated_at": None, "version": "0:0"}
            st = self.path.stat()
            return {"events": len(self._read_lines()), "bytes": st.st_size,
                    "updated_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
                    "version": f"{st.st_size}:{st.st_mtime_ns}"}

    def version(self) -> str:
        """Changes whenever the file changes; used to invalidate analysis caches."""
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return "0:0"
        return f"{st.st_size}:{st.st_mtime_ns}"

    # -- writing ---------------------------------------------------------------
    def append(self, event: dict) -> bool:
        """Store ``event``. Returns False if its ID is already stored; raises EventLogError on I/O failure."""
        line = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self._lock:
            ids = self._known_ids()
            if event["event_id"] in ids:
                return False
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8", newline="\n") as fh:
                    fh.write(line + "\n")
                    fh.flush()
            except OSError as exc:
                self.write_failures += 1
                self.last_error = type(exc).__name__
                raise EventLogError(str(exc)) from exc
            ids.add(event["event_id"])
            return True

    def extend(self, events: list[dict]) -> int:
        return sum(1 for e in events if self.append(e))

    def prune(self, retention_days: int, now: datetime | None = None) -> dict:
        """Drop events older than ``retention_days`` and unreadable lines; rewrite atomically."""
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
        with self._lock:
            lines = self._read_lines()
            keep, expired, damaged = [], 0, 0
            for line in lines:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    damaged += 1
                    continue
                ts = parse_timestamp(obj.get("timestamp")) if isinstance(obj, dict) else None
                if ts is None:
                    damaged += 1
                elif ts < cutoff:
                    expired += 1
                else:
                    keep.append(line)
            if expired or damaged:
                atomic_write_text(self.path, "".join(f"{x}\n" for x in keep))
                self._ids = None
            return {"kept": len(keep), "expired": expired, "damaged_removed": damaged}

    def reset(self) -> int:
        with self._lock:
            n = len(self._read_lines())
            try:
                os.remove(self.path)
            except FileNotFoundError:
                pass
            self._ids = set()
            return n
