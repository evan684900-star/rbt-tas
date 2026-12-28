"""« Va me chercher 12 mottes de gras » dans Territory Control 2, rien qu'en regardant l'écran.

Le robot repère les bâtiments grâce aux images du jeu installé, marche jusqu'au plus proche, l'ouvre,
lit son contenu (stockage.py), prend l'objet s'il y est, et passe sinon au suivant.
"""
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import sessions, stockage

SEUIL = 0.55          # sur une vraie capture : 0,67 et plus pour les bâtiments présents, 0,34 au plus pour les autres
SEUIL_ZOOM = 0.7
ZOOMS = np.geomspace(1.5, 7, 60)
TRI = 0.45            # premier tri, rapide, sur une image deux fois plus petite
COTE_MINI = 24        # une image plus petite n'est qu'un morceau de bâtiment
ESSAIS = 2
ATTENTE = 25          # images à attendre qu'une fenêtre s'ouvre
BLOQUE = 25           # images sans avancer avant de sauter
SAUTS = 4
BALADE = 90           # images (6 s) de marche de chaque côté pour découvrir d'autres bâtiments


@dataclass
class Batiment:
    nom: str
    x: float              # position dans le monde, en pixels de sprite
    y: float
    largeur: float
    visite: bool = False


class Reperage:
    """Trouve les bâtiments du jeu sur une capture."""

    def __init__(self, dossier):
        self.sprites, self.zoom = [], None
        vus = set()
        for f in sorted((Path(dossier) / "mods" / "TC2.Base" / "content").rglob("Buildings/*/prefab.*.hjson")):
            t = f.read_text(encoding="utf-8-sig", errors="replace")
            if "interactable:" not in t:
                continue
            texture = re.search(r'texture:\s*"?([\w.@]+)', t)
            p = texture and next((q for q in sorted(f.parent.glob("*.png")) if re.sub(r"@\w+$", "", q.stem) == texture[1]), None)
            if not p or p in vus:
                continue
            taille = re.search(r"sprite:\s*\{[^}]*size:\s*\[(\d+),\s*(\d+)\]", t)
            a = np.asarray(Image.open(p).convert("RGBA")).astype(np.float32)
            if taille:
                a = a[:int(taille[2]), :int(taille[1])]
            plein = a[..., 3] > 128
            if plein.sum() < 400:
                continue
            ys, xs = np.nonzero(plein)
            a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            if min(a.shape[:2]) < COTE_MINI:
                continue
            vus.add(p)
            nom = re.search(r'\$name:\s*"([^"]+)"', t)
            self.sprites.append((nom[1] if nom else f.stem, self._gris(a[..., :3]), (a[..., 3] > 128).astype(np.float32)))
        self.sprites.sort(key=lambda s: s[0] != "Storage")

    @staticmethod
    def _gris(a):
        return (a @ np.float32([0.299, 0.587, 0.114])).astype(np.float32)

    def _vue(self, image, zoom):
        """L'écran ramené à la taille des images du jeu : un pixel pour un pixel de sprite."""
        a = np.asarray(image.convert("L")).astype(np.float32)
        return cv2.resize(a, (max(1, round(a.shape[1] / zoom)), max(1, round(a.shape[0] / zoom))), interpolation=cv2.INTER_AREA)

    @staticmethod
    def _notes(vue, sprite):
        _, gris, masque = sprite
        if gris.shape[0] > vue.shape[0] or gris.shape[1] > vue.shape[1]:
            return None
        r = cv2.matchTemplate(vue, gris, cv2.TM_CCOEFF_NORMED, mask=masque)
        return np.where(np.isfinite(r), r, -1)

    def calibrer(self, image):
        """Cherche le zoom de la caméra sur les stockages visibles. Renvoie True s'il est trouvé."""
        stock = next((s for s in self.sprites if s[0] == "Storage"), None)
        if stock is None:
            return False

        def note(zoom):
            r = self._notes(self._vue(image, zoom), stock)
            return -1 if r is None else float(r.max())

        meilleur = max(ZOOMS, key=note)
        meilleur = max(np.linspace(meilleur * 0.98, meilleur * 1.02, 9), key=note)
        self.zoom = float(meilleur) if note(meilleur) >= SEUIL_ZOOM else None
        return self.zoom is not None

    def chercher(self, image):
        """[(nom, x, y, largeur)] du centre de chaque bâtiment, en fractions de l'image pour x et y."""
        vue, trouves = self._vue(image, self.zoom), []
        petite = cv2.resize(vue, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        for s in self.sprites:
            h, l = s[1].shape
            r = self._notes(petite, (s[0], *(cv2.resize(a, (l // 2, h // 2), interpolation=cv2.INTER_AREA) for a in s[1:])))
            if r is None:
                continue
            for _ in range(8):
                _, note, _, (x, y) = cv2.minMaxLoc(r)
                if note < TRI:
                    break
                r[max(0, y - h // 4): y + h // 4 + 1, max(0, x - l // 4): x + l // 4 + 1] = -1
                # Vérification en taille réelle, juste autour du candidat.
                x0, y0 = max(0, 2 * x - 3), max(0, 2 * y - 3)
                fin = self._notes(vue[y0: y0 + h + 6, x0: x0 + l + 6], s)
                if fin is None:
                    continue
                _, note, _, (x, y) = cv2.minMaxLoc(fin)
                if note >= SEUIL:
                    trouves.append((note, s[0], (x0 + x + l / 2) / vue.shape[1], (y0 + y + h / 2) / vue.shape[0], l))
        gardes = []
        for _, nom, x, y, l in sorted(trouves, reverse=True):
            if all(abs(x - g[1]) * vue.shape[1] > (l + g[3]) / 4 or abs(y - g[2]) * vue.shape[0] > 12 for g in gardes):
                gardes.append((nom, x, y, l))
        return gardes


def touches_marche(jeu):
    """(gauche, droite) d'après ce que le joueur utilise dans ses parties ; clavier français par défaut."""
    compte = {}
    for s in sessions.lister(jeu):
        if s["auteur"] == "humain":
            for t in s["touches"]:
                compte[t["nom"]] = compte.get(t["nom"], 0) + t["appuis"]
    gauche = max(("Q", "A", "GAUCHE"), key=lambda n: compte.get(n, 0))
    return gauche, "DROITE" if gauche == "GAUCHE" else "D"


class Mission:
    """Décide à chaque image : renvoie (touches, None, visée). `resultat` est rempli à la fin."""

    def __init__(self, reperage, lecteur, objet, quantite, marche=("Q", "D")):
        self.reperage, self.lecteur, self.objet, self.quantite = reperage, lecteur, objet, quantite
        self.gauche, self.droite = marche
        self.batiments, self.decalage = [], None
        self.pris, self.resultat, self.dit = 0.0, None, "Je cherche les bâtiments autour de toi."
        self.etape, self.depuis, self.cible = self._aller, 0, None
        self.essais = 0
        self.vus_ici = None
        self.balade = 0
        self.vus = 0.0  # quantité lue dans les stockages, prise ou non

    # --- outils ---
    def _passer(self, etape):
        self.etape, self.depuis = etape, 0

    def pause(self):
        """Le joueur a repris la main : on repartira de l'endroit où il laisse le personnage."""
        self.cible = None
        self._passer(self._aller)

    def _finir(self, message):
        self.resultat = message
        return set(), None, None

    def _suivre(self, image):
        """Met à jour la carte des bâtiments. Renvoie l'écran en pixels de sprite (largeur, hauteur)."""
        l, h = image.width / self.reperage.zoom, image.height / self.reperage.zoom
        vus = [(nom, x * l, y * h, w) for nom, x, y, w in self.reperage.chercher(image)]
        if self.decalage is None:
            self.decalage = np.zeros(2)
        # De combien la caméra a-t-elle glissé ? Le décalage qui explique le mieux ce qu'on revoit.
        candidats = [np.array([b.x - x, b.y - y]) for nom, x, y, _ in vus for b in self.batiments if b.nom == nom]
        candidats = [c for c in candidats if np.hypot(*(c - self.decalage)) < 60]
        if candidats:
            def accord(c):
                return (sum(any(b.nom == nom and abs(b.x - x - c[0]) < 5 and abs(b.y - y - c[1]) < 5 for b in self.batiments)
                            for nom, x, y, _ in vus), -np.hypot(*(c - self.decalage)))
            self.decalage = max(candidats, key=accord)
        for nom, x, y, w in vus:
            x, y = x + self.decalage[0], y + self.decalage[1]
            if not any(abs(b.x - x) < 10 and abs(b.y - y) < 10 for b in self.batiments):
                self.batiments.append(Batiment(nom, x, y, w))
        return l, h

    def _a_l_ecran(self, b, l, h):
        return (b.x - self.decalage[0]) / l, (b.y - self.decalage[1]) / h

    # --- étapes ---
    def decider(self, image, reprise=False):
        if reprise:
            self.pause()
        self.depuis += 1
        if self.reperage.zoom is None and not self.reperage.calibrer(image):
            return self._finir("Je ne vois aucun stockage à l'écran. Place-toi à côté d'un stockage, puis relance-moi.")
        return self.etape(image)

    def _aller(self, image):
        milieu = (0.5, 0.5)  # curseur au centre : la caméra reste sur le personnage
        if self.depuis < 6 and self.cible is None:
            return set(), None, milieu
        l, h = self._suivre(image)
        if self.cible is None:
            ici = self.decalage[0] + l / 2
            reste = [b for b in self.batiments if not b.visite]
            if not reste and self.balade < 3 * BALADE:
                # D'abord à droite, puis à gauche en repassant par le point de départ.
                self.balade += 1
                self.dit = "Rien ici, je cherche d'autres bâtiments un peu plus loin."
                saut = {"ESPACE"} if self.balade % 45 > 40 else set()
                return {self.droite if self.balade <= BALADE else self.gauche} | saut, None, milieu
            if not reste:
                n = sum(b.visite for b in self.batiments)
                if self.vus > self.pris:
                    return self._finir(f"J'ai vu {self.vus:g} « {self.objet.nom} », mais je n'ai réussi à en prendre que "
                                       f"{self.pris:g}. Ton inventaire est peut-être plein.")
                deja = f"J'en ai pris {self.pris:g} sur {self.quantite:g}. " if self.pris else ""
                return self._finir(f"{deja}J'ai fouillé {n} bâtiment{'s' if n > 1 else ''} : pas "
                                   f"{'assez ' if self.pris else ''}de « {self.objet.nom} » par ici.")
            # Les stockages d'abord, puis les autres bâtiments.
            self.cible = min(reste, key=lambda b: (b.nom != "Storage", abs(b.x - ici)))
            self.record, self.fige, self.sauts = None, 0, 0
            self.dit = f"Je vais voir : {self.cible.nom}."
        x, _ = self._a_l_ecran(self.cible, l, h)
        dx = (x - 0.5) * l
        if abs(dx) < self.cible.largeur * 0.25:
            self.essais = 0
            self._passer(self._ouvrir)
            return set(), None, milieu
        if self.record is None or abs(dx) < self.record - 2:
            self.record, self.fige = abs(dx), 0
        self.fige += 1
        touches = {self.droite if dx > 0 else self.gauche}
        if self.fige > BLOQUE:
            if self.fige > BLOQUE + 5:
                self.fige, self.sauts = 0, self.sauts + 1
                self.record = abs(dx)
            if self.sauts >= SAUTS:
                self.cible.visite, self.cible = True, None  # inaccessible
                return set(), None, milieu
            touches.add("ESPACE")
        return touches, None, milieu

    def _ouvrir(self, image):
        if self.depuis == 1:
            self._suivre(image)
            self.vus_ici = stockage.trouver_blocs(image)  # cases déjà affichées : barre d'objets, inventaire
            self.dit = f"J'ouvre : {self.cible.nom}."
        l, h = image.width / self.reperage.zoom, image.height / self.reperage.zoom
        if self.depuis % 5 == 0 and self.depuis < 10:
            self._suivre(image)
        vise = tuple(np.clip(self._a_l_ecran(self.cible, l, h), 0.02, 0.98))
        if self.depuis < 10:
            return set(), None, vise
        if self.depuis < 13:
            return {"E"}, None, vise
        if self._fenetre(image):
            self._passer(self._lire)
        elif self.depuis > 13 + ATTENTE:
            self.essais += 1
            if self.essais >= ESSAIS:
                self.cible.visite, self.cible = True, None
                self._passer(self._aller)
            else:
                self._passer(self._ouvrir)
        return set(), None, vise

    def _fenetre(self, image):
        """Le plus grand groupe de cases apparu depuis qu'on a appuyé sur E."""
        connues = {(z[0] // 8, z[1] // 8) for bloc in self.vus_ici for z in bloc}
        nouveaux = [b for b in stockage.trouver_blocs(image) if not any((z[0] // 8, z[1] // 8) in connues for z in b)]
        return max(nouveaux, key=len, default=None)

    def _lire(self, image):
        if self.depuis < 6:  # le temps que la fenêtre se pose
            return set(), None, None
        cases = [self.lecteur.lire_case(image, z) for z in self._fenetre(image) or []]
        self.a_prendre = [c for c in cases if c.objet is self.objet and c.quantite]
        self.vus = round(self.vus + sum(c.quantite for c in self.a_prendre), 2)
        self.a_prendre.sort(key=lambda c: (c.quantite < self.quantite - self.pris, c.quantite))
        self._passer(self._prendre if self.a_prendre else self._fermer)
        return set(), None, None

    def _prendre(self, image):
        """Maj + clic gauche sur la case : le jeu envoie la pile dans l'inventaire."""
        case = self.a_prendre[0]
        x, y, d, b = case.zone
        vise = ((x + d) / 2 / image.width, (y + b) / 2 / image.height)
        k = self.depuis
        self.dit = f"J'ai trouvé : {self.objet.nom}. Je prends."
        if k < 10:
            return set(), None, vise
        if k < 16:
            return {"MAJ", "CLIC_G"} if 12 <= k < 14 else {"MAJ"}, None, vise
        if k < 24:
            return set(), None, (0.5, 0.02)  # on écarte le curseur pour bien relire la case
        apres = self.lecteur.lire_case(image, case.zone)
        if apres.objet is self.objet:
            reste = apres.quantite or 0
        else:  # case vidée, ou prise par un autre objet ; illisible, on ne compte rien
            reste = 0 if apres.vide or apres.objet else case.quantite
        self.pris = round(self.pris + max(0, case.quantite - reste), 2)
        self.a_prendre.pop(0)
        fini = self.pris >= self.quantite
        self._passer(self._prendre if self.a_prendre and not fini else self._fermer)
        return set(), None, None

    def _fermer(self, image):
        if self.depuis < 4:
            return {"E"}, None, None
        if self.depuis < 12:
            return set(), None, None
        if self._fenetre(image) and self.depuis < 60:
            if self.depuis > 30:
                self.depuis = 0  # pas fermé : on réessaie
                self.essais += 1
                if self.essais > 3:
                    return self._finir("Je n'arrive pas à refermer cette fenêtre, je te laisse la main.")
            return set(), None, None
        self.cible.visite, self.cible = True, None
        if self.pris >= self.quantite:
            plus = " (la pile entière)" if self.pris > self.quantite else ""
            return self._finir(f"C'est fait ! J'ai pris {self.pris:g} « {self.objet.nom} »{plus}.")
        self._passer(self._aller)
        return set(), None, None
