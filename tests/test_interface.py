import sys

import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from robot import interface, sessions
from robot.touches import NOMS


@pytest.fixture
def fenetre(tmp_path, monkeypatch):
    class SystemeVide:
        def lister_fenetres(self):
            return [(1, "Mon Jeu")]

    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    monkeypatch.setattr(interface, "creer_systeme", SystemeVide)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(interface.STYLE)
    f = interface.Fenetre()
    f.minuteur.stop()
    f.show()
    yield f
    f.close()


def partie(auteur, touche):
    n = 300
    t = np.zeros((n, len(NOMS)), np.uint8)
    if touche:
        t[::10, NOMS.index(touche)] = 1
    return sessions.enregistrer("Mon Jeu", auteur, np.zeros((n, 84, 84), np.uint8), t, np.arange(n) / 15,
                                np.ones(n, int), NOMS, np.full(n, 0.8) if auteur == "robot" else np.array([]),
                                Image.new("RGB", (64, 48)), 15)


def test_sans_aucune_session(fenetre):
    p = fenetre.jouer
    assert not p.b_voir.isEnabled() and not p.b_jouer.isEnabled()
    p.fenetres.setCurrentIndex(1)
    assert p.nom_jeu() == "Mon Jeu"
    assert p.b_voir.isEnabled() and not p.b_apprendre.isEnabled()
    fenetre.aller(1)
    assert fenetre.analyses.pile.currentIndex() == 0


def test_analyses(fenetre):
    partie("humain", "ESPACE")
    partie("robot", "")  # le robot n'a rien fait : ne doit pas planter
    fenetre.jouer.fenetres.setCurrentIndex(1)
    assert fenetre.jouer.b_apprendre.isEnabled()
    fenetre.aller(1)
    a = fenetre.analyses
    assert a.liste.count() == 2
    for i in range(2):
        a.liste.setCurrentRow(i)
        assert a.entete.text() and a.remarques.text()
        fenetre.grab()  # dessine vraiment tous les graphiques
    fenetre.tic()
