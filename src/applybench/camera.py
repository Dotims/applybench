"""Pictures of the window, for whoever looks at a run later. They are taken only when asked for."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from collections.abc import Mapping, Sequence
from contextlib import suppress
from pathlib import Path

from opentelemetry.trace import Span
from playwright.async_api import (
    BrowserContext,
    CDPSession,
    FloatRect,
    Frame,
    Locator,
    Page,
    Request,
)
from playwright.async_api import Error as BrowserError

BEFORE = "applybench.frame.before"
AFTER = "applybench.frame.after"
BOX = "applybench.frame.box"
CHANGED = "applybench.frame"
QUALITY = 75
# Seconds after which a run goes on without the picture.
PATIENCE = 3.0
# The form reports a change before the browser has painted it.
PAINT = 0.05

Seen = Mapping[str, str | Sequence[float]]


class Camera:
    """Sees only what the window shows. A picture of the whole page would resize the page."""

    def __init__(self, folder: Path, run: Span) -> None:
        self._folder = folder
        self._run = run
        self._sessions: dict[Page, CDPSession] = {}
        self._acting = False
        # Where the form reported a change, of which field, and when.
        self._reported: tuple[Frame, str, int] | None = None
        self._following: asyncio.Task[None] | None = None
        folder.mkdir(parents=True, exist_ok=True)

    async def aim(self, page: Page, place: Locator | None) -> Seen:
        """The window before an action, and where in it the action goes."""
        self._acting = True
        box: Sequence[float] = ()
        if place is not None:
            with suppress(BrowserError):
                await place.scroll_into_view_if_needed(timeout=1000)
                found = await place.bounding_box(timeout=1000)
                box = _rounded(found) if found else ()
        return {BEFORE: await self._picture(page), BOX: box}

    async def look(self, page: Page) -> Seen:
        """The window after the action."""
        self._acting = False
        return {AFTER: await self._picture(page)}

    def watch(self, context: BrowserContext) -> None:
        """For agents with tools of their own: a picture whenever the form reports a change."""
        context.on("request", self._noticed)

    def _noticed(self, request: Request) -> None:
        if self._acting or request.method != "POST" or not request.url.endswith("/events"):
            return
        (*_, last) = request.post_data_json or [{}]
        self._reported = (request.frame, str(last.get("field", "")), time.time_ns())
        if self._following is None or self._following.done():
            self._following = asyncio.create_task(self._follow())

    async def _follow(self) -> None:
        while self._reported:
            (frame, field, at), self._reported = self._reported, None
            await asyncio.sleep(PAINT)
            with suppress(BrowserError):
                shown: Seen = {
                    AFTER: await self._picture(frame.page),
                    BOX: await _row(frame, field),
                }
                self._run.add_event(CHANGED, shown, at)

    async def close(self) -> None:
        if self._following:
            await asyncio.wait({self._following}, timeout=PATIENCE)
            self._following.cancel()

    async def _picture(self, page: Page) -> str:
        """The name of the file, or nothing. What looks the same twice is kept once."""
        try:
            data = await asyncio.wait_for(self._shoot(page), PATIENCE)
        except (BrowserError, TimeoutError):
            return ""
        name = f"{hashlib.sha256(data).hexdigest()[:16]}.webp"
        (self._folder / name).write_bytes(data)
        return name

    async def _shoot(self, page: Page) -> bytes:
        if page not in self._sessions:
            self._sessions[page] = await page.context.new_cdp_session(page)
        # Playwright's own screenshot hides the caret and stops animations, which a page can notice.
        shot = await self._sessions[page].send(
            "Page.captureScreenshot", {"format": "webp", "quality": QUALITY}
        )
        return base64.b64decode(shot["data"])


async def _row(frame: Frame, field: str) -> Sequence[float]:
    """Where the window shows a field with its label. Nothing when it is somewhere else."""
    named = f'[name="{field}"], [data-field="{field}"]'
    control = await frame.query_selector(named) if field else None
    if control is None:
        return ()
    row = await control.evaluate_handle("(control) => control.closest('.row') ?? control")
    element, window = row.as_element(), frame.page.viewport_size
    found = await element.bounding_box() if element else None
    if found is None or window is None or not 0 <= found["y"] < window["height"]:
        return ()
    return _rounded(found)


def _rounded(box: FloatRect) -> Sequence[float]:
    return [round(side, 1) for side in (box["x"], box["y"], box["width"], box["height"])]
