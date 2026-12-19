"""The countries a bot serves, the anti-abuse text and the local time of the reset (19/12/2026)."""

import pytest

from technas import (Allowed, Autorises, Blocked, Country, Interdits, LimitMessage, MaxPricePerMessage, MessageDeLimite,
                     Pays, PerUser, Period, PrixMaxParMessage)
from technas.bot import Bot, BotError, PersonLimitReached


def _bot():
    bot = Bot("shop")

    @bot.on_message
    def answer(message, ctx):
        return None
    return bot


def test_the_countries_go_in_the_manifest_as_typed_objects():
    bot = _bot()
    bot.countries(Allowed(Country.TG, Country.BJ), MaxPricePerMessage(eur=0.01),
                  message=LimitMessage("Not here yet {reprise}.", times=1))
    assert bot.manifest()["pays"] == {"autorises": ["BJ", "TG"], "prix_max_ueur": 10000,
                                      "mot": {"texte": "Not here yet {reprise}.", "fois": 1}}


def test_the_same_in_french():
    bot = _bot()
    bot.pays(Interdits(Pays.FR), PrixMaxParMessage(euros=0.05))
    assert bot.manifest()["pays"] == {"interdits": ["FR"], "prix_max_ueur": 50000}
    assert isinstance(Autorises(Pays.TG), Allowed)


@pytest.mark.parametrize("rules", [("TG",), (Allowed(Country.TG), Blocked(Country.FR)), ()])
def test_a_bare_text_or_two_lists_are_refused(rules):
    with pytest.raises((BotError, ValueError)):
        _bot().countries(*rules)


def test_the_anti_abuse_text_is_once_a_day():
    bot = _bot()
    bot.limits(abuse_message=LimitMessage("Back {reprise}."))
    assert bot.manifest()["mot_anti_abus"] == {"texte": "Back {reprise}.", "fois": 1}
    with pytest.raises(BotError):
        _bot().limits(message_anti_abus=MessageDeLimite("Trop.", fois=2))


def test_the_hit_says_when_in_the_time_of_the_person():
    hit = PersonLimitReached.from_event({"type": "limit.reached", "limit": {"messages": 3, "period": "day"},
                                         "count": 3, "resets_at": 1797292800, "first": True,
                                         "reprise": "demain à partir de 1 h (heure de Paris)", "from": "33612345678"})
    assert hit.reprise_locale() == "demain à partir de 1 h (heure de Paris)" == hit.local_resume()
