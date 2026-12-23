"""Dodokpo in small: one menu with a sub-menu, answered in writing and on a call. `technas chat examples/dodokpo_menu`."""
from pathlib import Path

from technas.bot import Bot, MenuPhrases
from technas.menus import CallSettings, MenuTree, Option, Recordings

THEMES = MenuTree("Quel thème ?",
    Option("Voyage", lambda pick, ctx: "On part en voyage. Première question : où est la gare ?", after_silence=5),
    Option("Cuisine", lambda pick, ctx: "On passe en cuisine. Première question : que manges-tu le matin ?"))
MENU = MenuTree("Que veux-tu faire ?",
    Option("Test de niveau", lambda pick, ctx: "Ton niveau est B1.", said="le test de niveau"),
    Option("Conversation", THEMES, said="la conversation"),
    welcome="Bienvenue chez Dodokpo.")

# Everything below is optional: `calls=True` is enough. Here the voice says « tape », the caller may SAY the choice,
# and the menus are files recorded once (`technas menus record`), so no AI is spent to read them.
CALLS = CallSettings(spoken=True, recordings=Recordings.load(Path(__file__).with_name("menus.json")),
    phrases=MenuPhrases(option="Pour {label}, tape {key}.", repeat="Pour réécouter, tape l'{key}.",
                        unknown="Je n'ai pas compris ton choix."))

bot = Bot("dodokpo_menu")
bot.menu(MENU, calls=CALLS)
handle = bot.handle
