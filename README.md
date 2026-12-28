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

### Et si c'est toi qui te loupes ?

Il ne copie pas tes erreurs, tant qu'il peut les reconnaître :

- **Tu prends un coup** : montre-lui une fois ta vie (voir « Les infos à l'écran »).
  Dès que ta vie baisse, il sait que la seconde d'avant était une erreur. Rien à régler pour Nétherion.
- **`F2` = « oups, raté »** : les 3 dernières secondes ne servent pas de modèle. Rappuie aussitôt pour
  remonter de 3 secondes de plus. Ça marche aussi pendant « Regarde-moi jouer ».
- **Tu recommences le passage** : pendant une correction `F9`, si tu repasses au même endroit dans la
  minute en jouant autrement, il ne garde que ton dernier essai.

Refais donc toujours le passage **en le réussissant** : c'est cet essai-là qu'il copie. Sans coup
reçu, `F2` ou deuxième essai, il ne peut pas deviner qu'un geste était raté.

### Les infos à l'écran

Clique sur **Montrer des infos à l'écran**, entoure une zone à la souris, puis dis-lui ce que c'est.
Il affiche aussitôt ce qu'il lit, pour que tu vérifies. Un nombre, une barre ou des cœurs, 12 zones maximum :

| Tu lui dis | Ce qu'il en fait |
|---|---|
| **Ma vie** | si elle baisse, la seconde d'avant était une erreur : il ne la copie pas |
| **Une info utile** (munitions, énergie…) | il s'en sert pour décider, par exemple recharger à 0 |
| **Un résultat** (score, argent…) | il le suit dans les analyses, sans s'en servir pour jouer |

- Règle les zones **avant** de lui montrer tes parties : il ne peut pas relire les anciennes.
- Elles doivent rester **à la même place** à l'écran. Il ne lit pas les mots ni les icônes.
- Si ta vie est une barre, une mort d'un seul coup avec beaucoup de vie peut lui échapper : il croit
  que la barre est cachée par un menu. Utilise `F2`.

La page **Analyses** montre pour chaque partie où et comment les coups sont tombés, l'évolution de tes
infos, le rythme, les touches utilisées, les zones animées de l'écran, et compare le robot à toi.

## Deux sortes de joueurs

| | Robot qui apprend | Bot expert |
|---|---|---|
| Fonctionne sur | presque tous les jeux au clavier | un seul jeu |
| Il lui faut | tes parties | un fichier Python écrit pour ce jeu |
| Niveau | au mieux, proche du tien | peut être bien plus fort que toi |

Un bot expert est un fichier dans `experts/` avec `NOM` (le nom du profil) et `decider(image)`,
qui renvoie les touches à tenir. Exemple : [`experts/attrape_la_balle.py`](experts/attrape_la_balle.py).

### Le bot expert de Nétherion

[`experts/netherion.py`](experts/netherion.py) joue à [Nétherion](https://netherion.vercel.app) en ne
regardant que l'écran. Il avance, se bat, se soigne, escalade et rallume des lanternes.

1. Ouvre le jeu et mets-le en **plein écran** (`F11`) : les onglets du navigateur fausseraient ses mesures.
2. Commence une partie et **prends l'épée** : le bot démarre à partir de là.
3. Dans l'appli, crée un profil dont le nom contient `Nétherion`, puis lance le bot expert.

Il explore un peu au hasard : en 3 minutes, il rallume 2 ou 3 des 3 lanternes du premier niveau, et passe
parfois la grande porte. Il ne sait pas finir le jeu.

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
