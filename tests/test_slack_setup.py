"""Slack setup, isolated queue, and delivery behaviour. All connections are mocked."""

import json
from datetime import datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from slack_integration.client import DeliveryError
from slack_integration.config import (
    Destination,
    Settings,
    dashboard_base,
    load_settings,
)
from slack_integration.delivery import Delivery, dry_run, work_once
from slack_integration.outbox import Outbox
from web_ui.catalog import safe


def test_catalog_strips_path_keys_at_every_depth():
    keys = ("D:/research/a.tif", r"C:\research\b.tif", "/mnt/data/c.tif", r"\\host\d.tif", "file:///data/e.tif")
    response = safe({"training_cohorts": [{"positives": 5386}], "input_hashes": dict.fromkeys(keys, "fingerprint")})
    assert response == {"training_cohorts": [{"positives": 5386}], "input_hashes": {}}


@pytest.mark.parametrize("url", ["http://127.0.0.1:8766", "http://127.1", "http://[::1]",
                                 "http://[::ffff:127.0.0.1]", "http://localhost.", "http://test.localhost",
                                 "https://user:pass@forest.example", "https://forest.example?token=unsafe"])
def test_dashboard_rejects_local_or_sensitive_urls(url):
    assert dashboard_base(url) == ""


def test_disabled_uses_no_optional_timezone_or_delivery(monkeypatch):
    monkeypatch.setenv("SLACK_ENABLED", "0")
    monkeypatch.setenv("SLACK_TIMEZONE", "wrong/zone")
    assert not load_settings().active


def test_quiet_hours_across_midnight():
    tz = ZoneInfo("Asia/Kolkata")
    settings = Settings(timezone=tz, quiet_hours=(datetime.strptime("22:00", "%H:%M").time(),
                                                datetime.strptime("07:00", "%H:%M").time()))
    evening = datetime(2026, 12, 6, 22, 10, tzinfo=tz)
    morning = datetime(2026, 12, 7, 7, tzinfo=tz)
    assert settings.delivery_time(evening.timestamp()) == morning.timestamp()
    assert settings.delivery_time(morning.timestamp()) == morning.timestamp()


def test_queue_dedupe_force_and_thread(tmp_path):
    queue = Outbox(tmp_path / "slack.sqlite3")
    settings = Settings(active=True, destinations={"alerts": Destination("C000000001")})
    client = Mock()
    client.post.side_effect = ["11.000001", "12.000001", "13.000001"]
    render = lambda _job: Delivery({"text": "fixture"})
    assert queue.enqueue("run-1", "finished", "alerts", {}, now=1, due=1)
    assert not queue.enqueue("run-1", "finished", "alerts", {}, now=2, due=2, force=True)
    assert work_once(settings, queue, render, client, clock=lambda: 3)
    assert not queue.enqueue("run-1", "finished", "alerts", {}, now=4, due=4)
    assert queue.enqueue("run-1", "finished", "alerts", {}, now=4, due=4, force=True)
    assert work_once(settings, queue, render, client, clock=lambda: 5)
    assert client.post.call_args.args[-1] == "11.000001"


def test_retry_after_attachment_failure_does_not_repost_card(tmp_path):
    queue = Outbox(tmp_path / "slack.sqlite3")
    settings = Settings(active=True, destinations={"patrol": Destination("C000000002")})
    client = Mock()
    client.post.return_value = "11.000001"
    client.upload.side_effect = [DeliveryError("rate limited", retry_after=50), None]
    render = lambda _job: Delivery({"text": "fixture"}, [{"filename": "coarse.gpx", "content": "example"}])
    assert queue.enqueue("run-1", "patrol", "patrol", {}, now=1, due=1)
    assert work_once(settings, queue, render, client, clock=lambda: 1)
    assert not work_once(settings, queue, render, client, clock=lambda: 50)
    assert work_once(settings, queue, render, client, clock=lambda: 51)
    client.post.assert_called_once()
    assert client.upload.call_count == 2


def test_expired_claim_is_never_blindly_retried(tmp_path):
    queue = Outbox(tmp_path / "slack.sqlite3")
    assert queue.enqueue("run-1", "finished", "alerts", {}, now=1, due=1)
    assert queue.claim(1)
    assert queue.claim(301) is None
    assert not queue.enqueue("run-1", "finished", "alerts", {}, now=100_000, due=100_000)
    assert queue.enqueue("run-1", "finished", "alerts", {}, now=100_000, due=100_000, force=True)


def test_dry_run_serializes_without_client():
    result = json.loads(dry_run(Delivery({"text": "fixture card"}), "alerts"))
    assert result == {"purpose": "alerts", "message": {"text": "fixture card"}, "attachments": []}
