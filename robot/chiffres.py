"""Lecture d'un nombre affiché à l'écran (munitions, score, vie…).

On utilise seulement le petit modèle de reconnaissance fourni avec RapidOCR
(licence Apache 2.0), sur le processeur et sans connexion.
"""
import importlib.util
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

PERMIS = "0123456789/:.,%"
HAUTEUR = 48
LARGEUR_MINI = 160  # sans marge autour, un chiffre isolé est mal lu (7 pris pour 1)
CONFIANCE = 0.5
# Un zéro barré ou pointé est lu « Ø », ou même « 日 ». Vrai seulement s'il n'y a pas de mot autour.
SOSIES = {**dict.fromkeys("OoØøQDθ日曰", "0"), **dict.fromkeys("lI|!", "1")}


@lru_cache(maxsize=1)
def _modele():
    import onnxruntime as ort

    dossier = Path(importlib.util.find_spec("rapidocr").submodule_search_locations[0]) / "models"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1  # le jeu a besoin du processeur
    s = ort.InferenceSession(str(next(dossier.glob("*rec*.onnx"))), options, providers=["CPUExecutionProvider"])
    signes = [""] + s.get_modelmeta().custom_metadata_map["character"].splitlines()
    sosies = [(k, 1 + PERMIS.index(SOSIES[c])) for k, c in enumerate(signes) if c in SOSIES]
    return s, s.get_inputs()[0].name, [0] + [signes.index(c) for c in PERMIS], signes + [" "], sosies


def lire_texte(image):
    """Chiffres et ponctuation lus sur un petit morceau d'image."""
    s, entree, permis, signes, sosies = _modele()
    largeur = int(np.clip(round(image.width * HAUTEUR / image.height), 16, 960))
    a = np.asarray(image.convert("RGB").resize((largeur, HAUTEUR), Image.Resampling.BICUBIC), np.float32)
    a = np.pad(a[..., ::-1] / 127.5 - 1, ((0, 0), (0, max(0, LARGEUR_MINI - largeur)), (0, 0)))
    p = s.run(None, {entree: a.transpose(2, 0, 1)[None]})[0][0]
    # Ce qui n'est pas un chiffre (« PV », une icône) compte comme un blanc.
    q = p[:, permis]
    if not any(signes[k].isalpha() and signes[k] not in SOSIES for k in p.argmax(axis=1)):
        for k, j in sosies:
            q[:, j] += p[:, k]
    choix = np.where(q.max(axis=1) >= CONFIANCE, q.argmax(axis=1), 0)
    return "".join(PERMIS[c - 1] for i, c in enumerate(choix) if c and (i == 0 or c != choix[i - 1]))


def lire_ligne(image):
    """(texte, confiance de 0 à 1) lus sur un morceau d'image qui contient une seule ligne."""
    s, entree, _, signes, _ = _modele()
    largeur = int(np.clip(round(image.width * HAUTEUR / image.height), 16, 960))
    a = np.asarray(image.convert("RGB").resize((largeur, HAUTEUR), Image.Resampling.BICUBIC), np.float32)
    a = np.pad(a[..., ::-1] / 127.5 - 1, ((0, 0), (0, max(0, LARGEUR_MINI - largeur)), (0, 0)))
    p = s.run(None, {entree: a.transpose(2, 0, 1)[None]})[0][0]
    choix = p.argmax(axis=1)
    gardes = [i for i, c in enumerate(choix) if c and (i == 0 or c != choix[i - 1])]
    return "".join(signes[choix[i]] for i in gardes), float(p.max(axis=1)[gardes].mean()) if gardes else 0.0


def lire_mots(image):
    """Texte court lu sur un morceau d'image, lettres comprises."""
    return lire_ligne(image)[0]


def valeur(texte):
    """« 29/150 » donne 29, « 1:30 » donne 90, « 12,500 » donne 12500. None si aucun nombre."""
    t = re.search(r"(\d+):(\d\d)(?!\d)", texte)
    if t:
        return float(int(t[1]) * 60 + int(t[2]))
    t = re.search(r"\d+(?:[.,]\d+)*", texte)
    if not t:
        return None
    parties = re.split(r"[.,]", t[0])
    if len(parties) > 1 and not all(len(x) == 3 for x in parties[1:]):
        return float(f"{''.join(parties[:-1])}.{parties[-1]}")
    return float("".join(parties))


def lire_nombre(image):
    return valeur(lire_texte(image))
