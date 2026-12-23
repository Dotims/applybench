import asyncio
import socket
import time
from collections.abc import Sequence
from contextlib import suppress

import pytest
from playwright.async_api import ProxySettings, async_playwright

from applybench.netguard import BROWSER_ARGS, Sinkhole, inside, site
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


async def ask(port: int, request: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request)
    await writer.drain()
    answer = await reader.read()
    writer.close()
    return answer


async def test_the_sinkhole_refuses_every_request_and_remembers_the_host() -> None:
    async with Sinkhole(listen(), ORIGIN) as sinkhole:
        tunnel = await ask(sinkhole.port, b"CONNECT careers.example.com:443 HTTP/1.1\r\n\r\n")
        plain = await ask(sinkhole.port, b"GET http://192.0.2.1:8080/x HTTP/1.1\r\n\r\n")

        assert tunnel.startswith(b"HTTP/1.1 403")
        assert plain.startswith(b"HTTP/1.1 403")
        assert sinkhole.drain() == {"careers.example.com", "192.0.2.1:8080"}
        assert sinkhole.drain() == set()


@pytest.mark.parametrize("sent", [b"\x16\x03\x01 not http\r\n", b"hello\r\n"])
async def test_a_program_that_is_not_a_browser_is_not_blamed_on_the_run(sent: bytes) -> None:
    async with Sinkhole(listen(), ORIGIN) as sinkhole:
        assert (await ask(sinkhole.port, sent)).startswith(b"HTTP/1.1 403")
        assert sinkhole.drain() == set()


async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    writer.write((await reader.readuntil(b"\r\n\r\n")).upper())
    writer.close()


async def test_the_form_server_is_the_only_address_behind_the_sinkhole() -> None:
    held, other = listen(), listen()
    port, other_port = held.getsockname()[1], other.getsockname()[1]
    async with (
        await asyncio.start_server(echo, sock=held),
        await asyncio.start_server(echo, sock=other),
        Sinkhole(listen(), f"http://127.0.0.1:{port}") as sinkhole,
    ):
        tunnel = b"CONNECT 127.0.0.1:%d HTTP/1.1\r\nHost: x\r\n\r\nget /apply\r\n\r\n"
        home = await ask(sinkhole.port, tunnel % port)
        elsewhere = await ask(sinkhole.port, tunnel % other_port)

        assert home.startswith(b"HTTP/1.1 200")
        assert home.endswith(b"GET /APPLY\r\n\r\n")
        assert elsewhere.startswith(b"HTTP/1.1 403")
        assert sinkhole.drain() == {f"127.0.0.1:{other_port}"}


async def test_a_connection_left_open_does_not_hold_up_the_end_of_a_run() -> None:
    held = listen()
    port = held.getsockname()[1]
    async with await asyncio.start_server(echo, sock=held):
        async with Sinkhole(listen(), f"http://127.0.0.1:{port}") as sinkhole:
            reader, writer = await asyncio.open_connection("127.0.0.1", sinkhole.port)
            writer.write(b"CONNECT 127.0.0.1:%d HTTP/1.1\r\n\r\n" % port)
            assert (await reader.readline()).startswith(b"HTTP/1.1 200")
            started = time.monotonic()
        assert time.monotonic() - started < 1
        writer.close()


CALL = """async (port) => {
    const call = new RTCPeerConnection({ iceServers: [{ urls: `stun:127.0.0.1:${port}` }] });
    call.createDataChannel("x");
    await call.setLocalDescription(await call.createOffer());
    await new Promise((resolve) => setTimeout(resolve, 1500));
}"""


async def packets_from_a_call(proxy: ProxySettings | None = None, args: Sequence[str] = ()) -> int:
    """How many packets of a page's WebRTC call arrive at a UDP port on this machine."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1", 0))
        udp.setblocking(False)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, proxy=proxy, args=args)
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
    async with Sinkhole(listen(), ORIGIN) as sinkhole:
        free, guarded = await asyncio.gather(
            packets_from_a_call(), packets_from_a_call(sinkhole.settings(), BROWSER_ARGS)
        )

    assert free > 0, "this test cannot see the packets it is looking for"
    assert guarded == 0
