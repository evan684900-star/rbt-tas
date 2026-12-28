"""Le réseau de neurones : apprend par imitation quelles touches presser selon l'écran."""
import math
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from . import sessions
from .touches import OPPOSEES

PILE = 4            # le réseau voit 4 images d'affilée, pour percevoir le mouvement
LOT, LR = 64, 1e-3
IPS = 15
BLOC = 75           # le contrôle se fait sur des blocs de 5 s jamais montrés à l'entraînement
UN_BLOC_SUR = 6
MIN_IMAGES = 450    # environ 30 s de jeu
MIN_APPUIS = 2
POIDS_CORRECTION = 3.0
APPAREIL = "cuda" if torch.cuda.is_available() else "cpu"


class DonneesInsuffisantes(Exception):
    pass


def reseau(nb_touches):
    return nn.Sequential(
        nn.Conv2d(PILE, 32, 8, 4), nn.ReLU(),
        nn.Conv2d(32, 64, 4, 2), nn.ReLU(),
        nn.Conv2d(64, 64, 3, 1), nn.ReLU(),
        nn.Flatten(), nn.Linear(64 * 7 * 7, 256), nn.ReLU(), nn.Dropout(0.3),
        nn.Linear(256, nb_touches),
    )


def indices_pile(segments):
    """Pour chaque image, les indices des 4 images à empiler, sans franchir de pause."""
    n = len(segments)
    debut = np.zeros(n, int)
    for i in range(1, n):
        debut[i] = i if segments[i] != segments[i - 1] else debut[i - 1]
    return np.stack([np.maximum(np.arange(n) - k, debut) for k in range(PILE - 1, -1, -1)], axis=1)


def _f1(proba, vrai, seuil):
    pred = proba >= seuil
    vp = (pred & vrai).sum()
    return 2 * vp / max(pred.sum() + vrai.sum(), 1)


def _regler_seuils(proba, vrai):
    """Seuil de déclenchement de chaque touche, et note de fidélité (F1 moyen, 0 à 1)."""
    grille = np.arange(0.1, 0.95, 0.05)
    seuils, notes = [], []
    for k in range(vrai.shape[1]):
        if not vrai[:, k].any():
            seuils.append(0.5)
            continue
        f = [_f1(proba[:, k], vrai[:, k], s) for s in grille]
        meilleur = max(f)
        # au milieu du plateau des meilleurs seuils : plus stable
        seuils.append(float(np.mean(grille[np.array(f) >= meilleur - 1e-9])))
        notes.append(meilleur)
    return np.array(seuils, dtype=np.float32), float(np.mean(notes)) if notes else 0.0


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


def charger_exemples(jeu):
    utiles = [s for s in sessions.lister(jeu) if s["images_humaines"]]
    if not utiles:
        raise DonneesInsuffisantes("Montre-moi d'abord comment on joue !")
    donnees = [sessions.charger_donnees(s["dossier"]) for s in utiles]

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
        raise DonneesInsuffisantes("Je n'ai vu presque aucune touche. Joue au clavier dans la fenêtre du jeu.")

    images, touches, piles, controle, poids = [], [], [], [], []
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
        y = d["touches"][:, [colonnes.index(nom) for nom in noms]]
        c = (np.arange(n) // BLOC) % UN_BLOC_SUR == UN_BLOC_SUR // 2
        p = indices_pile(d["segments"])
        images.append(d["images"])
        touches.append(y)
        piles.append(p + base)
        controle.append(c & humain)
        # Aucune image de contrôle, même dans la pile. Les corrections comptent plus :
        # elles sont rares et montrent quoi faire là où le robot se trompe.
        utile = ~c & ~c[p].any(axis=1) & humain
        poids.append(utile * (1.0 if complete else POIDS_CORRECTION))
        base += n
    return (noms, np.concatenate(images), np.concatenate(touches), np.concatenate(piles),
            np.concatenate(controle), np.concatenate(poids), ecartees)


class Cerveau:
    def __init__(self, noms, net, seuils, fidelite=0.0, images_vues=0):
        self.noms, self.net, self.seuils = noms, net.to(APPAREIL).eval(), seuils
        self.fidelite, self.images_vues = fidelite, images_vues

    @staticmethod
    def chemin(jeu) -> Path:
        return sessions.dossier_jeu(jeu) / "cerveau.pt"

    @classmethod
    def charger(cls, jeu):
        f = cls.chemin(jeu)
        if not f.exists():
            return None
        d = torch.load(f, map_location="cpu", weights_only=True)
        net = reseau(len(d["noms"]))
        net.load_state_dict(d["poids"])
        return cls(d["noms"], net, np.array(d["seuils"], np.float32), d["fidelite"], d["images_vues"])

    def sauver(self, jeu):
        f = self.chemin(jeu)
        tmp = f.with_suffix(".tmp")
        torch.save({"noms": self.noms, "poids": self.net.state_dict(), "seuils": self.seuils.tolist(),
                    "fidelite": self.fidelite, "images_vues": self.images_vues}, tmp)
        tmp.replace(f)

    @torch.inference_mode()
    def probabilites(self, piles):
        """piles : tableau uint8 (N, 4, 84, 84)."""
        x = torch.from_numpy(piles).to(APPAREIL).float() / 255
        return torch.sigmoid(self.net(x)).cpu().numpy()

    def decider(self, pile):
        """Renvoie (touches à tenir, certitude 0..1) pour les 4 dernières images."""
        p = self.probabilites(pile[None])[0]
        choix = {n for n, v, s in zip(self.noms, p, self.seuils) if v >= s}
        marge = dict(zip(self.noms, p - self.seuils))
        for a, b in OPPOSEES:
            if a in choix and b in choix:
                choix.discard(a if marge[a] < marge[b] else b)
        return choix, float(np.abs(2 * p - 1).mean())


def _varier(x, marge=3):
    """Décale un peu chaque pile et change sa luminosité : le robot généralise bien mieux."""
    b, n, h, l = x.shape
    x = nn.functional.pad(x, (marge,) * 4, mode="replicate")
    dy, dx = torch.randint(0, 2 * marge + 1, (2, b, 1), device=x.device)
    ys = (dy + torch.arange(h, device=x.device))[:, None, :, None]
    xs = (dx + torch.arange(l, device=x.device))[:, None, None, :]
    lots = torch.arange(b, device=x.device)[:, None, None, None]
    x = x[lots, torch.arange(n, device=x.device)[None, :, None, None], ys, xs]
    contraste, lumiere = torch.rand(2, b, 1, 1, 1, device=x.device) - 0.5
    return x * (1 + 0.2 * contraste) + 0.1 * lumiere


def entrainer(jeu, progres=lambda part: None, stop=lambda: False, pas=None, max_secondes=900):
    """Entraîne sur tout ce que le joueur a montré. Renvoie le Cerveau, ou None si arrêté."""
    noms, images, touches, piles, controle, poids, ecartees = charger_exemples(jeu)
    i_app, i_ctl = np.flatnonzero(poids), np.flatnonzero(controle)
    tirage = poids[i_app] / poids[i_app].sum()
    ancien = Cerveau.charger(jeu)
    net = reseau(len(noms))
    if ancien and ancien.noms == noms:
        net.load_state_dict(ancien.net.state_dict())  # on reprend là où on en était
    cerveau = Cerveau(noms, net, np.full(len(noms), 0.5, np.float32), images_vues=sum(s["images_humaines"] for s in sessions.lister(jeu)))

    freq = touches[i_app].mean(axis=0)
    equilibre = np.clip((1 - freq) / np.maximum(freq, 1e-3), 1, 3)
    perte = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(equilibre, dtype=torch.float32, device=APPAREIL))
    opt = torch.optim.AdamW(net.parameters(), lr=LR, weight_decay=1e-2)
    hasard = np.random.default_rng()
    # Peu d'images demandent quand même beaucoup de pas : trop court, le robot
    # semble fidèle sur le papier mais joue très mal.
    pas = pas or int(np.clip(len(i_app), 1500, 8000))
    depart, fait, part = time.monotonic(), 0, 0.0
    net.train()
    while part < 1:
        if stop():
            return None
        for g in opt.param_groups:  # montée rapide puis descente douce
            g["lr"] = LR * min(part / 0.1 + 0.05, 0.5 + 0.5 * math.cos(math.pi * part))
        idx = hasard.choice(i_app, LOT, p=tirage)
        x = torch.from_numpy(images[piles[idx]]).to(APPAREIL).float() / 255
        y = torch.from_numpy(touches[idx]).to(APPAREIL).float()
        opt.zero_grad()
        perte(net(_varier(x)), y).backward()
        opt.step()
        fait += 1
        part = max(fait / pas, (time.monotonic() - depart) / max_secondes)
        progres(min(part, 1))

    net.eval()
    if len(i_ctl):
        proba = np.concatenate([cerveau.probabilites(images[piles[i_ctl[d:d + 256]]])
                                for d in range(0, len(i_ctl), 256)])
        cerveau.seuils, cerveau.fidelite = _regler_seuils(proba, touches[i_ctl] > 0)
    cerveau.ecartees = ecartees
    cerveau.coups = sum(c["humain"] for s in sessions.lister(jeu) for c in s["coups"] or [])
    cerveau.sauver(jeu)
    return cerveau
