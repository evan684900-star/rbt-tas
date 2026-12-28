"""Reconnaître les objets de Territory Control 2 à l'écran, grâce aux images du jeu installé.

Les images et les noms sont lus dans le dossier du jeu (mods/**/material.*.hjson) : rien n'est copié ici.
"""
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import chiffres

ECHELLES = (1, 2, 3, 4)
SEUIL = 0.92          # vraies icônes : 0,94 à 0,99 ; les autres restent sous 0,91
PIXELS_MINI = 20


@dataclass
class Objet:
    cle: str
    nom: str
    images: list      # une image RGBA par taille de tas, sans les coins que le jeu recouvre avec la quantité


@dataclass
class Trouvaille:
    objet: Objet
    zone: tuple       # (x, y, droite, bas) en pixels
    note: float
    quantite: float = None


def _sans_nombres(image):
    """Efface les coins où le jeu écrit la quantité : en bas à gauche et en haut à droite."""
    image = image.copy()
    h, l = image.shape[:2]
    image[int(h * 0.58):, :int(l * 0.62), 3] = 0
    image[:int(h * 0.2), int(l * 0.3):, 3] = 0
    return image


def _paire(texte, cle, defaut):
    m = re.search(cle + r":\s*\[\s*(\d+)[\s,]+(\d+)", texte)
    return (int(m[1]), int(m[2])) if m else defaut


class Catalogue:
    def __init__(self, dossier):
        dossier = Path(dossier)
        dossier = dossier / "mods" if (dossier / "mods").is_dir() else dossier
        textures = {}
        for f in dossier.rglob("*.png"):
            textures.setdefault(re.sub(r"@\w+$", "", f.stem).lower(), f)
        self.objets = {}
        for f in sorted(dossier.rglob("material.*.hjson")):
            texte = f.read_text(encoding="utf-8-sig", errors="replace")
            nom = re.search(r'^\s*name:\s*"?([^"\r\n]+)', texte, re.M)
            icone = re.search(r"icon:\s*\{(.*?)\}", texte, re.S)
            texture = icone and re.search(r'texture:\s*"?([^"\s]+)', icone[1])
            source = texture and textures.get(texture[1].lower())
            if not nom or not source:
                continue
            l, h = _paire(icone[1], "size", (16, 16))
            planche = np.asarray(Image.open(source).convert("RGBA"))
            y = _paire(icone[1], "frame", (0, 0))[1] * h
            images = [_sans_nombres(planche[y:y + h, x:x + l]) for x in range(0, planche.shape[1] - l + 1, l)
                      if y + h <= planche.shape[0]]
            images = [i for i in images if (i[..., 3] > 128).sum() >= PIXELS_MINI]
            if images:
                cle = f.name[len("material."):-len(".hjson")]
                self.objets[cle] = Objet(cle, nom[1].strip(), images)

    def nommes(self, texte):
        """Objets dont le nom ou la clé contient `texte`, les plus courts d'abord."""
        t = texte.strip().lower()
        return sorted((o for o in self.objets.values() if t and (t in o.nom.lower() or t in o.cle)), key=lambda o: len(o.nom))

    def reconnaitre(self, image, echelles=ECHELLES):
        """L'objet dessiné sur ce petit morceau d'écran, ou None."""
        a = np.asarray(image.convert("RGB")).astype(np.float32)
        note, objet = max(((n, o) for o in self.objets.values() for i in o.images for e in echelles
                           for _, n in _reperer(a, i, e, 1)), key=lambda x: x[0], default=(0, None))
        return objet if note >= SEUIL else None

    def chercher(self, image, objet, echelles=ECHELLES):
        """Tous les endroits de l'écran où se trouve cet objet, avec la quantité si elle est écrite."""
        a = np.asarray(image.convert("RGB")).astype(np.float32)
        trouves = sorted((Trouvaille(objet, z, n) for i in objet.images for e in echelles
                          for z, n in _reperer(a, i, e, 40) if n >= SEUIL), key=lambda t: -t.note)
        gardes = []
        for t in trouves:
            x, y, d, b = t.zone
            if any(x < g.zone[2] and g.zone[0] < d and y < g.zone[3] and g.zone[1] < b for g in gardes):
                continue
            # Un sosie peut dépasser le seuil : l'objet voulu doit aussi battre tous les autres.
            if self.reconnaitre(image.crop((x - 2, y - 2, d + 2, b + 2)), echelles) is objet:
                haut = b - y
                nombre = image.crop((x, round(y + haut * 0.6), round(x + (d - x) * 0.7), b + 1))
                # Les chiffres du jeu sont minuscules : agrandis, le 0 barré ne passe plus pour un 8.
                t.quantite = chiffres.lire_nombre(nombre.resize((nombre.width * 4, nombre.height * 4), Image.Resampling.NEAREST))
                gardes.append(t)
        return gardes


def _reperer(ecran, image, echelle, maxi):
    """Endroits (zone de l'icône entière, note) qui ressemblent le plus à cette image."""
    grand = np.repeat(np.repeat(image, echelle, axis=0), echelle, axis=1)
    masque = grand[..., 3] > 128
    ys, xs = np.nonzero(masque)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    modele, masque = grand[y0:y1, x0:x1, :3].astype(np.float32), masque[y0:y1, x0:x1]
    h, l = masque.shape
    if h > ecran.shape[0] or l > ecran.shape[1]:
        return []
    carte = cv2.matchTemplate(ecran, modele, cv2.TM_CCOEFF_NORMED, mask=np.dstack([masque.astype(np.float32)] * 3))
    carte[~np.isfinite(carte)] = -1
    sortie = []
    for _ in range(maxi):
        _, note, _, (x, y) = cv2.minMaxLoc(carte)
        if note < SEUIL:
            break
        # Même forme mais autre teinte (plaque d'acier ou de cuivre) : on recompare avec les couleurs.
        vu, voulu = ecran[y:y + h, x:x + l][masque].ravel(), modele[masque].ravel()
        vu, voulu = vu - vu.mean(), voulu - voulu.mean()
        couleur = float((vu * voulu).sum() / max(np.sqrt((vu ** 2).sum() * (voulu ** 2).sum()), 1e-6))
        coin = int(x - x0), int(y - y0)
        sortie.append(((*coin, coin[0] + grand.shape[1], coin[1] + grand.shape[0]), min(note, couleur)))
        carte[max(0, y - h // 2):y + h // 2 + 1, max(0, x - l // 2):x + l // 2 + 1] = -1
    return sortie
