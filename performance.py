"""Wall-clock stage measurements, independent of model calculations."""
from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import perf_counter

_active = ContextVar("stage_recorder", default=None)


class StageRecorder:
    """Collect exclusive times so nested stages do not double count."""

    def __init__(self, callback=None):
        self.times = {}
        self.stack = []
        self.callback = callback
        self._failure = None
        self.start = perf_counter()

    @contextmanager
    def stage(self, name):
        if self.callback:
            self.callback(name)
        entry = [perf_counter(), 0.0]
        self.stack.append(entry)
        try:
            yield
        except BaseException as exc:
            if self._failure is None or self._failure[0] is not exc:
                self._failure = (exc, name)
            raise
        finally:
            elapsed = perf_counter() - entry[0]
            self.stack.pop()
            if self.stack:
                self.stack[-1][1] += elapsed
            self.times[name] = self.times.get(name, 0.0) + elapsed - entry[1]
            print(f"STAGE {name}: {elapsed:.3f}s (inclusive)", flush=True)

    def failure_stage(self, exc):
        return self._failure[1] if self._failure and self._failure[0] is exc else None

    def write(self, directory):
        total = sum(self.times.values())
        rows = [{"stage": k, "seconds": v, "share_percent": v / total * 100 if total else 0}
                for k, v in self.times.items()]
        (directory / "stage_timings.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print("Stage timing table (exclusive seconds)", flush=True)
        for row in rows:
            print(f"{row['stage']:35} {row['seconds']:9.3f}s {row['share_percent']:6.2f}%", flush=True)
        print(f"TOTAL {total:.3f}s", flush=True)


@contextmanager
def measure(name):
    recorder = _active.get()
    if recorder is None:
        yield
    else:
        with recorder.stage(name):
            yield


def timed(name):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            with measure(name):
                return function(*args, **kwargs)
        return wrapped
    return decorate
