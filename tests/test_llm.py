"""The model path, against a fake server."""

from __future__ import annotations

import importlib.util
import json
import time

import pytest
from conftest import FORM, good_reply, packet, picture_pdf, refusal, text_pdf

from changeorder import llm
from changeorder.__main__ import report
from changeorder.layout import Signature, from_text
from changeorder.pipeline import extract, from_bytes, run

GOOD = json.dumps(good_reply())


@pytest.fixture
def form(tmp_path):
    path = tmp_path / "form.txt"
    path.write_text(FORM, encoding="utf-8")
    return str(path)


@pytest.fixture
def signed_page():
    """A page with a place to sign, which the model gets to see as a picture too."""
    return from_bytes(text_pdf(FORM.replace("Owner:      ____", "Signature:  ____")), "form.pdf")


def requests_made(api) -> list[tuple]:
    """What was asked for each time: the model, the format and whether there were pictures."""
    return [(r["model"], r.get("response_format", {}).get("type"), isinstance(r["messages"][1]["content"], list)) for r in api.requests]


# A normal run ---------------------------------------------------------------------

def test_the_model_is_only_used_when_a_key_is_set(form):
    assert not llm.is_configured()
    assert {c.source for c in run(form).choices.values()} <= {"rules", "none"}


def test_a_good_reply_is_combined_with_the_rules(api, form):
    api.answers = [GOOD]
    result = run(form)
    assert result.record["amount"]["value"] == 12650
    assert result.record["approval_status"]["value"] == "pending"
    assert result.choices["amount"].bucket == "both agree"
    assert api.key_seen == "Bearer test-key"


def test_the_request_asks_for_the_schema_and_sends_the_rules_and_the_text(api, form):
    api.answers = [GOOD]
    run(form)
    request = api.requests[0]
    assert request["model"] == llm.DEFAULT_MODEL
    assert set(request) == {"model", "messages", "response_format"}
    assert request["response_format"]["json_schema"]["strict"] is True
    assert "A project number, job number, bid number" in request["messages"][0]["content"]
    assert "Harlow Creek Pump Station" in request["messages"][1]["content"]


def test_a_saved_reply_gives_the_same_record_as_a_live_one(api, form):
    api.answers = [GOOD]
    assert run(form).record == extract(from_text(FORM), good_reply()).record


def test_the_model_name_comes_from_the_environment(api, form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_MODEL", "some-other-model")
    api.answers = [GOOD]
    report(run(form), explain=True)
    assert api.requests[0]["model"] == "some-other-model"
    said = capsys.readouterr().err
    assert "read by the rules reader and some-other-model" in said
    assert "make calibrate FRESH=1" in said  # the counts were made with another model


def test_a_server_without_a_key_is_mentioned(form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    report(run(form), explain=True)
    said = capsys.readouterr().err
    assert "LLM_API_KEY is empty" in said and "read by" not in said


def test_settings_for_other_programs_are_not_sent(api, form, monkeypatch):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-private")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-private")
    api.answers = [GOOD]
    run(form)
    assert not any("private" in value for value in api.headers.values())


def test_the_pages_with_signature_lines_are_shown_first(capsys, monkeypatch):
    doc = from_bytes(packet(*[picture_pdf("A page without much on it\nbut a few words")] * 7), "scan.pdf")
    doc.pages[6].signatures = [Signature("Owner", True)]
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_converse", lambda client, messages: {})
    content = llm.build_messages(doc)[1]["content"]
    assert [part["text"] for part in content if part["type"] == "text"][1:] == [f"Picture of page {n}:" for n in (1, 2, 3, 4, 5, 7)]
    llm.ask(doc)
    assert "pictures of 6 pages" in capsys.readouterr().err


def test_the_model_is_told_when_it_does_not_see_everything(api, tmp_path, capsys):
    path = tmp_path / "long.txt"
    path.write_text(FORM + "\nThe contractor keeps a record of every delivery to the site.\n" * 3000, encoding="utf-8")
    reply = good_reply() | {"contract_number": {"quote": "", "value": None}}
    api.answers = [json.dumps(reply)]
    result = run(str(path))
    assert "only sees the first 150000 characters" in capsys.readouterr().err
    assert result.record["contract_number"]["value"] == "HC-2023-17"  # a null about a part of the document says nothing


# Servers that support less ----------------------------------------------------------

def test_a_server_without_structured_outputs_gets_simpler_requests(api, form):
    api.answers = [
        refusal(400, "response_format json_schema is not supported"),
        refusal(400, "response_format is not supported"),
        f"Here you go:\n```json\n{GOOD}\n```",
    ]
    assert run(form).choices["amount"].source == "both"
    assert [kind for _, kind, _ in requests_made(api)] == ["json_schema", "json_object", None]


def test_pictures_are_dropped_for_a_model_that_cannot_see(api):
    doc = from_bytes(picture_pdf(FORM), "scan.pdf")
    api.answers = [refusal(400, "this model does not support image input"), GOOD]
    llm.ask(doc)
    first, second = (r["messages"][1]["content"] for r in api.requests)
    assert any(part["type"] == "image_url" for part in first)
    assert isinstance(second, str)


@pytest.mark.parametrize("status", [400, 404, 500])
def test_a_refusal_of_pictures_is_understood_whatever_its_status(api, signed_page, monkeypatch, status):
    monkeypatch.setattr(llm, "PAUSES", ())
    api.answers = [refusal(status, "No endpoints found that support image input"), GOOD]
    assert llm.ask(signed_page) == good_reply()
    assert requests_made(api) == [(llm.DEFAULT_MODEL, "json_schema", True), (llm.DEFAULT_MODEL, "json_schema", False)]


@pytest.mark.parametrize("answer", [
    refusal(404, "gpt-6-luna is not a valid model ID"), refusal(400, "gpt-6-luna is not a valid model ID"),
    refusal(403, "Project x does not have access to model gpt-6-luna"),
])
def test_the_same_model_under_a_longer_name_is_found(api, form, answer):
    api.models = [f"openai/{llm.DEFAULT_MODEL}", "another/model"]
    api.answers = [answer, GOOD]
    run(form)
    assert [name for name, _, _ in requests_made(api)] == [llm.DEFAULT_MODEL, f"openai/{llm.DEFAULT_MODEL}"]


def test_a_server_with_one_model_is_used_as_it_is(api, form):
    api.models = ["local-model"]
    api.answers = [refusal(404, "model not found"), GOOD]
    run(form)
    assert [name for name, _, _ in requests_made(api)] == [llm.DEFAULT_MODEL, "local-model"]


def test_a_server_with_many_models_asks_for_a_choice(api, form, capsys):
    api.models = ["alpha", "beta"]
    api.answers = [refusal(404, "model not found")]
    run(form)
    assert "Set LLM_MODEL to one of: alpha, beta" in capsys.readouterr().err


# Failures -----------------------------------------------------------------------------

@pytest.mark.parametrize("answer, message", [
    (refusal(401, "bad key"), "the server refused LLM_API_KEY"),
    ("I am sorry, I cannot help with that.", "never with the nine fields. The last answer: I am sorry"),
    ((200, {"unexpected": True}), "never with the nine fields"),
    ((200, ["a", "list"]), "carrying on without the model"),
    ((200, {"choices": []}), "never with the nine fields. The last answer: nothing"),
    ((200, {"choices": [{"index": 0, "message": None}]}), "never with the nine fields"),
    ((200, {"choices": [{"index": 0, "finish_reason": "length", "message": {"role": "assistant", "content": GOOD[:200]}}]}), "it was cut off before its end"),
    ((200, {"choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": None, "refusal": "I will not"}}]}), "I will not"),
    ((200, {"error": {"message": "Provider returned error", "code": 502}}), "Provider returned error"),
    ((403, {"error": "no access"}), "status 403: no access"),
])
def test_when_the_model_fails_the_rules_carry_on(api, form, capsys, monkeypatch, answer, message):
    monkeypatch.setenv("LLM_MODEL", "gpt-6-luna")
    api.answers = [answer]
    assert run(form).record["amount"]["value"] == 12650
    said = capsys.readouterr().err
    assert "carrying on without the model" in said and message in said


@pytest.mark.parametrize("answer", [refusal(404, "404 page not found"), refusal(405, "Method Not Allowed"), (200, {"error": "Unexpected endpoint or method"})])
def test_an_address_without_v1_gets_a_hint(api, form, capsys, monkeypatch, answer):
    api.answers = [answer]
    monkeypatch.setenv("LLM_MODEL", "gpt-6-luna")
    run(form)
    assert "end in /v1" not in capsys.readouterr().err
    monkeypatch.setenv("LLM_BASE_URL", api.url.removesuffix("/v1"))
    run(form)
    assert "end in /v1" in capsys.readouterr().err


def test_an_unreachable_server_is_not_the_end(form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(llm, "PAUSES", ())
    assert run(form).record["change_order_number"]["value"] == "4"
    assert "could not be reached" in capsys.readouterr().err


def test_a_busy_server_is_asked_again(api, form, monkeypatch):
    monkeypatch.setattr(llm, "PAUSES", (0, 0))
    api.answers = [refusal(429, "slow down"), refusal(503, "overloaded"), GOOD]
    assert run(form).choices["amount"].bucket == "both agree"
    assert len(api.requests) == 3


def test_a_server_that_keeps_failing_is_left_alone_soon(api, signed_page, monkeypatch):
    monkeypatch.setattr(llm, "PAUSES", ())
    api.answers = [refusal(500, "boom")]
    with pytest.raises(llm.ModelError, match="status 500: boom"):
        llm.ask(signed_page)
    assert requests_made(api) == [(llm.DEFAULT_MODEL, "json_schema", True), (llm.DEFAULT_MODEL, None, False)]


def test_a_server_that_cannot_be_reached_is_told_from_a_slow_one():
    import openai
    http = importlib.import_module("httpx2" if importlib.util.find_spec("httpx2") else "httpx")  # newer versions of openai use the first one
    problem = openai.APITimeoutError(request=http.Request("POST", "http://127.0.0.1:9/v1"))
    assert "did not answer within 180 seconds" in llm._why(problem)
    problem.__cause__ = http.ConnectTimeout("")
    assert "could not be reached within 10 seconds" in llm._why(problem)


def test_a_server_that_does_not_answer_in_time_is_not_asked_twice(api, form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_TIMEOUT", "1")
    api.answers = [lambda: time.sleep(1.6) or GOOD]
    start = time.monotonic()
    assert run(form).record["amount"]["value"] == 12650
    assert time.monotonic() - start < 5
    assert "did not answer within 1 seconds" in capsys.readouterr().err
    assert len(api.requests) == 1


def test_the_key_and_passwords_are_never_printed(api, form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "not-a-real-key")
    api.answers = [refusal(403, "Key not-a-real-key may not use this")]
    run(form)
    monkeypatch.setenv("LLM_BASE_URL", "http://user:*@127.0.0.1:9/v1?api-key=abcdef".replace("*", "opensesame"))
    monkeypatch.setattr(llm, "PAUSES", ())
    run(form)
    said = "".join(capsys.readouterr())
    assert "may not use this" in said and "could not be reached" in said
    assert not any(secret in said for secret in ("not-a-real-key", "opensesame", "abcdef"))


def test_a_key_far_back_in_a_long_message_is_not_printed(api, form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "not-a-real-key-but-a-long-one")
    api.answers = [refusal(403, "x" * 280 + " not-a-real-key-but-a-long-one may not use this")]
    run(form)
    assert "not-a-real-key" not in capsys.readouterr().err


@pytest.mark.parametrize("address", [
    "user:*@127.0.0.1:9/v1", "HTTP://user:*@127.0.0.1:9/v1", "http://user:*@x@127.0.0.1:9/v1", "http://user:*/*@127.0.0.1:9/v1", "http://user:12/*@127.0.0.1:9/v1",
    "http://user:*#x@127.0.0.1:9/v1", "ftp://user:*@127.0.0.1:9/v1", "htp://user:*@127.0.0.1:9/v1", "http://user:* x@127.0.0.1:9/v1", "http://[user:*@127.0.0.1:9/v1",
])
def test_a_password_in_a_strange_address_is_not_printed(form, monkeypatch, capsys, address):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", address.replace("*", "opensesame"))
    monkeypatch.setattr(llm, "PAUSES", ())
    assert run(form).record["amount"]["value"] == 12650
    said = capsys.readouterr().err
    assert "carrying on without the model" in said
    assert "opensesame" not in said


def test_a_part_of_the_key_is_not_printed_either(api, form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "not-a-real-key-but-a-long-one")
    api.answers = [refusal(401, "Incorrect API key provided: not-a-real-key-but")]
    run(form)
    assert "not-a-real" not in capsys.readouterr().err


def test_a_key_with_a_line_break_is_explained(api, form, monkeypatch, capsys):
    monkeypatch.setenv("LLM_API_KEY", "first half\nsecond half")
    run(form)
    assert "LLM_API_KEY holds a blank or a line break" in capsys.readouterr().err


# Reading the reply --------------------------------------------------------------------

DRAFT = json.dumps(good_reply() | {"amount": {"quote": "New contract sum                      $1,281,050.00", "value": 1281050}})


@pytest.mark.parametrize("text", [
    f'{{"change_order": {GOOD}}}', f"<think>the amount is {{12}}</think>{GOOD}", f"```\n{GOOD}\n```", f"Sure. {GOOD} Anything else?",
    f"<think>{DRAFT} No, that is the new sum.</think>{GOOD}", f"{DRAFT} No, that is the new sum.\n</think>\n{GOOD}", f"{DRAFT}\nThat is the new sum. Corrected:\n{GOOD}",
])
def test_json_is_found_in_untidy_replies(text):
    assert llm.read_json(text)["amount"]["value"] == 12650


EMPTY = json.dumps({name: {"quote": "", "value": None} for name in good_reply()})


@pytest.mark.parametrize("text", [
    GOOD.replace("Requested by: Dana", "Requested by:\n\tDana"), GOOD[:-1] + ",}", f'{{"result": {{"data": {GOOD}}}}}', json.dumps({"answer": GOOD}),
    json.dumps([{"field": name, **entry} for name, entry in good_reply().items()]), f"{GOOD}\nThe format is: {EMPTY}",
])
def test_json_that_is_not_quite_as_asked_for(text):
    assert llm.read_json(text)["amount"]["value"] == 12650


def test_thinking_without_an_end_is_not_an_answer():
    assert llm.read_json(f"<think>{DRAFT} but that is the new sum, so") is None
    assert llm.read_json(EMPTY)["amount"]["value"] is None


def test_a_reply_in_parts_is_put_together(api, form):
    api.answers = [(200, {"choices": [{"index": 0, "message": {"role": "assistant", "content": [{"type": "text", "text": GOOD[:90]}, {"type": "text", "text": GOOD[90:]}]}}]})]
    assert run(form).choices["amount"].bucket == "both agree"


# Saved replies --------------------------------------------------------------------------

def test_a_failed_run_leaves_the_saved_replies_alone(api, monkeypatch, tmp_path):
    import labelled

    folder, replies = tmp_path / "dev", tmp_path / "replies"
    for path, content in {
        folder / "one.txt": FORM, folder / "one.json": json.dumps({"expected": {}, "problem": None}),
        replies / "dev" / "one.json": '{"old": 1}', replies / "about.json": '{"dev": {"model": "old"}}',
    }.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(labelled, "HERE", tmp_path)
    monkeypatch.setattr(labelled, "REPLIES", replies)

    api.answers = [refusal(401, "wrong key")]
    with pytest.raises(SystemExit):
        labelled.ask_again("dev")
    assert json.loads((replies / "dev" / "one.json").read_text(encoding="utf-8")) == {"old": 1}
    assert labelled.who_replied("dev") == {"model": "old"}

    api.answers = [GOOD]
    labelled.ask_again("dev")
    assert json.loads((replies / "dev" / "one.json").read_text(encoding="utf-8")) == good_reply()
    assert labelled.who_replied("dev")["model"] == llm.DEFAULT_MODEL
    assert labelled.who_replied("dev")["prompt"] == llm.prompt_version()
