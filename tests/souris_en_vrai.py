"""Essai réel de la souris et de la garde sur le stand de tir.

    python tests/souris_en_vrai.py [secondes de démonstration] [secondes de jeu] [dossier]
"""
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from robot import garde, sessions  # noqa: E402
from robot.moteur import Capteur, Moteur  # noqa: E402
from robot.systeme import creer_systeme  # noqa: E402

DEMO = int(sys.argv[1]) if len(sys.argv) > 1 else 75
JEU = int(sys.argv[2]) if len(sys.argv) > 2 else 30
sessions.RACINE = Path(sys.argv[3] if len(sys.argv) > 3 else tempfile.mkdtemp())
sessions.RACINE.mkdir(parents=True, exist_ok=True)
s, m, capteur = creer_systeme(), Moteur(), Capteur()


class Stand:
    def __init__(self, *options):
        self.sortie = []
        self.proc = subprocess.Popen([sys.executable, str(BASE / "jeu_test" / "stand.py"), *options],
                                     stdout=subprocess.PIPE, text=True)
        threading.Thread(target=lambda: self.sortie.extend(iter(self.proc.stdout.readline, "")), daemon=True).start()
        fin = time.time() + 30
        while not (f := next((i for i, t in s.lister_fenetres() if t == "Stand de tir"), None)):
            assert time.time() < fin, "fenêtre du stand introuvable"
            time.sleep(0.1)
        self.fen = f
        s.activer(f)
        time.sleep(2)

    def score(self):
        """ratons, fuites, poules, tirs dans le vide"""
        return np.array(list(map(int, re.findall(r"\d+", self.sortie[-1]))) if self.sortie else [0] * 4)

    def fermer(self):
        self.proc.kill()
        time.sleep(0.5)


def ratons(image, couleur=(0x8B, 0x8B, 0x93)):
    """Position (x, y) en pixels d'une bête bien visible, d'après sa couleur : un raton par défaut."""
    a = np.asarray(image).astype(int)
    y, x = np.nonzero(np.abs(a - couleur).max(axis=-1) < 6)
    x, y = x[x > 0], y[x > 0]
    if len(x) < 200:
        return None
    pres = np.abs(x - np.median(x)) < 25
    cx, cy = x[pres].mean(), y[pres].mean()
    return (cx, cy) if 40 < cx < image.width - 40 else None


def tireur(fen, stop):
    """Joueur modèle : suit le raton avec la souris et clique dessus."""
    sy, cap, n = creer_systeme(), Capteur(), 0
    while not stop.is_set():
        z = sy.zone(fen)
        p = ratons(cap.capturer(z))
        if p:
            sy.bouger(z[0] + p[0], z[1] + p[1])
            n += 1
            if n % 12 == 8:
                sy.envoyer("CLIC_G", True)
                time.sleep(0.12)
                sy.envoyer("CLIC_G", False)
        time.sleep(0.03)


def bilan(nom, avant, apres):
    d = apres - avant
    print(f"{nom:13} ratons {d[0]}, fuites {d[1]}, poules {d[2]}, dans le vide {d[3]} |", m.etat.message, flush=True)
    assert not m.etat.erreur, m.etat.message
    return d


jeu = Stand("--libre")
try:
    x, y, l, h = s.zone(jeu.fen)
    for px, py in ((x + 50, y + 60), (x + l - 40, y + h - 30)):
        s.bouger(px, py)
        time.sleep(0.2)
        assert np.abs(np.subtract(s.curseur(), (px, py))).max() <= 1, ("curseur mal placé", s.curseur(), (px, py))
    print("curseur précis au pixel près")

    m.observer(jeu.fen, "Stand")
    time.sleep(1)
    stop, avant = threading.Event(), jeu.score()
    t = threading.Thread(target=tireur, args=(jeu.fen, stop))
    t.start()
    time.sleep(DEMO)
    stop.set()
    t.join()
    m.arreter(attendre=True)
    bilan("joueur modèle", avant, jeu.score())
    debut = time.time()
    m.apprendre("Stand")
    m.attendre()
    print(f"apprentissage en {time.time() - debut:.0f} s |", m.etat.message, flush=True)
    avant = jeu.score()
    m.jouer(jeu.fen, "Stand")
    time.sleep(JEU)
    m.arreter(attendre=True)
    appris = bilan("robot", avant, jeu.score())
finally:
    jeu.fermer()

jeu = Stand()  # ici, l'arme doit d'abord être sortie avec la touche 2
try:
    exemples = []
    # Comme le ferait le joueur : un raton à abattre, et une poule à ne jamais toucher.
    gris, blanc = (0x8B, 0x8B, 0x93), (0xF4, 0xEF, 0xE2)
    for nom, couleur, autre, (g, t, d, b) in (("Raton", gris, blanc, (26, 17, 28, 15)), ("Poule", blanc, gris, (22, 20, 24, 18))):
        fin, exemple = time.time() + 60, None
        while exemple is None:
            assert time.time() < fin, f"pas de {nom.lower()} à montrer"
            vue = capteur.capturer(s.zone(jeu.fen))
            p = ratons(vue, couleur)
            if p and 100 < p[0] < 540:
                z = (p[0] - g, p[1] - t, p[0] + d, p[1] + b)
                # Une poule sur le raton, ou deux ratons l'un sur l'autre : le garde chercherait un monstre qui n'existe pas.
                # Le joueur attend qu'ils se séparent : rien de l'autre couleur, et rien de la même juste autour.
                large = np.asarray(vue.convert("RGB").crop((z[0] - 30, z[1] - 20, z[2] + 30, z[3] + 20)), int)
                meme = np.abs(large - couleur).max(2) <= 3
                meme[20:-20, 30:-30] = False
                if (np.abs(large - autre).max(2) <= 3).any() or meme.any():
                    time.sleep(0.05)
                    continue
                try:
                    exemple = garde.nouvel_exemple(vue, (z[0] / vue.width, z[1] / vue.height, z[2] / vue.width, z[3] / vue.height),
                                                   nom, ami=nom == "Poule")
                except ValueError as x:  # deux bêtes pareilles sur la photo : refus voulu, on en reprend une comme le ferait le joueur
                    print("photo refusée :", x, flush=True)
                    time.sleep(0.5)
                    continue
                vue.save(sessions.RACINE / f"stand_{nom}.png")
            time.sleep(0.05)
        exemples.append(exemple)
    garde.sauver("Stand", garde.Reglage((0.05, 0, 0.95, 1), "2", exemples))
    avant = jeu.score()
    m.garder(jeu.fen, "Stand")
    time.sleep(JEU)
    m.arreter(attendre=True)
    g = bilan("garde", avant, jeu.score())
finally:
    jeu.fermer()
assert g[0] >= 5 and g[1] <= 3 and g[2] == 0, "le garde a mal travaillé"
assert appris[0] >= 4, "le robot vise trop mal"  # sans viser, il n'en toucherait aucun
print("OK")
