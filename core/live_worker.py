"""Entry point for the Streamlit live analysis subprocess."""
from __future__ import annotations

import faulthandler
import json
import logging
import os
import re
import sys
from pathlib import Path
from threading import Timer

from atomic_io import atomic_path
from config import PipelineSettings
from core import RunSettings, run_pipeline
from slack_integration import notify as slack_notify
from slack_integration.messages import LIVE as SLACK_LIVE

LIVE_TIMEOUT_SECONDS = 30 * 60


def main(directory: Path) -> int:
    def report(message: str) -> None:
        with atomic_path(directory / "worker_failure.json") as temporary:
            temporary.write_text(json.dumps({"message": message}), encoding="utf-8")

    def stop_overrun() -> None:
        try:
            stage = None
            try:
                stage = json.loads((directory / "run_timings.json").read_text(encoding="utf-8")).get("current_stage")
            except (OSError, ValueError, AttributeError):
                pass
            slack_notify.failed(directory, SLACK_LIVE, stage, event="stalled")
            report(f"Live analysis exceeded {LIVE_TIMEOUT_SECONDS // 60} minutes. See run_timings.json for the last stage.")
        finally:
            faulthandler.dump_traceback(all_threads=True)
            os._exit(124)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    faulthandler.dump_traceback_later(120, repeat=True)
    watchdog = Timer(LIVE_TIMEOUT_SECONDS, stop_overrun)
    watchdog.daemon = True
    watchdog.start()
    entered_pipeline = False
    try:
        payload = json.loads((directory / "worker_settings.json").read_text(encoding="utf-8"))
        pipeline = payload.pop("pipeline")
        for key in ("cache_dir", "official_esz_path"):
            if pipeline.get(key):
                pipeline[key] = Path(pipeline[key])
        if payload.get("precomputed_directory"):
            payload["precomputed_directory"] = Path(payload["precomputed_directory"])
        payload["output_directory"] = directory
        settings = RunSettings(pipeline=PipelineSettings(**pipeline), **payload)
        entered_pipeline = True
        run_pipeline(settings)
    except Exception as exc:  # noqa: BLE001 - report any worker failure to the Streamlit parent
        if not entered_pipeline:
            slack_notify.failed(directory, SLACK_LIVE, "worker_setup")
        message = re.sub(r"https?://[^\s]+", "[service URL]", str(exc))
        report(f"{type(exc).__name__}: {message}")
        print(f"{type(exc).__name__}: {message}", flush=True)
        return 1
    finally:
        watchdog.cancel()
        faulthandler.cancel_dump_traceback_later()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
