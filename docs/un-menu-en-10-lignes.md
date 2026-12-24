# Un menu en 10 lignes, à l'écrit et en appel

Vous écrivez le menu, et ce que fait chaque choix. Technas fait le reste : les boutons sur WhatsApp, Instagram et
Messenger, et au téléphone les touches, l'annonce du choix, la réécoute, le retour et l'au revoir.

## Le bot entier

Python (`bot.py`) :

```python
from technas.bot import Bot
from technas.menus import MenuTree, Option

bot = Bot("dodokpo_menu", language="fr")
bot.menu(MenuTree("Que veux-tu faire ?",
    Option("Test de niveau", lambda pick: "Ton niveau est B1."),
    Option("Conversation", MenuTree("Quel thème ?",
        Option("Voyage", lambda pick: "Première question : où est la gare ?", after_silence=5),
        Option("Cuisine", lambda pick: "Première question : que manges-tu le matin ?")))), calls=True)
handle = bot.handle
```

Node (`bot.mjs`) :

```js
import { Bot } from "technas/bot";
import { MenuTree, Option } from "technas/menus";

const bot = new Bot("dodokpo_menu", { language: "fr" });
bot.menu(new MenuTree("Que veux-tu faire ?", [
  new Option("Test de niveau", (pick) => "Ton niveau est B1."),
  new Option("Conversation", new MenuTree("Quel thème ?", [
    new Option("Voyage", (pick) => "Première question : où est la gare ?", { afterSilence: 5 }),
    new Option("Cuisine", (pick) => "Première question : que manges-tu le matin ?")])),
]), { calls: true });
export const handle = bot.handle;
```

Essayez sur votre machine avec `technas chat .`, puis mettez en service avec `technas deploy .`.

## Ce que vit la personne

| À l'écrit | En appel |
|---|---|
| Elle écrit n'importe quoi : la question et deux boutons | Elle appelle : « Que veux-tu faire ? Pour Test de niveau, faites le 1. Pour Conversation, faites le 2. » |
| Elle touche « Conversation » : les deux thèmes, et « Menu précédent » | Elle tape 2 : « Choix 2 : Conversation. », puis les deux thèmes, et le 0 pour revenir |
| Elle touche « Cuisine » : votre réponse, et « Menu précédent » | Elle ne tape rien pendant 5 secondes : « Voyage » part tout seul (`after_silence=5`) |
| | Elle tape l'étoile : le menu est relu. Une touche coupe toujours la voix |
| | Elle se tait 20 secondes, ou le menu est lu 3 fois : un au revoir, puis l'appel se termine |

## Ce que rend votre fonction

| Vous rendez | Il se passe |
|---|---|
| Une phrase | Elle est écrite ou dite, puis le retour au menu est proposé |
| Rien | Le même menu |
| Un `MenuTree` de l'arbre, ou `MENU.after("Test fini : 8 sur 10.")` | Ce menu, après votre phrase |
| Un `Reply` à l'écrit, un `Say` en appel (`pick.on_call`, `pick.onCall` en Node) | Vous reprenez la main : un document, une conversation en direct, la fin de l'appel |

`pick` dit aussi quel choix a été fait (`pick.option.value`), par qui (`pick.sender`), et comment : à la voix (`pick.spoken`)
ou par le silence (`pick.silent`).

## Les réglages de l'appel

`calls=True` suffit. Sinon, `calls=CallSettings(...)`. Chaque règle se change, et `None` (`null` en Node) l'éteint.

| Réglage | Au départ | Ce qu'il change |
|---|---|---|
| `silence` | 20 | Secondes sans réponse avant l'au revoir (3 à 120) |
| `readings` | 3 | Lectures du menu avant l'au revoir (1 à 10) |
| `repeat`, `back` | `"*"`, `"0"` | Les touches pour réécouter et pour revenir |
| `spoken` | éteint | La personne peut aussi DIRE son choix : « deux », « la conversation » |
| `say_labels` (`sayLabels`) | éteint | Avec `spoken` : le menu invite à dire le nom du choix, « Dites « mes commandes », ou faites le 2. » |
| `second_listen` (`secondListen`) | éteint | Avec `spoken` : un mot court mal compris est réécouté dans la langue du menu |
| `phrases` | selon la langue | Les phrases autour du menu, par exemple `MenuPhrases(option="Pour {label}, tape {key}.")` |
| `recordings` | aucun | Vos menus enregistrés une fois, joués tels quels |
| `sounds`, `voice_line` (`voiceLine`) | allumés | Le jingle du décroché, le modèle de voix |

### Dire son choix

Nous avons mesuré 20 phrases en français, anglais, allemand et espagnol (16 choix, 4 phrases sans choix), avec des voix de
synthèse : 12 choix sur 16 reconnus, 13 avec `second_listen`, et aucun choix fait à tort. Les ratés sont surtout des mots
très courts. Une phrase entendue coûte 1 crédit IA, une réécoute 1 de plus. Quand un mot n'est pas reconnu, le menu est relu
et les touches marchent toujours : gardez-les dans la phrase du menu.

Au téléphone, un mot d'une syllabe comme « un » s'entend souvent mal, et un nom rarement. `say_labels` (`sayLabels` en Node)
invite donc à dire le nom du choix. Les touches et les numéros restent acceptés.

**Déclarez les mots que la personne dira.** Le nom lu est toujours compris ; ajoutez dans `words` ses façons courtes :

```python
Option("Le test", start, said="le test à l'oreille", words=("à l'oreille",))
Option("Les deux", both, said="les deux", words=("les deux ensemble", "tous les deux"))
```

```js
new Option("Le test", start, { said: "le test à l'oreille", words: ["à l'oreille"] })
new Option("Les deux", both, { said: "les deux", words: ["les deux ensemble", "tous les deux"] })
```

Un mot qui n'est déclaré nulle part n'est pas un choix : le menu est relu. Ne donnez pas le même mot à deux choix.

## Enregistrer les menus

La voix lit un menu à chaque appel. Vous pouvez l'enregistrer une fois :

```bash
technas menus record . --dry-run
```

```bash
technas menus record . --voice marin --base-url https://media.example.com/menus
```

La première commande montre les textes, sans rien dépenser. La seconde les enregistre, réécoute chaque fichier, refait
celui qui ne dit pas le bon texte, et écrit `menus.json`. Mettez les fichiers à cette adresse, puis :

- Python : `calls=CallSettings(recordings=Recordings.load(Path(__file__).with_name("menus.json")))`
- Node : `calls: new CallSettings({ recordings: Recordings.load(new URL("./menus.json", import.meta.url)) })`

Un texte changé est lu par la voix jusqu'au prochain enregistrement. Rien ne casse.

## L'exemple complet

[`examples/dodokpo_menu`](https://github.com/Technas-Organization/technas-python/tree/main/examples/dodokpo_menu) : le même
menu qui tutoie, avec le choix à la voix et ses trois menus déjà enregistrés (25 crédits IA, une seule fois).

## Les limites

9 choix par menu, 6 niveaux, des titres de 20 signes (ce sont des boutons ; `said="…"` donne à la voix un texte plus long), et
600 signes lus par menu, 400 pour le premier. Au-delà, `technas check` refuse et dit quoi raccourcir.
