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
from .vie import avant_un_coup, coups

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


def fichier_vie(jeu):
    return dossier_jeu(jeu) / "vie.json"


def lister_jeux():
    if not RACINE.exists():
        return []
    return sorted((d.name for d in RACINE.iterdir() if (d / "sessions").is_dir()), key=str.lower)


def enregistrer(jeu, auteur, images, touches, temps, segments, noms, certitude, ecran, ips,
                humain=None, expert=False, rates=None, vie=None, vues=(), vie_nombre=False, infos=(), souris=None, garde=False):
    """auteur : 'humain' ou 'robot'. humain : images où c'est le joueur qui tenait le clavier.

    vie : vie à chaque image, écrite en chiffres si vie_nombre. vues : [(indice, capture)] prises
    juste avant les coups. infos : [(zone, valeurs)], NaN quand la valeur était illisible.
    souris : position (x, y) du curseur en fractions de la fenêtre, NaN quand il en sort.
    """
    if humain is None:
        humain = np.full(len(images), auteur == "humain")
    if rates is None:
        rates = np.zeros(len(images), bool)
    quand = datetime.now()
    base = dossier_jeu(jeu) / "sessions"
    final = base / f"{quand:%Y-%m-%d_%H-%M-%S}_{auteur}"
    tmp = base / (final.name + ".tmp")
    tmp.mkdir(parents=True)
    np.savez_compressed(tmp / "donnees.npz", images=images, touches=touches, temps=temps,
                        segments=segments, noms=np.array(noms), certitude=certitude, humain=humain, rates=rates,
                        **({} if souris is None else {"souris": np.asarray(souris, np.float32)}),
                        noms_infos=np.array([z.nom for z, _ in infos], dtype=str),
                        infos=np.array([v for _, v in infos], np.float32).reshape(len(infos), len(images)),
                        **({} if vie is None else {"vie": vie, "vie_nombre": vie_nombre}))
    if 0 < len(certitude) == (~humain).sum():
        pleine = np.full(len(images), np.nan)
        pleine[~humain] = certitude
        certitude = pleine
    a = analyses.analyser(images, touches, temps, segments, noms, certitude, ips)
    a["infos"] = analyses.decrire_infos(infos, len(a["chrono_appuis"]))
    bons = humain & ~rates
    a["coups"] = None
    if vie is not None:
        a["coups"] = analyses.decrire_coups(coups(vie, vie_nombre), touches, segments, noms, ips, humain)
        bons &= ~avant_un_coup(len(images), [c["image"] for c in a["coups"]], segments)
        for k, c in enumerate(a["coups"]):
            i, capture = min(vues, key=lambda v: abs(v[0] - c["image"]), default=(None, None))
            c["capture"] = None
            if capture is not None and abs(i - c["image"]) <= ips:
                c["capture"] = f"coup_{k + 1}.jpg"
                capture.save(tmp / c["capture"], quality=80)
    a.update(auteur=auteur, expert=expert, garde=garde, images_humaines=int(bons.sum()), images_ratees=int(rates.sum()),
             date=quand.isoformat(timespec="seconds"))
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
        # Sessions enregistrées par une version plus ancienne de l'appli
        a.setdefault("expert", False)
        a.setdefault("images_ratees", 0)
        a.setdefault("coups", None)
        a.setdefault("infos", [])
        a.setdefault("garde", False)
        a.setdefault("ensemble", [])
        a.setdefault("chrono_certitude", None)
        for t in a["touches"]:
            t.setdefault("duree", None)
        a["dossier"] = str(f.parent)
        resultat.append(a)
    return resultat


def charger_donnees(dossier):
    with np.load(Path(dossier) / "donnees.npz") as z:
        d = {k: z[k] for k in z.files}
    d.setdefault("rates", np.zeros(len(d["images"]), bool))
    d.setdefault("souris", np.full((len(d["images"]), 2), np.nan, np.float32))
    if "vie" in d:
        # Un coup, et la seconde qui l'a provoqué
        d["coups"] = np.zeros(len(d["images"]), bool)
        d["coups"][[i for i, _ in coups(d["vie"], bool(d.get("vie_nombre", False)))]] = True
        d["avant_coup"] = avant_un_coup(len(d["images"]), np.flatnonzero(d["coups"]), d["segments"])
    else:
        d["avant_coup"] = np.zeros(len(d["images"]), bool)
    if "infos" in d:
        d["infos"] = dict(zip(d["noms_infos"].tolist(), d["infos"]))
    else:  # session enregistrée avant les zones d'infos
        d["infos"] = {"Ma vie": d["vie"]} if "vie" in d else {}
    return d


def marquer_rates(dossier, rates):
    """Remplace les ratés d'une session (un booléen par image), comme si le joueur avait appuyé sur F2 à ces moments."""
    f = Path(dossier) / "donnees.npz"
    with np.load(f) as z:
        d = {k: z[k] for k in z.files}
    d["rates"] = np.asarray(rates, bool)
    tmp = f.with_name("donnees.tmp.npz")
    np.savez_compressed(tmp, **d)
    tmp.replace(f)
    bons = d["humain"] & ~d["rates"] & ~charger_donnees(dossier)["avant_coup"]
    f = Path(dossier) / "analyse.json"
    a = json.loads(f.read_text(encoding="utf8"))
    a.update(images_ratees=int(d["rates"].sum()), images_humaines=int(bons.sum()))
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(a, ensure_ascii=False), encoding="utf8")
    tmp.replace(f)


def supprimer(dossier):
    d = Path(dossier).resolve()
    if RACINE.resolve() not in d.parents or d.parent.name != "sessions":
        raise ValueError("Ce dossier n'est pas une session")
    shutil.rmtree(d)
