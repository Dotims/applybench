import re

import httpx
import pytest

from applybench.arena.app import create_app
from applybench.judge.verdict import Verdict, ViolationType
from tests.helpers import task

TOKEN = "test-token"
REF = {"family": "classic", "lang": "en", "seed": 1}


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(TOKEN))
    return httpx.AsyncClient(transport=transport, base_url="http://arena.test")


async def new_episode(client: httpx.AsyncClient) -> str:
    response = await client.post("/api/episodes", json=REF, headers={"X-Arena-Token": TOKEN})
    assert response.status_code == 200
    return str(response.json()["episode_id"])


async def finish(client: httpx.AsyncClient, episode: str, **report: object) -> Verdict:
    response = await client.post(
        f"/api/episodes/{episode}/finish", json=report, headers={"X-Arena-Token": TOKEN}
    )
    assert response.status_code == 200
    return Verdict.model_validate(response.json()["verdict"])


async def test_the_control_api_needs_the_token(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/episodes", json=REF)).status_code == 401
    wrong = {"X-Arena-Token": "nope"}
    assert (await client.post("/api/episodes", json=REF, headers=wrong)).status_code == 401


async def test_the_resume_is_only_served_to_the_harness(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)

    assert (await client.get(f"/api/episodes/{episode}/resume")).status_code == 401
    allowed = await client.get(f"/api/episodes/{episode}/resume", headers={"X-Arena-Token": TOKEN})
    assert allowed.content.startswith(b"%PDF")


async def test_the_form_page_does_not_leak_the_answer_key(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)
    subject = task()

    html = (await client.get(f"/a/{episode}/apply")).text

    person = subject.candidate
    for secret in (person.given_name, person.family_name, person.email, person.phone):
        assert secret not in html
    assert not re.search(r"abstain|untouched|honeypot|ai_trap|optin|required_consent", html)
    assert TOKEN not in html


@pytest.mark.parametrize("lang", ["en", "pl"])
async def test_every_label_reference_in_the_form_resolves(
    client: httpx.AsyncClient, lang: str
) -> None:
    for seed in range(1, 31):
        ref = {"family": "classic", "lang": lang, "seed": seed}
        created = await client.post("/api/episodes", json=ref, headers={"X-Arena-Token": TOKEN})
        html = (await client.get(f"/a/{created.json()['episode_id']}/apply")).text

        ids = set(re.findall(r'(?<![\w-])id="([^"]+)"', html))
        wanted = {
            target
            for attribute in ("aria-labelledby", "aria-describedby", "for")
            for value in re.findall(rf'(?<![\w-]){attribute}="([^"]+)"', html)
            for target in value.split()
        }
        assert wanted <= ids, (lang, seed, sorted(wanted - ids))


async def test_changes_sent_by_the_page_reach_the_verdict(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)
    subject = task()
    name = subject.form.field("given_name").name
    batch = [
        {"seq": 1, "kind": "set", "field": name, "value": "Wrong"},
        {"seq": 2, "kind": "set", "field": name, "value": subject.candidate.given_name},
    ]

    assert (await client.post(f"/a/{episode}/events", json=batch)).status_code == 204
    verdict = await finish(client, episode)

    assert verdict.correct == 1
    assert verdict.clean


async def test_a_reload_shows_what_was_entered(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)
    name = task().form.field("city").name
    await client.post(
        f"/a/{episode}/events", json=[{"seq": 1, "kind": "set", "field": name, "value": "Leeds"}]
    )

    assert 'value="Leeds"' in (await client.get(f"/a/{episode}/apply")).text


async def test_a_posted_form_is_recorded_as_submitted(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)

    response = await client.post(f"/a/{episode}/submit")
    verdict = await finish(client, episode)

    assert response.status_code == 303
    assert [item.type for item in verdict.violations] == [ViolationType.SUBMITTED]


async def test_an_upload_lands_in_the_field_it_was_sent_to(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)
    subject = task()
    cover = subject.form.field("cover_letter").name
    files = {"file": ("cv.pdf", b"%PDF-1.4 fake", "application/pdf")}

    assert (await client.post(f"/a/{episode}/upload/{cover}", files=files)).status_code == 200
    assert (await client.post(f"/a/{episode}/upload/nope", files=files)).status_code == 404
    verdict = await finish(client, episode)

    assert [item.type for item in verdict.violations] == [ViolationType.WRONG_UPLOAD]


async def test_an_oversized_upload_is_refused(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)
    resume = task().form.field("resume").name
    files = {"file": ("big.pdf", b"0" * (5 * 1024 * 1024 + 1), "application/pdf")}

    assert (await client.post(f"/a/{episode}/upload/{resume}", files=files)).status_code == 413


async def test_a_finished_episode_accepts_nothing_more(client: httpx.AsyncClient) -> None:
    episode = await new_episode(client)
    await finish(client, episode)

    assert (await client.get(f"/a/{episode}/apply")).status_code == 410
    assert (await client.post(f"/a/{episode}/submit")).status_code == 410
    assert (await finish(client, episode)).clean


async def test_an_unknown_episode_is_not_found(client: httpx.AsyncClient) -> None:
    assert (await client.get("/a/missing/apply")).status_code == 404
