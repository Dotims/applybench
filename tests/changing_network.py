"""Uses forms while network interfaces come and go. Run it in a network of its own."""

import asyncio
import subprocess
import sys
from collections import Counter

import httpx
from playwright.async_api import Browser, async_playwright
from playwright.async_api import Error as BrowserError

from applybench.arena.app import NewEpisode
from applybench.runner import DROPPED, arena, control_client
from tests.helpers import components

CHURN = """
while :; do
  ip link add va type veth peer name vb && ip addr add 10.9.9.1/24 dev va
  ip link set va up && ip link set vb up; sleep 0.2
  ip link del va; sleep 0.2
done
"""


async def visit(browser: Browser, control: httpx.AsyncClient, room: asyncio.Semaphore) -> str:
    """What does not work on a freshly opened form, or nothing."""
    made = await control.post("/api/episodes", json=components(framed=False).ref.model_dump())
    address = NewEpisode.model_validate(made.json()).brief.start_url + "apply"
    async with room:
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.goto(address)
        except BrowserError as failure:
            await context.close()
            # A page that got lost itself is the business of the runner.
            return "" if DROPPED in str(failure) else str(failure)
        broken = []
        if not await page.evaluate("Boolean(window.arena)"):
            broken.append("nothing records the changes")
        button = page.locator(".picks button").first
        await button.click()
        if await button.get_attribute("aria-pressed") != "true":
            broken.append("a button does nothing")
        await page.locator('[role="combobox"]').first.fill("a")
        try:
            await page.locator('[role="option"]').first.wait_for(timeout=5000)
        except BrowserError:
            broken.append("a list stays empty")
        await context.close()
        return ", ".join(broken)


async def main(visits: int, *, churn: bool) -> int:
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)  # noqa: ASYNC221, S607
    changes = await asyncio.create_subprocess_shell(CHURN if churn else "sleep 600")
    try:
        async with (
            arena("token") as origin,
            control_client(origin, "token") as control,
            async_playwright() as playwright,
        ):
            browser = await playwright.chromium.launch(headless=True)
            room = asyncio.Semaphore(4)
            found = await asyncio.gather(*(visit(browser, control, room) for _ in range(visits)))
            await browser.close()
    finally:
        changes.kill()
    broken = Counter(filter(None, found))
    print(f"{broken.total()} of {visits} forms were broken: {dict(broken)}")
    return min(broken.total(), 100)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(int(sys.argv[1]), churn="calm" not in sys.argv)))
