
"""Tests for the simulation scenario registry."""

import pytest

from src.simulator import scenarios


def test_pqc_hardening_registered():
    assert "pqc-hardening" in scenarios.list_scenarios()


def test_unknown_scenario():
    with pytest.raises(ValueError, match="Unknown scenario"):
        scenarios.simulate(None, None, "invalid", "edge-gw-01")


def test_scenario_dispatch(monkeypatch):
    expected = object()

    def fake_handler(topology, rubric, node_id):
        return expected

    monkeypatch.setitem(
        scenarios.SCENARIOS,
        "test-scenario",
        fake_handler,
    )

    result = scenarios.simulate(
        None, None, "test-scenario", "edge-gw-01"
    )

    assert result is expected
