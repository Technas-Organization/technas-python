"""0.22.0: ``ctx.preuves``, a public page for a share card (``https://bot.technas.fr/r/<token>``).

Technas prepares two tokens in the event (``proofs.offers``) with the pages of this person (``proofs.mine``); the
answer claims them (``preuves``) or takes pages down (``preuves_retirees``). Absent where Technas does not offer it.
No test reaches a real network."""
from __future__ import annotations

import pytest

import technas
from technas.bot import LOCAL_PROOF_URL, Bot, Card, Context, ProofError, Proofs, Reply

KW = dict(family="niveau", name="Akossiwa Mawuénam KPODAR", big="B2", language="Anglais", caption="Ton niveau estimé")
CARD = Card("wax-carre", **KW)
RESULT = Card("blanc-vertical", family="resultat", name="Awa", big="8/10", language="Anglais", footer="")
MINE, THEIRS = "M" * 22, "T" * 22
EVENT = {"type": "whatsapp.message", "text": "oui", "from": "22890000001", "id": "wamid.1", "state": {},
         "proofs": {"offers": [{"token": "A" * 22, "url": "https://bot.technas.fr/r/" + "A" * 22},
                               {"token": "B" * 22, "url": "https://bot.technas.fr/r/" + "B" * 22}],
                    "mine": [MINE]}}


def _bot():
    bot = Bot("anglais")

    @bot.on_message
    def answer(message, ctx):
        preuves = getattr(ctx, "preuves", None)
        if preuves is None:
            return Reply.text("pas de page")
        if message.text == "retire":
            return Reply.text(f"{preuves.retirer(MINE)} {preuves.retirer(THEIRS)}")
        return Reply.text(preuves.publier(CARD, consentement=True))
    return bot


def test_the_version():
    assert technas.__version__ == "0.100.0"


def test_publish_returns_the_offered_url_at_once_and_the_answer_claims_it():
    wire = _bot().handle(EVENT)
    assert wire["actions"][0]["texte"] == "https://bot.technas.fr/r/" + "A" * 22
    assert wire["preuves"] == [{"jeton": "A" * 22, "consentement": True, "carte": {
        "type": "carte", "modele": "wax-carre", "famille": "niveau", "nom": "Akossiwa", "grand": "B2",
        "langue": "Anglais"}}]                    # the first name only, no caption
    assert "preuves_retirees" not in wire


def test_absent_where_technas_does_not_offer_it():
    event = {k: v for k, v in EVENT.items() if k != "proofs"}
    wire = _bot().handle(event)
    assert wire["actions"][0]["texte"] == "pas de page" and "preuves" not in wire
    ctx = Context.local()
    assert getattr(ctx, "preuves", None) is None and not hasattr(ctx, "preuves")
    assert isinstance(Context.local(proofs=True).preuves, Proofs)
    assert _bot().test_message("oui").reply.texts == ("pas de page",)


@pytest.mark.parametrize("consent", [None, False, "true", 1, "oui", [True]])
def test_consent_must_be_exactly_true_or_nothing_is_published(consent):
    preuves = Context.local(proofs=True).preuves
    with pytest.raises(ProofError, match="consentement=True"):
        preuves.publier(CARD, consentement=consent)
    with pytest.raises(ProofError):
        preuves.publier(CARD)
    assert preuves._to_wire({}) == {}


def test_only_level_and_result_cards_two_per_answer():
    preuves = Context.local(proofs=True).preuves
    with pytest.raises(ProofError, match="niveau or resultat"):
        preuves.publier(Card("wax-carre", family="serie", name="Awa", big="30", language="Anglais"), consentement=True)
    with pytest.raises(ProofError, match="Card"):
        preuves.publier({"type": "carte"}, consentement=True)
    first = preuves.publier(CARD, consentement=True)
    second = preuves.publier(RESULT, consentement=True)
    assert first.startswith(LOCAL_PROOF_URL) and second.startswith(LOCAL_PROOF_URL) and first != second
    with pytest.raises(ProofError, match="2 pages"):
        preuves.publier(CARD, consentement=True)


def test_withdraw_true_for_her_page_false_for_someone_else_or_unknown():
    wire = _bot().handle({**EVENT, "text": "retire"})
    assert wire["actions"][0]["texte"] == "True False"
    assert wire["preuves_retirees"] == [MINE] and "preuves" not in wire
    preuves = Proofs(EVENT["proofs"])
    assert preuves.retirer("https://bot.technas.fr/r/" + MINE) is True       # the whole address works
    assert preuves.retirer(MINE) is True                                      # already asked: still true, once
    assert preuves._to_wire({})["preuves_retirees"] == [MINE]
    assert preuves.retirer("pas un jeton") is False and preuves.retirer(None) is False


def test_withdraw_what_this_answer_published_means_it_never_goes_out():
    preuves = Context.local(proofs=True).preuves
    url = preuves.publier(CARD, consentement=True)
    assert preuves.retirer(url) is True and preuves._to_wire({}) == {}


def test_a_local_test_offers_pages_and_reads_the_claim():
    turn = _bot().test_message("oui", proofs=True)
    assert turn.reply.texts[0].startswith(LOCAL_PROOF_URL)
    assert turn.wire["preuves"][0]["carte"]["nom"] == "Akossiwa"
    turn = _bot().test_message("retire", proofs=[MINE])
    assert turn.reply.texts == ("True False",) and turn.wire["preuves_retirees"] == [MINE]
