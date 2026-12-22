"""Le rapport PDF d'une CONVERSATION (0.53.0) : ``Reply.report(…, questions=[], conversation=ConversationReport(…))``."""
import pytest

import technas
from technas.bot import ConversationError, ConversationReport, Reply, ReplyError

CONV = ConversationReport(topic="Restaurant", skills=[("Vocabulaire", "B1"), ("Grammaire", "A2")],
                          errors=[ConversationError("I am liking the sun", "I like the sun", "Une préférence.")],
                          strong_point="Vocabulaire", sentences=21, seconds=600)


def _rapport(**plus):
    return Reply.text("Ton bilan.").report("bogolan", name="Awa", big="B1", language="Anglais", questions=[], **plus)


def test_une_conversation_part_sans_question():
    wire = _rapport(conversation=CONV).to_wire()["actions"][-1]
    assert wire["questions"] == [] and wire["conversation"] == {
        "theme": "Restaurant", "point_fort": "Vocabulaire", "phrases": 21, "duree_s": 600,
        "criteres": [["Vocabulaire", "B1"], ["Grammaire", "A2"]],
        "erreurs": [["I am liking the sun", "I like the sun", "Une préférence."]]}


def test_sans_conversation_il_faut_une_question():
    with pytest.raises(ReplyError):
        _rapport()


@pytest.mark.parametrize("fabrique", [
    lambda: ConversationReport(topic="x" * 41), lambda: ConversationReport(skills=[("Vocabulaire",)]),
    lambda: ConversationReport(errors=["texte"]), lambda: ConversationReport(sentences=-1),
    lambda: ConversationReport(errors=[ConversationError("a", "b", "c")] * 13),
    lambda: ConversationError("a", "", "c"), lambda: ConversationReport(strong_point="Niveau certifié")])
def test_un_bilan_de_travers_est_refuse(fabrique):
    with pytest.raises(ReplyError):
        fabrique()


def test_exportes():
    assert {"ConversationReport", "ConversationError"} <= set(technas.bot.__all__)


def test_commentaire_axe_et_conseils():
    conv = ConversationReport(topic="Restaurant", skills=[("Grammaire", "A2", "Le présent simple reste à fixer.")],
                              improve="Le présent simple.", tips=["Redis chaque correction.", "Commande en anglais."])
    wire = conv.to_wire()
    assert wire["criteres"] == [["Grammaire", "A2", "Le présent simple reste à fixer."]]
    assert wire["axe"] == "Le présent simple." and wire["conseils"] == ["Redis chaque correction.", "Commande en anglais."]


@pytest.mark.parametrize("fabrique", [
    lambda: ConversationReport(tips=["a", "b", "c"]), lambda: ConversationReport(tips="un"),
    lambda: ConversationReport(improve="x" * 201), lambda: ConversationReport(skills=[("G", "A2", "x" * 161)]),
    lambda: ConversationReport(tips=["Un niveau certifié."])])
def test_conseils_de_travers(fabrique):
    with pytest.raises(ReplyError):
        fabrique()
