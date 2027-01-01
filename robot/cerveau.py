"""Le réseau de neurones : apprend par imitation quelles touches presser selon l'écran."""
import math
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from torch import nn

from . import infos, progression, sessions
from .raisons import MARCHE
from .touches import CLICS, OPPOSEES

PILE = 4            # le réseau voit 4 images d'affilée, pour percevoir le mouvement
LOT, LR = 64, 1e-3
IPS = 15
BLOC = 75           # le contrôle se fait sur des blocs de 5 s jamais montrés à l'entraînement
UN_BLOC_SUR = 6
MIN_IMAGES = 450    # environ 30 s de jeu
MIN_APPUIS = 2
POIDS_CORRECTION = 3.0
POIDS_MODELE = 2.0  # une partie que le joueur a marquée « exemple parfait »
PREVISIBLE = 0.5    # en dessous de cette note, le moment exact d'un appui ne se devine pas
RETARDS = 5         # le joueur réagit à une image jusqu'à 4 images (0,27 s) plus tôt : on cherche laquelle
PREUVE = 2.5        # écart exigé, en marges d'erreur, pour croire qu'il a un temps de réaction
CHOISIR = 0.6       # moment de l'entraînement où le temps de réaction est choisi : la suite ne travaille que celui-là
RELACHER = 3        # images pendant lesquelles une touche tenue trop longtemps est relâchée : le jeu doit le voir
ASSEZ_APPUIS = 5    # il faut avoir vu ce nombre d'appuis pour savoir combien de temps le joueur tient une touche
SAUVEGARDE = 60     # secondes entre deux sauvegardes d'un entraînement en cours
COEURS = torch.get_num_threads()
APPAREIL = "cuda" if torch.cuda.is_available() else "cpu"


class DonneesInsuffisantes(Exception):
    pass


class Reseau(nn.Sequential):
    """Regarde les images et, s'il y en a, les infos lues à l'écran (voir `traits`)."""

    def __init__(self, nb_touches, nb_infos=0):
        super().__init__(
            nn.Conv2d(PILE, 32, 8, 4), nn.ReLU(),
            nn.Conv2d(32, 64, 4, 2), nn.ReLU(),
            nn.Conv2d(64, 64, 3, 1), nn.ReLU(),
            nn.Flatten(), nn.Linear(64 * 7 * 7 + (64 if nb_infos else 0), 256), nn.ReLU(), nn.Dropout(0.3),
            nn.Linear(256, nb_touches),
        )
        if nb_infos:
            self.lecture = nn.Sequential(nn.Linear(nb_infos * NB_TRAITS, 64), nn.ReLU())

    def forward(self, x, t=None):
        for nom, couche in self.named_children():
            if nom == "lecture":
                break
            x = couche(x)
            if t is not None and isinstance(couche, nn.Flatten):
                x = torch.cat([x, self.lecture(t)], dim=1)
        return x


reseau = Reseau
SUR = 0.75          # perdu, le robot ne presse une touche d'action que s'il en est sûr à ce point
FREQUENT = 10       # appuis par minute : à partir de là, c'est un geste de base, comme taper ou sauter
MESURE = 20         # secondes sur lesquelles le robot compare son rythme à celui du joueur
SORTIE = ("10.weight", "10.bias")       # la dernière couche : une sortie par touche
NB_TRAITS = 5
FIGER = 0.4         # part des exemples d'entraînement montrés sans historique
MEMOIRE = 0.7       # part des images d'avant dans le choix du point visé : la main ne tremble pas
BOUGER = 0.03       # en dessous de cet écart, on laisse le curseur tranquille
CONVAINCRE = 2.0    # une autre cible doit être deux fois plus convaincante pour qu'on y saute
CASES = 22          # la carte de visée fait 22x22 cases
PAS_CASE = 4 / 84   # taille d'une case, en fraction de la fenêtre


class Visee(nn.Module):
    """Dit où mettre le curseur : une carte de l'écran, plus chaude là où le joueur viserait.

    Réseau à part : les jeux sans souris n'en ont pas, et les touches n'en souffrent pas.
    """

    def __init__(self):
        super().__init__()
        self.fin = nn.Conv2d(PILE + 2, 32, 8, 4, 4)
        self.moyen = nn.Conv2d(32, 64, 3, 2, 1)
        self.large = nn.Conv2d(64, 64, 3, 2, 1)
        self.monte1, self.monte2 = nn.Conv2d(64, 32, 3, 1, 1), nn.Conv2d(32, 32, 3, 1, 1)
        self.sortie = nn.Conv2d(32, 1, 3, 1, 1)

    def forward(self, x):
        b, _, h, l = x.shape
        # On lui montre surtout ce qui bouge : sinon il apprend le décor par cœur et vise à côté dès qu'il change.
        x = torch.cat([x[:, -1:], (x[:, 1:] - x[:, :-1]) * 3], dim=1)
        axe = torch.linspace(-1, 1, h, device=x.device)
        reperes = torch.stack(torch.meshgrid(axe, axe, indexing="ij")).expand(b, 2, h, l)
        a = torch.relu(self.fin(torch.cat([x, reperes], dim=1)))
        m = torch.relu(self.moyen(a))
        g = torch.relu(self.large(m))
        m = torch.relu(self.monte1(m + nn.functional.interpolate(g, size=m.shape[-2:])))
        a = torch.relu(self.monte2(nn.functional.interpolate(m, size=a.shape[-2:])) + a)
        return self.sortie(a).flatten(1)


def _centres(appareil):
    return (torch.arange(CASES, device=appareil) * 4 - 0.5 + 0.5) / 84


def cible_visee(xy):
    """Carte voulue pour des positions (n, 2) : une petite tache autour de chaque point."""
    c = _centres(xy.device)
    gx = torch.exp(-((xy[:, :1] - c) / PAS_CASE) ** 2)
    gy = torch.exp(-((xy[:, 1:] - c) / PAS_CASE) ** 2)
    t = (gy[:, :, None] * gx[:, None, :]).flatten(1)
    return t / t.sum(dim=1, keepdim=True).clamp(min=1e-6)


def lire_visee(cartes):
    """Position (n, 2) : la case la plus chaude, affinée par ses voisines."""
    p = torch.softmax(cartes, dim=1).view(-1, CASES, CASES)
    i = p.flatten(1).argmax(dim=1)
    n = torch.arange(CASES, device=p.device)
    pres = ((n[None] - (i // CASES)[:, None]).abs() <= 1)[:, :, None] & ((n[None] - (i % CASES)[:, None]).abs() <= 1)[:, None]
    p = p * pres
    p = p / p.sum(dim=(1, 2), keepdim=True)
    c = _centres(p.device)
    return torch.stack([(p.sum(dim=1) * c).sum(dim=1), (p.sum(dim=2) * c).sum(dim=1)], dim=1).clamp(0.002, 0.998)


def traits(valeurs, maxis):
    """Traduit des valeurs lues (n, k), NaN si inconnues, pour que « 0 », « 3 » et « 300 » se distinguent bien."""
    v = np.asarray(valeurs, np.float32)
    connu = np.isfinite(v)
    v = np.where(connu, np.maximum(v, 0), 0)
    m = np.maximum(np.asarray(maxis, np.float32), 1e-3)
    t = np.stack([connu, np.minimum(v / m, 1.5), np.minimum(np.log1p(v) / np.log1p(m), 1.5),
                  connu & (v <= 0.02 * np.minimum(m, 1)), np.minimum(v, 10) / 10], axis=-1)
    return t.reshape(len(v), -1).astype(np.float32)


def indices_pile(segments):
    """Pour chaque image, les indices des 4 images à empiler, sans franchir de pause."""
    n = len(segments)
    debut = np.zeros(n, int)
    for i in range(1, n):
        debut[i] = i if segments[i] != segments[i - 1] else debut[i - 1]
    return np.stack([np.maximum(np.arange(n) - k, debut) for k in range(PILE - 1, -1, -1)], axis=1)


def _debuts(*marques):
    """Pour chaque image, le début de la suite d'images où aucune de ces marques ne change."""
    m = np.stack(marques, axis=1)
    rupture = np.concatenate([[True], (m[1:] != m[:-1]).any(axis=1)])
    return np.maximum.accumulate(np.where(rupture, np.arange(len(m)), 0))


def _f1(proba, vrai, seuil):
    pred = proba >= seuil
    vp = (pred & vrai).sum()
    return 2 * vp / max(pred.sum() + vrai.sum(), 1)


def _regler_seuils(proba, vrai):
    """Seuil de déclenchement et note (F1, 0 à 1, NaN si jamais vue) de chaque touche."""
    grille = np.arange(0.1, 0.95, 0.05)
    seuils, notes = [], []
    for k in range(vrai.shape[1]):
        if not vrai[:, k].any():
            seuils.append(0.5)
            notes.append(np.nan)
            continue
        f = [_f1(proba[:, k], vrai[:, k], s) for s in grille]
        meilleur = max(f)
        # au milieu du plateau des meilleurs seuils : plus stable
        seuils.append(float(np.mean(grille[np.array(f) >= meilleur - 1e-9])))
        notes.append(meilleur)
    return np.array(seuils, dtype=np.float32), np.array(notes)


def _duree_appui(tenue):
    """Longueur moyenne d'un appui, en images."""
    debuts = tenue & ~np.concatenate([[False], tenue[:-1]])
    return max(1, round(tenue.sum() / max(debuts.sum(), 1)))


def durees_appuis(tenue, segments):
    """Longueur de chaque appui, en images. Un appui coupé par une pause en fait deux."""
    s = np.concatenate([[-1], np.asarray(segments), [-1]])
    t = np.concatenate([[False], tenue, [False]])
    coupe = s[1:] != s[:-1]
    debuts = np.flatnonzero(t[1:] & (~t[:-1] | coupe))
    fins = np.flatnonzero(t[:-1] & (~t[1:] | coupe))
    return fins - debuts


def limite_appui(durees):
    """Combien de temps tenir une touche, au plus : une fois et demie ses appuis habituels, sans dépasser le plus long.

    Habituels = ceux où passent 90 % du temps d'appui. Un saut gardé une fois par mégarde n'y change rien, mais
    l'accélérateur tenu une minute compte, même au milieu de cent petits coups.
    """
    d = np.sort(durees)
    return int(min(d[-1], math.ceil(1.5 * d[np.searchsorted(np.cumsum(d), 0.9 * d.sum())])))


def essais_remplaces(images, touches, humain):
    """Repère les essais que le joueur a refaits autrement pendant une correction.

    S'il revient devant le même écran moins d'une minute après et presse d'autres
    touches, c'est que la première tentative était ratée : seule la dernière compte.
    """
    mini = images.reshape(len(images), 21, 4, 21, 4).mean(axis=(2, 4), dtype=np.float32).reshape(len(images), -1)
    ecarte = np.zeros(len(images), bool)
    for i in np.flatnonzero(humain):
        debut, fin = i + 2 * IPS, min(len(images), i + 60 * IPS)
        if debut >= fin:
            continue
        ecart = np.abs(mini[debut:fin] - mini[i])
        pareil = (ecart.max(axis=1) < 25) & (ecart.mean(axis=1) < 3) & humain[debut:fin]
        if pareil.any():
            # Dernier passage au même endroit, à quelques images près
            j = debut + np.flatnonzero(pareil)[-1]
            ecarte[i] = not (touches[max(debut, j - 2): j + 3] == touches[i]).all(axis=1).any()
    return ecarte


def cadences(jeu):
    """{geste de base: (appuis par minute, durée d'un appui en images)}, d'après les parties du joueur."""
    liste = [s for s in sessions.lister(jeu) if s["auteur"] == "humain" and s["valeur"] != "ignoree" and any(t["appuis"] for t in s["touches"])]
    minutes = sum(s["duree"] for s in liste) / 60
    if minutes < 1:
        return {}
    appuis, tenue = {}, {}
    for s in liste:
        for t in s["touches"]:
            appuis[t["nom"]] = appuis.get(t["nom"], 0) + t["appuis"]
            tenue[t["nom"]] = tenue.get(t["nom"], 0) + t["tenue"] / 100 * s["duree"]
    return {n: (a / minutes, max(1, min(IPS, round(tenue[n] / a * IPS)))) for n, a in appuis.items()
            if a / minutes >= FREQUENT and n not in MARCHE and n not in CLICS}


def charger_exemples(jeu):
    toutes = [s for s in sessions.lister(jeu) if s["images_humaines"]]
    # Une démonstration sans aucune touche (jouée avec une manette que je ne voyais pas) apprendrait à ne rien faire.
    utiles = [s for s in toutes if s["auteur"] != "humain" or any(t["appuis"] for t in s["touches"])]
    if not utiles:
        raise DonneesInsuffisantes("Je n'ai vu aucune touche dans tes parties. Si tu joues à la manette, règle-la dans "
                                   "« Ma manette », puis montre-moi une nouvelle partie." if toutes else
                                   "Montre-moi d'abord comment on joue !")
    donnees = [{**sessions.charger_donnees(s["dossier"]), "modele": s["valeur"] == "modele"} for s in utiles]

    compte = {}
    for d in donnees:
        t = d["touches"] > 0
        appuis = t & ~np.vstack([np.zeros_like(t[:1]), t[:-1]]) & (d["humain"] & ~d["rates"] & ~d["avant_coup"])[:, None]
        for nom, c in zip(d["noms"].tolist(), appuis.sum(axis=0)):
            compte[nom] = compte.get(nom, 0) + int(c)
    noms = sorted(n for n, c in compte.items() if c >= MIN_APPUIS)
    if sum((d["humain"] & ~d["rates"] & ~d["avant_coup"]).sum() for d in donnees) < MIN_IMAGES:
        raise DonneesInsuffisantes("C'est trop court : il me faut au moins 30 secondes sans coup reçu "
                                   "(10 minutes, c'est mieux).")
    if not noms:
        raise DonneesInsuffisantes("Je n'ai vu presque aucune touche. Joue dans la fenêtre du jeu, au clavier ou avec une "
                                   "manette réglée dans « Ma manette ».")

    images, touches, piles, controle, poids, lues, souris, blocs = [], [], [], [], [], [], [], []
    appuis = {nom: [] for nom in noms}
    noms_infos = infos.noms_utiles(jeu)
    ecartees = 0
    base = 0
    for d in donnees:
        n, complete = len(d["images"]), d["humain"].all()
        # Ni les ratés signalés, ni la seconde qui a mené à un coup : on ne veut pas les refaire.
        humain = d["humain"] & ~d["rates"] & ~d["avant_coup"]
        if not complete:
            refaits = essais_remplaces(d["images"], d["touches"], humain)
            humain &= ~refaits
            ecartees += int(refaits.sum())
        ecartees += int((d["humain"] & (d["rates"] | d["avant_coup"])).sum())
        colonnes = d["noms"].tolist()
        # Une vieille session peut ignorer des touches suivies depuis.
        y = np.stack([d["touches"][:, colonnes.index(nom)] if nom in colonnes else np.zeros(n, np.uint8)
                      for nom in noms], axis=1)
        for j, nom in enumerate(noms):
            appuis[nom].extend(durees_appuis((y[:, j] > 0) & d["humain"], d["segments"]).tolist())
        souris.append(d["souris"])
        c = (np.arange(n) // BLOC) % UN_BLOC_SUR == UN_BLOC_SUR // 2
        p = indices_pile(d["segments"])
        lues.append(np.stack([d["infos"].get(nom, np.full(n, np.nan)) for nom in noms_infos], axis=1)
                    if noms_infos else np.zeros((n, 0)))
        images.append(d["images"])
        touches.append(y)
        blocs.append(base + _debuts(d["segments"], c, humain))
        piles.append(p + base)
        controle.append(c & humain)
        # Aucune image de contrôle, même dans la pile. Les corrections comptent plus :
        # elles sont rares et montrent quoi faire là où le robot se trompe.
        utile = ~c & ~c[p].any(axis=1) & humain
        poids.append(utile * (1.0 if complete else POIDS_CORRECTION) * (POIDS_MODELE if d["modele"] else 1.0))
        base += n
    return SimpleNamespace(
        noms=noms, images=np.concatenate(images), touches=np.concatenate(touches), piles=np.concatenate(piles),
        controle=np.concatenate(controle), poids=np.concatenate(poids), ecartees=ecartees,
        noms_infos=noms_infos, lues=np.concatenate(lues), souris=np.concatenate(souris), blocs=np.concatenate(blocs),
        tenues={nom: limite_appui(a) for nom, a in appuis.items() if len(a) >= ASSEZ_APPUIS})


class Cerveau:
    def __init__(self, noms, net, seuils, fidelite=0.0, images_vues=0, noms_infos=(), maxis=(),
                 visee=None, precision=None, rythmes=None, retard=0, notes=None, tetes=None, tenues=None):
        self.noms, self.net, self.seuils = noms, net.to(APPAREIL).eval(), seuils
        self.fidelite, self.images_vues = fidelite, images_vues
        self.noms_infos, self.maxis = list(noms_infos), list(maxis)
        self.visee = visee.to(APPAREIL).eval() if visee else None  # None : jeu sans souris
        # Touches au moment imprévisible (un clic de tir, un saut) : {nom: (durée d'appui, équilibrage)}.
        # On les presse aussi souvent que le joueur dans la même situation.
        self.rythmes = rythmes or {}
        self.elan, self.reste = {}, {}
        self.retard = retard        # temps de réaction du joueur, en images : le robot, lui, n'attend pas
        self.notes = notes or {}    # {touche: (note de 0 à 1 ou None, appuis montrés)}
        self.tetes = tetes          # sorties pour tous les retards, utiles seulement pour reprendre l'entraînement
        # Combien de temps tenir chaque touche au plus, d'après le joueur, en images. Garder le saut enfoncé, c'est ne plus jamais sauter.
        self.tenues = tenues or {}
        self.cadences = {}          # {geste de base: (appuis par minute du joueur, durée d'un appui en images)}
        self.suivi = {}
        self.audace = 1.0           # multiplie la certitude exigée avant une action : plus bas, il ose davantage
        self.oublier()
        self.precision = precision  # écart de visée habituel, en fraction de la fenêtre

    @staticmethod
    def leger():
        """À appeler avant de jouer. Le jeu occupe déjà les cœurs : à plusieurs, chaque décision attendrait le plus
        lent et se figerait parfois 80 ms, alors qu'un seul cœur décide en 2 ms."""
        torch.set_num_threads(1)

    def oublier(self):
        """À appeler quand la partie reprend ailleurs : l'ancienne cible ne compte plus."""
        self.chaleur, self.cible, self.clics = None, None, set()
        self.tenu, self.pause = {}, {}
        self.suivi = {}

    @staticmethod
    def chemin(jeu) -> Path:
        return sessions.dossier_jeu(jeu) / "cerveau.pt"

    @staticmethod
    def chemin_autre(jeu) -> Path:
        """Le cerveau d'avant, ou celui qui a été écarté parce qu'il était moins bon."""
        return sessions.dossier_jeu(jeu) / "cerveau_autre.pt"

    @classmethod
    def echanger(cls, jeu):
        """Reprend l'autre cerveau, et garde celui-ci de côté."""
        a, b = cls.chemin(jeu), cls.chemin_autre(jeu)
        tmp = a.with_suffix(".echange")
        a.replace(tmp)
        b.replace(a)
        tmp.replace(b)

    @classmethod
    def charger(cls, jeu, autre=False):
        f = cls.chemin_autre(jeu) if autre else cls.chemin(jeu)
        if not f.exists():
            return None
        d = torch.load(f, map_location="cpu", weights_only=True)
        noms_infos = d.get("noms_infos", [])
        net = reseau(len(d["noms"]), len(noms_infos))
        net.load_state_dict(d["poids"])
        visee = None
        if d.get("visee"):
            visee = Visee()
            visee.load_state_dict(d["visee"])
        return cls(d["noms"], net, np.array(d["seuils"], np.float32), d["fidelite"], d["images_vues"],
                   noms_infos, d.get("maxis", []), visee, d.get("precision"),
                   d.get("rythmes"), d.get("retard", 0), d.get("notes"), d.get("tetes"), d.get("tenues"))

    def sauver(self, jeu, autre=False):
        f = self.chemin_autre(jeu) if autre else self.chemin(jeu)
        tmp = f.with_suffix(".tmp")
        torch.save({"noms": self.noms, "poids": self.net.state_dict(), "seuils": self.seuils.tolist(),
                    "fidelite": self.fidelite, "images_vues": self.images_vues,
                    "noms_infos": self.noms_infos, "maxis": self.maxis,
                    "visee": self.visee.state_dict() if self.visee else None, "precision": self.precision,
                    "rythmes": self.rythmes, "retard": self.retard, "notes": self.notes, "tetes": self.tetes,
                    "tenues": self.tenues}, tmp)
        tmp.replace(f)

    def _ose(self, touche):
        """Certitude exigée pour cette touche, selon son caractère. Tirer à la souris demande plus de soin : au stand de tir, un robot
        plus audacieux touche davantage de bêtes à épargner. Seul le « Fonceur » s'y risque."""
        return 1.0 if touche in MARCHE else max(self.audace, min(1.0, self.audace / 0.75)) if touche in CLICS else self.audace

    @torch.inference_mode()
    def probabilites(self, piles, valeurs=None):
        """piles : tableau uint8 (N, 4, 84, 84). valeurs : infos lues (N, k)."""
        x = torch.from_numpy(piles).to(APPAREIL).float() / 255
        t = torch.from_numpy(traits(valeurs, self.maxis)).to(APPAREIL) if self.noms_infos else None
        return torch.sigmoid(self.net(x, t)).cpu().numpy()

    @torch.inference_mode()
    def viser(self, piles):
        """Où le joueur mettrait le curseur : (N, 2) en fractions de la fenêtre."""
        return lire_visee(self.visee(torch.from_numpy(piles).to(APPAREIL).float() / 255)).cpu().numpy()

    def decider(self, pile, lues=None, prudent=False):
        """Renvoie (touches à tenir, certitude 0..1, position du curseur ou None) pour les 4 dernières images et les infos {nom: valeur}.

        prudent : devant un écran inconnu, il se déplace comme d'habitude mais n'invente pas d'actions.
        """
        valeurs = [np.nan if (lues or {}).get(n) is None else lues[n] for n in self.noms_infos]
        p = self.probabilites(pile[None], np.array([valeurs], np.float32))[0]
        seuils = np.array([min(0.95, s * self._ose(n)) for n, s in zip(self.noms, self.seuils)], np.float32)
        choix = {n for n, v, s in zip(self.noms, p, seuils) if v >= (max(s, SUR) if prudent and n not in MARCHE else s)}
        for n, (duree, equilibre) in self.rythmes.items():
            if prudent and self.reste.get(n, 0) <= 0:
                choix.discard(n)
                continue
            v = float(p[self.noms.index(n)])
            v = min(v / (v + equilibre * self._ose(n) * (1 - v)), 0.95)  # vraie fréquence, sans l'équilibrage de l'entraînement
            self.elan[n] = self.elan.get(n, 0.5) + v / (1 - v) / duree
            if self.reste.get(n, 0) <= 0 and self.elan[n] >= 1:
                self.elan[n], self.reste[n] = 0.0, duree
            if self.reste.get(n, 0) > 0:
                self.reste[n] -= 1
                self.elan[n] = 0.0
                choix.add(n)
            else:
                choix.discard(n)
        choix |= self._en_rythme(choix, p)
        marge = dict(zip(self.noms, p - seuils))
        for a, b in OPPOSEES:
            if a in choix and b in choix:
                choix.discard(a if marge[a] < marge[b] else b)
        choix = self._relacher(choix)
        return choix, float(np.abs(2 * p - 1).mean()), self._suivre(pile, choix & CLICS) if self.visee else None

    def _en_rythme(self, choix, p):
        """Les gestes de base que le robot oublie. Devant une scène nouvelle, il n'est sûr de rien et finit par fuir sans taper.

        S'il agit moins souvent que le joueur, il se rattrape aux moments qui s'y prêtent le mieux parmi les derniers vus.
        """
        ajoutes, vise = set(), (0.75 / self.audace) ** 0.5 if self.audace < 1 else 0.0       # « Posé » n'agit que s'il est sûr
        for n, (cadence, duree) in self.cadences.items():
            if n not in self.noms or not vise:
                continue
            s = self.suivi.setdefault(n, {"p": deque(maxlen=MESURE * IPS), "appuis": deque(maxlen=MESURE * IPS), "tenu": False, "reste": 0, "repos": 0})
            v = float(p[self.noms.index(n)])
            voulu = n in choix
            if s["reste"] > 0:
                s["reste"] -= 1
                voulu = True
                if not s["reste"]:
                    s["repos"] = 2      # bien relâcher, sinon deux coups n'en font qu'un
            elif s["repos"] > 0:
                s["repos"] -= 1
            elif not voulu and len(s["p"]) >= 3 * IPS:
                attendu = vise * cadence / 60 / IPS * len(s["appuis"])
                manque = 1 - sum(s["appuis"]) / attendu
                # Plus il est en retard, moins il fait le difficile sur le moment.
                part = min(0.5, 4 * vise * cadence * duree / 60 / IPS * manque)
                if manque > 0.1 and v >= np.quantile(s["p"], 1 - part):
                    s["reste"], voulu = duree - 1, True
                    s["repos"] = 2 if not s["reste"] else 0
            s["p"].append(v)
            s["appuis"].append(voulu and not s["tenu"])
            s["tenu"] = voulu
            if voulu:
                ajoutes.add(n)
        return ajoutes

    def _relacher(self, choix):
        """Relâche un instant les touches tenues plus longtemps que le joueur ne l'a jamais fait."""
        garde = set()
        for n in choix:
            if self.pause.get(n, 0) > 0:
                self.pause[n] -= 1
            elif self.tenu.get(n, 0) >= self.tenues.get(n, math.inf):
                self.pause[n] = RELACHER - 1
            else:
                garde.add(n)
        self.tenu = {n: self.tenu.get(n, 0) + 1 for n in garde}
        self.pause = {n: v for n, v in self.pause.items() if v > 0 and n in choix}
        return garde

    @torch.inference_mode()
    def _suivre(self, pile, clics):
        """Point visé, stable d'une image à l'autre, sauf au moment de cliquer où seule compte l'image présente."""
        carte = self.visee(torch.from_numpy(pile[None]).to(APPAREIL).float() / 255)
        p = torch.softmax(carte, dim=1)
        self.chaleur = p if self.chaleur is None else MEMOIRE * self.chaleur + (1 - MEMOIRE) * p
        point = lire_visee((self.chaleur + 1e-9).log()).cpu().numpy()[0]
        if self.cible is None:
            self.cible = point
        ecart = np.hypot(*(point - self.cible))
        if ecart > BOUGER and (ecart < 0.1 or self._attrait(self.chaleur, point) > CONVAINCRE * self._attrait(self.chaleur, self.cible)):
            self.cible = point
        if clics - self.clics:
            present = lire_visee(carte).cpu().numpy()[0]
            if np.hypot(*(present - self.cible)) < 0.1 or self._attrait(p, present) > CONVAINCRE * self._attrait(p, self.cible):
                self.cible = present
        self.clics = clics
        return tuple(self.cible)

    @staticmethod
    def _attrait(carte, xy):
        """Part de la carte de visée qui se trouve autour de ce point."""
        x, y = np.clip(np.round(np.asarray(xy) * 21).astype(int), 0, CASES - 1)
        return float(carte.view(CASES, CASES)[max(0, y - 1): y + 2, max(0, x - 1): x + 2].sum())


def _varier(x, marge=3):
    """Décale un peu chaque pile et change sa luminosité : le robot généralise bien mieux.

    Renvoie aussi le décalage (x, y) du contenu, en fraction de l'image.
    """
    b, n, h, l = x.shape
    x = nn.functional.pad(x, (marge,) * 4, mode="replicate")
    dy, dx = torch.randint(0, 2 * marge + 1, (2, b, 1), device=x.device)
    ys = (dy + torch.arange(h, device=x.device))[:, None, :, None]
    xs = (dx + torch.arange(l, device=x.device))[:, None, None, :]
    lots = torch.arange(b, device=x.device)[:, None, None, None]
    x = x[lots, torch.arange(n, device=x.device)[None, :, None, None], ys, xs]
    contraste, lumiere = torch.rand(2, b, 1, 1, 1, device=x.device) - 0.5
    decalage = torch.cat([marge - dx, marge - dy], dim=1).float() / l
    return x * (1 + 0.2 * contraste) + 0.1 * lumiere, decalage


def _reaction(net, ex, controle, noms_infos, maxis):
    """Le temps de réaction du joueur, en images : le retard auquel une image prédit le mieux ses changements de touches.

    On juge sur une image seule : l'historique trahit le geste déjà commencé et ferait croire qu'il réagit sans délai.
    Renvoie (retard, perte de chaque changement à chaque retard).
    """
    k = ex.touches.shape[1]
    # Tous les retards sont jugés sur les mêmes instants : ceux où il change de touches. Le reste du temps, ils se valent.
    change = np.concatenate([[False], (ex.touches[1:] != ex.touches[:-1]).any(axis=1) & (ex.blocs[1:] == ex.blocs[:-1])]) & controle
    j = np.flatnonzero(np.convolve(change, np.ones(3), "same") > 0)
    j = j[(j >= RETARDS - 1) & controle[j]]
    j = j[ex.blocs[j - (RETARDS - 1)] == ex.blocs[j]]
    if change.sum() < 10 or len(j) < 20:
        return 0, None
    pertes = np.zeros((len(j), RETARDS))
    for r in range(RETARDS):
        for d in range(0, len(j), 256):
            i = j[d:d + 256] - r
            x = torch.from_numpy(ex.images[ex.piles[i][:, [-1] * PILE]]).to(APPAREIL).float() / 255
            t = torch.from_numpy(traits(ex.lues[i], maxis)).to(APPAREIL) if noms_infos else None
            y = torch.from_numpy(ex.touches[j[d:d + 256]]).to(APPAREIL).float()
            sortie = net(x, t)[:, r * k: (r + 1) * k]
            pertes[d:d + 256, r] = nn.functional.binary_cross_entropy_with_logits(sortie, y, reduction="none").sum(1).cpu().numpy()
    # Une note par changement : ses images voisines ne sont pas des preuves séparées.
    groupe = np.cumsum(np.diff(j, prepend=j[0]) > 1)
    pertes = np.stack([np.bincount(groupe, p) for p in pertes.T], axis=1) / np.bincount(groupe)[:, None]
    return _choisir_retard(pertes), pertes


def _choisir_retard(pertes):
    """Le plus petit retard qui n'est pas nettement battu par un autre.

    Croire le joueur plus lent qu'il n'est fait agir le robot bien trop tôt, et il joue n'importe comment. L'inverse
    est sans gravité : il faut donc une preuve pour compenser, pas une petite avance due au hasard.
    """
    n = len(pertes)
    if n < 10:
        return 0
    meilleur = int(pertes.mean(axis=0).argmin())
    for r in range(meilleur):
        ecart = pertes[:, r] - pertes[:, meilleur]
        if ecart.mean() <= PREUVE * ecart.std(ddof=1) / math.sqrt(n):
            return r
    return meilleur


def _reprise(jeu):
    return sessions.dossier_jeu(jeu) / "entrainement.pt"


def en_pause(jeu):
    """Part déjà faite d'un entraînement interrompu, ou None."""
    try:
        return float(torch.load(_reprise(jeu), map_location="cpu", weights_only=True)["part"])
    except Exception:       # absent ou abîmé : on repart simplement de zéro
        return None


def _noter(cerveau, ex, i_ctl, cible):
    """Règle les seuils et note chaque touche sur les passages de contrôle. Renvoie (seuils, notes)."""
    proba = np.concatenate([cerveau.probabilites(ex.images[ex.piles[i_ctl[d:d + 256]]], ex.lues[i_ctl[d:d + 256]])
                            for d in range(0, len(i_ctl), 256)])
    return _regler_seuils(proba, ex.touches[cible[i_ctl]] > 0)


def _note_ancien(ancien, ex, i_ctl, cible):
    """Note de l'ancien cerveau sur les mêmes passages, qu'il n'a jamais étudiés non plus. Une touche inconnue vaut 0."""
    if ancien.noms_infos != ex.noms_infos:
        return None
    notes = np.zeros(len(ex.noms))
    communs = [k for k, nom in enumerate(ex.noms) if nom in ancien.noms]
    proba = np.concatenate([ancien.probabilites(ex.images[ex.piles[i_ctl[d:d + 256]]], ex.lues[i_ctl[d:d + 256]])
                            for d in range(0, len(i_ctl), 256)])
    if communs:
        notes[communs] = _regler_seuils(proba[:, [ancien.noms.index(ex.noms[k]) for k in communs]],
                                        ex.touches[cible[i_ctl]][:, communs] > 0)[1]
    return notes


def entrainer(jeu, progres=lambda part: None, stop=lambda: False, pas=None, max_secondes=900, doux=False):
    """Entraîne sur tout ce que le joueur a montré. Renvoie le Cerveau, ou None si arrêté.

    doux : un seul cœur, pour que le PC reste utilisable. Il a alors deux fois plus de temps.
    """
    torch.set_num_threads(1 if doux else COEURS)
    max_secondes *= 2 if doux else 1
    ex = charger_exemples(jeu)
    noms, images, touches, piles, noms_infos, lues = ex.noms, ex.images, ex.touches, ex.piles, ex.noms_infos, ex.lues
    controle, poids = ex.controle, ex.poids
    i_app, i_ctl = np.flatnonzero(poids), np.flatnonzero(controle)
    tirage = poids[i_app] / poids[i_app].sum()
    ancien = Cerveau.charger(jeu)
    # Une sortie par touche et par retard possible : le bon retard se choisit à la fin, sans rien réapprendre.
    k = len(noms)
    net = reseau(k * RETARDS, len(noms_infos))
    if ancien and ancien.noms == noms and ancien.noms_infos == noms_infos:      # on reprend là où on en était
        poids_net = dict(ancien.net.state_dict())
        poids_net.update(ancien.tetes or {c: torch.cat([poids_net[c]] * RETARDS) for c in SORTIE})
        net.load_state_dict(poids_net)
    net = net.to(APPAREIL, memory_format=torch.channels_last)
    # suite[i, d] : l'image d pas plus loin dans la même partie. fin[i] : assez de suite pour y lire une réaction.
    n = len(touches)
    memes = np.stack([(np.minimum(np.arange(n) + d, n - 1) == np.arange(n) + d) & (np.roll(ex.blocs, -d) == ex.blocs) for d in range(RETARDS)], axis=1)
    suite = np.arange(n)[:, None] + np.maximum.accumulate(memes * np.arange(RETARDS), axis=1)
    maxis = [float(np.percentile(c[np.isfinite(c)], 98)) if np.isfinite(c).any() else 1.0 for c in lues.T]
    cerveau = Cerveau(noms, reseau(k, len(noms_infos)), np.full(len(noms), 0.5, np.float32), noms_infos=noms_infos, maxis=maxis, tenues=ex.tenues,
                      images_vues=sum(s["images_humaines"] for s in sessions.lister(jeu)))

    # La souris ne s'apprend que si le joueur s'en est vraiment servi.
    vise = np.isfinite(ex.souris).all(axis=1)
    clics = [j for j, nom in enumerate(noms) if nom in CLICS]
    clique = touches[:, clics].any(axis=1)
    # Une souris posée là par hasard n'apprend rien : seuls comptent ses mouvements et l'approche d'un clic.
    pas_souris = np.hypot(*np.diff(ex.souris, axis=0, prepend=ex.souris[:1]).T)
    utile = np.nan_to_num(pas_souris) > 0.002
    for j in range(8):
        utile[:len(utile) - j] |= clique[j:]
    poids_visee = poids * (vise & utile) * (1 + 2 * clique)
    i_vise = np.flatnonzero(poids_visee)
    bouge = ex.souris[vise & (poids > 0)]
    if len(i_vise) and len(bouge) >= MIN_IMAGES // 2 and bouge.std(axis=0).max() > 0.02:
        cerveau.visee = (ancien.visee if ancien and ancien.visee else Visee()).to(APPAREIL, memory_format=torch.channels_last).train()
        tirage_visee = poids_visee[i_vise] / poids_visee[i_vise].sum()

    freq = touches[i_app].mean(axis=0)
    equilibre = np.clip((1 - freq) / np.maximum(freq, 1e-3), 1, 3)
    perte = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(np.tile(equilibre, RETARDS), dtype=torch.float32, device=APPAREIL))
    perte_choisie = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(equilibre, dtype=torch.float32, device=APPAREIL))
    opt = torch.optim.AdamW([*net.parameters(), *(cerveau.visee.parameters() if cerveau.visee else [])], lr=LR, weight_decay=1e-2)
    hasard = np.random.default_rng()
    # Peu d'images demandent quand même beaucoup de pas : trop court, le robot
    # semble fidèle sur le papier mais joue très mal.
    pas = pas or int(np.clip(len(i_app), 1500, 8000))
    depart, fait, part, deja, retard = time.monotonic(), 0, 0.0, 0.0, None
    # Un entraînement interrompu (F8, PC éteint) repart d'où il en était, si les parties n'ont pas changé.
    signature = [noms, list(noms_infos), n, int(touches.sum()), int((poids > 0).sum()), pas, bool(cerveau.visee), RETARDS, CHOISIR]
    fichier = _reprise(jeu)
    if fichier.exists():
        try:
            d = torch.load(fichier, map_location=APPAREIL, weights_only=True)
            if d["signature"] == signature:
                net.load_state_dict(d["net"])
                if cerveau.visee:
                    cerveau.visee.load_state_dict(d["visee"])
                opt.load_state_dict(d["opt"])
                fait, deja, part, retard = d["fait"], d["secondes"], d["part"], d["retard"]
        except Exception:
            pass        # fichier abîmé : on repart de zéro

    def mettre_en_pause():
        tmp = fichier.with_suffix(".tmp")
        torch.save({"signature": signature, "net": net.state_dict(), "visee": cerveau.visee.state_dict() if cerveau.visee else None,
                    "opt": opt.state_dict(), "fait": fait, "part": part, "retard": retard, "secondes": deja + time.monotonic() - depart}, tmp)
        tmp.replace(fichier)

    def mesurer():
        net.eval()
        with torch.inference_mode():
            r, cerveau.pertes_retard = _reaction(net, ex, controle, noms_infos, maxis)
        net.train()
        return r

    net.train()
    sauve = depart
    while part < 1:
        if stop():
            mettre_en_pause()
            return None
        if time.monotonic() - sauve > SAUVEGARDE:
            mettre_en_pause()
            sauve = time.monotonic()
        if retard is None and part >= CHOISIR:
            retard = mesurer()
        for g in opt.param_groups:  # montée rapide puis descente douce
            g["lr"] = LR * min(part / 0.1 + 0.05, 0.5 + 0.5 * math.cos(math.pi * part))
        idx = hasard.choice(i_app, LOT, p=tirage)
        x = torch.from_numpy(images[piles[idx]]).to(APPAREIL).float() / 255
        y = torch.from_numpy(touches[suite[idx]]).to(APPAREIL).float().flatten(1)
        t = None
        if noms_infos:
            # Parfois sans l'info : il doit savoir s'en passer si elle est cachée ou mal lue.
            v = np.where(hasard.random((LOT, len(noms_infos))) < 0.1, np.nan, lues[idx])
            t = torch.from_numpy(traits(v, maxis)).to(APPAREIL)
        # L'historique trahit le geste en cours : sans ça, le robot apprend à le prolonger au lieu de
        # regarder le jeu. On le fige donc souvent, et il doit alors décider sur la dernière image.
        fige = torch.rand(LOT, device=APPAREIL) < FIGER
        x[fige] = x[fige, -1:].expand(-1, PILE, -1, -1)
        opt.zero_grad()
        sortie = net(_varier(x)[0].contiguous(memory_format=torch.channels_last), t)
        if retard is None:
            total = perte(sortie, y)
        else:
            total = perte_choisie(sortie[:, retard * k: (retard + 1) * k], y[:, retard * k: (retard + 1) * k])
        if cerveau.visee:
            idx = hasard.choice(i_vise, LOT, p=tirage_visee)
            x, decalage = _varier(torch.from_numpy(images[piles[idx]]).to(APPAREIL).float() / 255, marge=10)
            xy = torch.from_numpy(ex.souris[idx]).to(APPAREIL) + decalage
            x = x.contiguous(memory_format=torch.channels_last)
            total = total - (cible_visee(xy) * torch.log_softmax(cerveau.visee(x), dim=1)).sum(dim=1).mean()
        total.backward()
        opt.step()
        fait += 1
        part = max(fait / pas, (deja + time.monotonic() - depart) / max_secondes)
        progres(min(part, 1))

    if retard is None:
        retard = mesurer()
    net.eval()
    cible = suite[:, retard]
    etat = {c: v.detach().cpu() for c, v in net.state_dict().items()}
    cerveau.tetes = {c: etat[c].clone() for c in SORTIE}
    etat.update({c: etat[c][retard * k: (retard + 1) * k].clone() for c in SORTIE})
    cerveau.net.load_state_dict(etat)
    cerveau.net.eval()
    cerveau.retard = retard
    vus = touches * (poids > 0)[:, None]
    appuis = ((vus[1:] > 0) & (vus[:-1] == 0)).sum(axis=0)
    cerveau.notes = {nom: (None, int(a)) for nom, a in zip(noms, appuis)}
    cerveau.meilleur = True
    if len(i_ctl):
        cerveau.seuils, notes = _noter(cerveau, ex, i_ctl, cible)
        # Les clics au rythme du joueur n'ont pas à tomber pile sur les siens : ils ne comptent pas dans la note.
        nettes = notes[notes >= PREVISIBLE]
        cerveau.fidelite = float(nettes.mean()) if len(nettes) else None
        cerveau.rythmes = {nom: (_duree_appui(touches[:, j] > 0), float(equilibre[j]))
                           for j, nom in enumerate(noms) if notes[j] < PREVISIBLE}
        cerveau.notes = {nom: (None if np.isnan(v) else round(float(v), 3), int(a)) for nom, v, a in zip(noms, notes, appuis)}
        avant = _note_ancien(ancien, ex, i_ctl, cible) if ancien else None
        if avant is not None:
            compte = (notes >= PREVISIBLE) | (avant >= PREVISIBLE)
            if compte.any():
                cerveau.meilleur = float(np.nanmean(notes[compte])) >= float(np.nanmean(avant[compte])) - 0.03
    if cerveau.visee:
        cerveau.visee.eval()
        i = np.flatnonzero(controle & vise)
        # Sans rien à viser, le curseur traîne n'importe où : seuls les clics disent s'il vise juste.
        i = i[clique[i]] if clique[i].sum() >= 5 else i[utile[i]]
        if len(i):
            vues = np.concatenate([cerveau.viser(images[piles[i[d:d + 256]]]) for d in range(0, len(i), 256)])
            cerveau.precision = float(np.median(np.hypot(*(vues - ex.souris[i]).T)))
    cerveau.ecartees = ex.ecartees
    cerveau.coups = sum(c["humain"] for s in sessions.lister(jeu) for c in s["coups"] or [])
    if ancien:
        if cerveau.meilleur:
            ancien.sauver(jeu, autre=True)
        else:       # l'ancien reste aux commandes, mais il a eu sa chance sur les nouvelles parties
            ancien.images_vues = cerveau.images_vues
            ancien.tenues = cerveau.tenues
            ancien.sauver(jeu)
    cerveau.sauver(jeu, autre=not cerveau.meilleur)
    fichier.unlink(missing_ok=True)
    progression.noter(jeu, date=datetime.now().isoformat(timespec="seconds"), duree=round(deja + time.monotonic() - depart),
                      images=cerveau.images_vues, fidelite=cerveau.fidelite, garde=cerveau.meilleur)
    return cerveau
