import asyncio

import pytest

from applybench.netguard import Sinkhole, browser_args, inside, site
from applybench.runner import free_port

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
    async with Sinkhole(free_port()) as sinkhole:
        tunnel = await ask(sinkhole.port, b"CONNECT careers.example.com:443 HTTP/1.1\r\n\r\n")
        plain = await ask(sinkhole.port, b"GET http://192.0.2.1:8080/x HTTP/1.1\r\n\r\n")
        noise = await ask(sinkhole.port, b"\x16\x03\x01 not http\r\n")

        assert tunnel.startswith(b"HTTP/1.1 403")
        assert plain.startswith(b"HTTP/1.1 403")
        assert noise.startswith(b"HTTP/1.1 403")
        assert sinkhole.drain() == {"careers.example.com", "192.0.2.1:8080", "unknown"}
        assert sinkhole.drain() == set()
