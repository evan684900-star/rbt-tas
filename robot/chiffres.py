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
CONFIANCE = 0.5


@lru_cache(maxsize=1)
def _modele():
    import onnxruntime as ort

    dossier = Path(importlib.util.find_spec("rapidocr").submodule_search_locations[0]) / "models"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1  # le jeu a besoin du processeur
    s = ort.InferenceSession(str(next(dossier.glob("*rec*.onnx"))), options, providers=["CPUExecutionProvider"])
    signes = [""] + s.get_modelmeta().custom_metadata_map["character"].splitlines()
    return s, s.get_inputs()[0].name, [0] + [signes.index(c) for c in PERMIS]


def lire_texte(image):
    """Chiffres et ponctuation lus sur un petit morceau d'image."""
    s, entree, permis = _modele()
    largeur = int(np.clip(round(image.width * HAUTEUR / image.height), 16, 960))
    a = np.asarray(image.convert("RGB").resize((largeur, HAUTEUR), Image.Resampling.BICUBIC), np.float32)
    a = np.pad(a[..., ::-1] / 127.5 - 1, ((0, 0), (0, max(0, 64 - largeur)), (0, 0)))
    p = s.run(None, {entree: a.transpose(2, 0, 1)[None]})[0][0]
    # Ce qui n'est pas un chiffre (« PV », une icône) compte comme un blanc.
    q = p[:, permis]
    choix = np.where(q.max(axis=1) >= CONFIANCE, q.argmax(axis=1), 0)
    return "".join(PERMIS[c - 1] for i, c in enumerate(choix) if c and (i == 0 or c != choix[i - 1]))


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
