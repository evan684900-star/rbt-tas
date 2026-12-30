import time

import numpy as np
import pytest
from PIL import Image

from robot import cerveau, infos, sessions
from robot.touches import NOMS

ZONES = [infos.Zone("Ma vie", "vie", "barre", (0, 0, 0.5, 0.1)), infos.Zone("Adversaire", "ennemi", "barre", (0.5, 0, 1, 0.1)),
         infos.Zone("Score", "score", "nombre", (0.4, 0.9, 0.6, 1))]


@pytest.fixture(autouse=True)
def dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    infos.sauver("Jeu", ZONES)


def partie(auteur, n=900, recus=(), donnes=(), points=(), **k):
    v, w, s = np.full(n, 0.9, np.float32), np.full(n, 0.9, np.float32), np.zeros(n, np.float32)
    for i in recus:
        v[i:] -= 0.1
    for i in donnes:
        w[i:] -= 0.1
    for i in points:
        s[i:] += 1
    t = np.zeros((n, len(NOMS)), np.uint8)
    t[::10, NOMS.index("J")] = 1
    im = np.random.default_rng(n).integers(0, 255, (n, 84, 84), np.uint8)
    r = sessions.enregistrer("Jeu", auteur, im, t, np.arange(n) / 15, np.ones(n, int), NOMS, np.array([]), Image.new("RGB", (9, 9)), 15,
                             vie=v, infos=list(zip(ZONES, (v, w, s))), **k)
    time.sleep(1.05)
    return r


def bons(d):
    return cerveau.reussites("Jeu", sessions.charger_donnees(d))


def test_reperer_ses_echanges_gagnes():
    b = bons(partie("robot", donnes=[200, 500], recus=[490, 700], points=[800]))
    assert b[175:200].all() and not b[:165].any()       # ce qui a mené au coup donné
    assert not b[465:500].any()                          # touché en même temps : pas un exemple
    assert not b[680:705].any() and b[775:800].all()    # un coup reçu, puis un point marqué
    assert 50 < b.sum() < 80


def test_ce_que_le_joueur_a_fait_ne_compte_pas_deux_fois():
    assert not bons(partie("humain", donnes=[200])).any()
    assert not bons(partie("robot", donnes=[200], rates=np.ones(900, bool))).any()


def test_il_les_ajoute_a_ses_lecons():
    partie("humain")
    avant = cerveau.charger_exemples("Jeu")
    partie("robot", donnes=[100, 200, 300])
    partie("robot", donnes=[100], expert=True)
    partie("robot")             # rien réussi : rien à apprendre
    ex = cerveau.charger_exemples("Jeu")
    assert len(ex.poids) == len(avant.poids) + 900
    assert 40 < (ex.poids[900:] > 0).sum() <= 99 and (ex.poids[:900] == avant.poids).all()
    assert not ex.controle[900:].any() and ex.noms == avant.noms and ex.tenues == avant.tenues     # il reste jugé sur le jeu du joueur


def test_sans_partie_du_joueur():
    partie("robot", donnes=[100])
    with pytest.raises(cerveau.DonneesInsuffisantes):
        cerveau.charger_exemples("Jeu")
