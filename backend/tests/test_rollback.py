"""Rehearse deployment decisions with in-process Render and GitHub fixtures."""
from unittest.mock import Mock

import pytest

from ops import rollback


BASE = "https://app.example"
OLD, NEW = ("sha256:" + c * 64 for c in "ab")


@pytest.fixture
def releases(monkeypatch):
    history = [
        {"deploy": {"id": "dep-new", "status": "live", "image": {"sha": NEW}}},
        {"deploy": {"id": "dep-old", "status": "deactivated", "image": {"sha": OLD}}},
    ]
    bot = {"login": "github-actions[bot]"}
    github = Mock(side_effect=[
        [{"id": 1, "creator": bot, "environment": "sandbox", "payload": {"image_digest": OLD}}],
        [{"creator": bot, "state": "success", "environment_url": BASE}],
    ])
    render = Mock(side_effect=[history, history, {"id": "dep-restored"},
                              {"status": "live", "image": {"sha": OLD}}])
    monkeypatch.setattr(rollback, "github", github)
    monkeypatch.setattr(rollback, "render", render)
    monkeypatch.setattr(rollback, "healthy", Mock(side_effect=[False, True]))
    return render, github


def recover():
    rollback.recover("sandbox", BASE, "dep-new", NEW)


def test_one_rollback_checks_verified_digest_and_health(releases):
    render, _ = releases
    recover()
    assert render.call_args_list[2].args == ("", {"imageUrl": "ghcr.io/pulsebridge-dev/pulsebridge@" + OLD})
    assert render.call_count == 4 and rollback.healthy.call_count == 2


def test_unverified_image_not_restored(releases):
    render, github = releases
    github.side_effect = [[]]
    with pytest.raises(RuntimeError, match="verification"):
        recover()
    assert render.call_count == 1


def test_newer_deploy_prevents_rollback(releases):
    render, _ = releases
    with pytest.raises(RuntimeError, match="changed"):
        rollback.recover("sandbox", BASE, "dep-not-current", NEW)
    assert render.call_count == 1


def test_recovery_during_probes_requires_no_change(releases):
    render, _ = releases
    rollback.healthy.side_effect = [True]
    recover()
    render.assert_not_called()
