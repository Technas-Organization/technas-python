"""Constants before strings, the same in technas-python and technas-node.

``tests/constants.json`` is the file ``test/constants.json`` of technas-node, byte for byte. Three guards:

1. the constants of this SDK are exactly those of the file (one added here only fails here, then there);
2. a string of today is still accepted wherever a constant is, and an unknown answer of the server breaks nothing;
3. no example (README, AGENTS.md, llms.txt, the guide, the models of ``technas init``) writes a string where a constant exists.
"""
import ast
import enum
import hashlib
import importlib
import json
import pkgutil
import re
from pathlib import Path

import pytest

import technas

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "tests" / "constants.json").read_text(encoding="utf-8"))
#: The same in test/constants.test.mjs of technas-node: changing the file means changing both repositories.
CONTRACT_SHA256 = "e5e8a7b381aba685d6f0d2e41d93449bf6507054cd908cf1f76db62a8b3ecb02"
#: French names of the same constants, and one that is gone and only kept for the old imports.
ALIASES = {"bot.Langue", "limits.Pays", "limits.Periode", "limits.Portee", "functions.Zone"}
DOCS = ("README.md", "README.fr.md", "AGENTS.md", "llms.txt")


def _declared():
    found = {}
    for module in pkgutil.iter_modules(technas.__path__):
        if module.name.startswith("_") or module.name == "cli":
            continue
        loaded = importlib.import_module(f"technas.{module.name}")
        for name, thing in vars(loaded).items():
            if isinstance(thing, type) and issubclass(thing, enum.Enum) and not name.startswith("_") \
                    and thing.__module__ == loaded.__name__ and thing.__name__ == name and len(thing.__members__):
                found[f"{module.name}.{name}"] = {key: one.value for key, one in thing.__members__.items()}
    return found


def _camel(name):
    return re.sub(r"_([a-z])", lambda found: found[1].upper(), name)


def _texts(parameter):
    """text -> the constant to write, for this parameter."""
    named = CONTRACT["parameters"][parameter]
    return {str(value): f"{one.split('.')[1]}.{key}" for one in ([named] if isinstance(named, str) else named)
            for key, value in reversed(list(CONTRACT["constants"][one].items()))}


def strings_in(text, quoted=False):
    """Each string of an example that has a constant: ``(position, what is written, the constant)``. ``quoted``: a key
    between quotes counts too (a python dictionary); elsewhere it is JSON, which has no constant."""
    found = []
    for parameter in CONTRACT["parameters"]:
        names = "|".join(sorted({re.escape(parameter), re.escape(_camel(parameter))}))
        key = rf"(?:(?<![\w\"'-])(?:{names}){'|' if quoted else ''}" + (rf"\"(?:{names})\"" if quoted else "") + ")"
        texts = _texts(parameter)
        for one in re.finditer(key + r"\s*(?:===?|!==?|=|:)\s*([\"'])([^\"'\\\n]*)\1", text):
            if one[2] in texts:
                found.append((one.start(), one[0], texts[one[2]]))
    for call, named in CONTRACT["first_arguments"].items():
        texts = {value: f"{named.split('.')[1]}.{key}" for key, value in CONTRACT["constants"][named].items()}
        for one in re.finditer(rf"\.{call}\(\s*([\"'])([^\"'\\\n]*)\1", text):
            if one[2] in texts:
                found.append((one.start(), one[0], texts[one[2]]))
    return sorted(found)


def examples():
    """``(where, text, quoted)``: the words and the code of each document, then each text the package prints or writes."""
    for name in DOCS:
        parts = re.split(r"^(\s*```.*)$", (ROOT / name).read_text(encoding="utf-8"), flags=re.M)
        language, line = None, 1
        for part in parts:
            if part.strip().startswith("```"):
                language = (part.strip()[3:].strip() or "text") if language is None else None
            elif language != "json":
                yield f"{name}:{line}", part, language == "python"
            line += part.count("\n")
    for name in ("_guide.py", "_templates.py"):
        for node in ast.walk(ast.parse((ROOT / "src" / "technas" / name).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield f"{name}:{node.lineno}", node.value, name == "_templates.py"


def test_the_contract_is_the_one_of_technas_node():
    raw = (ROOT / "tests" / "constants.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == CONTRACT_SHA256, \
        "constants.json changed: copy it to technas-node/test and write the new hash in both tests."


def test_the_constants_are_those_of_the_contract():
    declared = _declared()
    assert set(declared) - ALIASES == set(CONTRACT["constants"])
    for name, members in CONTRACT["constants"].items():
        assert declared[name] == members, name


def test_a_constant_is_its_text_everywhere():
    for name, members in CONTRACT["constants"].items():
        module, kind = name.split(".")
        for key, value in members.items():
            one = getattr(importlib.import_module(f"technas.{module}"), kind)[key]
            assert one == value and str(one) == str(value) and f"{one}" == str(value) and json.dumps([one]) == json.dumps([value]), (name, key)


def test_the_lists_checked_by_the_code_are_the_constants():
    from technas import bot, functions, llm, speech
    for listed, kind in ((bot.CALL_REASONS, bot.CallEndReason), (bot.UNKNOWN_REASONS, bot.UnknownReason), (bot.CARD_STYLES, bot.CardStyle),
                         (bot.CARD_FORMATS, bot.CardFormat), (bot.CARD_FAMILIES, bot.CardFamily), (bot.card_models(), bot.CardModel),
                         (functions.EVENTS + (functions.WEB_EVENT, functions.STREAM_EVENT, functions.SHOW_EVENT, functions.GROUPS_EVENT, functions.GROUP_CALLS_EVENT), functions.EventType), (functions.RUNTIMES, functions.Runtime), (llm._ROLES, llm.Role),
                         (llm._RESPONSE_FORMATS, llm.ResponseFormat), (speech.FORMATS, speech.AudioFormat)):
        assert sorted(listed) == sorted(one.value for one in kind), kind


def test_strings_still_work_and_a_new_answer_of_the_server_stays_a_text():
    from technas.functions import ListingState, Log, MessageCategory
    from technas.llm import FinishReason, ResponseFormat, Role, chat_request
    typed = chat_request(None, [{"role": Role.USER, "content": "a"}], None, None, ResponseFormat.JSON)
    assert json.dumps(typed) == json.dumps(chat_request(None, [{"role": "user", "content": "a"}], None, None, "json_object"))
    assert Log(outcome="one_of_tomorrow").outcome == "one_of_tomorrow"
    assert ListingState.parse({"status": "one_of_tomorrow", "source": "one_of_tomorrow"}).source == "one_of_tomorrow"
    assert "one_of_tomorrow" != FinishReason.STOP and MessageCategory.UTILITY == "utility"


@pytest.mark.parametrize("category", ["utility", "UTILITY_CONSTANT"])
def test_the_price_of_a_message_takes_the_constant_or_its_text(category, monkeypatch):
    from technas.functions import Functions, MessageCategory
    from technas.limits import Country
    asked = []
    monkeypatch.setattr(Functions, "_send", lambda self, call: asked.append(vars(call) if hasattr(call, "__dict__") else call))
    t = Functions("tps_test_a.b")
    t.message_price(country=Country.TG, category=MessageCategory.UTILITY if category.isupper() else category)
    assert "category=utility&country=TG" in repr(asked[0])


def test_no_example_writes_a_string_that_has_a_constant():
    wrong = [f"{where} (+{text.count(chr(10), 0, position)}): {written} -> {constant}"
             for where, text, quoted in examples() for position, written, constant in strings_in(text, quoted)]
    assert not wrong, "write the constant in the examples:\n" + "\n".join(wrong)


def test_the_guard_of_the_examples_sees_a_wrong_one():
    assert [one[2] for one in strings_in('t.llm.chat(messages, response_format="json_object")')] == ["ResponseFormat.JSON"]
    assert [one[2] for one in strings_in("await t.llm.chat({ responseFormat: 'json_object' })")] == ["ResponseFormat.JSON"]
    assert [one[2] for one in strings_in('{"role": "user", "content": "a"}', quoted=True)] == ["Role.USER"]
    assert [one[2] for one in strings_in('if error.code == "insufficient_credits":')] == ["ErrorCode.INSUFFICIENT_CREDITS"]
    assert [one[2] for one in strings_in('Reply.card("kente-vertical", family="niveau")')] == ["CardModel.KENTE_VERTICAL", "CardFamily.LEVEL"]
    # JSON, a free text and a constant are left alone.
    assert strings_in('{"role": "user"}') == strings_in('language="Anglais"') == strings_in("response_format=ResponseFormat.JSON") == []
    assert sum(1 for _ in examples()) > 100
