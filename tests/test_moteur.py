import time

import pytest
from PIL import Image

from robot import experts, moteur, sessions


class FauxSysteme:
    def __init__(self):
        self.active, self.f8, self.f9, self.f2 = True, False, False, False
        self.clavier, self.envois = set(), []

    def activer(self, f): pass
    def existe(self, f): return True
    def zone(self, f): return (0, 0, 100, 100)
    def est_active(self, f): return self.active
    def arret_demande(self): return self.f8
    def reprise_enfoncee(self): return self.f9
    def oups_enfoncee(self): return self.f2
    def touches_enfoncees(self, noms): return self.clavier & set(noms)
    def curseur(self): return (5000, 5000)
    def envoyer(self, nom, bas): self.envois.append((nom, bas))

    def tenues(self):
        return {n for n, _ in self.envois if [b for m, b in self.envois if m == n][-1]}


class FauxCapteur(moteur.Capteur):
    def __init__(self): pass
    def capturer(self, zone): return Image.linear_gradient("L").resize((100, 100)).convert("RGB")


@pytest.fixture
def jeu(tmp_path, monkeypatch):
    s = FauxSysteme()
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    monkeypatch.setattr(moteur, "creer_systeme", lambda: s)
    monkeypatch.setattr(moteur, "Capteur", FauxCapteur)
    monkeypatch.setattr(experts, "charger", lambda jeu: lambda image: {"DROITE", "CLIC_G"})
    m = moteur.Moteur()
    yield m, s
    m.arreter(attendre=True)


def attendre(condition):
    fin = time.time() + 5
    while not condition():
        assert time.time() < fin
        time.sleep(0.01)


def test_f9_quitter_la_fenetre_et_f8(jeu):
    m, s = jeu
    m.jouer_expert(1, "Jeu")
    attendre(lambda: s.tenues() == {"DROITE"})  # pas de clic : le curseur est hors du jeu

    s.f9 = True
    attendre(lambda: m.etat.main_humaine)
    s.f9 = False
    s.clavier = {"GAUCHE"}
    attendre(lambda: m.etat.touches == {"GAUCHE"})
    assert not s.tenues()  # le robot a tout lâché
    time.sleep(1)
    s.f9 = True
    attendre(lambda: not m.etat.main_humaine and s.tenues() == {"DROITE"})
    s.f9 = False

    s.active = False
    attendre(lambda: m.etat.en_pause)
    n = len(s.envois)
    time.sleep(0.3)
    assert not s.tenues() and len(s.envois) == n  # rien n'est envoyé ailleurs
    s.active = True
    attendre(lambda: s.tenues() == {"DROITE"})
    time.sleep(1)

    s.f8 = True
    attendre(lambda: not m.occupe)
    assert not s.tenues() and not m.etat.erreur
    [a] = sessions.lister("Jeu")
    assert a["expert"] and 0 < a["images_humaines"] < a["images"]


def test_une_panne_relache_les_touches(jeu, monkeypatch):
    m, s = jeu
    appels = []

    def fragile(image):
        appels.append(1)
        if len(appels) > 5:
            raise RuntimeError("boum")
        return {"DROITE"}

    monkeypatch.setattr(experts, "charger", lambda jeu: fragile)
    m.jouer_expert(1, "Jeu")
    attendre(lambda: not m.occupe)
    assert m.etat.erreur and "boum" in m.etat.message and not s.tenues()


def test_f2_marque_les_dernieres_secondes(jeu):
    m, s = jeu
    m.observer(1, "Jeu")
    attendre(lambda: m.etat.duree > 4)
    for attendu in (3, 4):  # le 2e appui remonte plus loin : il ne reste rien à garder
        s.f2 = True
        attendre(lambda: m.etat.oups >= attendu)
        s.f2 = False
        time.sleep(0.2)
    attendre(lambda: m.etat.duree > 6)
    s.f8 = True
    attendre(lambda: not m.occupe)
    [a] = sessions.lister("Jeu")
    r = sessions.charger_donnees(a["dossier"])["rates"]
    assert r[:60].all() and not r[-15:].any()
    assert a["images_ratees"] == r.sum() and a["images_humaines"] == (~r).sum()
