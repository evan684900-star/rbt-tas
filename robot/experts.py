"""Bots experts : une stratégie écrite sur mesure pour un jeu (dossier experts/)."""
import ast
import importlib.util
import unicodedata
from pathlib import Path

from .touches import TOUCHES
from .vie import Jauge

DOSSIER = Path(__file__).resolve().parent.parent / "experts"


def _nom(fichier):
    """Lit la constante NOM sans exécuter le fichier."""
    try:
        for n in ast.parse(fichier.read_text(encoding="utf8")).body:
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "NOM":
                return ast.literal_eval(n.value)
    except (OSError, SyntaxError, ValueError):
        pass
    return None


def _simple(texte):
    """Sans accents ni majuscules."""
    return "".join(c for c in unicodedata.normalize("NFD", texte) if not unicodedata.combining(c)).lower()


def trouver(jeu):
    """Le nom du profil doit contenir NOM (« Nétherion - Google Chrome » et « netherion » conviennent)."""
    return next((f for f in sorted(DOSSIER.glob("*.py")) if _simple(_nom(f) or "\0") in _simple(jeu)), None)


def _module(f):
    spec = importlib.util.spec_from_file_location(f"expert_{f.stem}", f)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def jauge_vie(jeu, taille):
    """Barre de vie déjà connue pour ce jeu et cette taille (l, h) de fenêtre, ou None."""
    f = trouver(jeu)
    lire = getattr(_module(f), "jauge_vie", None) if f else None
    return Jauge(*lire(*taille)) if lire else None


def vie_pleine(jeu):
    """Valeur lue quand la barre de vie du jeu est pleine, 0 si on ne la connaît pas."""
    f = trouver(jeu)
    return float(getattr(_module(f), "VIE_PLEINE", 0.0)) if f else 0.0


def manette(jeu):
    """{bouton: touche} : les commandes d'origine du jeu, si on les connaît."""
    f = trouver(jeu)
    return dict(getattr(_module(f), "MANETTE", {})) if f else {}


def actions(jeu):
    """{action: touche, ou (touche, secondes à tenir)} : le nom des actions du jeu, si on les connaît."""
    f = trouver(jeu)
    return dict(getattr(_module(f), "ACTIONS", {})) if f else {}


def connait_la_vie(jeu):
    f = trouver(jeu)
    return bool(f) and "def jauge_vie(" in f.read_text(encoding="utf8")


def charger(jeu):
    """Renvoie la fonction decider(image) du jeu."""
    f = trouver(jeu)
    if f is None:
        raise FileNotFoundError(f"Aucun bot expert pour « {jeu} »")
    module = _module(f)

    def decider(image):
        voulues = set(module.decider(image))
        if voulues - TOUCHES.keys():
            raise ValueError(f"touche inconnue dans {f.name} : {sorted(voulues - TOUCHES.keys())}")
        return voulues

    return decider
