"""Les réglages de l'appli, et ceux qui sont propres à un jeu."""
import json

from . import sessions

RACCOURCIS = ("F1", "F2", "F3", "F4", "F6", "F7", "F8", "F9", "F10")    # sans F5, F11 ni F12 : navigateurs et Windows s'en servent
ACTIONS = {"stop": "Arrêter", "reprise": "Prendre ou rendre la main", "oups": "« Oups, raté »"}
DUREES = (0, 5, 10, 20, 30, 60, 120)        # minutes, 0 : jusqu'à ce qu'on l'arrête
# Certitude exigée avant une action, par rapport au réglage qui copie le mieux le joueur. Mesuré sur 6 robots, dans un jeu de combat
# simulé : 26 duels gagnés à 1, 63 à 0,75 et 81 à 0,55, sans prendre plus de coups. Au-dessus de 1, il n'ose plus rien et encaisse.
CARACTERES = {"pose": 1.0, "normal": 0.75, "fonceur": 0.55}

DEFAUTS = {"stop": "F8", "reprise": "F9", "oups": "F2", "sons": True, "duree": 0, "auto": False, "doux": False,
           "jeu": "", "fenetre": "", "vue": 0, "ia_rythme": "normal", "ia_maxi": 120}
IA_RYTHMES, IA_MAXIS = ("eco", "normal", "souvent"), (30, 60, 120, 250)     # quand l'IA regarde le jeu, et combien de fois par partie
DEFAUTS_JEU = {"caractere": "normal"}
_CHOIX = {"stop": RACCOURCIS, "reprise": RACCOURCIS, "oups": RACCOURCIS, "duree": DUREES, "ia_rythme": IA_RYTHMES, "ia_maxi": IA_MAXIS, "caractere": tuple(CARACTERES)}


def _lire(f, defauts):
    """Un fichier absent, abîmé ou bricolé à la main ne doit jamais empêcher l'appli de démarrer."""
    try:
        d = json.loads(f.read_text(encoding="utf8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    r = {}
    for nom, defaut in defauts.items():
        v = d.get(nom, defaut)
        r[nom] = v if type(v) is type(defaut) and v in _CHOIX.get(nom, (v,)) else defaut
    if "stop" in r and len({r[a] for a in ACTIONS}) < len(ACTIONS):     # deux actions sur la même touche
        r.update({a: DEFAUTS[a] for a in ACTIONS})
    return r


def _ecrire(f, d):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
    tmp.replace(f)


def charger():
    return _lire(sessions.RACINE / "reglages.json", DEFAUTS)


def changer(**champs):
    d = {**charger(), **champs}
    if len({d[a] for a in ACTIONS}) < len(ACTIONS):
        raise ValueError("Il faut trois touches différentes.")
    _ecrire(sessions.RACINE / "reglages.json", d)
    return d


def _fichier_jeu(jeu):
    return sessions.dossier_jeu(jeu) / "robot.json"


def du_jeu(jeu):
    return _lire(_fichier_jeu(jeu), DEFAUTS_JEU)


def changer_jeu(jeu, **champs):
    d = {**du_jeu(jeu), **champs}
    _ecrire(_fichier_jeu(jeu), d)
    return d


def touche(action):
    """La touche choisie pour arrêter, reprendre la main ou signaler un raté."""
    return charger()[action]
