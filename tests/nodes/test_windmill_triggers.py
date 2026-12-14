"""Run the checked-in Python wrappers with stubbed services and mapped flow inputs."""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.crm import lifecycle


FLOW = json.loads((Path(__file__).resolve().parents[2] / "windmill/daily_pipeline.flow.json").read_text())


def run_node(node_id, inputs):
    node = next(n["value"] for n in FLOW["value"]["modules"] if n["id"] == node_id)
    args = {}
    for arg, transform in node["input_transforms"].items():
        assert transform["expr"] == f"flow_input.{arg}"
        args[arg] = inputs.get(arg)
    namespace = {}
    exec(compile(node["content"], node_id, "exec"), namespace)
    return namespace["main"](**args)


@pytest.mark.parametrize("inputs", [
    FLOW["triggers"]["webhook_funding"]["sample_body"],
    {"funding_event": {}}, {"event": {}}, {"event": {"company": "Demo"}},
    {"mode": "funding_poll"}, {"mode": "unipile_engagement"},
])
def test_realtime_never_drains_unrelated_followups(monkeypatch, inputs):
    followups = Mock(return_value=[{"_followup": True}])
    monkeypatch.setattr(lifecycle, "main", followups)
    assert run_node("load_lifecycle", inputs) == []
    followups.assert_not_called()


def test_daily_batch_loads_followups_once(monkeypatch):
    inputs = FLOW["schedule"]["args"]
    followups = Mock(return_value=[{"_followup": True}])
    monkeypatch.setattr(lifecycle, "main", followups)
    assert run_node("load_lifecycle", inputs) == [{"_followup": True}]
    followups.assert_called_once_with()
