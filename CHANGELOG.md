# Journal des versions

## 0.22.0

- Cartes à partager : la famille `resultat` (un quiz, une séance). Elle seule prend `overline` (30 signes, à la
  place de « RÉSULTAT »), `footer` (`None` : « niveau estimé » ; `""` : la date seule ; sinon 40 signes) et `note`
  (60 signes). Toute autre famille les refuse (`ReplyError`) : une carte de niveau garde « niveau estimé ».
- Aucun texte d'une carte, légende comprise, ne dit « certifié », « diplôme » ni « TOEIC » (sans casse ni accents).
- Sur le fil, l'action `carte` porte `surtitre`, `mention` et `note`.

## 0.21.0

- L'appel sans modèle de voix : `Say.silence()`, `Say.silence(wait=…)` (1 à 900 s, sans ligne) et `Say(…).without_voice_line()`.

## 0.20.0

- `ctx.db` : les documents d'un bot, tenus par Technas.
