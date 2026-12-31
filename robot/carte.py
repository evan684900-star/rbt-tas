"""La carte que le robot a en tête : les endroits traversés, et par où on en sort.

Le joueur fait des détours, mais sa DERNIÈRE sortie de chaque endroit ne le ramène jamais en arrière : la suivre
d'endroit en endroit mène au bout de son trajet, sans boucle. Là où le joueur n'est jamais passé, le robot se
sert de ses propres parties pour revenir sur le chemin.
"""
import json
from collections import deque

import numpy as np

from . import sessions
from .touches import CLICS, FLECHES, NOMS, OPPOSEES

MARCHE = FLECHES | set("ZQSDAW")
PIECE = 0.75            # ressemblance au-delà de laquelle on est au même endroit
AILLEURS = 0.6          # il faut ressembler moins que ça à tous les endroits connus pour en être un nouveau
DECOR = 0.2             # part de l'écran occupée par du décor : quelques objets sur un fond uni ne sont pas un endroit
VOYAGE = 4              # sorties à la suite, sans revenir : en dessous c'est une arène, pas un trajet
PAS = 3                 # une image étudiée sur 3
MAXI = 500              # endroits retenus
AVANT = 22              # images avant une sortie où l'on regarde ce que le joueur pressait
GLISSE = 4              # décalage de caméra toléré, en cases (sur 28)
VISITE = 3.0            # secondes dans un endroit avant de penser à en sortir
ESSAI = 6.0             # secondes à tenter une sortie
ESSAIS = 3              # comme le joueur, puis plus simplement, puis en fouillant l'endroit
OUBLI = 60.0            # secondes avant de retenter une sortie abandonnée
REPOS = 3.0             # secondes de jeu libre entre deux tentatives
COTE = 28 - 2 * GLISSE
FILM = 60               # images gardées du dernier passage du joueur dans un endroit (une sur deux, donc 8 s)
VOISINES = 3            # images du film les plus proches de l'écran, qui votent pour le geste


def _cases(images):
    return images.reshape(-1, 28, 3, 28, 3).mean(axis=(2, 4), dtype=np.float32)


def _petite(images):
    return images.reshape(-1, 42, 2, 42, 2).mean(axis=(2, 4)).astype(np.uint8)


def _norme(v):
    v = v - v.mean(axis=-1, keepdims=True)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.where(n >= 60, v / np.maximum(n, 1), 0)       # un écran presque uni ne ressemble à rien


def _centre(cases):
    return _norme(cases[GLISSE:-GLISSE, GLISSE:-GLISSE].ravel())


def _decales(cases):
    f = np.lib.stride_tricks.sliding_window_view(cases, (COTE, COTE))
    return _norme(f.reshape(-1, COTE * COTE))


def empreinte(image):
    """Ce qui permet de reconnaître une pièce même un peu décalée, ou None s'il n'y a pas de vrai décor."""
    cases = _cases(image[None])[0]
    milieu = cases[GLISSE:-GLISSE, GLISSE:-GLISSE]
    centre = _centre(cases)
    return centre if centre.any() and (np.abs(milieu - np.median(milieu)) > 6).mean() >= DECOR else None


def ressemblances(image, empreintes):
    """Ressemblance de l'écran avec chaque pièce, au meilleur décalage de la caméra."""
    return (_decales(_cases(image[None])[0]) @ empreintes.T).max(axis=0)


class Carte:
    def __init__(self):
        self.vues = np.zeros((0, COTE * COTE), np.float32)      # le milieu de l'écran : le score et la vie sont au bord
        self.sorties = {}       # endroit -> {suivant: {"gestes", "frappes", "humain" (moment de la dernière fois) ou None}}
        self.visites = {}       # endroit -> plus longue visite du joueur, en secondes
        self.films = {}         # endroit -> (suivant, images 42x42, touches) : la dernière sortie du joueur
        self.etudiees = []      # sessions déjà sur la carte
        self.horloge = 0

    # --- lecture et écriture ---
    @staticmethod
    def _fichier(jeu):
        return sessions.dossier_jeu(jeu) / "carte.npz"

    @classmethod
    def charger(cls, jeu):
        c = cls()
        try:
            with np.load(cls._fichier(jeu)) as z:
                d = json.loads(str(z["liens"]))
                vues = z["vues"]
                f_ou, f_im, f_t = z["films_ou"], z["films_images"], z["films_touches"]
            if vues.shape[1:] == c.vues.shape[1:]:
                c.vues = vues.astype(np.float32) / 32767
                c.sorties = {int(a): {int(b): s for b, s in v.items()} for a, v in d["sorties"].items()}
                c.visites = {int(a): v for a, v in d["visites"].items()}
                c.etudiees, c.horloge = d["etudiees"], d["horloge"]
                for a, b in np.unique(f_ou, axis=0).tolist():
                    m = (f_ou == (a, b)).all(axis=1)
                    c.films[a] = (b, f_im[m], f_t[m])
        except (OSError, ValueError, KeyError, EOFError):
            return cls()
        return c

    def sauver(self, jeu):
        f = self._fichier(jeu)
        tmp = f.with_name("carte.tmp.npz")
        films = [(np.full((len(t), 2), (a, b)), im, t) for a, (b, im, t) in self.films.items()] or [
            (np.zeros((0, 2), int), np.zeros((0, 42, 42), np.uint8), np.zeros((0, len(NOMS)), np.uint8))]
        ou, images, touches = (np.concatenate(x) for x in zip(*films))
        np.savez_compressed(tmp, films_ou=ou, films_images=images, films_touches=touches, vues=np.round(self.vues * 32767).astype(np.int16), liens=json.dumps(
            {"sorties": self.sorties, "visites": self.visites, "etudiees": self.etudiees, "horloge": self.horloge}))
        tmp.replace(f)

    @classmethod
    def du_jeu(cls, jeu, stop=lambda: False):
        """La carte à jour de toutes les parties. Une partie supprimée fait repartir de zéro."""
        c = cls.charger(jeu)
        liste = [s for s in sessions.lister(jeu) if not s["garde"] and not s["expert"] and s["valeur"] != "ignoree"]
        noms = [s["dossier"].replace("\\", "/").rsplit("/", 1)[-1] for s in liste]
        if not set(c.etudiees) <= set(noms):
            c = cls()
        neuves = [(n, s) for n, s in zip(noms, liste) if n not in c.etudiees and not s["allegee"]]
        for n, s in neuves:
            if stop():
                break
            d = sessions.charger_donnees(s["dossier"])
            c.ajouter(d["images"], d["touches"], d["noms"].tolist(), d["segments"], d["humain"] & ~d["rates"], round(s.get("ips", 15)) or 15)
            c.etudiees.append(n)
        if neuves:
            c.sauver(jeu)
        return c

    # --- se repérer ---
    def reconnaitre(self, image, ici=None, ajouter=False):
        """Numéro de l'endroit, ou None. `ici` : l'endroit d'avant, qui garde la priorité quand on hésite."""
        centre = empreinte(image)
        if centre is None:
            return None
        if len(self.vues):
            notes = ressemblances(image, self.vues)
            if ici is not None and notes[ici] >= PIECE - 0.05:
                return ici
            k = int(notes.argmax())
            if notes[k] >= PIECE:
                return k
            if notes[k] >= AILLEURS:
                return None
        if ajouter and len(self.vues) < MAXI:
            self.vues = np.concatenate([self.vues, centre[None]])
            return len(self.vues) - 1
        return None

    def ajouter(self, images, touches, noms, segments, humain, ips=15):
        """Ajoute une partie à la carte."""
        ici = attente = None
        entree = 0
        for i in range(0, len(images), PAS):
            if i and segments[i] != segments[i - PAS]:
                ici = attente = None
            k = self.reconnaitre(images[i], ici, True)
            if k is None or k == ici:
                attente = None
                continue
            if ici is not None and (attente is None or attente[0] != k):
                attente = (k, i)        # une explosion ou un éclair n'est pas un voyage
                continue
            depuis = attente[1] if attente else i
            if ici is not None:
                self._sortie(ici, k, touches[max(entree, depuis - AVANT):depuis + 1] > 0, noms, bool(humain[max(0, depuis - AVANT):depuis + 1].all()))
                if humain[entree:depuis + 1].all() and self._directe(ici, ()) == k:
                    self._filmer(ici, k, images[max(entree, depuis - 2 * FILM):depuis + 1], touches[max(entree, depuis - 2 * FILM):depuis + 1], noms)
                if humain[entree:depuis].any():
                    self.visites[ici] = max(self.visites.get(ici, 0), (depuis - entree) / ips)
            ici, attente, entree = k, None, depuis
            if humain[i]:
                self.visites.setdefault(k, 0)

    def _filmer(self, a, b, images, touches, noms):
        """Garde le dernier passage du joueur : ce qu'il pressait selon où il se trouvait."""
        t = np.zeros((len(touches), len(NOMS)), np.uint8)
        for j, n in enumerate(noms):
            if n in NOMS and n not in CLICS:
                t[:, NOMS.index(n)] = touches[:, j] > 0
        garde = np.flatnonzero(t.any(axis=1))[::2]      # quand il ne fait rien, il n'y a rien à copier
        if len(garde) >= 3:
            self.films[a] = (b, _petite(images[garde]), t[garde])
        else:
            self.films.pop(a, None)

    def geste(self, a, b, image):
        """Ce que le joueur pressait à cet endroit précis lors de son dernier passage, ou None."""
        f = self.films.get(a)
        if not f or f[0] != b:
            return None
        ecarts = np.abs(f[1].astype(np.int16) - _petite(image[None])[0]).mean(axis=(1, 2))
        k = np.argsort(ecarts)[:VOISINES]
        return {NOMS[j] for j in np.flatnonzero(f[2][k].mean(axis=0) > 0.5)}

    def _sortie(self, a, b, t, noms, humain):
        self.horloge += 1
        part = t.mean(axis=0)
        gestes = [n for p, n in sorted(((float(part[j]), n) for j, n in enumerate(noms) if n in MARCHE), reverse=True) if p >= 0.3]
        gestes = [n for n in gestes[:2] if n == gestes[0] or not any({n, gestes[0]} == set(p) for p in OPPOSEES)]
        presses = (t[1:] & ~t[:-1]).any(axis=0) if len(t) > 1 else np.zeros(len(noms), bool)
        frappes = [n for j, n in enumerate(noms) if n not in MARCHE and n not in CLICS and presses[j]]
        if not gestes and not frappes:
            return      # l'écran a changé tout seul
        s = self.sorties.setdefault(a, {})
        ancien = s.get(b)
        if ancien and ancien["humain"] and not humain:
            return      # le geste du joueur vaut mieux que celui du robot
        s[b] = {"gestes": gestes, "frappes": frappes[:3], "humain": self.horloge if humain else None}

    # --- décider où aller ---
    def _directe(self, ici, ecartees):
        s = [(v["humain"], b) for b, v in self.sorties.get(ici, {}).items() if v["humain"] and (ici, b) not in ecartees]
        return max(s)[1] if s else None

    def voyage(self):
        """Longueur du plus long trajet du joueur sans repasser au même endroit."""
        mieux = 0
        for a in self.sorties:
            vus = {a}
            while (a := self._directe(a, ())) is not None and a not in vus:
                vus.add(a)
            mieux = max(mieux, len(vus) - 1)
        return mieux

    def _au_bout(self, ici):
        """Vrai si le chemin du joueur finit par repasser ici : il est au bout, le suivre ferait des tours."""
        a, vus = self._directe(ici, ()), set()
        while a is not None and a not in vus:
            if a == ici:
                return True
            vus.add(a)
            a = self._directe(a, ())
        return False

    def prochaine(self, ici, ecartees=()):
        """(endroit suivant, comment y aller, True si c'est le chemin du joueur), ou None."""
        b = self._directe(ici, ecartees)
        if b is not None:
            return None if self._au_bout(ici) else (b, self.sorties[ici][b], True)
        if ici in self.visites or self._directe(ici, ()) is not None:
            return None     # le joueur s'est arrêté là, ou ses sorties ne marchent pas : à lui d'explorer
        # Hors du chemin : le plus court trajet connu pour y revenir
        file, vus = deque([(ici, None)]), {ici}
        while file:
            a, premier = file.popleft()
            if premier is not None and self._directe(a, ecartees) is not None:
                return premier, self.sorties[ici][premier], False
            for b in self.sorties.get(a, {}):
                if b not in vus and (a, b) not in ecartees:
                    vus.add(b)
                    file.append((b, b if premier is None else premier))
        return None


class Guide:
    """Pendant la partie : sait où est le robot, et quand il traîne, par où continuer."""

    def __init__(self, carte):
        self.carte = carte
        self.actif = carte.voyage() >= VOYAGE
        self.reprendre()
        self.ecartees = {}      # (endroit, suivant) -> (tentatives ratées, moment de la dernière)
        marche = [n for s in carte.sorties.values() for v in s.values() for n in v["gestes"]]
        self.cotes = sorted(set(marche), key=lambda n: -marche.count(n))[:2]
        self.pense, self.passages, self.tentatives = "", 0, 0
        self.venues = {}        # endroit -> moments où il y est entré

    @classmethod
    def du_jeu(cls, jeu, stop=lambda: False):
        return cls(Carte.du_jeu(jeu, stop))

    def bilan_ecrit(self):
        if not self.passages:
            return ""
        return f" J'ai suivi ton chemin {self.passages} fois pour ne pas tourner en rond."

    def reprendre(self):
        self.ici, self.attente, self.entree, self.n = None, None, 0.0, 0
        self.essai = None       # (suivant, sortie, début, sur le chemin)
        self.repos = 0.0

    def _situer(self, image, t):
        k = self.carte.reconnaitre(image, self.ici)
        if k is None or k == self.ici:
            self.attente = None
            return
        if self.attente != k:
            self.attente = k
            return
        if self.essai and self.essai[0] == k:
            self.passages += 1
        self.ici, self.attente, self.entree, self.essai, self.repos = k, None, t, None, 0.0
        self.venues[k] = [v for v in self.venues.get(k, []) if t - v < 90] + [t]

    def appliquer(self, touches, image, t, insiste=False):
        """insiste : la réflexion trouve qu'il tourne en rond, il n'attend pas davantage."""
        self.pense = ""
        if not self.actif:
            return touches
        if self.n % PAS == 0:
            self._situer(image, t)
        self.n += 1
        if self.ici is None:
            return touches
        if self.essai is None:
            # Il y revient encore : il tourne en rond entre des endroits connus, inutile d'attendre.
            patience = max(VISITE, 1.2 * self.carte.visites.get(self.ici, 0)) if len(self.venues.get(self.ici, ())) < 3 else 0.5
            if t < self.repos or (t - self.entree < patience and not insiste):
                return touches
            self.ecartees = {k: v for k, v in self.ecartees.items() if v[0] < ESSAIS or t - v[1] < OUBLI}
            ratees = {k for k, v in self.ecartees.items() if v[0] >= ESSAIS}
            p = self.carte.prochaine(self.ici, ratees)
            if p is None:
                return touches
            self.essai = (p[0], p[1], t, p[2])
            self.tentatives += 1
        suivant, sortie, debut, chemin = self.essai
        essai = self.ecartees.get((self.ici, suivant), (0, 0))[0]
        if t - debut > ESSAI * (1 + (essai == 2)):
            self.ecartees[self.ici, suivant] = (essai + 1, t)
            self.essai, self.repos = None, t + REPOS
            return touches
        touches = set(touches)
        self.pense = "Je continue par là : c'est ton chemin." if chemin else "Je suis sorti de ton chemin, j'y retourne."
        comme_lui = self.carte.geste(self.ici, suivant, image) if chemin and not essai else None
        if comme_lui:
            return touches - MARCHE - set(sortie["frappes"]) | comme_lui
        if essai == 2 and self.cotes:       # il fouille : un côté, puis l'autre
            self.pense = "Je n'arrive pas à passer, je fouille l'endroit."
            touches = touches - MARCHE | {self.cotes[int((t - debut) / (ESSAI / 2)) // 2 % len(self.cotes)]}
        elif sortie["gestes"]:
            touches = touches - MARCHE | set(sortie["gestes"])
        for k, n in enumerate(sortie["frappes"]):       # un appui par seconde, l'un après l'autre
            if (t - debut + 0.3 * k) % 1.0 < 0.35:
                touches.add(n)
        return touches
