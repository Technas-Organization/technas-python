"""The country of a person, read on the calling code, and the apology sent to a refused country."""

import pytest

from technas import Country, CountryMessage, MessageDePays, Pays
from technas.bot import Allowed, Bot, Context, Language, Message, Reply, Timezone, User


@pytest.mark.parametrize("number, country", [
    ("+228 90 00 00 00", Country.TG), ("22890000000", Country.TG), ("+12025550123", Country.US),
    ("+14165550123", Country.CA), ("+18095550123", Country.DO), ("+77011234567", Country.KZ),
    ("+78121234567", Country.RU), ("+5511987654321", Country.BR), ("+999", None), ("", None),
    ("telegram-22890123456", None), ("instagram-178412345", None), ("messenger-33612345678", None),
])
def test_from_phone_reads_the_calling_code(number, country):
    assert Country.from_phone(number) is country
    assert Pays.depuis_le_numero(number) is country


def test_from_phone_never_takes_a_number_type():
    with pytest.raises(ValueError):
        Country.from_phone(22890000000)  # type: ignore[arg-type]


def test_a_country_has_its_names_its_timezones_and_its_code():
    assert Country.BR.name_in(Language.FR) == "Brésil"
    assert Country.BR.name_in(Language.PT_BR) == "Brasil"
    assert Country.DE.name_in(Language.DE) == "Deutschland"
    assert Country.US.name_in(Language.FR) == "États-Unis"
    assert Country.BR.name_in(Language.JA) == "Brazil"            # other languages: English
    assert Pays.TG.nom_en(Language.FR) == "Togo"
    assert Country.TG.timezones == (Timezone.AFRICA_LOME,)
    assert Timezone.AMERICA_NEW_YORK in Country.US.timezones and len(Country.US.timezones) > 3
    assert Country.TG.calling_code == "228" and Pays.TG.indicatif == "228"
    with pytest.raises(ValueError):
        Country.BR.name_in("fr")                                   # never a bare text


def test_ctx_user_carries_the_country():
    bot = Bot("pays")
    seen = []

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        seen.append(ctx.user)
        return Reply.text("ok")

    bot.test_message("salut", sender="22890000000")
    bot.test_message("hi", sender="12025550123")
    assert seen[0] == User("22890000000", Country.TG) and seen[0].country.name_in(Language.FR) == "Togo"
    assert seen[1].country is Country.US and seen[1].pays is Country.US
    assert Context(event={}).user is None


def test_a_person_of_another_channel_has_no_invented_country():
    user = User.from_event({"from": "telegram-22890123456", "country": None})
    assert user == User("telegram-22890123456", None)
    assert User.from_event({"from": "telegram-22890123456", "country": "FR"}).country is Country.FR


def test_the_refusal_message_goes_to_the_manifest():
    bot = Bot("pays")
    bot.countries(Allowed(Country.TG), refusal_message=CountryMessage("Not yet in {country}.", times=2))
    assert bot._countries == {"autorises": ["TG"], "mot": {"texte": "Not yet in {country}.", "fois": 2}}
    muet = Bot("pays")
    muet.pays(Allowed(Pays.TG), message_de_refus=MessageDePays.silence())
    assert muet._countries == {"autorises": ["TG"], "mot": {"silence": True}}
    assert repr(CountryMessage.silent()) == "CountryMessage.silent()"
    with pytest.raises(ValueError):
        CountryMessage("")
    with pytest.raises(Exception):
        Bot("pays").countries(Allowed(Country.TG), refusal_message="Désolé")   # type: ignore[arg-type]
