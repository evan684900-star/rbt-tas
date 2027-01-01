import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtWidgets import QApplication

from robot import cerveau, consignes, ecrit, infos, interface, moteur, sessions, souvenirs
from robot.consignes import Consignes, comprendre
from robot.ecrit import Ligne
from robot.touches import NOMS
from test_interface import fenetre  # noqa: F401
from test_moteur import attendre, jeu  # noqa: F401


def lignes(*textes):
    return [Ligne(t, (0.1, 0.1 * k, 0.5, 0.1 * k + 0.05)) for k, t in enumerate(textes)]


def ecran(*textes, taille=(1280, 720), corps=34):
    im = Image.new("RGB", taille, (28, 34, 48))
    d = ImageDraw.Draw(im)
    for x, y, t in textes:
        d.text((x, y), t, fill=(235, 235, 240), font=ImageFont.load_default(corps))
    return im


def test_lire_un_ecran():
    vu = ecrit.lire(ecran((100, 80, "Game Over"), (700, 500, "Continuer"), (100, 600, "Appuie sur E pour parler")))
    assert [x.texte for x in vu] == ["Game Over", "Continuer", "Appuie sur E pour parler"]
    x, y = ecrit.trouver("continuer", vu).centre
    assert 700 < x * 1280 < 860 and 500 < y * 720 < 545
    assert ecrit.touche_demandee(vu) == "E" and ecrit.trouver("Victoire", vu) is None
    assert ecrit.lire(Image.new("RGB", (640, 480), (40, 60, 40))) == []


@pytest.mark.parametrize("cherche, trouve", [
    ("Game over", True), ("les ruines englouties", True), ("ruines", True), ("mort", True), ("passer l’entraînement", True), ("niveau 10", True),
    ("niveau 1", False), ("niveau", True), ("mor", False), ("ouvert", False), ("victoire", False), ("OK", False), ("", False)])
def test_trouver_malgre_les_erreurs_de_lecture(cherche, trouve):
    vu = lignes("Garne Over", "Les Ruines", "Énglouties", "Niveau 10", "immortel", "Vous êtes MORT", "Passerl'entrainement", "Lieu découvert")
    assert bool(ecrit.trouver(cherche, vu)) == trouve


@pytest.mark.parametrize("texte, touche", [
    ("Appuie sur E pour parler", "E"), ("Press [SPACE] to jump", "ESPACE"), ("Press any key", "ESPACE"), ("Appuie sur une touche", "ESPACE"),
    ("Maintenez Maj pour courir", "MAJ"), ("Garde Maj appuyé pour courir", "MAJ"), ("Appuyez sur Entrée", "ENTREE"), ("Press A to jump", "A"),
    ("N'appuie pas sur E", None), ("Don't press E", None), ("Appuie sur l'interrupteur", None), ("Press Start", None),
    ("Presse à outils", None), ("Appuyez sur le bouton rouge", None), ("Bienvenue", None)])
def test_touche_demandee(texte, touche):
    assert ecrit.touche_demandee(lignes(texte)) == touche


def test_touches_du_menu():
    menu = [Ligne(t, (x, y, x + 0.1, y + 0.04)) for y, cases in (
        (0.1, ["Commandes", "E"]), (0.2, ["Aller à gauche", "A", "←"]), (0.3, ["Sauter", "Espace"]), (0.4, ["Tirer, viser", "Clic gauche"]), (0.5, ["Retour"]))
            for x, t in zip((0.1, 0.4, 0.6), cases)]
    assert ecrit.touches_du_menu(menu) == [("aller a gauche", "A"), ("sauter", "ESPACE"), ("tirer", "CLIC_G")]


class FauxYeux:
    def __init__(self):
        self.lignes, self.t, self.la = [], None, True

    def lire(self, t, *textes):
        self.lignes, self.t = lignes(*textes), t

    def encore_la(self, ligne):
        return self.la


def test_agir_sur_un_texte():
    y = FauxYeux()
    c = Consignes([r for _, r in consignes.lire('quand tu vois "Game Over", appuie sur Entrée\nquand tu vois "Danger", va à gauche\n'
                                                'quand tu vois "Rejouer", clique dessus\nfais ce que le jeu te dit')])
    assert c.appliquer({"D"}, {}, 0.0, y) == {"D"}                      # rien n'est encore lu
    y.lire(1.0, "GAME OVER")
    assert "ENTREE" in c.appliquer(set(), {}, 1.1, y) and "Game Over" in c.dit
    assert not any("ENTREE" in c.appliquer(set(), {}, t, y) for t in (1.5, 3.0, 5.0))    # même lecture : pas deux appuis
    y.lire(5.5, "GAME OVER")
    assert "ENTREE" in c.appliquer(set(), {}, 6.0, y)
    assert c.appliquer({"D"}, {}, 20.0, y) == {"D"}                     # lecture trop vieille
    y.lire(21.0, "Zone de danger")
    assert c.appliquer({"D"}, {}, 21.1, y) == {"Q"}
    y.la = False                                                        # le message vient de partir
    assert c.appliquer({"D"}, {}, 21.2, y) == {"D"}
    y.la = True
    y.lire(30.0, "Score", "Rejouer")
    gestes = [(c.appliquer({"CLIC_G"}, {}, 30 + k / 15, y), c.vise) for k in range(12)]
    assert gestes[0] == (set(), y.lignes[1].centre) and sum("CLIC_G" in t for t, v in gestes if v) in (3, 4)
    y.lire(40.0, "Appuie sur F")
    assert "F" in c.appliquer(set(), {}, 40.1, y)


def test_texte_parti():
    y, c = FauxYeux(), Consignes([comprendre('quand "Pause" disparaît, saute')])
    y.lire(0.0, "Pause")
    assert not c.appliquer(set(), {}, 0.1, y)
    y.lire(1.0)
    assert not c.appliquer(set(), {}, 1.1, y)       # une lecture peut rater le texte
    y.lire(3.0)
    assert c.appliquer(set(), {}, 3.1, y) == {"ESPACE"}


VIE = infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1))
MUN = infos.Zone("Munitions", "info", "nombre", (0, 0, 1, 1))


def joue(phrase, etapes, touches=()):
    """Touches renvoyées à chaque image pour une suite de (vie, munitions)."""
    c = Consignes([r for _, r in consignes.lire(phrase, [VIE, MUN], consignes.actions("netherion"))])
    assert c.regles, phrase
    return [c.appliquer(set(touches), {"Ma vie": v, "Munitions": m}, k / 15) for k, (v, m) in enumerate(etapes)]


def test_deux_conditions():
    et = joue("si ma vie passe sous 30 et munitions = 0, appuie sur R", [(0.2, 5), (0.9, 0), (None, 0), (0.2, 0)])
    assert [bool(t) for t in et] == [False, False, False, True]
    ou = joue("si ma vie passe sous 30 ou munitions = 0, appuie sur R", [(0.9, 5), (0.9, 0)])
    assert [bool(t) for t in ou] == [False, True]
    entre = joue("quand ma vie est entre 20 et 40, n'attaque pas", [(0.1, 5), (0.3, 5), (0.5, 5)], {"J"})
    assert [bool(t) for t in entre] == [True, False, True]


def test_compter_tenir_et_combiner():
    t = joue("quand je prends un coup, saute 3 fois", [(1.0, 1)] * 3 + [(0.8, 1)] * 27)
    assert sum("ESPACE" in b and "ESPACE" not in a for a, b in zip(t, t[1:])) == 3
    t = joue("quand je prends un coup, va à gauche pendant 2 secondes", [(1.0, 1)] * 3 + [(0.8, 1)] * 60, {"D"})
    assert 28 <= sum("Q" in x for x in t) <= 32 and t[-1] == {"D"}
    t = joue("maintiens F quand ma vie est basse", [(0.9, 1), (0.2, 1), (0.2, 1), (0.9, 1)])
    assert [("F" in x) for x in t] == [False, True, True, False]
    assert {"MAJ", "CLIC_G"} in joue("maj clic gauche toutes les 2 secondes", [(1.0, 1)] * 40)


def test_attendre_et_chronometrer():
    t = joue("quand je prends un coup, ne touche à rien\nattaque sans arrêt", [(1.0, 1)] * 10 + [(0.8, 1)] * 40, {"D"})
    assert "D" in t[5] and not any(t[11:24]) and any("J" in x for x in t[30:])
    t = joue("si ma vie est basse, attends 1 seconde puis appuie sur E", [(0.2, 1)] * 10 + [(0.9, 1)] + [(0.2, 1)] * 30, {"D"})
    assert next(k for k, x in enumerate(t) if "E" in x) in (26, 27)      # une seconde d'affilée, sans interruption
    t = joue("quand ma vie est basse, attends 2 secondes", [(0.9, 1)] * 5 + [(0.2, 1)] * 100 + [(0.9, 1)] * 5 + [(0.2, 1)] * 40, {"D"})
    assert 28 <= sum(not x for x in t[:105]) <= 32 and 28 <= sum(not x for x in t[105:]) <= 32      # une fois par alerte
    t = joue("va à gauche pendant 1 seconde toutes les 4 secondes", [(1.0, 1)] * 150, {"D"})
    assert t[10] == {"D"} and 28 <= sum(x == {"Q"} for x in t) <= 32


def test_bloque():
    c = Consignes([comprendre("si je suis bloqué, saute")])
    mur, libre = np.zeros((84, 84), np.uint8), np.random.default_rng(1).integers(0, 255, (60, 84, 84), np.uint8)
    assert not any("ESPACE" in c.appliquer({"D"}, {}, k / 15, None, libre[k]) for k in range(60))
    assert any("ESPACE" in c.appliquer({"D"}, {}, 10 + k / 15, None, mur) for k in range(40))
    assert not any("ESPACE" in c.appliquer(set(), {}, 20 + k / 15, None, mur) for k in range(40))      # il attend, c'est tout


def test_yeux_et_moteur(jeu, monkeypatch):
    m, s = jeu
    monkeypatch.setattr(ecrit, "PAUSE", 0.02)
    monkeypatch.setattr(ecrit, "lire", lambda image: lignes("Appuyez sur K"))
    consignes.sauver("Jeu", "suis les instructions à l'écran")
    m.jouer_expert(1, "Jeu")
    attendre(lambda: ("K", True) in s.envois and "K" in m.etat.pense)
    m.arreter(attendre=True)
    assert not s.tenues()


def test_lecture_en_panne(jeu, monkeypatch):
    m, s = jeu

    def panne(image):
        raise RuntimeError("modèle absent")

    monkeypatch.setattr(ecrit, "lire", panne)
    consignes.sauver("Jeu", 'quand tu vois "Fin", appuie sur K')
    m.jouer_expert(1, "Jeu")
    attendre(lambda: s.tenues() == {"DROITE"})      # il joue quand même
    time.sleep(0.3)
    m.arreter(attendre=True)
    assert "modèle absent" in m.etat.message


def test_lire_les_touches_dans_la_fenetre(fenetre, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    menu = ecran(*[(x, 100 + 90 * k, t) for k, (a, b) in enumerate((("Attaquer", "J"), ("Recharger", "R"), ("Esquiver", "L"))) for x, t in ((150, a), (800, b))])
    d = interface.DialogueConsignes(fenetre, "Jeu", lambda delai, suite: suite(menu))
    d.texte.setPlainText("attaquer = K")
    d.lire_ecran()
    assert d.texte.toPlainText().splitlines() == ["attaquer = K", "recharger = R", "esquiver = L"]     # ce qu'il a écrit gagne
    d.photographier = lambda delai, suite: suite(None)
    d.lire_ecran()
    assert "Je ne vois pas" in d.lu.text() and d.b_lire.isEnabled()


# --- « je ne connais pas cet endroit » ---
def decors(graine, n):
    """Un décor flou qui glisse, comme dans un jeu."""
    a = np.kron(np.random.default_rng(graine).integers(0, 255, (12, 40)), np.ones((7, 7))).astype(np.uint8)
    return np.stack([a[:, k % 190: k % 190 + 84] for k in range(n)])


def test_reconnaitre_un_ecran_inconnu():
    m = souvenirs.Souvenirs(decors(1, 900), np.arange(900) // 150)
    assert not any(m.regarder(x, k / 15) for k, x in enumerate(decors(1, 90)))
    vus = [m.regarder(x, 10 + k / 15) for k, x in enumerate(decors(2, 90))]
    assert not any(vus[:20]) and all(vus[30:])
    assert m.prudent(13) and not m.prudent(30)      # il finit par tout retenter, sinon il resterait coincé
    p = m.moments_perdus(np.concatenate([decors(1, 60), decors(2, 60), decors(1, 60), decors(2, 10)]), 15)
    assert not p[:55].any() and p[65:115].all() and not p[125:].any()       # un écran inconnu trop bref ne compte pas


def test_perdu_il_n_invente_pas():
    c = SimpleNamespace(_ose=lambda n: 1.0, _en_rythme=lambda choix, p: set(), noms=["D", "J", "CLIC_G"], seuils=np.full(3, 0.4), noms_infos=[], rythmes={"CLIC_G": (3, 1.0)}, elan={}, reste={},
                        probabilites=lambda pile, v: np.array([[0.5, 0.5, 0.9]]), visee=None, _relacher=lambda x: x)
    pile = np.zeros((4, 84, 84), np.uint8)
    assert cerveau.Cerveau.decider(c, pile)[0] >= {"D", "J"}
    assert all(cerveau.Cerveau.decider(c, pile, None, True)[0] - {"CLIC_G"} == {"D"} for _ in range(5))


def test_perdu_du_debut_a_la_fin(jeu, monkeypatch):
    """Une partie montrée, un cerveau, un décor jamais vu : le robot le dit, et on retrouve l'endroit après coup."""
    m, s = jeu
    n, touches = 600, np.zeros((600, len(NOMS)), np.uint8)
    touches[:, NOMS.index("D")] = 1
    sessions.enregistrer("Jeu", "humain", decors(1, n), touches, np.arange(n) / 15, np.ones(n, int), NOMS, np.array([]), Image.new("RGB", (64, 48)), 15)
    net = cerveau.reseau(2)
    net[-1].weight.data.zero_()
    net[-1].bias.data[:] = cerveau.torch.tensor([3.0, 0.2])         # sûr pour D, hésitant pour J
    cerveau.Cerveau(["D", "J"], net, np.full(2, 0.5, np.float32)).sauver("Jeu")
    connu, inconnu = decors(1, 600), decors(2, 600)
    vu = {"images": connu, "k": 0}

    def reduire(image):
        vu["k"] += 1
        return vu["images"][vu["k"] % 600]

    monkeypatch.setattr(moteur.Capteur, "reduire", staticmethod(reduire))
    m.jouer(1, "Jeu")
    attendre(lambda: s.tenues() == {"D", "J"})
    time.sleep(1)
    assert m.etat.perdu == 0
    vu["images"] = inconnu
    attendre(lambda: "jamais montré ça" in m.etat.pense and s.tenues() == {"D"})
    time.sleep(3.5)         # le bilan ne parle que des vraies absences, au-delà de 3 s
    m.arreter(attendre=True)
    assert "J'étais perdu pendant" in m.etat.message and not s.tenues()

    QApplication.instance() or QApplication(sys.argv)
    robot = next(x for x in sessions.lister("Jeu") if x["auteur"] == "robot")
    d = interface.DialogueRevoir(None, robot)
    assert len(d.perdus) == 1 and not d.b_perdu.isHidden()
    d.perdu_suivant()
    assert d.i == d.perdus[0] > 10 and "perdu" in d.dit.text()
    d.accept()
