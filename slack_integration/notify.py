"""Pipeline hooks that queue metadata and leave network delivery to the worker."""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from contextvars import ContextVar
from pathlib import Path
from time import time

from .config import Settings, load_settings
from .messages import ARCHIVE, FORECAST, LIVE, STAGES, years
from .outbox import Job, Outbox

LOG = logging.getLogger(__name__)
LIVE_TERMINAL = ContextVar("slack_live_terminal", default=None)
_DESTINATIONS = {"finished": "alerts", "patrol": "patrol", "failed": "errors", "stalled": "errors", "cancelled": "errors",
                 "stopped": "errors", "unexpected": "errors"}


def descriptor(directory: Path, artifact: str, *, seconds=None) -> dict:
    workflow = "forecast" if artifact == FORECAST else "historical"
    payload = {"directory": str(directory.resolve()), "workflow": workflow, "artifact": artifact}
    if seconds is not None:
        payload["seconds"] = seconds
    return payload


def job_for(event: str, payload: dict) -> Job:
    run_id = hashlib.sha256(f"{payload['directory']}|{payload['workflow']}".encode()).hexdigest()[:20]
    return Job("", run_id, event, _DESTINATIONS[event], payload, 0, None)


def enqueue(settings: Settings, jobs: list[Job], *, force=False) -> int:
    pending = [job for job in jobs if settings.destination(job.purpose).enabled]
    if not settings.active or not pending:
        return 0
    now = time()
    outbox = Outbox(settings.outbox)
    return sum(outbox.enqueue(job.run_id, job.event, job.purpose, job.payload, now=now,
                              due=settings.delivery_time(now), dedupe_hours=settings.dedupe_hours,
                              force=force) for job in pending)


def _queue(events, directory, artifact, *, seconds=None, stage=None, period=(), synthetic=False):
    try:
        if artifact == LIVE and (terminal := LIVE_TERMINAL.get()) is not None:
            terminal(events[0], stage, seconds=seconds)
            return
        settings = load_settings()
        if not settings.active:
            return
        payload = descriptor(directory, artifact, seconds=seconds)
        if stage in STAGES:
            payload["stage"] = stage
        if parsed := years(period):
            payload["period"] = parsed
        if synthetic:
            payload["provenance"] = "SYNTHETIC"
        enqueue(settings, [job_for(event, payload) for event in events])
    except (OSError, ValueError, sqlite3.Error, KeyError, RuntimeError):
        LOG.warning("Slack notification could not be queued; local analysis is unaffected")


def completed(directory: Path, artifact: str, *, seconds=None) -> None:
    if artifact in (FORECAST, ARCHIVE, LIVE):
        events = ("finished", "patrol") if artifact == FORECAST else ("finished",)
        _queue(events, directory, artifact, seconds=seconds)


def failed(directory: Path, artifact: str, stage, *, event="failed", period=(), synthetic=False) -> None:
    _queue((event,), directory, artifact, stage=stage, period=period, synthetic=synthetic)
