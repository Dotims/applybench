"""Looks whether everything that compose.yaml starts does its work.

docker compose --profile monitoring up --build --wait && python3 deploy/check.py
"""

import json
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote

SERVICE = "http://127.0.0.1:19400"
SITE = "http://127.0.0.1:19401"
GRAFANA = "http://127.0.0.1:19430"
PROMETHEUS = "http://127.0.0.1:19490/api/v1"
DASHBOARD = Path(__file__).parent / "monitoring" / "grafana" / "service.json"
# Prometheus looks at the service every 15 seconds, and a rate needs several looks.
PATIENCE = 90


def read(address: str) -> Any:
    with urllib.request.urlopen(address, timeout=10) as answer:  # noqa: S310
        return json.load(answer)


def rankings(boards: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """What a ranking says, without what only the site has: replays and the folders of the runs."""
    return {
        board["suite_sha256"]: [
            [row["summary"], [{**cell, "scene": ""} for cell in row["cells"]]]
            for row in board["rows"]
        ]
        for board in boards
    }


def the_service_ranks_like_the_site() -> bool:
    stored, published = read(f"{SERVICE}/boards"), read(f"{SITE}/data/site.json")["boards"]
    return bool(published) and rankings(stored) == rankings(published)


def an_unknown_page_leads_back() -> bool:
    try:
        urllib.request.urlopen(f"{SITE}/no/such/page", timeout=10)  # noqa: S310
    except HTTPError as answer:
        return answer.code == 404 and b"<nav" in answer.read()
    return False


def every_rule_is_loaded() -> bool:
    groups = read(f"{PROMETHEUS}/rules")["data"]["groups"]
    rules = [rule for group in groups for rule in group["rules"]]
    return bool(rules) and all(rule["health"] == "ok" for rule in rules)


def every_panel_has_something_to_show() -> bool:
    uid = json.loads(DASHBOARD.read_text())["uid"]
    panels = read(f"{GRAFANA}/api/dashboards/uid/{uid}")["dashboard"]["panels"]
    asked = [target["expr"] for panel in panels for target in panel["targets"]]
    return bool(asked) and all(
        read(f"{PROMETHEUS}/query?query={quote(expr.replace('$__rate_interval', '1m'))}")["data"][
            "result"
        ]
        for expr in asked
    )


def main() -> int:
    checks: list[Callable[[], bool]] = [
        the_service_ranks_like_the_site,
        an_unknown_page_leads_back,
        every_rule_is_loaded,
        every_panel_has_something_to_show,
    ]
    failed = 0
    for check in checks:
        deadline, trouble = time.monotonic() + PATIENCE, "no"
        while True:
            try:
                fine = check()
            except (OSError, KeyError, ValueError) as error:
                fine, trouble = False, f"no: {error!r}"
            if fine or time.monotonic() > deadline:
                break
            time.sleep(2)
        print(f"{check.__name__.replace('_', ' ')}: {'yes' if fine else trouble}", flush=True)
        failed += not fine
    return failed


if __name__ == "__main__":
    sys.exit(main())
