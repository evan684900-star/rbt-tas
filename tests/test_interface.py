import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from robot import garde, infos, interface, sessions
from robot.touches import NOMS


@pytest.fixture
def fenetre(tmp_path, monkeypatch):
    class SystemeVide:
        def lister_fenetres(self):
            return [(1, "Mon Jeu")]

    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    monkeypatch.setattr(interface, "creer_systeme", SystemeVide)
    app = QApplication.instance() or QApplication(sys.argv)
    if app.styleSheet() != interface.STYLE:
        app.setStyleSheet(interface.STYLE)
    f = interface.Fenetre()
    f.minuteur.stop()
    f.show()
    yield f
    f.close()
    f.deleteLater()     # sinon chaque fenêtre ralentit les tests suivants
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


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


def test_montrer_des_infos(fenetre):
    im = Image.new("RGB", (800, 600), (20, 25, 50))
    im.paste((236, 60, 40), (40, 30, 240, 50))
    ImageDraw.Draw(im).text((700, 550), "128", fill="white", font=ImageFont.load_default(28))
    d = interface.DialogueInfos(fenetre, im, [])
    d.show()
    c, k = d.choix, d.choix.width() / 800

    def tracer(x, y, x2, y2):
        a, b = (QPoint(round(u * k), round(w * k)) for u, w in ((x, y), (x2, y2)))
        QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=a)
        QTest.mouseMove(c, b)
        QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=b)

    d.nom.setCurrentText("Ma vie")
    assert d.role.currentData() == "vie"
    tracer(500, 400, 700, 420)
    assert not d.b_ajouter.isEnabled()          # rien à lire ici
    tracer(240, 50, 40, 30)                      # dans l'autre sens, ça marche aussi
    assert "barre remplie" in d.etat.text()
    d.b_ajouter.click()
    d.nom.setEditText("Flèches")
    assert d.role.currentData() == "info" and not d.b_ajouter.isEnabled()
    tracer(692, 548, 760, 586)
    assert "128" in d.etat.text()
    d.b_ajouter.click()
    assert [(z.nom, z.role, z.type) for z in d.zones] == [("Ma vie", "vie", "barre"), ("Flèches", "info", "nombre")]
    d.grab()
    infos.sauver("Mon Jeu", d.zones)
    assert infos.charger("Mon Jeu") == d.zones
    fenetre.jouer.fenetres.setCurrentIndex(1)
    fenetre.jouer.rafraichir()
    assert "Ma vie, Flèches" in fenetre.jouer.info_zones.text() and fenetre.jouer.b_zones.text() == "Modifier"
    d.retirer(d.zones[0])
    assert len(d.zones) == 1
    tracer(40, 30, 240, 50)
    d.enregistrer()
    assert not d.result() and "ce que c'est" in d.etat.text()
    d.nom.setEditText("Ma vie")
    d.enregistrer()
    assert d.result() and [z.nom for z in d.zones] == ["Flèches", "Ma vie"]


def test_infos_dans_les_analyses(fenetre):
    z = infos.Zone("Score", "score", "nombre", (0, 0, 1, 1))
    partie("humain", "ESPACE", infos=[(z, np.linspace(0, 100, 300))])
    fenetre.jouer.fenetres.setCurrentIndex(1)
    fenetre.aller(1)
    a = fenetre.analyses
    assert a.g_infos.count() == 1 and "Score : de" in a.remarques.text()
    fenetre.grab()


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


def test_regler_la_garde(fenetre):
    im = Image.new("RGB", (800, 600), (60, 80, 50))
    d = ImageDraw.Draw(im)
    d.ellipse((300, 300, 360, 340), fill=(140, 140, 150))
    d.rectangle((345, 305, 358, 312), fill=(20, 20, 20))
    dlg = interface.DialogueGarde(fenetre, im, garde.Reglage(), lambda delai, suite: suite(im))
    dlg.show()
    c, k = dlg.choix, dlg.choix.width() / 800

    def tracer(x, y, x2, y2):
        a, b = (QPoint(round(u * k), round(w * k)) for u, w in ((x, y), (x2, y2)))
        QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=a)
        QTest.mouseMove(c, b)
        QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=b)

    assert not dlg.ok.isEnabled()
    dlg.ajouter()
    assert "Entoure" in dlg.etat.text()
    tracer(296, 296, 364, 344)
    dlg.ajouter()
    assert "nom" in dlg.etat.text()
    dlg.nom.setEditText("Raton")
    dlg.ajouter()
    assert dlg.ok.isEnabled() and len(dlg.exemples) == 1
    dlg.quoi.setCurrentIndex(dlg.ZONE)
    tracer(100, 100, 700, 500)
    dlg.ajouter()
    assert dlg.zone[0] == pytest.approx(0.125, abs=0.01)
    dlg.arme.setCurrentIndex(dlg.arme.findData("2"))
    dlg.b_photo.click()
    dlg.grab()
    garde.sauver("Mon Jeu", dlg.reglage())
    r = garde.charger("Mon Jeu")
    assert (r.arme, r.zone, r.exemples[0].nom) == ("2", dlg.zone, "Raton")
    fenetre.jouer.fenetres.setCurrentIndex(1)
    fenetre.jouer.rafraichir()
    assert fenetre.jouer.joueur.findData("garde") >= 0
    dlg.retirer(dlg.exemples[0])
    assert not dlg.ok.isEnabled()


def test_temps_d_entrainement_restant(fenetre):
    page, e = fenetre.jouer, fenetre.jouer.moteur.etat
    e.mode, e.message = "apprentissage", ""
    for progres, reste, attendu in ((0.0, None, "Je démarre"), (0.2, 480, "Encore 8 min"), (0.95, 30, "Bientôt fini")):
        e.progres, e.reste = progres, reste
        page.tic()
        assert attendu in page.etat.text()
    e.mode = "repos"
