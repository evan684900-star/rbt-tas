import json
import time

import numpy as np
import pytest
from PIL import Image

from robot import cerveau, consignes, interface, moteur, questions, raisons, sessions, souvenirs
from robot.questions import Carnet, Question
from robot.touches import NOMS
from test_ecrit import decors, ecran
from test_interface import fenetre  # noqa: F401
from test_moteur import attendre, jeu  # noqa: F401

PHOTO = Image.new("RGB", (1280, 720), (30, 60, 90))
LIEUX = [decors(k, 1)[0] for k in range(20, 40)]


@pytest.fixture(autouse=True)
def dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)


def montrer(n=600, touche="D", images=None, auteur="humain", **k):
    t = np.zeros((n, len(NOMS)), np.uint8)
    t[::10, NOMS.index(touche)] = 1
    return sessions.enregistrer("Jeu", auteur, decors(1, n) if images is None else images, t, np.arange(n) / 15, np.ones(n, int), NOMS,
                                np.array([]), PHOTO, 15, **k)


def note(*quoi):
    c = Carnet()
    for lieu, genre, combien, *touche in quoi:
        c.noter(genre, PHOTO, LIEUX[lieu], combien, *touche)
    return c


def test_ne_demander_que_ce_qui_compte():
    c = note((0, "inconnu", 1.0), (1, "bloque", 1), (2, "inconnu", 9.0), (3, "bloque", 3), (4, "boucle", 1, "E"))
    c.noter("inconnu", PHOTO, np.zeros((84, 84), np.uint8), 60)      # un écran noir n'est pas un endroit
    assert questions.preparer("Jeu", c) == 3
    a, b, d = questions.ouvertes("Jeu")
    assert (a.genre, b.genre, d.genre) == ("bloque", "inconnu", "boucle")
    assert "coincé 3 fois" in a.texte and "9 s" in b.texte and "insisté sur E" in d.texte
    assert questions.capture("Jeu", a).size == (960, 540)
    assert questions.preparer("Jeu", note((2, "inconnu", 30.0))) == 3        # le même endroit : pas de question en double


def test_jamais_un_interrogatoire():
    assert questions.preparer("Jeu", note(*[(k, "inconnu", 5.0 + k) for k in range(20)])) == questions.MAXI_ENDROITS
    for _ in range(3):
        questions.preparer("Jeu", note(*[(k, "inconnu", 5.0 + k) for k in range(20)]))
    assert len(questions.ouvertes("Jeu")) == questions.MAXI and len({q.id for q in questions.charger("Jeu")}) == len(questions.charger("Jeu"))


def joue(images, touches=(), depart=0.0):
    c = questions.completer("Jeu", consignes.Consignes.du_jeu("Jeu"))
    return c, [(c.appliquer(set(touches), {}, depart + k / 15, None, i), c.vise) for k, i in enumerate(images)]


@pytest.mark.parametrize("dit, attendu", [("appuie sur E", {"E"}), ("E", {"E"}), ("saute deux fois", {"ESPACE"}), ("tu dois appuyer sur entrée", {"ENTREE"}),
                                          ("va à gauche", {"Q"}), ("attends", set()), ("ne touche à rien", set()), ("n'appuie pas sur D", set())])
def test_repondre_avec_des_mots(dit, attendu):
    questions.preparer("Jeu", note((0, "inconnu", 9.0)))
    ok, message = questions.repondre("Jeu", questions.ouvertes("Jeu")[0], dit)
    assert ok and "quand je revois cet endroit" in message.lower() and not questions.ouvertes("Jeu")
    _, t = joue([LIEUX[0]] * 10, {"D"})
    assert attendu <= t[0][0] and (attendu or not t[0][0])
    assert all(x == {"D"} for x, _ in joue([LIEUX[1]] * 10, {"D"})[1])      # ailleurs, il joue comme d'habitude
    assert all(x == {"D"} for x, _ in joue([np.zeros((84, 84), np.uint8)] * 5, {"D"})[1])


def test_repondre_de_travers():
    questions.preparer("Jeu", note((0, "inconnu", 9.0)))
    q = questions.ouvertes("Jeu")[0]
    for dit in ("", "débrouille-toi", "bats le boss", "appuie sur échap", "si ma vie est basse, saute"):
        ok, message = questions.repondre("Jeu", q, dit)
        assert not ok and message, dit
    assert questions.ouvertes("Jeu") == [q]


def test_montrer_ou_cliquer():
    questions.preparer("Jeu", note((0, "inconnu", 9.0)))
    assert questions.repondre("Jeu", questions.ouvertes("Jeu")[0], "", (0.25, 0.75))[0]
    c, t = joue([LIEUX[0]] * 40, {"D", "CLIC_G"})
    assert t[0] == ({"D"}, (0.25, 0.75))        # le curseur d'abord
    clics = [("CLIC_G" in x) for x, v in t if v]
    assert 4 <= sum(clics) <= 10 and not clics[0] and all(v in (None, (0.25, 0.75)) for _, v in t)


def test_aller_quelque_part_ne_demande_pas_le_pixel_pres():
    large = np.repeat(np.repeat(np.random.default_rng(5).integers(0, 255, (16, 16), np.uint8), 6, 0), 6, 1)
    vue, decalee = large[:84, :84].copy(), large[4:88, 5:89].copy()
    for dit, ailleurs in (("va à droite en sautant", {"D", "ESPACE"}), ("appuie sur E", {"Q"})):
        questions.sauver("Jeu", [])
        c = Carnet()
        c.noter("inconnu", PHOTO, vue, 9.0)
        questions.preparer("Jeu", c)
        assert questions.repondre("Jeu", questions.ouvertes("Jeu")[0], dit)[0]
        assert joue([decalee] * 3, {"Q"})[1][0][0] == ailleurs
        assert joue([LIEUX[2]] * 3, {"Q"})[1][0][0] == {"Q"}


@pytest.mark.parametrize("dit, attendu", [("va à gauche puis appuie sur E", 2), ("saute et attaque", 2), ("clique sur \"Jouer et sauver\"", 1),
                                          ("appuie sur E trois fois puis va à gauche", 2), ("cours à droite", 1)])
def test_reponses_en_plusieurs_morceaux(dit, attendu):
    assert len(consignes.dans_un_lieu(dit, "k", {"attaque": "J"})) == attendu


def test_perdu_devant_un_autre_onglet_il_se_sert_de_la_reponse():
    """Même menu, autre onglet : il clique sur la croix montrée, seulement s'il est perdu et si la croix est là."""
    from robot import souvenirs
    alea = np.random.default_rng(3)
    cadre = np.kron(alea.integers(0, 255, (14, 14), np.uint8), np.ones((60, 60), np.uint8))
    autre = cadre.copy()
    autre[300:540, 120:600] = np.kron(alea.integers(0, 255, (4, 8), np.uint8), np.ones((60, 60), np.uint8))
    croix = np.eye(40, dtype=np.uint8) * 255 | np.eye(40, dtype=np.uint8)[::-1] * 255
    for a in (cadre, autre):
        a[20:60, 780:820] = croix
    sans = autre.copy()
    sans[0:120, 720:840] = np.arange(120, dtype=np.uint8)
    petit = lambda a: np.asarray(Image.fromarray(a).resize((84, 84)))
    ecart = 1 - souvenirs.forme(petit(cadre)) @ souvenirs.forme(petit(autre))
    assert souvenirs.PAREIL < ecart < consignes._VOISIN
    c = Carnet()
    c.noter("inconnu", Image.fromarray(cadre).convert("RGB"), petit(cadre), 9.0)
    questions.preparer("Jeu", c)
    assert questions.repondre("Jeu", questions.ouvertes("Jeu")[0], "", (800 / 840, 40 / 840))[0]

    def clique(ecran, perdu):
        r = questions.completer("Jeu", consignes.Consignes([]))
        r.perdu, r.photo = perdu, Image.fromarray(ecran)
        return any("CLIC_G" in r.appliquer(set(), {}, 10 + i / 15, None, petit(ecran)) for i in range(15))
    assert clique(cadre, False) and clique(autre, True)
    assert not clique(autre, False) and not clique(sans, True)


def test_une_reponse_qui_ne_marche_pas():
    questions.preparer("Jeu", note((0, "bloque", 2)))
    questions.repondre("Jeu", questions.ouvertes("Jeu")[0], "saute")
    assert questions.preparer("Jeu", note((0, "bloque", 1))) == 0
    assert questions.preparer("Jeu", note((0, "bloque", 3))) == 1
    q = questions.ouvertes("Jeu")[0]
    assert "« saute » ici, mais ça ne me débloque pas" in q.texte
    assert questions.repondre("Jeu", q, "recule")[0] and len(questions.charger("Jeu")) == 1
    for etat in (questions.MONTRER, questions.NORMAL):       # il n'insiste pas
        questions.classer("Jeu", q, etat)
        assert questions.preparer("Jeu", note((0, "bloque", 9))) == 0
        assert len(questions.ecrans_connus("Jeu")) == (etat == questions.NORMAL)


def test_la_meme_piece_vue_d_un_peu_plus_loin():
    large = np.repeat(np.repeat(np.random.default_rng(5).integers(0, 255, (16, 16), np.uint8), 6, 0), 6, 1)
    a, b, autre = large[:84, :84], large[4:88, 5:89], LIEUX[3]
    c = Carnet()
    for i, n in ((a, 6.0), (b, 5.0), (autre, 4.0)):
        c.noter("inconnu", PHOTO, i.copy(), n)
    assert len(c.notes) == 3 and questions.preparer("Jeu", c) == 2
    assert "11 s" in questions.ouvertes("Jeu")[0].texte
    c = Carnet()
    c.noter("inconnu", PHOTO, large[2:86, 1:85].copy(), 30)
    assert questions.preparer("Jeu", c) == 2


def test_attendre_devant_un_ecran_qui_ne_passe_jamais():
    questions.preparer("Jeu", note((0, "inconnu", 9.0)))
    questions.repondre("Jeu", questions.ouvertes("Jeu")[0], "attends")
    c, t = joue([LIEUX[0]] * 400, {"D"})
    assert not t[200][0] and t[-1][0] == {"D"}      # au bout de 20 s, il reprend la main
    for k in range(100):
        c.appliquer({"D"}, {}, 27 + k / 15, None, LIEUX[1])
    assert not c.appliquer({"D"}, {}, 34, None, LIEUX[0])       # il y revient plus tard : la réponse compte de nouveau


def test_les_coups():
    vie = np.full(600, 0.9, np.float32)
    for k in range(4):
        vie[100 * (k + 1):] -= 0.15
    d = montrer(auteur="robot", vie=vie)
    assert questions.preparer("Jeu", Carnet(), d) == 1
    q = questions.ouvertes("Jeu")[0]
    assert q.genre == "coup" and "4 coups" in q.texte
    zones = [consignes.infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1))]
    assert not questions.repondre("Jeu", q, "", None, zones)[0] and not questions.repondre("Jeu", q, "fais un truc", None, zones)[0]
    assert questions.repondre("Jeu", q, "recule", None, zones)[0]
    assert consignes.charger("Jeu") == "quand je prends un coup, recule"
    assert questions.preparer("Jeu", Carnet(), d) == 0
    questions.oublier("Jeu", questions.charger("Jeu")[0])
    assert consignes.charger("Jeu") == "" and questions.preparer("Jeu", Carnet(), d) == 1
    consignes.sauver("Jeu", "si je suis touché, saute")      # il l'a déjà dit lui-même
    questions.sauver("Jeu", [])
    assert questions.preparer("Jeu", Carnet(), d) == 0


def test_montrer_ou_il_prend_des_coups():
    images = np.stack([LIEUX[0]] * 300 + [LIEUX[1]] * 150 + [LIEUX[2]] * 150)
    vie = np.full(600, 1.0, np.float32)
    for k in (60, 130, 200, 380, 520):
        vie[k:] -= 0.12
    vues = [(k, Image.new("RGB", (400, 225), (k % 250, 0, 0))) for k in (60, 130, 200, 380, 520)]
    assert questions.preparer("Jeu", Carnet(), montrer(auteur="robot", vie=vie, images=images, vues=vues)) == 1
    q = questions.ouvertes("Jeu")[0]
    assert "5 coups dans cette partie, dont 3 ici" in q.texte and questions.capture("Jeu", q).size == (400, 225)


def test_a_quoi_sert_cette_touche():
    montrer(touche="K")
    time.sleep(1.1)         # une session par seconde au plus : sa date est son nom
    montrer(touche="D")
    assert questions.preparer("Jeu", Carnet()) == 1         # pas la marche
    q = questions.ouvertes("Jeu")[0]
    assert "pressé K 60 fois" in q.texte
    for dit in ("", "=", "c'est pour recharger mon arme quand elle est vide", "J"):
        assert not questions.repondre("Jeu", q, dit)[0], dit
    assert questions.repondre("Jeu", q, "recharger")[0]
    assert consignes.charger("Jeu") == "recharger = K"
    questions.preparer("Jeu", note((0, "inconnu", 9.0)))
    assert questions.repondre("Jeu", questions.ouvertes("Jeu")[0], "recharge")[0]    # le mot sert tout de suite
    assert joue([LIEUX[0]])[1][0][0] == {"K"}


def test_confirmer_une_raison():
    r = [raisons.Raison("E", "info", "Ma vie", "<", 0.4, True, 11, 11), raisons.Raison("R", "info", "Munitions", "<", 1, False, 7, 8)]
    raisons.sauver("Jeu", r, {})
    assert questions.preparer("Jeu", Carnet()) == 1         # une seule à la fois
    q = questions.ouvertes("Jeu")[0]
    assert "sous 40\u00a0%" in q.texte and q.texte.endswith("C'est bien pour ça ?")
    questions.trancher("Jeu", q, False)
    assert [x.refusee for x in raisons.charger("Jeu")[0]] == [True, False]
    assert questions.preparer("Jeu", Carnet()) == 1 and "Munitions" in questions.ouvertes("Jeu")[0].texte
    questions.trancher("Jeu", questions.ouvertes("Jeu")[0], True)
    assert questions.preparer("Jeu", Carnet()) == 0
    questions.oublier("Jeu", questions.charger("Jeu")[0])
    assert not raisons.charger("Jeu")[0][0].refusee


def test_fichiers_abimes():
    questions.preparer("Jeu", note((0, "inconnu", 9.0), (1, "inconnu", 9.0)))
    a, b = questions.ouvertes("Jeu")
    d = sessions.dossier_jeu("Jeu") / "questions"
    for q in (a, b):
        questions.repondre("Jeu", q, "saute")
    (d / f"{a.id}.png").write_bytes(b"abime")
    (d / a.image).unlink()
    assert questions.capture("Jeu", a) is None and len(questions.completer("Jeu", consignes.Consignes([])).lieux) == 1
    questions.oublier("Jeu", b)
    assert sorted(f.name for f in d.glob("*.*g")) == [f"{a.id}.png"]      # les images oubliées disparaissent
    (d / "questions.json").write_text("{", encoding="utf8")
    assert questions.charger("Jeu") == [] and questions.preparer("Jeu", note((3, "inconnu", 9.0))) == 1


def test_il_joue_demande_puis_sait(jeu, monkeypatch):  # noqa: F811
    """Le tour complet : perdu, il demande ; la réponse donnée, il sait quoi faire au même endroit."""
    m, s = jeu
    montrer()
    net = cerveau.reseau(1)
    net[-1].weight.data.zero_()
    net[-1].bias.data[:] = 3.0
    cerveau.Cerveau(["D"], net, np.full(1, 0.5, np.float32)).sauver("Jeu")
    vu = {"image": LIEUX[0]}
    monkeypatch.setattr(moteur.Capteur, "reduire", staticmethod(lambda image: vu["image"]))
    m.jouer(1, "Jeu")
    attendre(lambda: "jamais montré ça" in m.etat.pense)
    time.sleep(3.5)
    m.arreter(attendre=True)
    assert m.etat.questions == 1 and "J'ai 1 question pour toi !" in m.etat.message
    assert questions.repondre("Jeu", questions.ouvertes("Jeu")[0], "appuie sur J")[0]

    s.envois.clear()
    m.jouer(1, "Jeu")
    attendre(lambda: ("J", True) in s.envois)
    time.sleep(2.5)
    assert m.etat.perdu == 0 and "jamais montré ça" not in m.etat.pense
    m.arreter(attendre=True)
    assert m.etat.questions == 0 and "question" not in m.etat.message and not s.tenues()


def test_la_fenetre_des_questions(fenetre):  # noqa: F811
    c = note((0, "inconnu", 20.0), (1, "bloque", 3), (2, "boucle", 1, "E"))
    c.notes[0]["image"] = ecran((100, 80, "Appuie sur F pour ouvrir"))
    montrer(touche="K")
    raisons.sauver("Jeu", [raisons.Raison("E", "info", "Ma vie", "<", 0.4, True, 11, 11)], {})
    assert questions.preparer("Jeu", c) == 5
    fenetre.jouer.jeu.setCurrentText("Jeu")
    fenetre.jouer.rafraichir()
    assert fenetre.jouer.b_questions.text() == "Répondre à ses questions (5)"
    d = fenetre.jouer.voir_questions()
    assert d.reponse.text() == "appuie sur F"       # le jeu donnait la réponse
    d.repondre()
    assert d.q.genre == "bloque" and "j'appuie sur F" in d.dit.text()
    d.reponse.setText("vole")
    d.repondre()
    assert d.q.genre == "bloque" and d.dit.property("erreur")        # pas compris : il reste sur la question
    d.reponse.setText("")
    d.image.point = (0.5, 0.5)
    d._pointe()
    d.repondre()
    assert d.q.genre == "boucle" and "là où tu m'as montré" in d.dit.text()
    d._classer(questions.NORMAL)
    assert d.q.genre == "raison"
    d._trancher(True)
    assert d.q.genre == "touche"
    d._plus_tard()
    assert d.q is None and len(questions.ouvertes("Jeu")) == 1
    premiere = [q for q in questions.charger("Jeu") if q.etat != questions.OUVERTE][0]
    d._oublier(premiere)
    d.accept()
    assert fenetre.jouer.b_questions.text() == "Répondre à ses questions (1)"
    assert premiere.id not in {q.id for q in questions.charger("Jeu")}


def test_la_fenetre_s_ouvre_toute_seule(fenetre, monkeypatch):  # noqa: F811
    ouvertes = []
    monkeypatch.setattr(fenetre.jouer, "voir_questions", lambda: ouvertes.append(1))
    fenetre.moteur.etat.fini += 1
    fenetre.tic()
    assert not ouvertes
    fenetre.moteur.etat.fini, fenetre.moteur.etat.questions = fenetre.moteur.etat.fini + 1, 2
    fenetre.tic()
    fenetre.tic()
    assert ouvertes == [1]
