# RBT-TAS 🤖🎮

Un robot qui te regarde jouer, apprend, puis joue à ta place. Pour Windows.

## Démarrer

1. Installe [Python 3.13](https://www.python.org/downloads/).
2. Télécharge ce projet (bouton **Code**, puis **Download ZIP**) et décompresse-le.
3. Double-clique sur `lancer.bat`. La première fois, il installe tout : ça prend quelques minutes.

Pour l'essayer sans risque, lance le petit jeu fourni dans un terminal ouvert dans le dossier :
`.venv\Scripts\python.exe jeu_test\attrape.py`

## Réglages

- **Tes touches** : change `F8`, `F9` et `F2` si ton jeu s'en sert déjà. Les autres pages de ce guide citent celles d'origine.
- **Petits sons** quand il commence, te rend la main ou s'arrête.
- **S'entraîner tout seul** dès que tu as fini de lui montrer une partie.
- **En douceur** : l'entraînement n'occupe qu'un cœur du processeur. C'est plus long, mais le PC reste utilisable.
- **Mes jeux** : la place prise par chaque jeu. **Faire de la place** enlève les images des vieilles parties du robot, jamais les
  tiennes. **Sauvegarder ce jeu** met tout dans un fichier `.zip`, et **Remettre une sauvegarde** ne remplace jamais rien.
- **Tout vérifier** : ce qui marche et ce qui coince, avec un rapport à copier si tu demandes de l'aide. Rien n'est envoyé tout seul.

## Utilisation

1. Mets ton jeu en **mode fenêtré**, puis choisis sa fenêtre dans l'appli.
2. **Regarde-moi jouer** : joue 10 minutes ou plus. `F8` pour finir.
3. **Entraîne-toi** : de quelques dizaines de secondes à 15 minutes, surtout s'il apprend aussi la souris.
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
| **La vie de l'adversaire** | il s'en sert pour jouer, et fait le bilan de vos combats |
| **Un résultat** (score, argent…) | il le suit dans les analyses, sans s'en servir pour jouer |

- Règle les zones **avant** de lui montrer tes parties : il ne peut pas relire les anciennes.
- Elles doivent rester **à la même place** à l'écran. Il ne lit pas les mots ni les icônes.
- Si ta vie est une barre, une mort d'un seul coup avec beaucoup de vie peut lui échapper : il croit
  que la barre est cachée par un menu. Utilise `F2`.

La page **Analyses** montre pour chaque partie où et comment les coups sont tombés, l'évolution de tes
infos, le rythme, les touches utilisées, les zones animées de l'écran, et compare le robot à toi.

Une partie coupée par un plantage n'est pas perdue : à la prochaine ouverture, il la retrouve, à une minute près.

### Les combats

Entoure **ta vie** et **la vie de l'adversaire** avant de lui montrer tes combats. **Analyses** compte alors les coups donnés
et reçus, les duels gagnés, les ripostes, et dit quelle touche porte le plus souvent.

Son **caractère** se choisit à l'étape 3 :

| Caractère | Ce qu'il fait |
|---|---|
| **Posé** | il n'agit que s'il est aussi sûr que toi |
| **Normal** | il ose davantage. Dans un jeu de combat d'essai : 63 duels gagnés contre 26, pour un peu moins de coups reçus |
| **Fonceur** | il ose encore plus (81 duels gagnés), même les clics de la souris. Déconseillé s'il y a des bêtes ou des alliés à épargner |

Sauf en **Posé**, il garde aussi **ton rythme** : s'il tape ou saute moins souvent que toi, il se rattrape aux moments qui s'y
prêtent le mieux. Cela ne vaut que pour les gestes que tu fais au moins dix fois par minute, jamais pour les clics.

### Voir s'il progresse

Dans **Analyses** :

- **Exemple parfait** : une partie dont tu es fier compte double à l'entraînement. **À ignorer** : il n'en apprend rien.
- **Revoir cette partie** se pilote au clavier (Espace, flèches, `C`, `R`), au ralenti ou jusqu'à 4 fois plus vite. **Garder un
  film** enregistre 10 secondes en GIF.
- **Voir sa progression** : ses parties et ses entraînements au fil du temps, ses records, et **ce qui l'aiderait le
  plus** (plus de jeu à étudier, une touche trop rare, une info à entourer…).
- **Revoir cette partie** : l'écran tel que le robot le voit, avec les coups reçus. Tu peux y marquer un raté après
  coup : **Début du raté**, avance, puis **Fin du raté**. Il ne le copiera pas au prochain entraînement.

Ce qui se passe pendant l'entraînement :

- **Il peut être coupé** : `F8` ou un PC éteint, et il reprend là où il en était, tant que tes parties n'ont pas changé.
- **Il ne régresse pas en douce** : si le nouveau cerveau imite moins bien tes parties que l'ancien, l'ancien reste.
  **Reprendre l'autre cerveau** permet de changer à la main.
- **Il mesure ton temps de réaction** : tu appuies un peu après avoir vu. S'il en est sûr, il compense, pour ne pas
  réagir en retard comme un humain.
- **Il retient combien de temps tu tiens chaque touche** : il ne les garde pas enfoncées bien plus longtemps que toi.

### La garde

Il surveille un endroit pendant que tu es absent, et tire sur les monstres que tu lui as montrés.

1. **Régler la garde** : entoure un monstre, donne-lui un nom, **Ajouter**. Prends une « nouvelle photo »
   pour le montrer sous d'autres poses. 8 images maximum.
2. Choisis si besoin **la zone à surveiller** et **la touche qui sort l'arme**.
3. Si ton jeu affiche un signe quand un mur bloque le tir, montre-le aussi : tant qu'il le voit, il ne tire pas.
   Sans ce signe, il abandonne une cible après 3 secondes de tir sans résultat.
4. Des bêtes à épargner ? Choisis **Un ami à ne jamais toucher** et entoure-les. Il retient son tir quand elles sont dans sa
   ligne de mire. Seule limite : une bête entièrement cachée derrière un monstre dès le début, il ne peut pas la voir.
5. À l'étape 3, choisis **Monter la garde**. `F8` l'arrête.

Il ne tire que sur ce qui ressemble à tes images, avec un clic gauche. Il ne se déplace pas.

Pour surveiller un endroit, préfère la garde au robot qui apprend : lui peut toucher une bête à épargner.

### Jouer à la manette

Le robot joue toujours au clavier et à la souris, mais il peut apprendre d'une partie à la manette :

1. Branche la manette et clique sur **Ma manette**. Appuie sur un bouton pour vérifier que l'appli la voit.
2. Choisis, pour chaque bouton, la touche du clavier qui fait la même chose **dans ce jeu**, puis **Enregistrer**.
3. Montre-lui une nouvelle partie avec **Regarde-moi jouer**.

- Pour Nétherion, tout est déjà réglé (clavier français) : il suffit que le profil contienne `Nétherion`.
- Le jeu doit pouvoir se jouer au clavier.
- Il lui faut une manette Xbox, ou une autre que Windows voit comme une manette Xbox. Le stick droit n'est pas lu.
- Une partie à la manette enregistrée avant ce réglage ne contient aucun bouton : elle est ignorée à l'entraînement.

### Il cherche pourquoi tu fais ça

À la fin de chaque entraînement, le robot compare tes appuis avec ta vie, tes infos à l'écran et les coups reçus. Il en déduit
tes raisons, par exemple « tu presses E quand ta vie est sous 40 %, ensuite elle remonte ». Clique sur **Ce que j'ai compris**
pour les lire, et sur **C'est faux** s'il se trompe.

Quand il joue, il s'en sert pour :
- garder une touche pour le bon moment, si toi tu ne la presses jamais sans raison ;
- penser à un geste que tu fais presque à chaque fois, et abandonner après trois essais sans effet ;
- aller au bout d'une action longue, comme un soin ;
- arrêter de répéter la même touche devant le même écran ;
- repartir s'il campe au même endroit, ou entre deux endroits, bien plus longtemps que toi ;
- essayer tes autres touches si marcher ne le débloque pas, par exemple dans un menu.

Pendant qu'il joue, la ligne sous l'aperçu dit ce qu'il pense, et le message de fin compte ses corrections. Il explore mieux
grâce à ça, mais il ne se bat pas mieux pour autant : pour les combats, montre-lui plus de parties.

Pour l'aider, entoure ta vie et tes munitions avec **Montrer des infos à l'écran** avant de jouer : une raison qu'il ne voit pas
à l'écran, il ne peut pas la deviner. Il lui faut au moins 6 exemples du même geste. Il trouve des liens nets, il ne lit pas
dans tes pensées : « j'explore pour trouver la sortie » reste hors de sa portée.

### La carte dans sa tête

Le robot retient les endroits que tu traverses et par où tu en sors. Quand il traîne quelque part plus longtemps que toi, il
reprend ton chemin : il suit ta **dernière** sortie de chaque endroit, donc sans refaire tes détours. Si ça ne passe pas, il
essaie autrement, puis fouille l'endroit. Arrivé au bout de ce que tu lui as montré, il explore tout seul.

Pour lui donner un but, montre-lui donc une partie qui **va quelque part**. Il faut au moins cinq endroits à la suite :
dans une arène ou un jeu à un seul écran, la carte ne sert pas.

### Ses questions après une partie

Quand il a fini de jouer, il te demande ce qu'il n'a pas compris, avec l'image du moment : un écran jamais vu, un endroit où il
était coincé, des coups reçus au même endroit, une touche dont il ignore l'usage, ou une raison à confirmer. Il pose cinq
questions au plus par partie.

Réponds avec tes mots (`appuie sur E`, `saute`, `attends`) ou clique sur l'image là où il doit cliquer. Il s'en sert dès la partie
suivante, sans nouvel entraînement, quand il revoit **le même endroit**. Pour une direction (`va à droite en sautant`), il lui
suffit de reconnaître la pièce. Et s'il est perdu devant un écran très proche, comme un autre onglet du même menu, il se sert de
la réponse la plus ressemblante. Si tu as montré un bouton du doigt, il vérifie qu'il est toujours là avant de cliquer. Si ta réponse ne le débloque pas, il te le redemande.
Tu retrouves tout avec le bouton **Mes réponses**, où tu peux aussi lui en faire oublier une.

### Les jeux de combat et les duels

Avec **Montrer des infos à l'écran**, entoure ta vie : il oublie alors les gestes qui t'ont coûté un coup. Tu peux aussi entourer
la vie de l'adversaire, il en tient compte pour décider. Montre-lui surtout **la bonne parade à chaque attaque**, plusieurs fois :
il apprend à reconnaître l'attaque qui se prépare. Dans mes essais, montrer deux fois plus de combats lui fait
donner environ deux fois plus de coups, mais en prendre davantage aussi. Un coup trop rapide pour être vu venir, il le prendra.

C'est fait pour l'entraînement, les adversaires contrôlés par le jeu et les parties entre amis d'accord. En ligne contre de
vrais joueurs, c'est de la triche et ton compte risque d'être banni.

### Quand il ne connaît pas

Le robot n'a pas de base de données sur les jeux : il ne connaît que ce que tu lui as montré. Il compare donc chaque écran avec ceux
de tes parties. S'il n'a jamais rien vu qui y ressemble, il écrit « Tu ne m'as jamais montré ça » et évite les actions dont il
n'est pas sûr. Après quelques secondes il retente tout, pour ne pas rester coincé. Le message de fin dit combien de temps il
était perdu.

Pour l'aider, ouvre **Analyses**, **Revoir cette partie**, puis **Où il était perdu**. Tu vois les endroits à lui montrer.
Il compare l'allure générale de l'écran : un petit ennemi nouveau dans un décor connu ne se remarque pas.

### Lui écrire des consignes

Clique sur **Mes consignes** et écris une consigne par ligne. L'appli montre tout de suite ce que le robot a compris.

- `n'appuie jamais sur E`, `pas plus d'un E toutes les 10 secondes`, `appuie sur R de temps en temps`
- `si ma vie passe sous 30, recule`, `si munitions = 0, appuie sur R`, `quand je prends un coup, saute`
- `si je suis presque mort, recule et n'appuie pas sur F` (« blessé » : sous 60 %, « peu de vie » : 30 %, « presque mort » : 20 %)
- `va à droite`, `ne va jamais à gauche`, `joue pendant 10 minutes`

**Avec le nom des actions.** Pour Nétherion, le robot les connaît déjà : `attaque sans arrêt`, `soigne-toi quand tu es blessé`,
`n'utilise jamais la griffe`. Pour un autre jeu, apprends-lui tes mots : `recharger = R`, puis `recharge toutes les 20 secondes`.

**Plusieurs choses à la fois.** `si ma vie passe sous 30 et munitions = 0, appuie sur R`, `quand je prends un coup, saute 3 fois`,
`quand je prends un coup, va à gauche pendant 2 secondes`, `si je suis bloqué, saute`, `maj clic gauche toutes les 5 secondes`,
`si je suis bloqué depuis 5 secondes, saute`, `va à gauche pendant 2 secondes toutes les 20 secondes`

**Avec ce qui est écrit dans le jeu.** Mets le texte du jeu entre guillemets :

- `quand tu vois "Game Over", appuie sur Entrée`
- `quand tu vois "Rejouer", clique dessus`
- `quand tu vois "Zone dangereuse", va à gauche`
- `quand "Chargement" est affiché, ne touche à rien`
- `quand tu vois "Fin", attends 2 secondes puis appuie sur Entrée`
- `fais ce que le jeu te dit` : il obéit aux messages comme « Appuie sur E pour parler »

Il lit l'écran une à deux fois par seconde : un texte affiché moins d'une seconde peut lui échapper, et les polices très décorées
aussi. Il lit l'alphabet latin, pas le japonais ni le russe.

**Lire l'écran du jeu.** Ce bouton, dans la même fenêtre, montre ce que le robot arrive à lire en ce moment. Si le menu des touches
de ton jeu est ouvert, il ajoute les touches trouvées à tes consignes : vérifie-les avant d'enregistrer.

Les conditions marchent avec les infos que tu lui as montrées à l'écran. Une barre se compte en pour cent.
Pour une barre de vie, 100 % est la plus grande vie que le robot a vue : la première fois, commence avec ta vie pleine. Il suit ces
consignes quand il joue tout seul, pas pendant la garde ni les missions. Ce ne sont que des tournures reconnues, sans IA ni
Internet : « explore le niveau » ou « évite les pièges » se montrent en jouant, et tes explications (« parce que… ») sont ignorées.

### Lui donner un but, avec l'aide d'une IA

Le robot copie tes gestes, il ne comprend pas le jeu. Pour qu'il sache où aller, une IA en ligne (Gemini, de Google) peut regarder la
partie à côté de lui :

1. Crée une clé gratuite sur [aistudio.google.com](https://aistudio.google.com) (il faut avoir 18 ans). **Réglages**, **Une IA pour
   l'aider** : colle ta clé, puis **Essayer et garder**. Ne la donne à personne et ne la mets jamais sur GitHub.
2. Page **Jouer**, bouton **Son but** : écris ce qu'il doit réussir. Un but précis, qu'on peut vérifier à l'écran, marche mieux qu'un
   but vague. Tu peux écrire les étapes, ou laisser l'IA le faire.
3. Lance-le. Sous l'image, tu vois l'étape en cours et combien de questions il a posées.

L'IA regarde le jeu toutes les 12 secondes environ, dès qu'il est coincé, et plus souvent quand il s'approche d'un objet précis. Elle lit l'écran et les dialogues, garde des notes d'une
partie à l'autre, et choisit quelques gestes dans une liste fermée : les touches que tu lui as montrées, rien d'autre. L'IA réfléchit, le
robot joue : elle montre où aller, il y court tout seul, esquive et se bat sans attendre sa réponse, qui met 1 à 5 secondes à arriver.

Ce qu'il faut savoir :

- des images de la fenêtre du jeu partent chez Google, rien d'autre de ton écran. En gratuit, Google peut s'en servir pour améliorer ses
  produits ; ses conditions l'excluent en Europe, en Suisse et au Royaume-Uni ;
- ta clé reste sur ton PC (chiffrée avec ton compte Windows), hors des sauvegardes et des rapports ;
- quand un modèle est débordé ou traîne, un autre répond à sa place ; cette question compte alors pour les deux. Sans internet ou sans quota, le robot joue comme avant ;
- l'IA se trompe parfois : elle peut confondre un ennemi et un marchand, ou croire une étape finie.

### Les stockages de Territory Control 2

Ouvre un stockage dans le jeu, puis clique sur **Lire un stockage (TC2)**. Le robot reconnaît les objets grâce aux
images du jeu installé sur ton PC, lit les quantités et retient le tout. Donne un nom à chaque stockage, puis
cherche un objet, en français si la traduction est installée.

- Il ne voit que ce qui est affiché : relis un stockage quand son contenu a changé.
- Il lit bien à la taille normale ou doublée de l'interface du jeu, mal aux tailles intermédiaires.
- Quelques objets ont exactement la même image (tabac et opium, certaines munitions) : il les laisse de côté.

### « Va me chercher 12 mottes de gras »

Place ton personnage à côté d'un stockage, dans un endroit sans danger, puis clique sur **Va chercher (TC2)**, choisis
l'objet et la quantité. Le robot marche jusqu'aux bâtiments, les ouvre avec `E`, lit ce qu'il y a dedans et prend
l'objet avec Maj + clic gauche. S'il ne trouve rien, il explore quelques secondes de chaque côté.

- Il prend des **piles entières**, donc parfois plus que demandé.
- Laisse le panneau **Interactions** du jeu déplié : le robot y lit les bâtiments à portée, même complètement cachés, et les
  ouvre en cliquant sur leur case. Sans lui, il pointe le bâtiment et appuie sur `E`.
- De loin, un bâtiment en partie caché est reconnu s'il en reste à peu près la moitié de visible.
- Il se déplace à plat et saute les petits obstacles : pas d'échelles, pas d'étages.
- Choisis un bâtiment dans **Rapporte-le** pour qu'il y dépose sa récolte. Sinon, il la garde sur lui.
- `F8` l'arrête, `F9` te rend la main.

### « Prépare telle recette dans tel bâtiment »

Clique sur **Préparer une recette (TC2)**, choisis la recette, sa variante s'il y en a plusieurs, le nombre de fois et le
bâtiment. Le robot regarde ce qui s'y trouve déjà, cherche tous les ingrédients manquants dans les autres bâtiments,
revient et les dépose. S'il manque quelque chose, il te dit quoi.

- Il ne lance pas la fabrication : c'est toi qui cliques sur la recette.
- Les quantités sont arrondies au-dessus, à partir des fichiers du jeu.

## Deux sortes de joueurs

| | Robot qui apprend | Bot expert |
|---|---|---|
| Fonctionne sur | presque tous les jeux au clavier et à la souris | un seul jeu |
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
- Il gère le clavier (flèches, lettres, chiffres, Espace, Entrée, Maj, Ctrl, Tab), la souris et ses deux clics.
  Il apprend aussi d'une manette Xbox, traduite en touches. Pas la molette, ni les jeux en vue subjective, où le curseur est caché.
- Pour viser, il voit l'écran en tout petit : il vise bien les grosses cibles, moins les détails.
  Il se repère surtout à ce qui bouge : si toute l'image défile, il vise moins bien.
- La fenêtre du jeu doit rester visible : il regarde l'écran, comme toi.
- Si le jeu tourne en administrateur, lance aussi `lancer.bat` en administrateur.
- Les touches ne sont lues que quand la fenêtre du jeu est au premier plan. Tout reste sur ton PC,
  dans `parties/`. Ne tape pas de mot de passe dans le jeu pendant l'observation.

## Mises à jour

`lancer.bat` installe tout seul la dernière [version publiée](https://github.com/evan684900-star/rbt-tas/releases/latest).
Tes parties et tes réglages ne sont pas touchés. Sans connexion, il lance simplement la version que tu as.
Si tu modifies le code toi-même, une mise à jour écrase tes changements (l'ancienne version reste dans `.maj/`).

## Tests

`python -m pytest tests` pour le cœur, `python tests/bout_en_bout.py` et `python tests/souris_en_vrai.py` pour
de vraies parties à l'écran (ne touche à rien pendant ce temps). Chaque version n'est publiée que si tout est réussi.
