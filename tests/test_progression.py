"""Temps de réaction, pause, cerveau gardé et conseils."""
import sys

import numpy as np
import pytest
import torch
from PIL import Image

from robot import analyses, cerveau, progression, sessions
from robot.touches import NOMS


@pytest.fixture(autouse=True)
def racine(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)


def partie(retard=0, n=1800, graine=0, auteur="humain", jeu="Jeu", **k):
    """Un carré à gauche ou à droite, au hasard. Le joueur appuie du bon côté, avec un certain retard."""
    h = np.random.default_rng(graine)
    cotes = np.repeat(h.integers(0, 3, n), h.integers(5, 14, n))[:n]        # 2 : rien à l'écran
    im = np.full((n, 84, 84), 30, np.uint8)
    im[cotes == 0, 30:50, 5:25] = 220
    im[cotes == 1, 30:50, 60:80] = 220
    vu = np.concatenate([np.full(retard, 2), cotes[:n - retard]])
    t = np.zeros((n, len(NOMS)), np.uint8)
    t[vu == 0, NOMS.index("GAUCHE")] = 1
    t[vu == 1, NOMS.index("DROITE")] = 1
    return sessions.enregistrer(jeu, auteur, im, t, np.arange(n) / 15, np.ones(n, int), NOMS,
                                np.full(n, 0.8) if auteur == "robot" else np.array([]), Image.new("RGB", (64, 48)), 15, **k)


@pytest.mark.parametrize("retard", [0, 3])
def test_il_mesure_le_temps_de_reaction(retard):
    torch.manual_seed(0)
    partie(retard)
    c = cerveau.entrainer("Jeu", pas=250)
    assert c.retard == retard and c.fidelite > 0.9
    # Lui n'attend pas autant que le joueur : le carré apparaît, il réagit en deux images au plus.
    c = cerveau.Cerveau.charger("Jeu")
    im = np.full((8, 84, 84), 30, np.uint8)
    im[4:, 30:50, 5:25] = 220
    attente = next(k for k in range(1, 5) if c.decider(im[k:k + 4])[0] == {"GAUCHE"})
    assert c.retard == retard and attente <= 2
    assert c.notes["GAUCHE"][0] > 0.9 and c.notes["GAUCHE"][1] > 20


def test_un_entrainement_arrete_reprend_ou_il_en_etait():
    partie()
    parts = []
    assert cerveau.entrainer("Jeu", parts.append, lambda: len(parts) >= 30, pas=60) is None
    assert cerveau.en_pause("Jeu") == pytest.approx(0.5, abs=0.02) and not cerveau.Cerveau.chemin("Jeu").exists()
    suite = []
    assert cerveau.entrainer("Jeu", suite.append, pas=60) is not None
    assert len(suite) == 30 and suite[0] > 0.5 and cerveau.en_pause("Jeu") is None
    # Une nouvelle partie change tout : on repart de zéro.
    parts.clear()
    cerveau.entrainer("Jeu", parts.append, lambda: len(parts) >= 30, pas=60)
    partie(graine=1)
    suite.clear()
    cerveau.entrainer("Jeu", suite.append, pas=60)
    assert len(suite) == 60


def test_le_temps_de_reaction_choisi_survit_a_une_pause(monkeypatch):
    partie()
    mesures = []
    monkeypatch.setattr(cerveau, "_reaction", lambda *a: (mesures.append(1), (2, None))[1])
    parts = []
    assert cerveau.entrainer("Jeu", parts.append, lambda: len(parts) >= 45, pas=60) is None
    assert cerveau.entrainer("Jeu", pas=60).retard == 2
    assert len(mesures) == 1    # choisi une fois, avant la pause, et pas remis en question après


def test_il_ne_tient_pas_une_touche_plus_longtemps_que_le_joueur():
    t = np.array([1, 1, 0, 1, 1, 1, 1, 0, 0, 1], bool)
    assert cerveau.durees_appuis(t, [0] * 10).tolist() == [2, 4, 1]
    assert cerveau.durees_appuis(t, [0] * 5 + [1] * 5).tolist() == [2, 2, 2, 1]
    assert cerveau.durees_appuis(np.zeros(4, bool), [0] * 4).tolist() == []
    assert cerveau.limite_appui([8] * 100 + [30]) == 12         # un saut gardé une fois par mégarde
    assert cerveau.limite_appui([3] * 100 + [900, 850]) == 900  # l'accélérateur se tient vraiment longtemps
    assert cerveau.limite_appui([2, 2, 2, 2, 2]) == 2
    c = cerveau.Cerveau(["DROITE", "ESPACE"], cerveau.reseau(2, 0), np.zeros(2), tenues={"ESPACE": 5})
    im = np.zeros((4, 84, 84), np.uint8)     # seuils à zéro : le réseau voudrait tout tenir, toujours
    tenu = [c.decider(im)[0] for _ in range(16)]
    assert ["ESPACE" in x for x in tenu] == [True] * 5 + [False] * 3 + [True] * 5 + [False] * 3
    assert all("DROITE" in x for x in tenu)  # durée inconnue : on n'y touche pas
    c.oublier()
    assert "ESPACE" in c.decider(im)[0]
    partie()
    c = cerveau.entrainer("Jeu", pas=5)
    assert c.tenues and cerveau.Cerveau.charger("Jeu").tenues == c.tenues


def test_une_sauvegarde_abimee_ne_bloque_rien():
    partie()
    cerveau._reprise("Jeu").write_bytes(b"n'importe quoi")
    assert cerveau.en_pause("Jeu") is None and cerveau.entrainer("Jeu", pas=5) is not None


def test_un_cerveau_moins_bon_ne_remplace_pas_l_ancien(monkeypatch):
    partie()
    bon = cerveau.entrainer("Jeu", pas=250)
    assert bon.meilleur and not cerveau.Cerveau.chemin_autre("Jeu").exists()
    bon.tenues = {}     # cerveau d'une vieille version, qui ne retenait pas les durées d'appui
    bon.sauver("Jeu")
    monkeypatch.setattr(cerveau, "LR", 3.0)     # de quoi tout casser
    rate = cerveau.entrainer("Jeu", pas=20)
    assert not rate.meilleur
    p = np.random.default_rng(0).integers(0, 255, (3, 4, 84, 84), np.uint8)
    garde = cerveau.Cerveau.charger("Jeu")
    assert garde.tenues == rate.tenues != {}
    assert np.allclose(garde.probabilites(p), bon.probabilites(p), atol=1e-4)
    cerveau.Cerveau.echanger("Jeu")
    assert np.allclose(cerveau.Cerveau.charger("Jeu").probabilites(p), rate.probabilites(p), atol=1e-4)
    assert [e["garde"] for e in progression.lire("Jeu")] == [True, False]


def test_un_cerveau_d_avant_la_mise_a_jour_sert_encore():
    partie()
    cerveau.entrainer("Jeu", pas=250)
    f = cerveau.Cerveau.chemin("Jeu")
    d = torch.load(f, weights_only=True)
    for cle in ("retard", "notes", "tetes"):
        del d[cle]
    torch.save(d, f)
    ancien = cerveau.Cerveau.charger("Jeu")
    assert ancien.retard == 0 and ancien.notes == {}
    c = cerveau.entrainer("Jeu", pas=20)        # il repart de ce qu'il savait
    assert c.fidelite > 0.9


def resume(auteur="humain", duree=700, coups=None, vues=None, touches=("J",), infos=()):
    return {"auteur": auteur, "duree": duree, "ips": 15, "images": duree * 15, "expert": False, "garde": False, "date": "2026-12-30T10:00:00",
            "images_humaines": duree * 15 if auteur == "humain" else 0 if vues is None else vues, "infos": list(infos),
            "coups": None if coups is None else [{"temps": k} for k in range(coups)], "touches": [{"nom": n} for n in touches]}


def test_conseils():
    c = progression.conseils
    assert "première partie" in c([])[0]
    t = " ".join(c([resume(duree=120)]))
    assert "rien étudié" in t and "vise 10 min" in t and "Entoure ta vie" in t
    l = [resume(coups=10), resume("robot", coups=60)]
    vues = 700 * 15
    assert "F9" in " ".join(c(l, {}, vues, True))
    t = " ".join(c([resume(coups=1)], {"R": (0.3, 4), "J": (0.4, 80), "E": (0.95, 5)}, vues, True))
    assert "R (4 fois)" in t and "tu presses J" in t and "E (5" not in t
    assert "Rien ne me manque" in c([resume(coups=1)], {"J": (0.9, 80)}, vues, True)[0]
    assert len(c([resume(duree=60), resume("robot", coups=90)], {"R": (0.1, 2), "J": (0.1, 90)}, 1)) == 4


def test_courbes_et_journal():
    score = {"nom": "Score", "role": "score", "debut": 0, "fin": 70}
    r = progression.courbes([resume(coups=7, infos=[score]), resume("robot", coups=14), resume(duree=5, coups=3)])
    assert r["Score par minute"] == {"humain": [("2026-12-30T10:00:00", 6.0)]}
    assert [v for _, v in r["Coups reçus par minute"]["robot"]] == [1.2] and len(r["Coups reçus par minute"]["humain"]) == 1
    sessions.dossier_jeu("Jeu").mkdir(parents=True)
    progression._journal("Jeu").write_text("{cassé", encoding="utf8")
    assert progression.lire("Jeu") == []
    progression.noter("Jeu", date="x")
    assert progression.lire("Jeu") == [{"date": "x"}]


def test_nouvelles_analyses_d_une_session():
    n = 600
    t = np.zeros((n, 3), np.uint8)
    t[:300, 0] = t[:200, 1] = 1
    cert = np.full(n, 0.9)
    cert[300:330] = 0.2
    a = analyses.analyser(np.zeros((n, 84, 84), np.uint8), t, np.arange(n) / 15, np.ones(n, int), ["DROITE", "J", "E"], cert, 15)
    assert a["ensemble"] == [(["DROITE", "J"], 33.3)]
    assert a["touches"][0]["duree"] == pytest.approx(20, abs=0.1)
    assert int(np.argmin(a["chrono_certitude"])) * a["tranche_s"] == pytest.approx(20, abs=2)
    assert analyses.sans_coup({"coups": [{"temps": 5}, {"temps": 30}], "duree": 40}) == 25
    # La main reprise par le joueur laisse un trou : la courbe reste lisible.
    humain = np.zeros(n, bool)
    humain[:100] = True
    d = sessions.enregistrer("Jeu", "robot", np.zeros((n, 84, 84), np.uint8), t, np.arange(n) / 15, np.ones(n, int), ["DROITE", "J", "E"],
                             np.full(500, 0.7), None, 15, humain)
    assert set(sessions.lister("Jeu")[0]["chrono_certitude"]) == {70.0} and d.exists()


def test_page_progression(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from robot import interface
    monkeypatch.setattr(interface, "creer_systeme", lambda: type("S", (), {"lister_fenetres": lambda s: [(1, "Jeu")]})())
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(interface.STYLE)
    partie()
    partie(graine=2, auteur="robot", n=400)
    cerveau.entrainer("Jeu", pas=30)
    f = interface.Fenetre()
    f.minuteur.stop()
    f.show()
    f.aller(1)
    p = f.analyses
    assert p.pile.currentIndex() == 1 and p.b_suppr.isEnabled()
    p.voir_progression()
    assert p.pile.currentIndex() == 2 and not p.b_suppr.isEnabled()
    v = p.progression
    assert v.touches.rowCount() == 2 and v.journal.rowCount() == 1 and "Entoure ta vie" in v.conseils.text()
    p._montrer(0)
    assert p.pile.currentIndex() == 1 and p.b_suppr.isEnabled()
    f.close()


def test_revoir_une_partie_et_marquer_un_rate(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from robot import interface
    QApplication.instance() or QApplication(sys.argv)
    vie = np.full(900, 0.9, np.float32)
    vie[400:] = 0.5
    partie(n=900, vie=vie)
    s = sessions.lister("Jeu")[0]
    assert len(s["coups"]) == 1
    d = interface.DialogueRevoir(None, s)
    d.coup_suivant()
    assert 370 <= d.i <= 385
    d.aller(100)
    d.marquer()
    d.aller(160)
    d.marquer()
    assert d.rates.sum() == 61 and not d.avant.any()
    d.aller(120)
    assert d.b_effacer.isEnabled()
    d.lire()
    assert d.minuteur.isActive()
    d.accept()
    assert not d.minuteur.isActive()
    apres = sessions.lister("Jeu")[0]
    assert apres["images_ratees"] == 61 and apres["images_humaines"] == s["images_humaines"] - 61
    ex = cerveau.charger_exemples("Jeu")
    assert not ex.poids[100:161].any() and ex.poids[200:300].any()      # le robot ne copiera pas ce passage
    # Et on peut changer d'avis.
    d = interface.DialogueRevoir(None, apres)
    d.aller(130)
    d.effacer()
    d.accept()
    assert sessions.lister("Jeu")[0]["images_humaines"] == s["images_humaines"]
    assert len(list(sessions.dossier_jeu("Jeu").rglob("*tmp*"))) == 0


def test_records():
    score = {"nom": "Score", "role": "score", "debut": 0, "fin": 70, "chrono": [0, 90, 70]}
    r = progression.records([resume(coups=2, infos=[score]), resume("robot", duree=60, coups=0)])
    assert r == ["Plus longue série sans coup : 11 min 39 pour toi, 1 min 00 pour le robot.", "Meilleur « Score » : 90 pour toi."]


def test_il_faut_une_preuve_pour_croire_a_un_temps_de_reaction():
    h = np.random.default_rng(0)
    trompes = 0
    for _ in range(300):        # un joueur sans délai, peu d'exemples, beaucoup de bruit
        p = h.gamma(1.0, 1.0, (12, cerveau.RETARDS))
        trompes += cerveau._choisir_retard(p) > 0
    assert trompes <= 15
    net = h.gamma(1.0, 0.3, (30, cerveau.RETARDS)) + [2.2, 1.8, 0, 0.9, 1.5]
    assert cerveau._choisir_retard(net) == 2 and cerveau._choisir_retard(net[:8]) == 0
    # Deux retards qui se valent : le plus petit, moins risqué.
    assert cerveau._choisir_retard(h.gamma(1.0, 0.3, (30, cerveau.RETARDS)) + [2.2, 1.8, 0, 0, 1.5]) == 2
