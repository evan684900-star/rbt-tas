"""Reconnaître les objets de Territory Control 2 à l'écran, grâce aux images du jeu installé.

Les images et les noms sont lus dans le dossier du jeu (mods/**/material.*.hjson) : rien n'est copié ici.
"""
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .vision import cv2
import numpy as np
from PIL import Image

from . import chiffres, sessions

ECHELLES = (1, 2, 3, 4)
SEUIL = 0.92          # vraies icônes : 0,94 à 0,99 ; les autres restent sous 0,91
PIXELS_MINI = 20


@dataclass
class Objet:
    cle: str
    nom: str
    images: list      # une image RGBA par taille de tas, sans les coins que le jeu recouvre avec la quantité
    anglais: str = ""
    icone: np.ndarray = None  # l'image que le jeu montre dans une case, entière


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


def est_le_jeu(dossier):
    return (Path(dossier) / "mods" / "TC2.Base" / "content").is_dir()


def trouver_jeu():
    """Dossier de Territory Control 2 : celui choisi par le joueur, sinon celui de Steam. None si introuvable."""
    pistes = []
    try:
        pistes.append(Path((sessions.RACINE / "dossier_tc2.txt").read_text(encoding="utf8").strip()))
    except (OSError, ValueError):
        pass
    if sys.platform == "win32":
        import winreg
        steam = [Path(r"C:\Program Files (x86)\Steam")]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam.insert(0, Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
        for s in list(steam):
            try:
                t = (s / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf8", errors="replace")
                steam += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', t)]
            except OSError:
                pass
        pistes += [s / "steamapps" / "common" / "TerritoryControl2" for s in steam]
    return next((p for p in pistes if est_le_jeu(p)), None)


def retenir_jeu(dossier):
    sessions.RACINE.mkdir(parents=True, exist_ok=True)
    (sessions.RACINE / "dossier_tc2.txt").write_text(str(dossier), encoding="utf8")


def _traductions(dossier):
    """Textes anglais -> français de la traduction installée, quelle que soit la forme du fichier."""
    try:
        a_voir = [json.loads((dossier / "traduction_fr" / "fr.json").read_text(encoding="utf-8-sig"))]
    except (OSError, ValueError):
        return {}
    textes = {}
    while a_voir:
        d = a_voir.pop()
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, str):
                    textes[k.strip().lower()] = v.strip()
                else:
                    a_voir.append(v)
        elif isinstance(d, list):
            a_voir += d
    return textes


def _simple(t):
    """Sans accents ni majuscules, pour chercher « Écorce » en tapant « ecorce »."""
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c)).strip()


class Catalogue:
    def __init__(self, dossier):
        dossier = Path(dossier)
        francais = _traductions(dossier)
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
            colonne, ligne = _paire(icone[1], "frame", (0, 0))
            y = ligne * h
            entiere = planche[y:y + h, colonne * l:(colonne + 1) * l]
            images = [_sans_nombres(planche[y:y + h, x:x + l]) for x in range(0, planche.shape[1] - l + 1, l)
                      if y + h <= planche.shape[0]]
            images = [i for i in images if (i[..., 3] > 128).sum() >= PIXELS_MINI]
            if images:
                cle = f.name[len("material."):-len(".hjson")]
                self.objets[cle] = Objet(cle, francais.get(nom[1].strip().lower()) or nom[1].strip(), images, nom[1].strip(),
                                          entiere if entiere.shape[:2] == (h, l) else None)

    def nommes(self, texte):
        """Objets dont le nom ou la clé contient `texte`, les plus courts d'abord."""
        t = _simple(texte)
        return sorted((o for o in self.objets.values() if t and any(t in _simple(n) for n in (o.nom, o.anglais, o.cle))),
                      key=lambda o: len(o.nom))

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
