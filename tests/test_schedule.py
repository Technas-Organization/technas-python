"""Tâches planifiées (`@bot.on_schedule`, 18/12/2026, Jonas : « le SDK permet-il un cron job ? ») : objets typés,
manifeste lu par le hub, une exécution sans personne, `ctx.send` borné, et la même prochaine heure que le hub."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from technas.bot import (MAX_SENDS_PER_RUN, Bot, BotError, Context, Reply, Schedule, ScheduledRun, ScheduleError,
                         ScheduleTurn, Send, Timezone, Weekday)

LOME = ZoneInfo("Africa/Lome")


def _bot(**options):
    bot = Bot("matin", **options)

    @bot.on_schedule(Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME))
    def bonjour(run: ScheduledRun, ctx: Context) -> None:
        for person in ctx.db.collection("inscrits").find():
            ctx.send(person["numero"], Reply.text(f"Bonjour {person['prenom']}, le mot du jour."))
        ctx.log(f"{run.name} {run.scheduled:%H:%M}")

    return bot


def test_les_constructeurs_ecrivent_le_cron():
    assert Schedule.daily(at=time(8)).expression == "0 8 * * *"
    assert Schedule.daily(at=time(7, 30), timezone="Africa/Lome").timezone == "Africa/Lome"
    assert Schedule.weekly(Weekday.MONDAY, at=time(9)).expression == "0 9 * * 1"
    assert Schedule.monthly(1, at=time(7)).expression == "0 7 1 * *"
    assert Schedule.hourly(minute=30).expression == "30 * * * *"
    assert Schedule.cron("0  8 * * 1-5").expression == "0 8 * * 1-5"


@pytest.mark.parametrize("faire", [
    lambda: Schedule.cron("0 8 * *"), lambda: Schedule.cron("61 8 * * *"), lambda: Schedule.cron("0 8 * * MON"),
    lambda: Schedule.daily(at=time(8, 0, 30)), lambda: Schedule.daily(at="8h"), lambda: Schedule.monthly(31, at=time(8)),
    lambda: Schedule.weekly(9, at=time(8)), lambda: Schedule.daily(at=time(8), timezone="Lune/Mer"),
])
def test_un_planning_de_travers_leve_tout_de_suite(faire):
    with pytest.raises(ScheduleError):
        faire()


def test_les_prochaines_heures_dans_le_fuseau():
    vendredi = datetime(2026, 12, 18, 9, tzinfo=LOME)
    assert [d.strftime("%a %d %H:%M") for d in Schedule.weekly(Weekday.MONDAY, at=time(7, 30), timezone="Africa/Lome")
            .next_runs(vendredi, 2)] == ["Mon 21 07:30", "Mon 28 07:30"]
    assert Schedule.cron("0 0 29 2 *").next_runs(vendredi, 1)[0].year == 2028


def test_le_manifeste_declare_la_tache_et_l_evenement():
    manifeste = _bot().manifest()
    assert manifeste["evenements"] == ["schedule.run"]
    assert manifeste["planifiees"] == [{"nom": "bonjour", "cron": "0 8 * * *", "fuseau": "Africa/Lome"}]


def test_le_fuseau_du_bot_sert_de_defaut():
    bot = Bot("matin", timezone=Timezone.AFRICA_LOME)
    bot.on_schedule(Schedule.weekly(Weekday.MONDAY, at=time(9)), name="lundi")(lambda run: None)
    assert bot.manifest()["planifiees"] == [{"nom": "lundi", "cron": "0 9 * * 1", "fuseau": "Africa/Lome"}]


@pytest.mark.parametrize("planning, mot", [
    (Schedule.cron("*/5 * * * *"), "15 minutes"), (Schedule.cron("0 0 30 2 *"), "never comes")])
def test_trop_souvent_ou_jamais_leve_a_l_import(planning, mot):
    bot = Bot("matin")
    with pytest.raises(BotError, match=mot):
        bot.on_schedule(planning, name="t")(lambda run: None)


def test_noms_doubles_trop_de_taches_et_mauvais_nom():
    bot = Bot("matin")
    for i in range(5):
        bot.on_schedule(Schedule.daily(at=time(i)), name=f"t{i}")(lambda run: None)
    with pytest.raises(BotError, match="5 scheduled tasks"):
        bot.on_schedule(Schedule.daily(at=time(9)), name="t9")(lambda run: None)
    autre = Bot("yy")
    autre.on_schedule(Schedule.daily(at=time(9)), name="a")(lambda run: None)
    with pytest.raises(BotError, match="Two scheduled tasks"):
        autre.on_schedule(Schedule.daily(at=time(10)), name="a")(lambda run: None)
    with pytest.raises(BotError, match="1 to 32"):
        Bot("zz").on_schedule(Schedule.daily(at=time(9)), name="Matin")(lambda run: None)


def test_une_execution_ecrit_aux_inscrits():
    bot = _bot()
    bot.test_db.collection("inscrits").insert({"numero": "22890000001", "prenom": "Awa"})
    tour = bot.test_schedule()
    assert isinstance(tour, ScheduleTurn) and tour.run.name == "bonjour" and tour.run.timezone == "Africa/Lome"
    assert tour.run.scheduled.hour == 8 and tour.logs[-1].endswith("bonjour 08:00")
    assert tour.sends == (Send("22890000001", Reply.text("Bonjour Awa, le mot du jour.")),)
    assert tour.wire == {"envois": [{"a": "22890000001",
                                     "actions": [{"type": "texte", "texte": "Bonjour Awa, le mot du jour."}]}]}


def test_l_evenement_du_hub_est_lu():
    bot, vus = Bot("matin"), []
    bot.on_schedule(Schedule.daily(at=time(8), timezone="Africa/Lome"), name="bonjour")(lambda run: vus.append(run))
    rendu = bot.handle({"type": "schedule.run", "schedule": "bonjour", "run": "bonjour-1797310800",
                        "scheduled": 1797310800, "cron": "0 8 * * *", "late": 3, "retry": 1,
                        "timezone": "Africa/Lome", "now": 1797310803})
    assert rendu == {}
    assert (vus[0].id, vus[0].retry, vus[0].late, vus[0].scheduled.hour) == ("bonjour-1797310800", 1, timedelta(seconds=3), 5)


def test_ctx_send_borne():
    bot = Bot("matin")

    @bot.on_schedule(Schedule.daily(at=time(8)))
    def tous(run, ctx):
        for i in range(MAX_SENDS_PER_RUN + 1):
            ctx.send(f"2289000{i:04d}", "Bonjour")

    with pytest.raises(BotError, match=f"{MAX_SENDS_PER_RUN} people"):
        bot.test_schedule()


@pytest.mark.parametrize("corps, mot", [
    (lambda ctx: ctx.send("+228 90", "x"), "digits only"),
    (lambda ctx: ctx.send("22890000001", Reply.handoff("x")), "hand over"),
    (lambda ctx: [ctx.send("22890000001", "a"), ctx.send("22890000001", "b")], "twice"),
    (lambda ctx: ctx.state.update(x=1), "ctx.db"),
    (lambda ctx: "Bonjour", "nobody wrote"),
])
def test_ce_qu_une_tache_ne_fait_pas(corps, mot):
    bot = Bot("matin")
    bot.on_schedule(Schedule.daily(at=time(8)), name="t")(lambda run, ctx: corps(ctx))
    with pytest.raises(BotError, match=mot):
        bot.test_schedule()


def test_ctx_send_hors_d_une_tache_dit_quoi_faire():
    bot = Bot("echo")

    @bot.on_message
    def echo(message, ctx):
        ctx.send("22890000001", "x")

    with pytest.raises(BotError, match="return the Reply"):
        bot.test_message("salut")


def test_la_prochaine_heure_est_celle_du_hub():
    """Le hub calcule la même chose (`app/locataires/cron.py`) : mêmes cas que ses tests."""
    cas = [("0 8 * * *", "2026-12-18 09:00", "2026-12-19 08:00"), ("30 7 * * 1", "2026-12-18 09:00", "2026-12-21 07:30"),
           ("0 12 13 * 5", "2026-12-18 09:00", "2026-12-18 12:00"), ("0 8 * * 7", "2026-12-18 09:00", "2026-12-20 08:00")]
    for expression, depuis, attendu in cas:
        moment = datetime.strptime(depuis, "%Y-%m-%d %H:%M").replace(tzinfo=LOME)
        assert Schedule.cron(expression, "Africa/Lome").next_runs(moment, 1)[0].strftime("%Y-%m-%d %H:%M") == attendu


def test_retry_et_retard():
    tour = _bot().test_schedule(retry=2, late=timedelta(minutes=3))
    assert tour.run.retry == 2 and tour.run.late == timedelta(minutes=3)


_DOSSIER = '''from datetime import time
from technas.bot import Bot, Schedule, Timezone

bot = Bot("matin", timezone=Timezone.AFRICA_LOME)


@bot.on_schedule(Schedule.daily(at=time(8)))
def bonjour(run, ctx):
    ctx.log(f"{run.name} {run.scheduled:%H:%M} retente {run.retry}")


handle = bot.handle
'''


def _dossier(tmp_path):
    (tmp_path / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (tmp_path / "bot.py").write_text(_DOSSIER, encoding="utf-8")
    return tmp_path


def test_check_et_run_connaissent_les_taches(tmp_path):
    """0.29.1 : `technas check`, `run` et `deploy` refusaient un bot à tâche planifiée (manifeste lu sans elles)."""
    from technas.functions import FunctionsError, check, run_local

    root = _dossier(tmp_path)
    assert check(root, cache=False).manifest["planifiees"] == [{"nom": "bonjour", "cron": "0 8 * * *", "fuseau": "Africa/Lome"}]
    joue = run_local(root, {"type": "schedule.run", "schedule": "bonjour", "scheduled": 1797321600})
    assert joue.response == {} and "bonjour 08:00 retente 0" in joue.logs
    with pytest.raises(FunctionsError, match="no scheduled task 'soir'"):
        run_local(root, {"type": "schedule.run", "schedule": "soir"})


@pytest.mark.parametrize("planifiees, evenements, mot", [
    ([{"nom": "t", "cron": "*/5 * * * *", "fuseau": "UTC"}], ["schedule.run"], "15 minutes"),
    ([{"nom": "t", "cron": "0 8 * *", "fuseau": "UTC"}], ["schedule.run"], "five fields"),
    ([{"nom": "T", "cron": "0 8 * * *"}], ["schedule.run"], "lowercase"),
    ([{"nom": "t", "cron": "0 8 * * *"}], ["whatsapp.message"], "without \"schedule.run\""),
    (None, ["schedule.run"], "without `planifiees`"),
])
def test_le_manifeste_ecrit_a_la_main_est_lu_comme_le_hub(planifiees, evenements, mot):
    from technas.functions import _manifest_defects

    manifeste = {"nom": "matin", "runtime": "python", "entree": "bot.py", "evenements": evenements}
    if planifiees is not None:
        manifeste["planifiees"] = planifiees
    assert any(mot in d for d in _manifest_defects(manifeste)), _manifest_defects(manifeste)
