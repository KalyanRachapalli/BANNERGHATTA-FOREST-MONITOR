"""Record live subprocess outcomes with the same transaction as their alerts."""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from contextlib import closing
from os import getpid
from pathlib import Path
from time import time
from uuid import uuid4

from .config import Settings, load_settings
from .messages import LIVE, STAGES, years
from .notify import descriptor
from .outbox import Outbox
from .secrets import protected

LOG = logging.getLogger(__name__)
START_GRACE = 120


def _identity(pid: int):
    import psutil

    try:
        process = psutil.Process(pid)
        return None if process.status() in {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD} else process.create_time()
    except psutil.NoSuchProcess:
        return None
    except psutil.AccessDenied:
        raise PermissionError("Live process identity is inaccessible") from None


class LiveRun:
    def __init__(self, settings: Settings, attempt: str):
        self.settings = settings
        self.attempt = attempt

    @classmethod
    def open(cls, directory: Path, *, attempt=None, period=()):
        try:
            settings = load_settings()
            if not settings.active:
                return None
            run = cls(settings, attempt or uuid4().hex)
            payload = descriptor(directory, LIVE)
            if parsed := years(period):
                payload["period"] = parsed
            queue = Outbox(settings.outbox)
            with closing(queue._connect()) as db, db:
                db.execute("INSERT OR IGNORE INTO live_runs(attempt, payload, created) VALUES (?, ?, ?)",
                           (run.attempt, protected(json.dumps(payload)), time()))
            return run
        except (OSError, ValueError, sqlite3.Error, KeyError, RuntimeError):
            LOG.warning("Slack live run could not be tracked")

    def attach(self, pid=None):
        try:
            pid = getpid() if pid is None else pid
            identity = _identity(pid)
            if identity is None:
                return
            queue = Outbox(self.settings.outbox)
            with closing(queue._connect()) as db, db:
                db.execute("UPDATE live_runs SET pid=?, born=? WHERE attempt=? AND terminal IS NULL",
                           (pid, identity, self.attempt))
        except (ImportError, OSError, sqlite3.Error, RuntimeError):
            LOG.warning("Slack could not record the live worker process identity")

    def finish(self, event: str, stage=None, *, seconds=None):
        try:
            self._finish(event, stage, seconds)
        except (OSError, ValueError, sqlite3.Error, KeyError, RuntimeError):
            LOG.warning("Slack terminal event could not be recorded; worker reconciliation will retry when possible")

    def _finish(self, event, stage, seconds):
        now = time()
        purpose = "alerts" if event == "finished" else "errors"
        run_id = hashlib.sha256(self.attempt.encode()).hexdigest()[:20]
        queue = Outbox(self.settings.outbox)
        with closing(queue._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM live_runs WHERE attempt=? AND terminal IS NULL",
                             (self.attempt,)).fetchone()
            if not row:
                return
            payload = json.loads(row[0])
            if isinstance(stage, str) and stage in STAGES:
                payload["stage"] = stage
            if seconds is not None:
                payload["seconds"] = seconds
            if self.settings.destination(purpose).enabled:
                queue._insert(db, run_id, event, purpose, payload, now=now,
                              due=self.settings.delivery_time(now))
            db.execute("UPDATE live_runs SET terminal=? WHERE attempt=?", (event, self.attempt))


def reconcile(settings: Settings, *, clock=time, identity=_identity):
    """Close orphaned attempts without racing a terminal event or a reused PID."""
    if not settings.active:
        return
    try:
        queue = Outbox(settings.outbox)
        with closing(queue._connect()) as db:
            active = db.execute("SELECT attempt, created, pid, born FROM live_runs WHERE terminal IS NULL").fetchall()
        for attempt, created, pid, born in active:
            if pid is None and clock() - created < START_GRACE:
                continue
            if pid is not None:
                try:
                    if identity(pid) == born:
                        continue
                except PermissionError:
                    continue
            LiveRun(settings, attempt)._finish("unexpected", None, None)
    except (ImportError, OSError, sqlite3.Error, RuntimeError):
        LOG.warning("Slack live run reconciliation could not complete")
