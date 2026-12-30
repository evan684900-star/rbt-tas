"""Lire ce qui est écrit dans le jeu : menus, messages, « Appuie sur E », « Game Over »…

Deux petits modèles fournis avec RapidOCR travaillent ici, sur le processeur et sans connexion :
le premier trouve où il y a du texte, le second le lit. C'est lent (une demi-seconde environ), donc
un fil à part s'en occupe pendant que le robot joue.
"""
import ctypes
import difflib
import importlib.util
import re
import sys
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from . import chiffres
from .objets import _simple
from .touches import TOUCHES

COTE = 640          # plus grand côté de l'image donnée au premier modèle
CONFIANCE = 0.6
PAUSE = 0.4         # secondes au moins entre deux lectures
RESSEMBLE = 0.85    # à partir de là, deux textes longs sont le même, mal lu


@dataclass
class Ligne:
    texte: str
    boite: tuple    # gauche, haut, droite, bas en fractions de l'image

    @property
    def centre(self):
        g, h, d, b = self.boite
        return (g + d) / 2, (h + b) / 2


@lru_cache(maxsize=1)
def _modele():
    import onnxruntime as ort

    dossier = Path(importlib.util.find_spec("rapidocr").submodule_search_locations[0]) / "models"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1    # le jeu a besoin du processeur
    s = ort.InferenceSession(str(next(dossier.glob("*det*.onnx"))), options, providers=["CPUExecutionProvider"])
    return s, s.get_inputs()[0].name


def _boites(image):
    """Où il y a du texte, en pixels."""
    import cv2

    s, entree = _modele()
    l, h = image.size
    k = min(1.5, COTE / max(l, h))
    petit = image.resize([max(32, round(v * k / 32) * 32) for v in (l, h)], Image.Resampling.BILINEAR, reducing_gap=2)
    a = np.asarray(petit.convert("RGB"), np.float32)[..., ::-1] / 127.5 - 1
    p = s.run(None, {entree: a.transpose(2, 0, 1)[None]})[0][0, 0]
    masque, r = (p > 0.3).astype(np.uint8), []
    kx, ky = l / p.shape[1], h / p.shape[0]
    for c in cv2.findContours(masque, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, t = cv2.boundingRect(c)
        if w < 3 or t < 3 or p[y:y + t, x:x + w][masque[y:y + t, x:x + w] > 0].mean() < 0.5:
            continue
        m = 0.8 * w * t / (w + t)       # le modèle entoure le cœur des lettres, pas leurs bords
        r.append((int(max(0, x - m) * kx), int(max(0, y - m) * ky),
                  int(min(l, (x + w + m) * kx)), int(min(h, (y + t + m) * ky))))
    return r


def _rangees(lignes):
    """Les lignes rangées de haut en bas, celles à la même hauteur ensemble et de gauche à droite."""
    rangees = []
    for x in sorted(lignes, key=lambda x: x.centre[1]):
        d = rangees[-1][-1] if rangees else None
        if d and abs(x.centre[1] - d.centre[1]) < 0.4 * min(x.boite[3] - x.boite[1], d.boite[3] - d.boite[1]):
            rangees[-1].append(x)
        else:
            rangees.append([x])
    return [sorted(r, key=lambda x: x.boite[0]) for r in rangees]


def lire(image):
    """Tout le texte visible, dans l'ordre où on le lit."""
    l, h = image.size
    r = []
    for b in _boites(image):
        texte, sur = chiffres.lire_ligne(image.crop(b))
        texte = " ".join(texte.split())
        # Un décor pris pour du texte donne souvent un idéogramme ou une bouillie peu sûre.
        fleche = texte in _FLECHES
        if sur >= CONFIANCE and (fleche or any(c.isalnum() for c in texte)) and (fleche or all(ord(c) < 0x250 or 0x2010 <= ord(c) < 0x2100 for c in texte)):
            r.append(Ligne(texte, (b[0] / l, b[1] / h, b[2] / l, b[3] / h)))
    return [x for rangee in _rangees(r) for x in rangee]


# --- retrouver un texte ---
_SOSIES = str.maketrans({"0": "o", "1": "i", "l": "i", "|": "i"})


def _cle(texte):
    return "".join(c for c in _simple(texte) if c.isalnum()).translate(_SOSIES).replace("rn", "m")


def trouver(cherche, lignes):
    """La Ligne où commence le texte cherché, ou None. Accents, majuscules, espaces et petites erreurs de lecture ne gênent pas."""
    but, nombres = _cle(cherche), re.findall(r"\d+", cherche)
    if not but:
        return None
    mots = [(m, x) for x in lignes for m in re.findall(r"[^\W_]+", _simple(x.texte))]
    for i, (_, ligne) in enumerate(mots):
        vu = ""
        for m, _ in mots[i:]:
            vu += m
            lu = _cle(vu)
            if len(lu) < 0.8 * len(but):
                continue
            if lu == but:
                return ligne
            # Un mot court doit être exact ; un long peut porter un « s » ou un « es » de plus, ou une lettre mal lue.
            if len(but) >= 6 and re.findall(r"\d+", vu) == nombres and (
                    lu.startswith(but) and len(lu) <= len(but) + 2 or difflib.SequenceMatcher(None, lu, but, False).ratio() >= RESSEMBLE):
                return ligne
            if len(lu) > len(but) + 2:
                break
    return None


# --- les touches écrites à l'écran ---
_FLECHES = {"←": "GAUCHE", "→": "DROITE", "↑": "HAUT", "↓": "BAS"}
_ECRITES = {
    "espace": "ESPACE", "barre espace": "ESPACE", "barre d'espace": "ESPACE", "space": "ESPACE", "spacebar": "ESPACE",
    "entree": "ENTREE", "enter": "ENTREE", "return": "ENTREE", "maj": "MAJ", "shift": "MAJ", "maj gauche": "MAJ", "left shift": "MAJ",
    "ctrl": "CTRL", "control": "CTRL", "left ctrl": "CTRL", "tab": "TAB", "clic gauche": "CLIC_G", "left click": "CLIC_G", "lmb": "CLIC_G",
    "souris gauche": "CLIC_G", "mouse 1": "CLIC_G", "clic droit": "CLIC_D", "right click": "CLIC_D", "rmb": "CLIC_D",
    "souris droite": "CLIC_D", "mouse 2": "CLIC_D", "fleche gauche": "GAUCHE", "fleche droite": "DROITE", "fleche haut": "HAUT",
    "fleche bas": "BAS", "left arrow": "GAUCHE", "right arrow": "DROITE", "up arrow": "HAUT", "down arrow": "BAS", **_FLECHES}


def _touche(t):
    t = t.strip(" []()<>«»\"'.:")
    return _ECRITES.get(_simple(t)) or (t.upper() if len(t) == 1 and t.upper() in TOUCHES else None)


_NOMS = "|".join(sorted(map(re.escape, _ECRITES), key=len, reverse=True))
_ORDRE = re.compile(r"\b(?:appuie[rsz]?|appuyer|appuyez|presse[rsz]?|press|hit|push|maintiens|maintenez|maintenir|hold|tape[rsz]?)\b\s*"
                    rf"(?:sur\s+|la\s+|le\s+|the\s+|touche\s+|key\s+)*(?:(une? (?:touche|bouton)|n'importe quelle touche|(?:any|a) (?:key|button))|[\[(<«\"']*\s*({_NOMS}|[a-z0-9])(?![\w'’]))")


def touche_demandee(lignes):
    """La touche que le jeu demande : « Appuie sur E pour parler » donne E. None s'il ne demande rien."""
    for rangee in _rangees(lignes):
        brut = " ".join(x.texte for x in rangee).replace("’", "'")
        t = _simple(re.sub(r"(?<!\S)à(?!\S)", "vers", brut))       # « presse à outils » ne parle pas de la touche A
        m = _ORDRE.search(t)
        garde = re.search(rf"\bgarde[rz]? ({_NOMS}|[a-z0-9]) (?:appuye|enfonce)", t)
        if garde:
            return _touche(garde[1])
        if m and not re.search(r"\b(?:ne|n'|don't|do not|never|sans)\s*$", t[:m.start()]) and not re.match(r"\s*pas\b", t[m.end():]):
            return "ESPACE" if m[1] else _touche(m[2])
    return None


_TITRES = re.compile(r"commandes?|controles?|controls?|touches?|clavier|keyboard|options?|menu|retour|back|son|image|jeu|game")


def touches_du_menu(lignes):
    """[(action, touche)] lues dans le menu des commandes du jeu : une action et sa touche sur la même rangée."""
    apres, avant = [], []       # la touche est à droite de l'action, ou à gauche
    for rangee in _rangees(lignes):
        cases = [(x.texte, _touche(x.texte)) for x in rangee]
        for (a, ta), (b, tb) in zip(cases, cases[1:]):
            if tb and not ta:
                apres.append((a, tb))
            if ta and not tb:
                avant.append((b, ta))
        for a, t in cases:      # « Sauter : Espace » lu d'un seul bloc
            m = re.match(r"(.{3,}?)\s*[:=]\s*(.+)$", a)
            if m and not t and _touche(m[2]):
                apres.append((m[1], _touche(m[2])))
    r, vus = [], set()
    for a, t in apres if len(apres) >= len(avant) else avant:
        nom = re.split(r"[,/(:;]", _simple(a).replace("’", "'"))[0].strip(" .-")
        if re.fullmatch(r"[a-z][a-z' -]{2,24}", nom) and nom not in vus and not _TITRES.fullmatch(nom):
            vus.add(nom)
            r.append((nom, t))
    return r


class Yeux:
    """Lit l'écran dans un fil à part. `lignes` est la dernière lecture, `t` le moment où cet écran a été vu."""

    def __init__(self):
        self.lignes, self.t = [], None
        self.image = self.erreur = self.vue = self.lue = None     # vue : l'écran de maintenant, lue : celui de la lecture
        self.pret, self.arret = threading.Event(), threading.Event()
        self.libre = True
        self.fil = threading.Thread(target=self._tourner, daemon=True)
        self.fil.start()

    def montrer(self, image, t):
        """À appeler à chaque image : ne garde que ce que le lecteur a le temps de lire."""
        self.vue = image
        if self.libre and not self.arret.is_set():
            self.libre, self.image = False, (image.copy(), t)
            self.pret.set()

    def encore_la(self, ligne):
        """Faux si l'endroit où c'était écrit a changé depuis la lecture : inutile d'attendre la suivante pour s'arrêter."""
        if self.vue is None or self.lue is None or self.vue.size != self.lue.size:
            return True
        l, h = self.vue.size
        g, t, d, b = ligne.boite
        a, avant = (np.asarray(i.crop((int(g * l), int(t * h), int(d * l) + 1, int(b * h) + 1)).convert("L").resize((64, 12)), np.int16)
                    for i in (self.vue, self.lue))
        return np.abs(a - avant).mean() < 14

    def fermer(self):
        self.arret.set()
        self.pret.set()
        self.fil.join(timeout=10)       # quitter Python pendant une lecture ferait planter l'appli

    def _tourner(self):
        if sys.platform == "win32":     # le jeu passe d'abord
            k = ctypes.windll.kernel32
            k.GetCurrentThread.restype = ctypes.c_void_p
            k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), -1)
        avant = None
        while True:
            self.pret.wait()
            self.pret.clear()
            if self.arret.is_set():
                return
            image, t = self.image
            debut = time.perf_counter()
            try:
                a = np.asarray(image.convert("L").resize((320, 180), Image.Resampling.BOX), np.int16)
                if avant is None or np.abs(a - avant).max() > 12:       # écran immobile : rien à relire
                    lignes = lire(image)
                    self.lignes, self.lue, avant = lignes, image, a
                self.t = t
            except Exception as x:      # sans lecture, le robot joue quand même
                self.erreur = str(x)
                return
            # Au plus la moitié d'un cœur
            self.arret.wait(max(PAUSE, time.perf_counter() - debut))
            self.libre = True
