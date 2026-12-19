"""The referral programme of a bot (technas.referral): declared in objects, the link, the milestone, the two rewards."""

import pytest

from technas.bot import Bot, BotError, Context, Message, Reply
from technas.referral import (Jalon, Milestone, ParMois, Parrainage, PerMonth, Referral, ReferralError,
                              ReferralReward, ReferralRole)

TEST_DONE = Milestone("test_done")
LINK = {"code": "K7F2", "link": "https://wa.me/22872096926?text=Dodokpo%20K7F2"}


def _bot() -> Bot:
    bot = Bot("english_level")
    bot.referral(Referral(reward="one free lesson", when=TEST_DONE, cap=PerMonth(5)))

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if message.text == "done":
            ctx.referral.reach(TEST_DONE)
            return Reply.text(f"Invite a friend: {ctx.referral.link()}")
        return Reply.text(f"Your code: {ctx.referral.code}")

    @bot.on_referral_reward
    def rewarded(reward: ReferralReward, ctx: Context) -> Reply:
        ctx.profile["lessons"] = ctx.profile.get("lessons", 0) + 1
        who = "your friend finished" if reward.role is ReferralRole.REFERRER else "welcome"
        return Reply.text(f"{who}: {reward.reward}{' (capped)' if reward.capped else ''}")

    return bot


def _message(text: str) -> dict:
    return {"type": "whatsapp.message", "text": text, "from": "22890000002", "referral": LINK, "profile": {}}


def test_the_manifest_declares_the_programme_and_task_due():
    manifest = _bot().manifest()
    assert manifest["parrainage"] == {"jalon": "test_done", "plafond": {"par_mois": 5}}
    assert "task.due" in manifest["evenements"]


def test_the_link_and_the_milestone_reached_in_a_turn():
    bot = _bot()
    plain = bot.handle(_message("hello"))
    assert plain["actions"][0]["texte"] == "Your code: K7F2" and "jalon" not in plain
    done = bot.handle(_message("done"))
    assert done["jalon"] == "test_done"
    assert done["actions"][0]["texte"].endswith("?text=Dodokpo%20K7F2")


@pytest.mark.parametrize("role,text", [("referred", "welcome: one free lesson"),
                                       ("referrer", "your friend finished: one free lesson")])
def test_each_reward_reaches_its_handler_with_the_person_profile(role, text):
    event = {"type": "task.due", "task": "r1", "data": None, "attempt": 1, "can_reply": True, "from": "22890000001",
             "profile": {"lessons": 2}, "referral_reward": {"role": role, "milestone": "test_done", "capped": False}}
    wire = _bot().handle(event)
    assert wire["actions"][0]["texte"] == text
    assert wire["profil"]["lessons"] == 3


def test_the_objects_refuse_what_the_hub_would():
    with pytest.raises(ReferralError):
        Milestone("Test done")
    with pytest.raises(ReferralError):
        PerMonth(0)
    with pytest.raises(ReferralError):
        Referral(reward="x", when="test_done")          # a Milestone, not a text
    bot = _bot()
    with pytest.raises(ReferralError):
        bot.referral(Referral(reward="x", when=TEST_DONE))      # one per bot
    ctx = Context(None, {"referral": LINK})
    from technas.referral import ReferralLink
    ctx._referral = ReferralLink(LINK, Referral(reward="x", when=TEST_DONE))
    with pytest.raises(ReferralError):
        ctx.referral.reach("another_one")


def test_a_programme_needs_its_reward_handler():
    bot = Bot("half")
    bot.referral(Referral(reward="x", when=TEST_DONE))

    @bot.on_message
    def answer(message: Message) -> str:
        return "hi"

    with pytest.raises(BotError):
        bot.manifest()


def test_french_names():
    assert Parrainage is Referral and Jalon is Milestone and ParMois is PerMonth
    bot = Bot("niveau")
    bot.parrainage(Parrainage(reward="une leçon offerte", when=Jalon("test_fini"), cap=ParMois(5)))
    bot.on_recompense_de_parrainage(lambda recompense, ctx: Reply.text("ok"))
    bot.on_message(lambda message, ctx: Reply.text("salut"))
    assert bot.manifest()["parrainage"] == {"jalon": "test_fini", "plafond": {"par_mois": 5}}
