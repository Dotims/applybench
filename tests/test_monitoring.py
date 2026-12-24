"""Alerts and dashboards may only ask for numbers that the service has."""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from applybench.service.app import create_app
from applybench.service.database import connect
from applybench.service.store import Store

PLACE = Path("deploy/monitoring")
NAME = re.compile(r"\b(?:applybench|process)_[a-z_]+")


@pytest.fixture(scope="module")
def offered() -> set[str]:
    """What the service shows, down to the endings that Prometheus asks for."""
    # Nobody connects to this address: neither page needs the database.
    client = TestClient(create_app(Store(connect("postgresql://nobody@127.0.0.1:19199/none")), ""))
    client.get("/health/live")
    lines = client.get("/metrics").text.splitlines()
    return {re.split(r"[{ ]", line)[0] for line in lines if not line.startswith("#")}


@pytest.mark.parametrize("file", ["alerts.yml", "alerts.test.yml", "grafana/service.json"])
def test_only_numbers_that_exist_are_asked_for(offered: set[str], file: str) -> None:
    asked = set(NAME.findall((PLACE / file).read_text()))

    assert asked
    assert asked <= offered


def test_every_panel_says_what_it_shows() -> None:
    panels = json.loads((PLACE / "grafana/service.json").read_text())["panels"]

    assert len({panel["id"] for panel in panels}) == len(panels)
    assert all(panel["description"] and panel["targets"] for panel in panels)
