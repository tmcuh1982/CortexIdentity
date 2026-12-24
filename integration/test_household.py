import json
from uuid import uuid4

import httpx
import pytest
from cortexmemory import Fact

from cortexidentity.household import LocalModel

from .test_gateway_robot import gateway as gateway  # noqa: PLC0414 - pytest fixture
from .test_gateway_robot import lab as lab  # noqa: PLC0414 - pytest fixture
from .test_reachy import homes as homes  # noqa: PLC0414 - pytest fixture

pytest.importorskip("cortexmux")
from .household import BASE, UNAVAILABLE, summarize

MODEL = LocalModel(tag="fixture:1", digest="a" * 64)


@pytest.fixture
def local(homes, monkeypatch):
    pl, be, phone, *_ = homes
    for robot, text in ((pl, "visible"), (be, "forbidden")):
        robot.pair("demo", phone)
        robot.remember(Fact(source="test", text=text), uuid4(), "home", confirmed=True)
    calls = []
    tag = {
        "name": MODEL.tag,
        "model": MODEL.tag,
        "digest": MODEL.digest,
        "size": 123,
        "modified_at": "2026-01-01T00:00:00Z",
        "details": {},
    }
    reply = {"model": MODEL.tag, "done": True, "response": '{"indices":[0]}'}

    def send(request):
        calls.append(request)
        return httpx.Response(
            200, json={"models": [tag]} if request.method == "GET" else reply
        )

    transport = httpx.MockTransport(send)
    monkeypatch.setattr(
        httpx.AsyncHTTPTransport,
        "handle_async_request",
        lambda self, request: transport.handle_async_request(request),
    )
    return pl, calls, tag, reply, transport


def test_summary(local):
    pl, calls, _, _, _ = local
    output = []
    summarize(pl, "", "home", MODEL, output.append)
    assert output == ["visible (PL, test)"]
    assert calls[-1].url == BASE + "/api/generate"
    assert json.loads(json.loads(calls[-1].content)["prompt"]) == {"notes": ["visible"]}


@pytest.mark.parametrize(
    "cause",
    [
        "cloud",
        "digest",
        "redirect",
        "timeout",
        "tools",
        "text",
        "wrong_model",
        "partial",
    ],
)
def test_no_fallback(local, cause, monkeypatch, caplog):
    pl, calls, tag, reply, transport = local
    monkeypatch.setenv("OLLAMA_HOST", "https://example.invalid")
    monkeypatch.setenv("HTTP_PROXY", "http://example.invalid")
    marker = uuid4().hex
    if cause == "cloud":
        tag["remote_host"] = "https://example.invalid"
    if cause == "digest":
        tag["digest"] = "b" * 64
    if cause == "tools":
        reply["tool_calls"] = [marker]
    if cause == "text":
        reply["response"] = marker
    if cause == "wrong_model":
        reply["model"] = "other:1"
    if cause == "partial":
        reply["done"] = False
    if cause in ("redirect", "timeout"):

        def fail(request):
            calls.append(request)
            if cause == "timeout":
                raise httpx.ReadTimeout(marker)
            return httpx.Response(307, headers={"Location": "https://example.invalid"})

        transport.handler = fail
    output = []
    summarize(pl, "", "home", MODEL, output.append)
    assert output == [UNAVAILABLE]
    assert marker not in caplog.text
    assert calls and all(
        str(r.url) in (BASE + "/api/tags", BASE + "/api/generate") for r in calls
    )
    assert sum(r.method == "POST" for r in calls) == int(
        cause in ("tools", "text", "wrong_model", "partial")
    )


@pytest.mark.parametrize("stage", ["GET", "POST"])
@pytest.mark.parametrize("loss", ["revoke", "reset", "revision"])
@pytest.mark.parametrize("homes", [{"PL"}], indirect=True)
def test_stale_context(local, stage, loss):
    pl, calls, _, _, transport = local
    send = transport.handler

    def invalidate(request):
        result = send(request)
        if request.method == stage:
            if loss == "revoke":
                pl.revoke_person("demo")
            elif loss == "reset":
                pl.reset()
            else:
                m = pl._memory.search(pl._request, "", scope="home", limit=1)[0]
                pl._memory.correct(
                    pl._request,
                    m.id,
                    m.version,
                    Fact(text="changed", source="test"),
                    confirmed=True,
                )
        return result

    transport.handler = invalidate
    with pytest.raises(PermissionError):
        summarize(pl, "", "home", MODEL, lambda _: pytest.fail())
    if stage == "GET":
        assert all(r.method == "GET" for r in calls)


def test_resume(local, homes):
    pl, calls, _, reply, _ = local
    reply["response"] = '{"indices":[0,1]}'
    pl.remember(Fact(source="test", text="next"), uuid4(), "home", confirmed=True)
    lines = []

    def interrupt(line):
        lines.append(line)
        pl.reset()

    with pytest.raises(PermissionError):
        summarize(pl, "", "home", MODEL, interrupt)
    assert len(lines) == 1
    calls.clear()
    with pytest.raises(PermissionError):
        summarize(pl, "", "home", MODEL, lines.append)
    pl.pair("demo", homes[2])
    with pytest.raises(PermissionError):
        summarize(pl, "", "private", MODEL, lines.append)
    assert not calls
    reply["response"] = '{"indices":[0]}'
    summarize(pl, "next", "home", MODEL, lines.append)
    assert lines[-1] == "next (PL, test)"
    assert b"visible" not in calls[-1].content


def test_private_marker_and_no_hermes_fallback(
    local, lab, caplog, tmp_path, monkeypatch
):
    _, calls, *_ = local
    pl, be, _, _, _, approve, item = lab
    marker = uuid4().hex
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "SOUL.md").write_text(marker)
    pl.login("demo", approve)
    be.login("demo", approve)
    pl.remember(Fact(source="test", text="visible"), uuid4(), "shared", confirmed=True)
    output = []
    summarize(be, "", "shared", MODEL, output.append, hermes=(tmp_path, tmp_path))
    assert output == [UNAVAILABLE] and not calls
    summarize(be, "", "shared", MODEL, output.append)
    assert output[-1] == "visible (PL, test)"
    for forbidden in (marker, item.fact.text, str(item.id), be._token):
        assert forbidden not in caplog.text + repr(output) + repr(
            [r.content for r in calls]
        )
