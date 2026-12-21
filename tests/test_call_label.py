"""What a paid call was for (``label``, ``technas.labelled``, the run of a bot): sent in X-Technas-* headers,
shown on the movements of the AI credits in the Console instead of "AI by the API" (21/12/2026)."""

from __future__ import annotations

from typing import List
from urllib.parse import unquote

import httpx

import technas
from technas import Technas
from technas.bot import Bot, Context, Message, Reply

SECRET = "tps_test_pk_demo12345678.whsec_demo"
ANSWER = {"choices": [{"message": {"content": "ok"}}], "credits_charged": 1}


def _client(seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/stream") or b'"stream": true' in request.content:
            return httpx.Response(200, content=b'data: {"credits_charged": 1}\n\ndata: [DONE]\n\n')
        return httpx.Response(200, json=ANSWER)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _said(request: httpx.Request) -> dict:
    return {k[len("x-technas-"):]: unquote(v) for k, v in request.headers.items() if k.startswith("x-technas-")}


def test_without_a_label_nothing_is_sent():
    seen: List[httpx.Request] = []
    _client(seen).llm.chat(messages=[{"role": "user", "content": "x"}])
    assert _said(seen[0]) == {}


def test_a_label_and_a_block_say_what_the_call_was_for():
    seen: List[httpx.Request] = []
    t = _client(seen)
    t.llm.chat(messages=[{"role": "user", "content": "x"}], label="correction d'une réponse")
    with technas.labelled("bilan vocal", source="anglais_niveau", person="Kodjo Élom", exchange="wamid.42"):
        t.llm.chat(messages=[{"role": "user", "content": "x"}])
        t.llm.chat(messages=[{"role": "user", "content": "x"}], label="plan d'étude")
        with technas.labelled(person="Ama"):
            stream = t.llm.stream(messages=[{"role": "user", "content": "x"}])
    list(stream)  # started outside the block: it keeps the label of the moment it was created
    t.llm.chat(messages=[{"role": "user", "content": "x"}])
    assert _said(seen[0]) == {"label": "correction d'une réponse"}
    assert _said(seen[1]) == {"label": "bilan vocal", "source": "anglais_niveau", "person": "Kodjo Élom",
                              "exchange": "wamid.42"}
    assert _said(seen[2])["label"] == "plan d'étude" and _said(seen[2])["source"] == "anglais_niveau"
    assert _said(seen[3])["person"] == "Ama" and _said(seen[3])["label"] == "bilan vocal"
    assert _said(seen[4]) == {}
    # One line, 80 characters at most; nothing of it goes into the body sent to the model.
    assert b"bilan" not in seen[1].content


def test_a_label_is_one_line_of_80_characters_at_most():
    assert technas.CallLabel(label="a\nb " + "x" * 200).headers()["X-Technas-Label"].startswith("a%20b%20")
    assert len(unquote(technas.CallLabel(label="x" * 200).headers()["X-Technas-Label"])) == 80


def test_a_bot_run_labels_its_paid_calls_with_the_bot_the_person_and_the_message():
    seen: List[httpx.Request] = []
    t = _client(seen)
    bot = Bot("anglais_niveau")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        with technas.labelled("bilan vocal"):
            t.llm.chat(messages=[{"role": "user", "content": message.text}])
        return Reply.text("ok")

    bot.handle({"type": "whatsapp.message", "from": "22890123456", "name": "Kodjo", "id": "wamid.42", "text": "hi"})
    bot.handle({"type": "whatsapp.message", "from": "22890123456", "id": "wamid.43", "text": "hi"})
    assert _said(seen[0]) == {"label": "bilan vocal", "source": "anglais_niveau", "person": "Kodjo",
                              "exchange": "wamid.42"}
    # No name: the number goes, and Technas masks it before writing it down.
    assert _said(seen[1])["person"] == "22890123456" and _said(seen[1])["exchange"] == "wamid.43"
    # After the run, nothing is left behind.
    t.llm.chat(messages=[{"role": "user", "content": "x"}])
    assert _said(seen[2]) == {}
