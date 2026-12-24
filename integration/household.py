"""Optional, synchronous household host. All I/O is on the robot's thread."""

import asyncio
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import httpx
from cortexmemory import Unavailable
from cortexmux import CortexMux
from cortexmux.core.config import CortexMuxConfig
from cortexmux.core.exceptions import CortexMuxError
from cortexmux.providers.ollama import OllamaClient, OllamaProvider
from cortexmux.schemas.requests import TextGenerationRequest
from cortexreachy.humour import SOURCE

from cortexidentity.household import SYSTEM, Context, LocalModel, Selection
from cortexidentity.provenance import timestamp

from .hermes import isolated_identity
from .reachy import LinkedRobot

BASE = "http://127.0.0.1:11434"
UNAVAILABLE = "Résumé local indisponible."


def _validate_catalog(model: LocalModel, data: dict) -> None:
    tags = [m for m in data["models"] if m["name"] == model.tag]
    if (
        len(tags) != 1
        or tags[0]["digest"] != model.digest
        or tags[0].get("model", model.tag) != model.tag
        or any(k.startswith("remote") for k in tags[0])
    ):
        raise ValueError


def check_local_model(model: LocalModel) -> None:
    """Preflight the pinned local route without transmitting household data."""
    with httpx.Client(
        base_url=BASE, trust_env=False, follow_redirects=False, timeout=5
    ) as client:
        response = client.get("/api/tags")
        if response.status_code != 200:
            raise PermissionError
        _validate_catalog(model, response.json())


async def _select(
    model: LocalModel, context: Context, system: str, check: Callable[[], None]
) -> tuple[int, ...]:
    prompt = context.model_dump_json()
    options = {"temperature": 0, "num_predict": 64}
    expected = {
        "model": model.tag,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "options": options,
        "keep_alive": 0,
    }
    pinned = sent = False

    async def restrict(request: httpx.Request) -> None:
        nonlocal sent
        if sent or "cookie" in request.headers or "authorization" in request.headers:
            raise PermissionError
        if request.method == "GET" and request.url == BASE + "/api/tags":
            return
        if (
            not pinned
            or request.method != "POST"
            or request.url != BASE + "/api/generate"
            or json.loads(request.content) != expected
        ):
            raise PermissionError
        check()
        sent = True

    async def verify(response: httpx.Response) -> None:
        nonlocal pinned
        if response.status_code != 200:
            raise ValueError
        await response.aread()
        data = response.json()
        if response.request.method == "GET":
            _validate_catalog(model, data)
            pinned = True
        elif (
            data["model"] != model.tag
            or data["done"] is not True
            or "tool_calls" in data
        ):
            raise ValueError

    async with (
        httpx.AsyncClient(
            base_url=BASE,
            trust_env=False,
            follow_redirects=False,
            timeout=15,
            event_hooks={"request": [restrict], "response": [verify]},
        ) as client,
        CortexMux(CortexMuxConfig(), register_builtin_providers=False) as mux,
    ):
        mux.register_provider(
            OllamaProvider(OllamaClient(BASE, timeout=15, client=client))
        )
        await client.get("/api/tags")
        result = await mux.arun(
            TextGenerationRequest(
                provider="ollama",
                model=model.tag,
                prompt=prompt,
                system=system,
                options=options,
                keep_alive=0,
            )
        )
        if not sent:
            raise ValueError
        return Selection.parse(result.content, len(context.notes))


def _question_prefix(query: str) -> str | None:
    """Map a supported French question to an explicit subject and predicate."""
    if len(query) > 256:
        return None
    match = re.fullmatch(
        r"(où est|où se trouve|à quelle heure commence|quand commence|quelle est la couleur de) ([\w’' -]{3,100}) *\?",
        query.strip().casefold(),
    )
    if not match:
        return None
    form, subject = match.groups()
    subject = subject.strip()
    if not subject or not subject[0].isalpha():
        return None
    if form.startswith("où"):
        return f"{subject} se trouve "
    if form.startswith("quelle"):
        return f"la couleur de {subject} est "
    return f"{subject} commence à "


def summarize(
    robot: LinkedRobot,
    query: str,
    scope: Literal["home", "shared"],
    model: LocalModel,
    emit: Callable[[str], None],
    *,
    provenance: bool = False,
    natural_questions: bool = False,
    hermes: tuple[Path, Path] | None = None,
) -> None:
    """Start fresh even on resume. Never accept caller-supplied history or tools."""
    if scope not in ("home", "shared"):
        raise PermissionError
    model = LocalModel.model_validate(model.model_dump())
    task = robot.guard(scope)
    memory, request = robot._memory, robot._request

    def allowed(note):
        return (
            note.scope == scope
            and note.fact.source != SOURCE
            and robot._rules.allows(task.check(), "read", scope, origin=note.site)
            is True
        )

    try:
        prefix = _question_prefix(query) if natural_questions else None
        candidates = memory.search(request, prefix or query, scope=scope, limit=12)
        refs = [
            (n.id, n.version)
            for n in candidates
            if allowed(n)
            and (prefix is None or n.fact.text.casefold().startswith(prefix))
        ]
        if prefix and (len(refs) != 1 or len(candidates) == 12):
            return
        task.check()
        if not refs:
            return

        def current(index):
            task.check()
            key, version = refs[index]
            try:
                note = memory.current(request, key)
            except Unavailable:
                raise PermissionError from None
            if note.version != version or not allowed(note):
                raise PermissionError
            task.check()
            return note

        def verify():
            for i in range(len(refs)):
                current(i)

        try:
            system = SYSTEM if hermes is None else isolated_identity(*hermes)
            context = Context(
                notes=tuple(current(i).fact.text for i in range(len(refs)))
            )
            with asyncio.Runner() as runner:
                indices = runner.run(_select(model, context, system, verify))
        except (
            CortexMuxError,
            httpx.HTTPError,
            OSError,
            subprocess.SubprocessError,
            ValueError,
            LookupError,
            TypeError,
        ):
            indices = None
        verify()
        if indices is None:
            emit(UNAVAILABLE)
            return
        for i in indices:
            note = current(i)
            suffix = (
                f", {timestamp(note.captured, note.site)}, {note.scope}"
                if provenance
                else ""
            )
            emit(f"{note.fact.text} ({note.site}, {note.fact.source}{suffix})")
    finally:
        task.cancel()
