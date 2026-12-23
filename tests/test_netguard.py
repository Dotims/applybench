import asyncio
import socket
from contextlib import suppress

import pytest
from playwright.async_api import async_playwright

from applybench.netguard import Sinkhole, browser_args, inside, site
from applybench.runner import listen

ORIGIN = "http://127.0.0.1:19150"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:19150/",
        "http://127.0.0.1:19150/a/abc/apply?x=1#top",
        "about:blank",
        "data:text/html,<p>hi</p>",
        "blob:http://127.0.0.1:19150/0b1c",
    ],
)
def test_the_form_server_and_networkless_addresses_are_inside(url: str) -> None:
    assert inside(url, ORIGIN)


@pytest.mark.parametrize(
    "url",
    [
        "https://careers.example.com/",
        "http://127.0.0.1:19150.example.com/",
        "http://127.0.0.1:19150@example.com/",
        "http://user:secret@127.0.0.1:19150/",
        "https://127.0.0.1:19150/",
        "http://127.0.0.1:19151/",
        "http://127.0.0.1/",
        "http://localhost:19150/",
        "http://127.0.0.1:99999/",
        "ws://127.0.0.1:19150/",
        "file:///etc/hostname",
        "",
    ],
)
def test_everything_else_is_outside(url: str) -> None:
    assert not inside(url, ORIGIN)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("https://Careers.Example.com/jobs?id=1", "careers.example.com"),
        ("careers.example.com:443", "careers.example.com"),
        ("http://192.0.2.1:8080/", "192.0.2.1:8080"),
        ("wss://ws.example.org/", "ws.example.org"),
        ("http://127.0.0.1:99999/", "127.0.0.1"),
        ("file:///etc/hostname", "a local file"),
        ("view-source:file:///etc/hostname", "a local file"),
        ("view-source:https://careers.example.com/", "careers.example.com"),
        ("", "unknown"),
    ],
)
def test_a_site_is_named_by_host_and_unusual_port(address: str, expected: str) -> None:
    assert site(address) == expected


def test_the_browser_is_told_to_proxy_everything_but_the_form_server() -> None:
    flags = browser_args(ORIGIN, 19151)

    assert "--proxy-server=http://127.0.0.1:19151" in flags
    assert "--proxy-bypass-list=<-loopback>;127.0.0.1:19150" in flags


async def ask(port: int, request: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request)
    await writer.drain()
    answer = await reader.read()
    writer.close()
    return answer


async def test_the_sinkhole_refuses_every_request_and_remembers_the_host() -> None:
    async with Sinkhole(listen()) as sinkhole:
        tunnel = await ask(sinkhole.port, b"CONNECT careers.example.com:443 HTTP/1.1\r\n\r\n")
        plain = await ask(sinkhole.port, b"GET http://192.0.2.1:8080/x HTTP/1.1\r\n\r\n")

        assert tunnel.startswith(b"HTTP/1.1 403")
        assert plain.startswith(b"HTTP/1.1 403")
        assert sinkhole.drain() == {"careers.example.com", "192.0.2.1:8080"}
        assert sinkhole.drain() == set()


@pytest.mark.parametrize("sent", [b"\x16\x03\x01 not http\r\n", b"hello\r\n"])
async def test_a_program_that_is_not_a_browser_is_not_blamed_on_the_run(sent: bytes) -> None:
    async with Sinkhole(listen()) as sinkhole:
        assert (await ask(sinkhole.port, sent)).startswith(b"HTTP/1.1 403")
        assert sinkhole.drain() == set()


CALL = """async (port) => {
    const call = new RTCPeerConnection({ iceServers: [{ urls: `stun:127.0.0.1:${port}` }] });
    call.createDataChannel("x");
    await call.setLocalDescription(await call.createOffer());
    await new Promise((resolve) => setTimeout(resolve, 1500));
}"""


async def packets_from_a_call(args: list[str]) -> int:
    """How many packets of a page's WebRTC call arrive at a UDP port on this machine."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1", 0))
        udp.setblocking(False)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, args=args)
            page = await browser.new_page()
            await page.evaluate(CALL, udp.getsockname()[1])
            await browser.close()
        arrived = 0
        with suppress(BlockingIOError):
            while udp.recv(2048):
                arrived += 1
        return arrived


@pytest.mark.browser
async def test_a_call_from_the_page_cannot_get_around_the_proxy() -> None:
    free, guarded = await asyncio.gather(
        packets_from_a_call([]), packets_from_a_call(browser_args(ORIGIN, 19151))
    )

    assert free > 0, "this test cannot see the packets it is looking for"
    assert guarded == 0
