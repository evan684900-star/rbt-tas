import sys

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from robot import interface, sessions, vie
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


def partie(auteur, touche, **k):
    n = 300
    t = np.zeros((n, len(NOMS)), np.uint8)
    if touche:
        t[::10, NOMS.index(touche)] = 1
    return sessions.enregistrer("Mon Jeu", auteur, np.zeros((n, 84, 84), np.uint8), t, np.arange(n) / 15,
                                np.ones(n, int), NOMS, np.full(n, 0.8) if auteur == "robot" else np.array([]),
                                Image.new("RGB", (64, 48)), 15, **k)


def test_sans_aucune_session(fenetre):
    p = fenetre.jouer
    assert not p.b_voir.isEnabled() and not p.b_jouer.isEnabled()
    p.fenetres.setCurrentIndex(1)
    assert p.nom_jeu() == "Mon Jeu"
    assert p.b_voir.isEnabled() and not p.b_apprendre.isEnabled()
    fenetre.aller(1)
    assert fenetre.analyses.pile.currentIndex() == 0


def test_montrer_sa_barre_de_vie(fenetre):
    im = Image.new("RGB", (800, 600), (20, 25, 50))
    im.paste((236, 60, 40), (40, 30, 240, 50))
    d = interface.DialogueVie(fenetre, im)
    d.show()
    c, k = d.choix, d.choix.width() / 800
    souris = lambda x, y: QPoint(round(x * k), round(y * k))  # noqa: E731
    QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=souris(500, 400))
    QTest.mouseMove(c, souris(700, 420))
    QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=souris(700, 420))
    assert not d.ok.isEnabled()          # rien ici
    QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=souris(240, 50))
    QTest.mouseMove(c, souris(40, 30))   # dans l'autre sens, ça marche aussi
    QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=souris(40, 30))
    assert d.ok.isEnabled()
    fenetre.jouer.fenetres.setCurrentIndex(1)
    d.jauge.sauver(sessions.fichier_vie("Mon Jeu"))
    fenetre.jouer.rafraichir()
    assert fenetre.jouer.b_vie.text() == "Changer"
    assert vie.Jauge.charger(sessions.fichier_vie("Mon Jeu")).lire(im) > 0.9


def test_galerie_des_coups(fenetre):
    v = np.ones(300)
    v[100:], v[200:] = 0.8, 0.5
    partie("humain", "ESPACE", vie=v, vues=[(100, Image.new("RGB", (400, 250), (90, 0, 0)))])
    fenetre.jouer.fenetres.setCurrentIndex(1)
    fenetre.aller(1)
    a = fenetre.analyses
    assert a.t["coups"].valeur.text() == "2" and a.g_coups.grille.count() == 2
    fenetre.grab()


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
