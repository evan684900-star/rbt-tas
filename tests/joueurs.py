"""Joueurs simulés dont on connaît les vraies raisons, pour vérifier que le robot les devine sans en inventer."""
import numpy as np
from PIL import Image

from robot import infos, sessions
from robot.touches import NOMS

IPS = 15


def partie(minutes=6, graine=0, soin=None, recharge=None, esquive=0.0, hasard=("J", "ESPACE"), oubli=0.0, soin_inutile=0.0,
           degats=(0.05, 0.2), coups_par_minute=8, images=True):
    """soin, recharge : seuil qui déclenche E et R (None : jamais). esquive : chance de presser L après un coup.

    oubli : chance d'ignorer une bonne raison. soin_inutile : appuis sur E par minute, sans raison.
    Renvoie (images, touches, vie, munitions).
    """
    h = np.random.default_rng(graine)
    n = int(minutes * 60 * IPS)
    t = np.zeros((n, len(NOMS)), np.uint8)
    k = {nom: NOMS.index(nom) for nom in ("E", "R", "L", "DROITE", "GAUCHE", *hasard)}
    vie, muni = np.zeros(n, np.float32), np.zeros(n, np.float32)
    v, m, soigne, x, sens = 1.0, 10, 0, 0.0, "DROITE"
    prevu = {}      # touche -> image où l'appui commence
    libre = {"E": 0, "R": 0}
    xs = np.zeros(n)
    for i in range(n):
        if h.random() < coups_par_minute / 60 / IPS and v > 0:
            v = max(0.05, v - h.uniform(*degats))
            if h.random() < esquive:
                prevu["L"] = i + h.integers(2, 8)
        if h.random() < 0.02:
            sens = "GAUCHE" if sens == "DROITE" else "DROITE"
        if soigne:
            soigne -= 1
            t[i, k["E"]] = 1
            if not soigne:
                v = min(1.0, v + 0.45)
        else:
            t[i, k[sens]] = 1
            x += 1 if sens == "DROITE" else -1
        if soin and v < soin and i >= libre["E"] and "E" not in prevu and not soigne:
            libre["E"] = i + 6 * IPS
            if h.random() >= oubli:
                prevu["E"] = i + h.integers(5, 30)
        if h.random() < soin_inutile / 60 / IPS and not soigne:
            prevu["E"] = i
        if recharge and m <= recharge and i >= libre["R"] and "R" not in prevu:
            libre["R"] = i + 4 * IPS
            if h.random() >= oubli:
                prevu["R"] = i + h.integers(3, 20)
        if prevu.get("E") == i:
            soigne = 38
            del prevu["E"]
        if prevu.get("R") == i:
            t[i:i + 3, k["R"]] = 1
            m = 10
            del prevu["R"]
        if prevu.get("L") == i:
            t[i:i + 3, k["L"]] = 1
            del prevu["L"]
        for nom in hasard:
            if h.random() < 0.03:
                t[i:i + 3, k[nom]] = 1
                if nom == "J":
                    m = max(0, m - 1)
        if not recharge and m == 0 and h.random() < 0.01:
            m = 10
        vie[i], muni[i], xs[i] = v, m, x
    im = np.zeros((n, 84, 84), np.uint8)
    if images:      # un décor qui défile
        decor = np.kron(h.integers(20, 235, (21, 200)), np.ones((4, 4))).astype(np.uint8)
        for i in range(n):
            d = int(xs[i] * 3) % (800 - 84)
            im[i] = decor[:, d: d + 84]
    return im, t, vie, muni


def zones():
    return [infos.Zone(infos.VIE, "vie", "barre", (0, 0, 0.3, 0.1), 100, 200), infos.Zone("Munitions", "info", "nombre", (0.8, 0, 1, 0.1))]


def sauver(jeu, im, t, vie, muni, auteur="humain"):
    infos.sauver(jeu, zones())
    n = len(im)
    v = vie * 0.7       # une barre pleine n'allume jamais toute la zone entourée
    sessions.enregistrer(jeu, auteur, im, t, np.arange(n) / IPS, np.ones(n, int), NOMS, np.array([]), Image.new("RGB", (64, 48)), IPS,
                         vie=v, infos=list(zip(zones(), (v, muni))))
