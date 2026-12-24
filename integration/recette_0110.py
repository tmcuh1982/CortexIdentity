"""Explicit offline release acceptance. Only synthetic records and mock HTTP."""

import json
from time import perf_counter
from uuid import uuid4

import pytest
from cortexmemory import Fact, Unavailable

from .test_gateway_robot import gateway as gateway  # noqa: PLC0414
from .test_gateway_robot import hardware as hardware  # noqa: PLC0414
from .test_gateway_robot import lab as lab  # noqa: PLC0414
from .test_household import MODEL, summarize
from .test_household import homes as homes  # noqa: PLC0414
from .test_household import local as local  # noqa: PLC0414


def test_cross_site_sources(lab, hardware, local, caplog):
    pl, be, _, _, _, approve, private = lab
    _, requests, *_ = local
    for robot in (pl, be):
        robot.login("demo", approve)
    marker = uuid4().hex
    pl.remember(Fact(text=marker, source="fixture"), uuid4(), "home", confirmed=True)
    elapsed = []
    for i in range(100):
        text = f"fixture{i:03}"
        start = perf_counter()
        pl.remember(
            Fact(text=text, source=f"source{i}"), uuid4(), "shared", confirmed=True
        )
        assert be.recall(text, "shared") == [f"{text} (PL, source{i})"]
        elapsed.append(perf_counter() - start)
    assert not be.recall(marker, "home")
    for i in range(30):
        text = f"fixture{i:03}"
        output = []
        summarize(be, text, "shared", MODEL, output.append)
        assert output == [f"{text} (PL, source{i})"]
        assert json.loads(json.loads(requests[-1].content)["prompt"]) == {
            "notes": [text]
        }
    before = len(requests)
    summarize(be, "absent", "shared", MODEL, lambda _: pytest.fail())
    assert len(requests) == before
    assert sum(r.method == "POST" for r in requests) == 30
    for forbidden in (marker, private.fact.text, str(private.id), pl._token, be._token):
        if forbidden in caplog.text or any(
            forbidden.encode() in r.content for r in requests
        ):
            pytest.fail("Forbidden marker", pytrace=False)
    assert hardware["a"]["purges"] == hardware["b"]["purges"] == 1
    print(
        f"100/100, p95 local passerelle {sorted(elapsed)[94] * 1000:.2f} ms, 30/30 sélections"
    )


@pytest.mark.parametrize("event", ["network", "device", "person"])
def test_stop_before_release(lab, hardware, local, event):
    pl, be, auth, memory, _, approve, _ = lab
    _, _, _, _, transport = local
    for robot in (pl, be):
        robot.login("demo", approve)
    key = pl.remember(
        Fact(text="fixture", source="test"), uuid4(), "shared", confirmed=True
    )
    memory.enqueue(be._request, key)
    send = transport.handler

    def interrupt(request):
        reply = send(request)
        if request.method == "POST":
            if event == "network":
                hardware["b"]["network"] = False
            elif event == "device":
                auth.revoke_device("b")
            else:
                auth.revoke("demo")
        return reply

    transport.handler = interrupt
    with pytest.raises(PermissionError):
        summarize(be, "fixture", "shared", MODEL, lambda _: pytest.fail())
    assert hardware["b"]["purges"] == 2
    with pytest.raises(Unavailable):
        memory.speak(be._request)
    if event == "person":
        with pytest.raises(PermissionError):
            pl.recall("", "shared")
    else:
        assert pl.recall("", "shared") == ["fixture (PL, test)"]


def test_natural_questions(lab, hardware, local):
    """Thirty controlled French questions. No question text in the stored answers."""
    pl, be, _, _, _, approve, _ = lab
    for robot in (pl, be):
        robot.login("demo", approve)
    cases = []
    for i, subject in enumerate(
        (
            "la lampe",
            "la valise",
            "la boussole",
            "la trousse",
            "la radio",
            "la guitare",
            "la boîte",
            "la carte",
            "la mallette",
            "la clé",
        )
    ):
        where = "Où est" if i % 2 else "Où se trouve"
        when = "Quand commence" if i % 2 else "À quelle heure commence"
        cases.extend(
            [
                (
                    f"{where} {subject} ?",
                    f"{subject.capitalize()} se trouve dans le casier {i}.",
                ),
                (
                    f"Quelle est la couleur de {subject} ?",
                    f"La couleur de {subject} est {'bleue' if i % 2 else 'verte'}.",
                ),
                (f"{when} l’atelier {i} ?", f"L’atelier {i} commence à {i + 8} h."),
            ]
        )
    for index, (_, text) in enumerate(cases):
        pl.remember(
            Fact(text=text, source=f"test{index}"), uuid4(), "shared", confirmed=True
        )
    for index, (question, expected) in enumerate(cases):
        output = []
        summarize(
            be,
            question,
            "shared",
            MODEL,
            output.append,
            provenance=True,
            natural_questions=True,
        )
        assert len(output) == 1
        assert output[0].startswith(f"{expected} (PL, test{index}, ")
        assert output[0].endswith(" Europe/Warsaw, shared)")
    pl.remember(
        Fact(text="La lampe se trouve au grenier.", source="other"),
        uuid4(),
        "shared",
        confirmed=True,
    )
    before = len(local[1])
    for unknown in (
        "Où est la lampe ?",
        "Où est la clé verte ?",
        "Quelle est la couleur de la porte ?",
        "Quand commence l’atelier 12 ?",
        "Où se trouve la radio bleue ?",
    ):
        summarize(
            be,
            unknown,
            "shared",
            MODEL,
            lambda _: pytest.fail(),
            provenance=True,
            natural_questions=True,
        )
    assert len(local[1]) == before
