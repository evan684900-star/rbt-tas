"""Essai réel, à l'écran : un joueur automatique montre, le robot apprend puis joue.

    python tests/bout_en_bout.py [secondes de démonstration] [secondes de jeu] [dossier]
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

from robot import infos, sessions  # noqa: E402
from robot.moteur import Capteur, Moteur  # noqa: E402
from robot.systeme import creer_systeme  # noqa: E402

DEMO = int(sys.argv[1]) if len(sys.argv) > 1 else 60
JEU = int(sys.argv[2]) if len(sys.argv) > 2 else 40
sessions.RACINE = Path(sys.argv[3] if len(sys.argv) > 3 else tempfile.mkdtemp())
NOM = "Attrape la balle"

sortie = []
proc = subprocess.Popen([sys.executable, str(BASE / "jeu_test" / "attrape.py")], stdout=subprocess.PIPE, text=True)
threading.Thread(target=lambda: sortie.extend(iter(proc.stdout.readline, "")), daemon=True).start()


def score():
    return tuple(map(int, re.findall(r"\d+", sortie[-1]))) if sortie else (0, 0)


def attendre(condition, limite, quoi):
    fin = time.time() + limite
    while not condition():
        if time.time() > fin:
            raise SystemExit(f"ÉCHEC : trop long ({quoi})")
        time.sleep(0.05)


def essai(lancer, secondes, nom):
    avant = score()
    lancer(fen, NOM)
    attendre(lambda: m.etat.duree > 0.5 or not m.occupe, 20, "début du jeu")
    assert m.occupe, m.etat.message
    time.sleep(secondes)
    m.arreter(attendre=True)
    r = np.subtract(score(), avant)
    vues = sessions.charger_donnees(m.etat.derniere_session)["temps"]
    print(f"{nom:13} (attrapées, ratées) :", r, "|", m.etat.message, f"| {len(vues) / vues[-1]:.1f} images/s, "
          f"plus long trou {np.diff(vues).max():.2f} s")
    assert not m.etat.erreur, m.etat.message
    time.sleep(0.2)
    s.touches_enfoncees(["GAUCHE", "DROITE"])
    assert not s.touches_enfoncees(["GAUCHE", "DROITE"]), "touche restée coincée"
    assert r[0] / max(r.sum(), 1) >= 0.7, f"{nom} joue trop mal"


def humain(fen, stop):
    """Vise la balle en regardant les couleurs de l'écran."""
    s, cap, tenue = creer_systeme(), Capteur(), None
    while not stop.is_set():
        a = np.asarray(cap.capturer(s.zone(fen))).astype(int)[::4, ::4]
        balle = np.flatnonzero(((a[..., 0] > 200) & (a[..., 2] < 90)).any(0))
        panier = np.flatnonzero((a[-9:] > 230).all(-1).any(0))
        voulue = None
        if len(balle) and len(panier):
            ecart = (balle.mean() - panier.mean()) / a.shape[1]
            voulue = "DROITE" if ecart > 0.03 else "GAUCHE" if ecart < -0.03 else None
        if voulue != tenue:
            if tenue:
                s.envoyer(tenue, False)
            if voulue:
                s.envoyer(voulue, True)
            tenue = voulue
        time.sleep(0.03)
    if tenue:
        s.envoyer(tenue, False)


try:
    s, m = creer_systeme(), Moteur()
    trouver = lambda: next((i for i, t in s.lister_fenetres() if t == NOM), None)  # noqa: E731
    attendre(trouver, 30, "fenêtre du jeu")
    fen = trouver()
    print("fenêtre :", s.zone(fen))

    s.activer(fen)
    time.sleep(0.5)
    sessions.RACINE.mkdir(parents=True, exist_ok=True)
    vue = Capteur().capturer(s.zone(fen))
    vue.save(sessions.RACINE / "ouverture.png")
    print("couleurs à l'ouverture :", len(vue.getcolors(300000)))  # 1 seule : le jeu n'est pas encore dessiné
    attendre(lambda: sortie, 20, "première balle")
    vue = Capteur().capturer(s.zone(fen))
    vue.save(sessions.RACINE / "depart.png")  # pour comprendre un échec
    zones = [infos.reperer(vue, (x / 480, 8 / 480, y / 480, 34 / 480), n, "score")
             for n, x, y in (("Attrapées", 14, 128), ("Ratées", 134, 225))]
    infos.sauver(NOM, zones)

    # Témoin : sans personne aux commandes
    time.sleep(12)
    print("sans joueur   (attrapées, ratées) :", score())

    m.observer(fen, NOM)
    attendre(lambda: m.etat.duree > 0.5 or not m.occupe, 20, "début de l'observation")
    assert m.occupe, m.etat.message
    stop, avant = threading.Event(), score()
    h = threading.Thread(target=humain, args=(fen, stop))
    h.start()
    time.sleep(DEMO)
    stop.set()
    h.join()
    m.arreter(attendre=True)
    demo = np.subtract(score(), avant)
    print("joueur modèle (attrapées, ratées) :", demo, "|", m.etat.message)
    assert not m.etat.erreur, m.etat.message

    t = time.time()
    m.apprendre(NOM)
    m.attendre()
    print(f"apprentissage en {time.time() - t:.0f} s |", m.etat.message)
    assert not m.etat.erreur, m.etat.message

    essai(m.jouer, JEU, "robot")
    essai(m.jouer_expert, JEU, "bot expert")
    lu = {i["nom"]: i["fin"] for i in sessions.lister(NOM)[-1]["infos"]}
    print("score lu à l'écran :", lu, "| vrai score :", score())
    assert abs(lu["Attrapées"] - score()[0]) <= 1 and abs(lu["Ratées"] - score()[1]) <= 1
    for a in sessions.lister(NOM):
        print(a["auteur"], {k: a[k] for k in ("duree", "ips", "appuis_minute", "temps_actif", "certitude")}, a["touches"])
    print("OK")
finally:
    proc.kill()
