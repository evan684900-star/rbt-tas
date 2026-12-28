# RBT-TAS 🤖🎮

Un robot qui te regarde jouer, apprend, puis joue à ta place. Pour Windows.

## Démarrer

1. Installe [Python 3.13](https://www.python.org/downloads/).
2. Télécharge ce projet (bouton **Code**, puis **Download ZIP**) et décompresse-le.
3. Double-clique sur `lancer.bat`. La première fois, il installe tout : ça prend quelques minutes.

Pour l'essayer sans risque, lance le petit jeu fourni dans un terminal ouvert dans le dossier :
`.venv\Scripts\python.exe jeu_test\attrape.py`

## Utilisation

1. Mets ton jeu en **mode fenêtré**, puis choisis sa fenêtre dans l'appli.
2. **Regarde-moi jouer** : joue 10 minutes ou plus. `F8` pour finir.
3. **Entraîne-toi** : de quelques dizaines de secondes à quelques minutes.
4. **À toi de jouer !** Lâche le clavier. `F8` l'arrête à tout moment.

**Pour le rendre vraiment bon :** quand il fait n'importe quoi, appuie sur `F9`, montre-lui la bonne
façon de faire, rappuie sur `F9`. Puis relance l'entraînement. Il apprend surtout de ces corrections.

La page **Analyses** montre pour chaque partie le rythme, les touches utilisées, les zones animées
de l'écran, et compare le robot à toi.

## Deux sortes de joueurs

| | Robot qui apprend | Bot expert |
|---|---|---|
| Fonctionne sur | presque tous les jeux au clavier | un seul jeu |
| Il lui faut | tes parties | un fichier Python écrit pour ce jeu |
| Niveau | au mieux, proche du tien | peut être bien plus fort que toi |

Un bot expert est un fichier dans `experts/` avec `NOM` (le nom du profil) et `decider(image)`,
qui renvoie les touches à tenir. Exemple : [`experts/attrape_la_balle.py`](experts/attrape_la_balle.py).

## À savoir

- **Jeux solo uniquement.** En ligne, c'est de la triche et tu risques le bannissement.
- Il gère le clavier (flèches, lettres, Espace, Entrée, Maj, Ctrl) et les clics, **pas les mouvements
  de la souris** ni la manette.
- La fenêtre du jeu doit rester visible : il regarde l'écran, comme toi.
- Si le jeu tourne en administrateur, lance aussi `lancer.bat` en administrateur.
- Les touches ne sont lues que quand la fenêtre du jeu est au premier plan. Tout reste sur ton PC,
  dans `parties/`. Ne tape pas de mot de passe dans le jeu pendant l'observation.

## Tests

`python -m pytest tests` pour le cœur, `python tests/bout_en_bout.py` pour une vraie partie à l'écran
(ne touche à rien pendant ce temps).
