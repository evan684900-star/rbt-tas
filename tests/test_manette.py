import time

import numpy as np
import pytest

from robot import cerveau, interface, manette, sessions
from robot.touches import NOMS
from test_interface import fenetre, partie  # noqa: F401
from test_moteur import attendre, jeu  # noqa: F401


class FauxPad:
    etat = None

    def __init__(self):
        self.prise = 0 if FauxPad.etat is not None else None

    def tenues(self):
        return None if FauxPad.etat is None else manette.commandes(*FauxPad.etat)


@pytest.fixture
def pad(monkeypatch):
    monkeypatch.setattr(manette, "Manette", FauxPad)
    FauxPad.etat = (0, 0, 0, 0, 0)
    yield FauxPad
    FauxPad.etat = None


def test_lire_l_etat():
    assert manette.commandes(0x1000 | 0x8, 0, 255, -30000, 5000) == {"A", "DROITE", "RT", "STICK_GAUCHE", "STICK_FOND"}
    assert manette.commandes(0, 20, 20, 6000, -6000) == set()  # stick au repos, un peu décentré
    m = manette.Manette()  # la vraie bibliothèque sur Windows, sans manette
    assert m.tenues() is None and m.tenues() is None


def test_netherion_est_deja_regle(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    t = manette.charger("netherion")  # même sans l'accent
    assert manette.traduire(manette.commandes(0x4000, 0, 0, 32767, 0), t) == {"DROITE", "MAJ", "J"}
    assert manette.traduire(manette.commandes(0, 0, 0, 20000, 0), t) == {"DROITE"}  # il marche
    assert all(v is None or v in NOMS for v in t.values()) and set(t) == set(manette.COMMANDES)
    manette.sauver("netherion", {**t, "X": "K"})
    assert manette.charger("netherion")["X"] == "K"
    assert manette.charger("Autre jeu")["X"] == "E"


def test_debranchee_puis_rebranchee(monkeypatch):
    m = manette.Manette()
    m._lire = lambda k: (0x1000, 0, 0, 0, 0) if k == 2 else None
    m.prochaine = 0
    assert m.tenues() == {"A"} and m.prise == 2
    m._lire = lambda k: None
    assert m.tenues() is None and m.prise is None


def test_une_partie_a_la_manette_devient_des_touches(jeu, pad):  # noqa: F811
    m, s = jeu
    manette.sauver("Jeu", {**manette.charger("Jeu"), "A": "E"})
    m.observer(1, "Jeu")
    pad.etat = (0x1000, 0, 255, 32767, 0)
    attendre(lambda: m.etat.touches == {"E", "D", "CLIC_G"})
    s.clavier = {"MAJ"}  # clavier et manette ensemble
    attendre(lambda: m.etat.touches == {"E", "D", "CLIC_G", "MAJ"})
    attendre(lambda: m.etat.duree > 2.5)
    s.f8 = True
    attendre(lambda: not m.occupe)
    assert m.etat.message == "Session enregistrée." and not s.envois
    assert {t["nom"] for t in sessions.lister("Jeu")[0]["touches"] if t["appuis"]} >= {"E", "D", "CLIC_G"}


def test_prevenir_quand_rien_n_est_vu(jeu, pad):  # noqa: F811
    m, s = jeu
    pad.etat = None
    m.observer(1, "Jeu")
    attendre(lambda: m.etat.duree > 2.5)
    s.f8 = True
    attendre(lambda: not m.occupe)
    assert "Ma manette" in m.etat.message


def test_une_session_sans_touche_n_apprend_rien(fenetre):  # noqa: F811
    partie("humain", None)
    with pytest.raises(cerveau.DonneesInsuffisantes, match="manette"):
        cerveau.charger_exemples("Mon Jeu")
    for _ in range(2):
        time.sleep(1.1)  # le nom d'une session est sa date, à la seconde près
        partie("humain", "A")
    ex = cerveau.charger_exemples("Mon Jeu")
    assert len(ex.images) == 600 and np.any(ex.touches)  # les 300 images sans touche ne sont pas là


def test_dialogue(fenetre, pad):  # noqa: F811
    d = interface.DialogueManette(fenetre, "Mon Jeu")
    pad.etat = (0x4000, 0, 0, 0, 0)
    d.regarder()
    assert "X" in d.vue.text() and d.noms["X"].font().bold() and not d.noms["Y"].font().bold()
    d.choix["X"].setCurrentIndex(d.choix["X"].findData("F"))
    d.choix["Y"].setCurrentIndex(0)
    d.accept()
    lu = manette.charger("Mon Jeu")
    assert lu["X"] == "F" and lu["Y"] is None and lu["A"] == "ESPACE"
