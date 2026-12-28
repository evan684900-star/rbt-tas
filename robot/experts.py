"""Bots experts : une stratégie écrite sur mesure pour un jeu (dossier experts/)."""
import ast
import importlib.util
from pathlib import Path

from .touches import TOUCHES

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


def trouver(jeu):
    """Le nom du profil doit contenir NOM (« Nétherion - Google Chrome » convient)."""
    return next((f for f in sorted(DOSSIER.glob("*.py")) if (_nom(f) or "\0").lower() in jeu.lower()), None)


def charger(jeu):
    """Renvoie la fonction decider(image) du jeu."""
    f = trouver(jeu)
    if f is None:
        raise FileNotFoundError(f"Aucun bot expert pour « {jeu} »")
    spec = importlib.util.spec_from_file_location(f"expert_{f.stem}", f)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def decider(image):
        voulues = set(module.decider(image))
        if voulues - TOUCHES.keys():
            raise ValueError(f"touche inconnue dans {f.name} : {sorted(voulues - TOUCHES.keys())}")
        return voulues

    return decider
