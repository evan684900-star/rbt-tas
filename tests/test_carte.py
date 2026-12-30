import time

import numpy as np
import pytest
from PIL import Image

from robot import carte, cerveau, moteur, sessions
from robot.carte import Carte, Guide
from robot.touches import NOMS
from test_moteur import attendre, jeu  # noqa: F401


@pytest.fixture(autouse=True)
def dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    monkeypatch.setattr(carte, "VOYAGE", 1)      # deux ou trois pièces suffisent ici


def salle(k, x=42):
    """Une pièce reconnaissable, avec un personnage à la position x."""
    im = np.random.default_rng(k).integers(0, 200, (14, 14), np.uint8).repeat(6, 0).repeat(6, 1)
    im[60:70, x - 3:x + 3] = 255
    return im


def partie(*etapes, n=30):
    """etapes : (pièce, touches pressées en y marchant)."""
    images, touches = [], []
    for piece, presses in etapes:
        for i in range(n):
            images.append(salle(piece, 42 + (i if "D" in presses else -i if "Q" in presses else 0)))
            touches.append([t in presses if t in "QDZS" else t in presses and i == n - 4 for t in NOMS])
    return np.stack(images), np.array(touches, np.uint8)


def ajouter(c, *etapes, humain=True, n=30):
    im, t = partie(*etapes, n=n)
    c.ajouter(im, t, NOMS, np.ones(len(im), int), np.full(len(im), humain))
    return c


def numero(c, k):
    return c.reconnaitre(salle(k))


def suivre(c, k):
    """Les pièces traversées en suivant la carte."""
    noms, chemin, ici = {numero(c, p): p for p in range(12)}, [k], numero(c, k)
    while (p := c.prochaine(ici)) and len(chemin) < 30:
        ici = p[0]
        chemin.append(noms[ici])
    return chemin


def test_suivre_le_joueur_sans_ses_detours():
    # Il part à droite, revient, tourne un moment, puis trouve la sortie.
    c = ajouter(Carte(), (0, "D"), (1, "Q"), (0, "D"), (1, "D"), (2, "Q"), (1, "Z"), (3, "D"), (4, "D"), (5, ""))
    assert len(c.vues) == 6
    assert suivre(c, 0) == [0, 1, 3, 4, 5]          # sans la pièce 2, un cul-de-sac
    assert suivre(c, 2) == [2, 1, 3, 4, 5]
    assert c.prochaine(numero(c, 1))[1]["gestes"] == ["Z"]


def test_au_bout_il_ne_repart_pas_en_arriere():
    c = ajouter(Carte(), (0, "D"), (1, "D"), (2, "Q"), (1, "Q"), (0, ""))      # il a fini là où il avait commencé
    for k in range(3):
        assert len(suivre(c, k)) <= 4
    assert c.prochaine(numero(c, 0)) is None


def test_revenir_sur_le_chemin():
    c = ajouter(Carte(), (0, "D"), (1, "D"), (2, ""))
    ajouter(c, (1, "S"), (7, "Q"), (8, "Z"), (1, "D"), humain=False)
    assert suivre(c, 7) == [7, 8, 1, 2]
    assert c.prochaine(numero(c, 7))[2] is False and c.prochaine(numero(c, 1))[2] is True
    assert suivre(c, 1) == [1, 2]            # ce que le robot a fait ne remplace pas le chemin du joueur


def test_ce_qui_ne_compte_pas():
    c = Carte()
    im, t = partie((0, "D"), (1, ""))
    im[14:17] = 255                          # un éclair d'un instant
    c.ajouter(im, t, NOMS, np.r_[np.ones(30, int), np.full(30, 2)], np.ones(60, bool))
    assert not c.sorties                     # le jeu était en pause entre les deux : pas un vrai passage
    c = ajouter(Carte(), (0, ""), (1, ""))
    assert not c.sorties                     # rien pressé : l'écran a changé tout seul
    assert Carte().reconnaitre(np.zeros((84, 84), np.uint8), None, True) is None
    c = ajouter(Carte(), (0, "DJ"), (1, ""))
    assert c.sorties[numero(c, 0)][numero(c, 1)]["frappes"] == ["J"]


def test_la_meme_piece_vue_autrement():
    grand = np.random.default_rng(3).integers(0, 200, (18, 18), np.uint8).repeat(6, 0).repeat(6, 1)
    c = Carte()
    a = c.reconnaitre(grand[:84, :84], None, True)
    assert c.reconnaitre(grand[6:90, 9:93]) == a
    assert c.reconnaitre(np.clip(grand[:84, :84] * 0.6 + 30, 0, 255).astype(np.uint8)) == a     # plus sombre
    assert c.reconnaitre(salle(9)) is None


def sauver(*etapes, humain=True):
    im, t = partie(*etapes)
    r = sessions.enregistrer("Jeu", "humain" if humain else "robot", im, t, np.arange(len(im)) / 15, np.ones(len(im), int), NOMS,
                             np.array([]), Image.new("RGB", (64, 48)), 15)
    time.sleep(1.05)
    return r


def test_garder_la_carte():
    sauver((0, "D"), (1, "Z"), (2, ""))
    a = Carte.du_jeu("Jeu")
    b = Carte.charger("Jeu")
    assert suivre(a, 0) == suivre(b, 0) == [0, 1, 2] and b.films.keys() == a.films.keys()
    assert all((a.films[k][1] == b.films[k][1]).all() and a.films[k][0] == b.films[k][0] for k in a.films)
    d = sauver((2, "D"), (3, ""))
    assert suivre(Carte.du_jeu("Jeu"), 0) == [0, 1, 2, 3]       # la suite d'une autre fois
    sessions.supprimer(d)
    assert len(Carte.du_jeu("Jeu").vues) == 3
    Carte._fichier("Jeu").write_bytes(b"abime")
    assert suivre(Carte.du_jeu("Jeu"), 0) == [0, 1, 2]


def test_le_guide_attend_essaie_puis_change():
    c = ajouter(Carte(), (0, "D"), (1, "Z"), (2, ""))
    g = Guide(c)
    r = [g.appliquer({"Q", "J"}, salle(0), k / 15) for k in range(600)]
    assert r[0] == {"Q", "J"} and r[20] == {"Q", "J"}           # d'abord, il laisse jouer
    premier = next(k for k, x in enumerate(r) if x != {"Q", "J"})
    assert 3 * 15 <= premier <= 5 * 15 and "D" in r[premier] and "J" in r[premier] and "Q" not in r[premier]
    assert g.ecartees[numero(c, 0), numero(c, 1)][0] == carte.ESSAIS and r[-1] == {"Q", "J"}     # il n'insiste pas pour toujours
    for k in range(60):
        x = g.appliquer({"Q"}, salle(0), 200 + k / 15)
    assert "D" in x                                             # plus tard, il retente
    for k in range(10):
        g.appliquer(set(), salle(1), 204 + k / 15)
    assert g.ici == numero(c, 1) and g.passages == 1


def test_des_objets_sur_un_fond_uni_ne_sont_pas_des_endroits():
    images = np.zeros((600, 84, 84), np.uint8)
    for i in range(600):
        x, y = 8 + (i // 40 * 23) % 66, i * 2 % 76
        images[i, y:y + 6, x:x + 6] = 255       # une balle qui tombe
        images[i, 76:80, i % 70:i % 70 + 14] = 200
    c = Carte()
    c.ajouter(images, np.ones((600, len(NOMS)), np.uint8), NOMS, np.ones(600, int), np.ones(600, bool))
    assert not len(c.vues) and not Guide(c).actif


def test_une_arene_n_est_pas_un_voyage(monkeypatch):
    monkeypatch.setattr(carte, "VOYAGE", 4)
    arene = ajouter(Carte(), *[(k % 3, "DQ"[k % 2]) for k in range(12)])
    assert not Guide(arene).actif
    trajet = ajouter(Carte(), (0, "D"), (1, "Q"), (0, "D"), (1, "D"), (2, "Z"), (3, "D"), (4, ""))
    assert trajet.voyage() == 4 and Guide(trajet).actif


def test_sans_carte_il_ne_touche_a_rien():
    im = np.stack([salle(0)] * 300)
    c = Carte()
    c.ajouter(im, np.ones((300, len(NOMS)), np.uint8), NOMS, np.ones(300, int), np.ones(300, bool))
    g = Guide(c)            # un jeu à un seul écran, comme attraper des balles
    assert not g.actif and all(g.appliquer({"Q"}, salle(0), k / 15) == {"Q"} for k in range(200))


def test_dans_une_vraie_partie(jeu, monkeypatch):  # noqa: F811
    m, s = jeu
    sauver((0, "D"), (1, "Z"), (2, ""), (2, ""), (2, ""), (2, ""), (2, ""), (2, ""), (2, ""), (2, ""), (2, ""), (2, ""))
    net = cerveau.reseau(1)
    net[-1].weight.data.zero_()
    net[-1].bias.data[:] = 3.0
    cerveau.Cerveau(["Q"], net, np.full(1, 0.5, np.float32)).sauver("Jeu")
    vu = {"k": 0}
    monkeypatch.setattr(moteur.Capteur, "reduire", staticmethod(lambda image: salle(vu["k"])))
    m.jouer(1, "Jeu")
    attendre(lambda: ("D", True) in s.envois)
    vu["k"] = 1
    attendre(lambda: ("Z", True) in s.envois)
    vu["k"] = 2
    time.sleep(1)
    m.arreter(attendre=True)
    assert "J'ai suivi ton chemin 2 fois" in m.etat.message and not s.tenues()
