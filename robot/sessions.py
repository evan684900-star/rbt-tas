"""Enregistrement des sessions sur le disque.

parties/<jeu>/sessions/<date>_<auteur>/ contient :
  donnees.npz   images 84x84, touches, temps
  analyse.json  résumé affiché dans l'appli
  ecran.jpg     capture en couleur (fond de la carte d'activité)
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np

from . import analyses

RACINE = Path(__file__).resolve().parent.parent / "parties"
_RESERVES = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}


def nettoyer_nom(nom):
    """Transforme un titre de fenêtre en nom de dossier valable sous Windows."""
    nom = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", nom)
    nom = re.sub(r"\s+", " ", nom).strip(" .")[:60].strip(" .")
    if nom.split(".")[0].upper() in _RESERVES:
        nom = "_" + nom
    return nom or "Mon jeu"


def dossier_jeu(jeu):
    return RACINE / nettoyer_nom(jeu)


def lister_jeux():
    if not RACINE.exists():
        return []
    return sorted((d.name for d in RACINE.iterdir() if (d / "sessions").is_dir()), key=str.lower)


def enregistrer(jeu, auteur, images, touches, temps, segments, noms, certitude, ecran, ips,
                humain=None, expert=False):
    """auteur : 'humain' ou 'robot'. humain : images où c'est le joueur qui tenait le clavier."""
    if humain is None:
        humain = np.full(len(images), auteur == "humain")
    quand = datetime.now()
    base = dossier_jeu(jeu) / "sessions"
    final = base / f"{quand:%Y-%m-%d_%H-%M-%S}_{auteur}"
    tmp = base / (final.name + ".tmp")
    tmp.mkdir(parents=True)
    np.savez_compressed(tmp / "donnees.npz", images=images, touches=touches, temps=temps,
                        segments=segments, noms=np.array(noms), certitude=certitude, humain=humain)
    a = analyses.analyser(images, touches, temps, segments, noms, certitude, ips)
    a.update(auteur=auteur, expert=expert, images_humaines=int(humain.sum()), date=quand.isoformat(timespec="seconds"))
    (tmp / "analyse.json").write_text(json.dumps(a, ensure_ascii=False), encoding="utf8")
    if ecran is not None:
        ecran.save(tmp / "ecran.jpg", quality=80)
    tmp.rename(final)  # le dossier n'apparaît que complet
    return final


def lister(jeu):
    """Résumés des sessions, de la plus ancienne à la plus récente."""
    resultat = []
    for f in sorted((dossier_jeu(jeu) / "sessions").glob("*/analyse.json")):
        if f.parent.suffix == ".tmp":
            continue
        try:
            a = json.loads(f.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        a["dossier"] = str(f.parent)
        resultat.append(a)
    return resultat


def charger_donnees(dossier):
    with np.load(Path(dossier) / "donnees.npz") as z:
        return {k: z[k] for k in z.files}


def supprimer(dossier):
    d = Path(dossier).resolve()
    if RACINE.resolve() not in d.parents or d.parent.name != "sessions":
        raise ValueError("Ce dossier n'est pas une session")
    shutil.rmtree(d)
