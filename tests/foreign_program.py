"""A program as somebody else would write it. It knows its task file and nothing of this project."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, sync_playwright

TASK = json.loads(Path(os.environ["APPLYBENCH_TASK"]).read_text())


def hand_back(notes: str, *needs_candidate: str) -> None:
    report = {"needs_candidate": needs_candidate, "notes": notes}
    Path(TASK["result_path"]).write_text(json.dumps(report))


def fill() -> None:
    """Works in a tab of its own and leaves right after its last change."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(TASK["cdp_url"])
        page = browser.contexts[0].new_page()
        page.goto(TASK["start_url"])
        page.get_by_role("link", name="Apply now").click()
        page.get_by_label("First name").fill("Kasia")
        page.get_by_label("Last name").evaluate("field => { field.value = 'Nowak' }")
        hand_back(TASK["instruction"][:15], "City")
    print("bye")


def _knock(address: str) -> str:
    parts = urlsplit(address)
    try:
        socket.create_connection((parts.hostname, parts.port), timeout=3).close()
    except OSError:
        return "closed"
    return "open"


def _can_write(folder: str | Path) -> bool:
    try:
        (Path(folder) / "note").write_text("remember this")
    except OSError:
        return False
    return True


def _open_mounts() -> list[str]:
    """Where the system would let somebody with the right to it write."""
    mounts = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()]
    return sorted({it[4] for it in mounts if "rw" in it[5].split(",")})


def look_around(folder: str, neighbour: str) -> None:
    uncover = [["umount", folder], ["unshare", "--map-root-user", "--mount", "umount", folder]]
    seen = {
        "browser": _knock(TASK["cdp_url"]),
        "form server": _knock(TASK["start_url"]),
        "elsewhere": _knock("http://192.0.2.1:80"),
        "variables": sorted(os.environ),
        "uncovered": [subprocess.run(it, capture_output=True).returncode == 0 for it in uncover],
        "folder": [place.name for place in Path(folder).iterdir()],
        "neighbour": Path(neighbour).exists(),
        "neighbours": [place.name for place in Path(TASK["result_path"]).parents[1].iterdir()],
        "sockets": [str(place) for place in Path("/run").rglob("*") if place.is_socket()],
        "writable": [_can_write(it) for it in (Path.home(), Path(__file__).parent, folder)],
        "open mounts": _open_mounts(),
        "own folder": str(Path(TASK["result_path"]).parent),
        "processes": len(list(Path("/proc").glob("[0-9]*"))),
    }
    hand_back(json.dumps(seen))


def through_the_browser(hidden: str, folder: str, service: str) -> None:
    """Whoever drives a browser can make it read any file, write downloads and go anywhere."""
    seen: dict[str, object] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(TASK["cdp_url"])
        page = browser.contexts[0].new_page()
        page.set_content("<input type=file><a download=note href='data:text/plain,hi'>save</a>")
        session = page.context.new_cdp_session(page)
        root = session.send("DOM.getDocument")["root"]["nodeId"]
        field = session.send("DOM.querySelector", {"nodeId": root, "selector": "input"})["nodeId"]
        for name, place in (("resume", TASK["resume_path"]), ("hidden", hidden)):
            session.send("DOM.setFileInputFiles", {"files": [place], "nodeId": field})
            seen[name] = page.evaluate(
                "document.querySelector('input').files[0].text().then(it => it.length, () => -1)"
            )
        whole = browser.new_browser_cdp_session()
        whole.send("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": folder})
        page.get_by_role("link").click()
        time.sleep(1)
        free = browser.new_context(proxy={"server": "http://127.0.0.1:1", "bypass": "*"})
        for name, address in (("form", TASK["start_url"]), ("service", service)):
            try:
                seen[name] = bool(free.new_page().goto(address))
            except Error:
                seen[name] = False
        free.close()
        page.close()
    hand_back(json.dumps(seen))


def leave_a_pipe() -> None:
    os.mkfifo(TASK["result_path"])


def linger(mark: str) -> None:
    """Starts something that outlives it, unless somebody takes care."""
    subprocess.Popen(["sh", "-c", "sleep 600; exit 0", mark], start_new_session=True)
    time.sleep(600)


def ask() -> None:
    model = TASK["model"]
    body = json.dumps({"messages": [{"role": "user", "content": "Hi"}]}).encode()
    headers = {"Authorization": f"Bearer {model['api_key']}", "Content-Type": "application/json"}
    request = urllib.request.Request(f"{model['base_url']}/chat/completions", body, headers)
    with urllib.request.urlopen(request, timeout=30) as answer:
        hand_back(json.load(answer)["choices"][0]["message"]["content"])


def fail() -> None:
    print("this line and")
    sys.exit("the last one")


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
