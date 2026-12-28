import pytest

from robot import consignes, infos, interface, sessions
from robot.consignes import Consignes, Regle, comprendre
from test_interface import fenetre  # noqa: F401
from test_moteur import attendre, jeu  # noqa: F401

ZONES = [infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1)), infos.Zone("Munitions", "info", "nombre", (0, 0, 1, 1))]


@pytest.mark.parametrize("ligne, attendu", [
    ("N'appuie jamais sur E", Regle("interdire", "E")),
    ("n'utilise pas la touche « e », parce que ça ouvre le stockage", Regle("interdire", "E")),
    ("ne saute jamais", Regle("interdire", "ESPACE")),
    ("jamais de clic droit !", Regle("interdire", "CLIC_D")),
    ("n’appuie pas sur E plus d'une fois toutes les 10 secondes", Regle("espacer", "E", 10)),
    ("pas plus d'un E toutes les 2 minutes", Regle("espacer", "E", 120)),
    ("appuie sur R toutes les 30 secondes", Regle("repeter", "R", 30)),
    ("Si ma vie passe sous 30%, recule", Regle("si", info="Ma vie", signe="<", seuil=30, action="reculer", barre=True)),
    ("quand munitions = 0, appuie sur R", Regle("si", "R", info="Munitions", signe="=", seuil=0, action="touche")),
    ("si mes munitions dépassent 50 alors arrête-toi", Regle("si", info="Munitions", signe=">", seuil=50, action="arreter")),
])
def test_comprendre(ligne, attendu):
    assert comprendre(ligne, ZONES) == attendu and str(attendu)


@pytest.mark.parametrize("ligne, indice", [
    ("il y a des ratons la nuit", "pas compris"), ("sois plus malin", "pas compris"), ("si le mana passe sous 3, recule", "Je connais : Ma vie"),
    ("si ma vie est basse, recule", "nombre"), ("appuie sur E", "Précise"), ("si ma vie passe sous 30, n'appuie pas sur E", "interdire"),
])
def test_dire_quand_on_ne_comprend_pas(ligne, indice):
    assert indice in comprendre(ligne, ZONES)


def jouer(textes, touches, lues=None, images=60):
    c = Consignes([comprendre(t, ZONES) for t in textes])
    return c, [c.appliquer(touches, lues or {}, 100 + k / 15) for k in range(images)]


def test_interdire_espacer_repeter():
    assert all(t == {"D"} for t in jouer(["jamais E"], {"E", "D"})[1])
    c = Consignes([comprendre("pas plus d'un E toutes les 2 secondes")])  # le robot matraque E, une image sur deux
    appuis = [c.appliquer({"E"} if k % 2 else set(), {}, k / 15) for k in range(90)]
    assert sum("E" in a for a in appuis) == 3
    appuis = ["R" in t for t in jouer(["appuie sur R toutes les 1 secondes"], set(), images=45)[1]]
    assert sum(b and not a for a, b in zip([False] + appuis, appuis)) == 2 and not appuis[0]
    assert not any("R" in t for t in jouer(["appuie sur R toutes les 1 secondes", "jamais R"], set())[1])


def test_conditions():
    assert jouer(["si ma vie passe sous 30, recule"], {"D"}, {"Ma vie": 0.8})[1][-1] == {"D"}
    assert all(t == {"Q"} for t in jouer(["si ma vie passe sous 30, recule"], {"D"}, {"Ma vie": 0.2})[1])
    assert jouer(["si ma vie passe sous 30, recule"], {"D"}, {"Ma vie": None})[1][-1] == {"D"}
    c, t = jouer(["si munitions = 0, appuie sur R", "si munitions est à 0, arrête-toi"], set(), {"Munitions": 0})
    assert t[0] == {"R"} and t[5] == set() and "Munitions" in c.arret


def test_le_robot_obeit(jeu):  # noqa: F811
    m, s = jeu
    consignes.sauver("Jeu", "n'utilise jamais la flèche droite\nappuie sur R toutes les 0,3 secondes")
    m.jouer_expert(1, "Jeu")
    attendre(lambda: ("R", True) in s.envois and ("R", False) in s.envois)
    assert "DROITE" not in {n for n, _ in s.envois}


def test_dialogue(fenetre):  # noqa: F811
    d = interface.DialogueConsignes(fenetre, "Jeu")
    d.texte.setPlainText("jamais E\nblabla")
    assert "✓ Je n'utiliserai jamais E." in d.compris.text() and "✗ « blabla »" in d.compris.text()
    d.accept()
    assert consignes.charger("Jeu") == "jamais E\nblabla" and sessions.dossier_jeu("Jeu").exists()
