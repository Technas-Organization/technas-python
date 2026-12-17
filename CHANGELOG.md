# Journal des versions

## 0.21.0 (non publiée)

- Cartes à partager : la famille `resultat` (un quiz, une séance). Elle seule prend `overline` (30 signes, à la
  place de « RÉSULTAT »), `footer` (`None` : « niveau estimé » ; `""` : la date seule ; sinon 40 signes) et `note`
  (60 signes). Toute autre famille les refuse (`ReplyError`) : une carte de niveau garde « niveau estimé ».
- Aucun texte d'une carte, légende comprise, ne dit « certifié », « diplôme » ni « TOEIC » (sans casse ni accents).
- Sur le fil, l'action `carte` porte `surtitre`, `mention` et `note`.

## 0.20.0 (non publiée)

Réservée aux PR #4 et #5 (`Say.silence()`, `Say(…).without_voice_line()`), d'une autre session.
