"""« Va me chercher 12 mottes de gras » dans Territory Control 2, rien qu'en regardant l'écran.

Le robot repère les bâtiments grâce aux images du jeu installé, marche jusqu'au plus proche, l'ouvre,
lit son contenu (stockage.py), prend tout ce qu'il cherche s'il y est, et passe sinon au suivant.
Avec une destination, il regarde d'abord ce qui s'y trouve déjà, puis y rapporte le reste.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from .vision import cv2
import numpy as np
from PIL import Image

from . import experts, panneau, sessions, stockage

SEUIL = 0.55          # sur une vraie capture : 0,67 et plus pour les bâtiments présents, 0,34 au plus pour les autres
SEUIL_ZOOM = 0.7
SEUIL_MORCEAUX = 0.65 # bâtiment en partie caché : 0,75 et plus quand un quart est masqué, 0,47 au plus ailleurs
TOUS_LES = 4          # images entre deux recherches de bâtiments cachés, plus lentes
MORCEAUX = (3, 4)     # lignes et colonnes de découpe
ZOOM_COURANT = 3.25   # vu sur la capture d'un vrai joueur : on commence par là
ZOOMS = sorted(np.geomspace(1.5, 7, 60), key=lambda z: abs(np.log(z / ZOOM_COURANT)))
TRI = 0.45            # premier tri, rapide, sur une image deux fois plus petite
COTE_MINI = 24        # une image plus petite n'est qu'un morceau de bâtiment
VISEES = (0, -0.28, 0.28)  # où pointer pour ouvrir : le milieu, puis les côtés si quelque chose est devant
ATTENTE = 25          # images à attendre qu'une fenêtre s'ouvre
BLOQUE = 25           # images sans avancer avant de sauter
SAUTS = 4
PORTEE = 60           # à moins de 60 pixels de sprite du personnage, un bâtiment est sans doute à portée
LOIN = 0.02           # où ranger le curseur (haut de l'écran) pour ne rien survoler
BALADE = 90           # images (6 s) de marche de chaque côté pour découvrir d'autres bâtiments


@dataclass
class Batiment:
    nom: str
    x: float              # position dans le monde, en pixels de sprite
    y: float
    largeur: float
    visite: bool = False
    devine: bool = False  # connu par le panneau « Interactions » seulement : position approximative


class Reperage:
    """Trouve les bâtiments du jeu sur une capture."""

    def __init__(self, dossier):
        self.sprites, self.zoom, self.dernier, self.tour = [], None, None, 0
        self.prefere = None   # nom du bâtiment à chercher en priorité, après les stockages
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
        self.morceaux = [self._decouper(*s[1:]) for s in self.sprites]
        self.panneau = panneau.Panneau(self.sprites)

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

    @staticmethod
    def _decouper(gris, masque):
        """[(y, x, morceau, masque ou None)] : les morceaux assez pleins et assez contrastés pour être reconnus."""
        (h, l), (n, m), sortie = gris.shape, MORCEAUX, []
        for i in range(n):
            for j in range(m):
                y0, y1, x0, x1 = h * i // n, h * (i + 1) // n, l * j // m, l * (j + 1) // m
                a, b = gris[y0:y1, x0:x1], masque[y0:y1, x0:x1]
                if b.mean() > 0.5 and a[b > 0].std() > 6:
                    sortie.append((y0, x0, a, None if b.all() else b))
        return sortie

    def _notes_partielles(self, vue, k):
        """Comme `_notes`, d'après la meilleure moitié des morceaux : le reste peut être caché par autre chose."""
        (h, l), morceaux = self.sprites[k][1].shape, self.morceaux[k]
        if h > vue.shape[0] or l > vue.shape[1] or len(morceaux) < 6:
            return None
        cartes = []
        for y, x, a, b in morceaux:
            c = cv2.matchTemplate(vue, a, cv2.TM_CCOEFF_NORMED, mask=b)
            c = np.clip(np.where(np.isfinite(c), c, -1), -1, 1)
            cartes.append(c[y:y + vue.shape[0] - h + 1, x:x + vue.shape[1] - l + 1])
        cartes, n = np.stack(cartes), len(cartes) - max(3, len(cartes) // 2)
        return np.partition(cartes, n, axis=0)[n:].mean(axis=0)

    def calibrer(self, image):
        """Cherche le zoom de la caméra sur les stockages visibles. Renvoie True s'il est trouvé."""
        stock = next((s for s in self.sprites if s[0] == "Storage"), None)
        if stock is None:
            return False

        self.tour = 0

        def note(zoom):
            r = self._notes(self._vue(image, zoom), stock)
            return -1 if r is None else float(r.max())

        # Pour un stockage caché, plus lent à chercher, on se limite aux alentours du personnage.
        l, h = image.size
        centre = image.crop((round(l * 0.2), round(h * 0.2), round(l * 0.8), round(h * 0.85))) if l > 900 else image

        def note_partielle(zoom):
            r = self._notes_partielles(self._vue(centre, zoom), 0)
            return -1 if r is None else float(r.max())

        for juge, seuil in ((note, SEUIL_ZOOM), (note_partielle, SEUIL_MORCEAUX)):
            if self.dernier and juge(self.dernier) >= seuil:  # le zoom de la dernière mission convient encore
                self.zoom = self.dernier
                return True
            meilleur = next((z for z in ZOOMS if juge(z) >= seuil), None)
            if meilleur is None:
                continue
            meilleur = max(np.linspace(meilleur * 0.96, meilleur * 1.04, 17), key=juge)
            if juge(meilleur) >= seuil:
                self.zoom = self.dernier = float(meilleur)
                return True
        self.zoom = None
        return False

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
        # Bâtiments en partie cachés : plus lent, donc un seul modèle par image, le stockage une fois sur deux.
        n, reste = divmod(self.tour, TOUS_LES)
        self.tour += 1
        voulu = next((i for i, s in enumerate(self.sprites) if s[0] == self.prefere), 0)
        k = (0, voulu, 0, (n // 4) % len(self.sprites))[n % 4]
        r = self._notes_partielles(vue, k) if reste == 0 else None
        h, l = self.sprites[k][1].shape
        for _ in range(8 if r is not None else 0):
            _, note, _, (x, y) = cv2.minMaxLoc(r)
            if note < SEUIL_MORCEAUX:
                break
            r[max(0, y - h // 2): y + h // 2 + 1, max(0, x - l // 2): x + l // 2 + 1] = -1
            trouves.append((note - 0.3, self.sprites[k][0], (x + l / 2) / vue.shape[1], (y + h / 2) / vue.shape[0], l))
        # À un même endroit, un seul bâtiment : le mieux reconnu, vu en entier de préférence.
        gardes, hauteurs = [], {s[0]: s[1].shape[0] for s in self.sprites}
        for _, nom, x, y, l in sorted(trouves, reverse=True):
            if all(abs(x - g[1]) * vue.shape[1] > (l + g[3]) / 4
                   or abs(y - g[2]) * vue.shape[0] > (hauteurs[nom] + hauteurs[g[0]]) / 4 for g in gardes):
                gardes.append((nom, x, y, l))
        return gardes


def touches_marche(jeu):
    """(gauche, droite) d'après ce que le joueur utilise dans ses parties ; clavier français par défaut."""
    compte = {}
    for s in sessions.lister(jeu):
        if s["auteur"] == "humain":
            for t in s["touches"]:
                compte[t["nom"]] = compte.get(t["nom"], 0) + t["appuis"]
    if not compte and "GAUCHE" in experts.manette(jeu).values():
        return "GAUCHE", "DROITE"
    gauche = max(("Q", "A", "GAUCHE"), key=lambda n: compte.get(n, 0))
    return gauche, "DROITE" if gauche == "GAUCHE" else "D"


class Mission:
    """Décide à chaque image : renvoie (touches, None, visée). `resultat` est rempli à la fin.

    `besoins` : [(objet, quantité)]. `destination` : nom du bâtiment où tout rapporter, ou None.
    """

    def __init__(self, reperage, lecteur, besoins, marche=("Q", "D"), destination=None, nom_destination=None):
        self.reperage, self.lecteur = reperage, lecteur
        reperage.prefere = destination
        self.objets = {o.cle: o for o, _ in besoins}
        self.voulu = {o.cle: float(n) for o, n in besoins}
        self.pris = dict.fromkeys(self.voulu, 0.0)
        self.sur_place = dict.fromkeys(self.voulu, 0.0)  # déjà dans le bâtiment de destination
        self.depose = dict.fromkeys(self.voulu, 0.0)
        self.echecs = set()       # objets vus, mais que le jeu n'a pas voulu donner
        self.gauche, self.droite = marche
        self.destination, self.nom_destination = destination, nom_destination or destination
        self.arrivee = None       # le bâtiment de destination, une fois visité
        self.livraison = False
        self.batiments, self.decalage = [], None
        self.sens, self.vitesse, self.precedente = 0, 3.0, None
        self.resultat, self.dit = None, "Je cherche les bâtiments autour de toi."
        self.etape, self.depuis, self.cible = self._aller, 0, None
        self.essais = 0
        self.file, self.par_panneau, self.rang = None, None, 0
        self.vus_ici = None
        self.balade = 0

    # --- outils ---
    def _passer(self, etape):
        self.etape, self.depuis = etape, 0

    def pause(self):
        """Le joueur a repris la main : on repartira de l'endroit où il laisse le personnage."""
        self.cible, self.livraison, self.precedente, self.sens = None, False, None, 0
        self.file, self.par_panneau = None, None
        self._passer(self._aller)

    def _finir(self, message):
        self.resultat = message
        return set(), None, None

    def manque(self):
        """{clé: quantité encore à trouver}"""
        restes = {c: round(n - self.pris[c] - self.sur_place[c], 2) for c, n in self.voulu.items()}
        return {c: n for c, n in restes.items() if n > 0}

    def _liste(self, quantites):
        return ", ".join(f"{n:g} « {self.objets[c].nom} »" for c, n in quantites.items() if n > 0)

    def _glisse(self, image):
        """De combien la caméra a glissé depuis la dernière image, d'après le sol (le ciel et le bas de l'écran trompent)."""
        zoom = self.reperage.zoom
        bas = image.crop((0, int(image.height * 0.5), image.width, int(image.height * 0.8))).convert("L")
        a = cv2.resize(np.asarray(bas).astype(np.float32), (max(8, round(bas.width / zoom)), max(8, round(bas.height / zoom))),
                       interpolation=cv2.INTER_AREA)
        avant, self.precedente = self.precedente, a
        if avant is None or avant.shape != a.shape:
            return np.zeros(2)
        (dx, dy), sur = cv2.phaseCorrelate(avant, a, cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F))
        if sur > 0.15 and abs(dx) < 60 and abs(dy) < 30:
            if self.sens and -dx * self.sens > 0.5:
                self.vitesse = 0.8 * self.vitesse + 0.2 * abs(dx)
            return np.array([-dx, -dy])
        return np.array([self.sens * self.vitesse, 0.0])  # sol uni : on compte les pas

    def _suivre(self, image):
        """Met à jour la carte des bâtiments. Renvoie l'écran en pixels de sprite (largeur, hauteur)."""
        l, h = image.width / self.reperage.zoom, image.height / self.reperage.zoom
        vus = [(nom, x * l, y * h, w) for nom, x, y, w in self.reperage.chercher(image)]
        self.decalage = (np.zeros(2) if self.decalage is None else self.decalage) + self._glisse(image)
        # On recale sur les bâtiments connus : le décalage qui explique le mieux ce qu'on revoit.
        candidats = [np.array([b.x - x, b.y - y]) for nom, x, y, _ in vus
                     for b in self.batiments if b.nom == nom and not b.devine]
        candidats = [c for c in candidats if np.hypot(*(c - self.decalage)) < 60]
        if candidats:
            def accord(c):
                return (sum(any(b.nom == nom and abs(b.x - x - c[0]) < 5 and abs(b.y - y - c[1]) < 5 for b in self.batiments)
                            for nom, x, y, _ in vus), -np.hypot(*(c - self.decalage)))
            self.decalage = max(candidats, key=accord)
        for nom, x, y, w in vus:
            x, y = x + self.decalage[0], y + self.decalage[1]
            if any(abs(b.x - x) < 10 and abs(b.y - y) < 10 and not b.devine for b in self.batiments):
                continue
            devine = next((b for b in self.batiments if b.devine and b.nom == nom and np.hypot(b.x - x, b.y - y) < PORTEE), None)
            if devine:  # on le voit enfin : sa vraie position
                devine.x, devine.y, devine.largeur, devine.devine = x, y, w, False
            else:
                self.batiments.append(Batiment(nom, x, y, w))
        return l, h

    def _deviner(self, image, l, h):
        """Ajoute les bâtiments que le jeu dit à portée et qu'on ne voit pas : cachés derrière autre chose."""
        noms = [nom for nom, _, _ in self.reperage.panneau.lire(image) or ()]
        x, y = self.decalage + (l / 2, h / 2)
        for nom in set(noms):
            connus = sum(b.nom == nom and np.hypot(b.x - x, b.y - y) < PORTEE + b.largeur / 2 for b in self.batiments)
            for _ in range(noms.count(nom) - connus):
                self.batiments.append(Batiment(nom, x, y, 40, devine=True))

    def _entrees(self, image):
        """Où cliquer dans le panneau « Interactions » pour ouvrir la cible : [(x, y)]. Vide s'il ne l'affiche pas."""
        cases = [(x, y) for nom, x, y in self.reperage.panneau.lire(image) or () if nom == self.cible.nom]
        if self.cible.nom != self.destination:
            return cases  # deux stockages côte à côte : impossible de savoir lequel est lequel, on ouvre tout
        # Pour la destination, toujours la même case : le jeu garde le même ordre.
        if self.arrivee is None:
            self.rang = len(cases)
            return cases[:1]
        if self.livraison:
            return cases[:1] if len(cases) in (1, self.rang) else []
        if len(cases) == 1 and not self.cible.devine:
            return cases  # une seule à portée : celle devant laquelle on se tient
        return cases[1:] if len(cases) == self.rang else []

    def _a_l_ecran(self, b, l, h):
        return (b.x - self.decalage[0]) / l, (b.y - self.decalage[1]) / h

    # --- étapes ---
    def decider(self, image, reprise=False):
        if reprise:
            self.pause()
        self.depuis += 1
        if self.reperage.zoom is None and not self.reperage.calibrer(image) and self.reperage.panneau.lire(image):
            # Aucun bâtiment visible, mais le jeu en annonce à portée : ils sont cachés.
            self.reperage.zoom = self.reperage.dernier or ZOOM_COURANT
        if self.reperage.zoom is None:
            return self._finir("Je ne vois aucun stockage à l'écran. Place-toi à côté d'un stockage dont on voit au moins la moitié, puis relance-moi.")
        touches, certitude, vise = self.etape(image)
        self.sens = (self.droite in touches) - (self.gauche in touches)
        return touches, certitude, vise

    def _choisir(self, ici):
        """Le prochain bâtiment où aller, ou None s'il faut explorer ou s'arrêter."""
        a_voir = [b for b in self.batiments if not b.visite]
        proche = lambda b: abs(b.x - ici)
        if self.destination and self.arrivee is None:
            # La destination d'abord : ce qui s'y trouve déjà n'est pas à chercher.
            cibles = [b for b in a_voir if b.nom == self.destination]
            if cibles:
                return min(cibles, key=proche)
        if self.manque() and a_voir:
            return min(a_voir, key=lambda b: (b.nom != "Storage", proche(b)))
        return None

    def _conclure(self):
        """Plus rien à chercher : on livre, ou on fait le bilan."""
        if self.arrivee is not None and any(self.pris.values()) and not self.livraison:
            self.livraison, self.cible = True, self.arrivee
            return None
        n, manque = sum(b.visite for b in self.batiments), self.manque()
        if not manque:
            if self.destination and any(self.pris.values()):
                return f"J'ai tout pris ({self._liste(self.pris)}), mais je n'ai pas pu rejoindre : {self.nom_destination}."
            return f"C'est fait ! J'ai pris {self._liste(self.pris)}."
        debut = f"J'ai pris {self._liste(self.pris)}. " if any(self.pris.values()) else ""
        bloques = {c: q for c, q in manque.items() if c in self.echecs}
        if bloques:
            debut += f"J'ai vu du « {self.objets[next(iter(bloques))].nom} » sans réussir à le prendre : inventaire plein ? "
        return f"{debut}J'ai fouillé {n} bâtiment{'s' if n > 1 else ''}, il manque : {self._liste(manque)}."

    def _aller(self, image):
        milieu = (0.5, 0.5)  # curseur au centre : la caméra reste sur le personnage
        if self.depuis < 2 and self.cible is None:
            return set(), None, milieu
        l, h = self._suivre(image)
        if self.depuis % 8 == 7 and not self.livraison:
            self._deviner(image, l, h)
        if self.depuis < 8 and self.cible is None:  # le temps de repérer aussi les bâtiments cachés
            return set(), None, milieu
        if self.cible is None:
            self.cible = self._choisir(self.decalage[0] + l / 2)
            if self.cible is None:
                explorer = self.manque() or (self.destination and self.arrivee is None)
                if explorer and self.balade < 3 * BALADE:
                    # D'abord à droite, puis à gauche en repassant par le point de départ.
                    self.balade += 1
                    self.dit = "Je cherche d'autres bâtiments un peu plus loin."
                    saut = {"ESPACE"} if self.balade % 45 > 40 else set()
                    return {self.droite if self.balade <= BALADE else self.gauche} | saut, None, milieu
                bilan = self._conclure()
                if bilan:
                    return self._finir(bilan)
            self.record, self.fige, self.sauts = None, 0, 0
            self.dit = f"Je rapporte tout : {self.nom_destination}." if self.livraison else f"Je vais voir : {self.cible.nom}."
        x, _ = self._a_l_ecran(self.cible, l, h)
        dx = (x - 0.5) * l
        if abs(dx) < self.cible.largeur * 0.25:
            self.essais, self.file, self.par_panneau = 0, None, None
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
                self._abandonner()
                return set(), None, milieu
            touches.add("ESPACE")
        return touches, None, milieu

    def _abandonner(self):
        """Bâtiment inaccessible, ou qui ne s'ouvre pas."""
        self.cible.visite, self.cible = True, None

    def _ouvrir(self, image):
        if self.depuis == 1:
            self._suivre(image)
            self.vus_ici = stockage.trouver_blocs(image)  # cases déjà affichées : barre d'objets, inventaire
            self.dit = f"J'ouvre : {self.cible.nom}."
            if self.file is None:
                self.file = self._entrees(image)
            self.par_panneau = self.file.pop(0) if self.file else None
        if self.par_panneau:
            return self._ouvrir_panneau(image)
        l, h = image.width / self.reperage.zoom, image.height / self.reperage.zoom
        if self.depuis % 5 == 0 and self.depuis < 10:
            self._suivre(image)
        x, y = self._a_l_ecran(self.cible, l, h)
        vise = tuple(np.clip((x + VISEES[self.essais] * self.cible.largeur / l, y), 0.02, 0.98))
        if self.depuis < 10:
            return set(), None, vise
        if self.depuis < 13:
            return {"E"}, None, vise
        if self._fenetre(image):
            self._passer(self._lire)
        elif self.depuis > 13 + ATTENTE:
            self.essais += 1
            if self.essais >= len(VISEES):
                self._abandonner()
                self._passer(self._aller)
            else:
                self._passer(self._ouvrir)
        return set(), None, vise

    def _ouvrir_panneau(self, image):
        """Clic gauche sur la case du bâtiment dans le panneau, puis curseur à l'écart (survoler la case ouvre une bulle)."""
        if self.depuis < 12:
            return {"CLIC_G"} if 8 <= self.depuis < 10 else set(), None, self.par_panneau
        if self.depuis >= 20:
            if self._fenetre(image):
                self._passer(self._lire)
            elif self.depuis > 20 + ATTENTE:  # rien : case suivante, ou à défaut la touche E
                self.par_panneau = None
                self._passer(self._ouvrir)
        return set(), None, (0.5, LOIN)

    def _fenetre(self, image, nouvelles=True):
        """Les cases apparues depuis qu'on a appuyé sur E, ou celles du joueur, déjà là avant."""
        connues = {(z[0] // 8, z[1] // 8) for bloc in self.vus_ici for z in bloc}
        blocs = [b for b in stockage.trouver_blocs(image) if any((z[0] // 8, z[1] // 8) in connues for z in b) != nouvelles]
        return [z for b in blocs for z in b]

    def _cases(self, image, nouvelles=True):
        cases = [self.lecteur.lire_case(image, z) for z in self._fenetre(image, nouvelles)]
        return [c for c in cases if c.objet and c.quantite and c.objet.cle in self.voulu]

    def _lire(self, image):
        if self.depuis < 6:  # le temps que la fenêtre se pose
            return set(), None, None
        if self.livraison:
            self.a_deposer = [c for c in self._cases(image, False) if self.pris[c.objet.cle] > 0]
            self._passer(self._deposer)
            return set(), None, None
        cases = self._cases(image)
        if self.cible.nom == self.destination and self.arrivee is None:
            self.arrivee = self.cible
            for c in cases:
                self.sur_place[c.objet.cle] += c.quantite
            cases = []
        manque = self.manque()
        self.a_prendre = [c for c in cases if c.objet.cle in manque]
        # Pour chaque objet, la plus petite pile qui suffit ; à défaut, les plus petites d'abord.
        self.a_prendre.sort(key=lambda c: (c.quantite < manque[c.objet.cle], c.quantite))
        self._passer(self._prendre)
        return set(), None, None

    def _maj_clic(self, image, case):
        """Maj + clic gauche sur une case. Renvoie la commande, ou la quantité partie quand c'est fini."""
        x, y, d, b = case.zone
        vise = ((x + d) / 2 / image.width, (y + b) / 2 / image.height)
        k = self.depuis
        if k < 10:
            return (set(), None, vise), None
        if k < 16:
            return ({"MAJ", "CLIC_G"} if 12 <= k < 14 else {"MAJ"}, None, vise), None
        if k < 24:
            return (set(), None, (0.5, 0.02)), None  # on écarte le curseur pour bien relire la case
        apres = self.lecteur.lire_case(image, case.zone)
        if apres.objet is case.objet:
            reste = apres.quantite or 0
        else:  # case vidée, ou prise par un autre objet ; illisible, on ne compte rien
            reste = 0 if apres.vide or apres.objet else case.quantite
        return (set(), None, None), round(max(0, case.quantite - reste), 2)

    def _prendre(self, image):
        manque = self.manque()
        while self.a_prendre and self.a_prendre[0].objet.cle not in manque:
            self.a_prendre.pop(0)
        if not self.a_prendre:
            self._passer(self._fermer)
            return set(), None, None
        case = self.a_prendre[0]
        self.dit = f"J'ai trouvé : {case.objet.nom}. Je prends."
        commande, parti = self._maj_clic(image, case)
        if parti is not None:
            cle = case.objet.cle
            self.pris[cle] = round(self.pris[cle] + parti, 2)
            if not parti:
                self.echecs.add(cle)
            self.a_prendre.pop(0)
            self._passer(self._prendre)
        return commande

    def _deposer(self, image):
        """Dans la destination : Maj + clic gauche sur chaque ingrédient de l'inventaire. La fenêtre reste ouverte."""
        while self.a_deposer and self.depose[self.a_deposer[0].objet.cle] >= self.pris[self.a_deposer[0].objet.cle]:
            self.a_deposer.pop(0)
        if self.a_deposer:
            case = self.a_deposer[0]
            self.dit = f"Je dépose : {case.objet.nom}."
            commande, parti = self._maj_clic(image, case)
            if parti is not None:
                self.depose[case.objet.cle] = round(self.depose[case.objet.cle] + parti, 2)
                self.a_deposer.pop(0)
                self._passer(self._deposer)
            return commande
        self.livraison = False
        garde = {c: round(n - self.depose[c], 2) for c, n in self.pris.items() if n > self.depose[c]}
        texte = f"Je suis arrivé : {self.nom_destination}. "
        if any(self.depose.values()):
            texte += f"J'ai déposé {self._liste(self.depose)}. "
        if garde:
            texte += f"J'ai encore sur moi {self._liste(garde)}. "
        manque = self.manque()
        return self._finir(texte + (f"Il manque : {self._liste(manque)}." if manque else "Tout y est, à toi de lancer la fabrication !"))

    def _fermer(self, image):
        if self.par_panneau and self.depuis < 12:  # un second clic sur la même case referme
            return {"CLIC_G"} if 8 <= self.depuis < 10 else set(), None, self.par_panneau
        if self.par_panneau and self.depuis < 20:
            return set(), None, (0.5, LOIN)
        if not self.par_panneau and self.depuis < 4:
            return {"E"}, None, None
        if self.depuis < 12:
            return set(), None, None
        if self._fenetre(image) and self.depuis < 60:
            if self.depuis > 38:
                self.depuis = 0  # pas fermé : on réessaie
                self.essais += 1
                if self.essais > 3:
                    return self._finir("Je n'arrive pas à refermer cette fenêtre, je te laisse la main.")
            return set(), None, None
        if self.file and self.manque():  # d'autres bâtiments du même nom, à portée d'ici
            self._passer(self._ouvrir)
            return set(), None, None
        if self.par_panneau and self.cible.nom != self.destination:
            for b in self.batiments:  # le panneau les a tous ouverts
                b.visite |= b.nom == self.cible.nom and np.hypot(b.x - self.cible.x, b.y - self.cible.y) < PORTEE / 2
        self.cible.visite, self.cible = True, None
        if not self.manque() and not any(self.pris.values()):
            return self._finir(f"Rien à aller chercher : tout est déjà dans {self.nom_destination}.")
        self._passer(self._aller)
        return set(), None, None
