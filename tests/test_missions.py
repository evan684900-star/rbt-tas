import numpy as np
import pytest
from PIL import Image, ImageDraw

from robot import interface, missions, objets, sessions, stockage
from test_interface import fenetre  # noqa: F401
from test_objets import catalogue  # noqa: F401
from test_stockage import _case

ZOOM, L, H = 3, 1200, 690


@pytest.fixture
def monde(catalogue, tmp_path):  # noqa: F811
    c, base = catalogue
    r = np.random.default_rng(8)
    for nom, (l, h) in {"Storage": (48, 40), "Kitchen": (48, 48)}.items():
        d = tmp_path / "mods" / "TC2.Base" / "content" / "Buildings" / nom
        d.mkdir(parents=True)
        a = np.repeat(np.repeat(r.integers(30, 200, (h // 4, l // 4, 3)), 4, 0), 4, 1).astype(np.uint8)
        Image.fromarray(np.dstack([a, np.full((h, l), 255, np.uint8)])).save(d / f"{nom.lower()}.png")
        (d / f"prefab.{nom.lower()}.hjson").write_text(
            f'$name: "{nom}"\nanimated.renderer:\n{{\n\tsprite:\n\t{{\n\t\ttexture: "{nom.lower()}"\n\t}}\n}}\ninteractable:\n{{\n}}\n', encoding="utf8")
    return tmp_path, c, base


class FauxTC2:
    """Un couloir vu de côté : la caméra suit le perso et penche un peu vers le curseur."""

    def __init__(self, dossier, base, batiments, mur=None, x=0.0):
        self.base, self.x, self.mur, self.y = base, x, mur, 0
        self.batiments = [(nom, bx, list(contenu)) for nom, bx, contenu in batiments]
        self.sprites = {p.stem: Image.open(p).convert("RGBA") for p in dossier.rglob("Buildings/*/*.png")}
        self.plein = False
        self.curseur, self.ouvert, self.avant, self.sac = [0.5, 0.5], None, set(), []

    def camera(self):
        return self.x + 40 * (self.curseur[0] - 0.5)

    def image(self):
        l, h = L // ZOOM, H // ZOOM
        im = Image.new("RGB", (l, h), (96, 90, 104))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 150, l, h), fill=(80, 52, 40))
        ecran = lambda x: round(x - self.camera() + l / 2)
        for nom, bx, _ in self.batiments:
            s = self.sprites[nom.lower()]
            im.paste(s, (ecran(bx) - s.width // 2, 150 - s.height), s)
        d.rectangle((ecran(self.x) - 4, 132 - self.y, ecran(self.x) + 4, 149 - self.y), fill=(200, 170, 140))
        im = im.resize((L, H), Image.Resampling.NEAREST)
        d = ImageDraw.Draw(im)
        for k in range(8):  # barre d'objets toujours affichée
            _case(im, d, self.base, 60 + 48 * k, 630, None, None)
        if self.ouvert is not None:
            for k, (cle, n) in enumerate(self.batiments[self.ouvert][2]):
                _case(im, d, self.base, 420 + 48 * (k % 4), 200 + 48 * (k // 4), cle, n)
        return im

    def jouer(self, touches, vise):
        if vise:
            self.curseur = [c + 0.6 * (v - c) for c, v in zip(self.curseur, vise)]
        if self.ouvert is None:
            x = self.x + 3 * (("D" in touches) - ("Q" in touches))
            self.y = 12 if "ESPACE" in touches else 0
            if not (self.mur is not None and min(self.x, x) <= self.mur <= max(self.x, x) and not self.y):
                self.x = x
        nouvelles = touches - self.avant
        if "E" in nouvelles:
            pres = [k for k, (_, bx, _) in enumerate(self.batiments) if abs(bx - self.x) < 30]
            self.ouvert = None if self.ouvert is not None else pres[0] if pres else None
        if "CLIC_G" in nouvelles and self.ouvert is not None and not self.plein:
            assert "MAJ" in touches
            k = int((self.curseur[0] * L - 418) // 48) + 4 * int((self.curseur[1] * H - 198) // 48)
            contenu = self.batiments[self.ouvert][2]
            self.sac.append(contenu[k])
            contenu[k] = (None, None)
        self.avant = set(touches)


VIDE = (None, None)


def lancer(monde, jeu, quantite, maxi=1500):
    dossier, c, _ = monde
    m = missions.Mission(missions.Reperage(dossier), stockage.Lecteur(c), c.objets["suif"], quantite)
    for _ in range(maxi):
        touches, _, vise = m.decider(jeu.image())
        jeu.jouer(touches, vise)
        if m.resultat:
            return m
    raise AssertionError(f"mission sans fin : {m.etape.__name__} {m.dit}")


def test_reperer_les_batiments(monde):
    r = missions.Reperage(monde[0])
    jeu = FauxTC2(monde[0], monde[2], [("Storage", -60, []), ("Kitchen", 90, [])])
    assert r.calibrer(jeu.image()) and r.zoom == pytest.approx(ZOOM, rel=0.03)
    vus = {nom: x for nom, x, _, _ in r.chercher(jeu.image())}
    assert vus == {"Storage": pytest.approx(0.5 - 60 / 400, abs=0.01), "Kitchen": pytest.approx(0.5 + 90 / 400, abs=0.01)}
    assert not r.calibrer(Image.new("RGB", (L, H), (90, 90, 90)))


def test_va_chercher_dans_le_bon_batiment(monde):
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", -70, [("charbon", "7"), ("acier", "40"), VIDE, VIDE]),
                                  ("Kitchen", 40, [("cuivre", "3"), VIDE, VIDE, VIDE]),
                                  ("Storage", 230, [("acier", "9"), ("suif", "8"), ("suif", "40"), VIDE])], mur=130)
    m = lancer(monde, jeu, 12)
    assert jeu.sac == [("suif", "40")] and m.pris == 40 and "C'est fait" in m.resultat
    assert jeu.ouvert is None and "Q" not in jeu.avant


def test_objet_introuvable(monde):
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", -70, [("charbon", "7"), VIDE, VIDE, VIDE]), ("Kitchen", 40, [VIDE] * 4)])
    m = lancer(monde, jeu, 12)
    assert jeu.sac == [] and "fouillé 2 bâtiments" in m.resultat
    jeu = FauxTC2(dossier, base, [])
    assert "aucun stockage" in lancer(monde, jeu, 1).resultat


def test_inventaire_plein(monde):
    jeu = FauxTC2(monde[0], monde[2], [("Storage", 0, [("suif", "40"), VIDE, VIDE, VIDE])])
    jeu.plein = True
    m = lancer(monde, jeu, 12)
    assert m.pris == 0 and "J'ai vu 40" in m.resultat


def test_reprise_apres_une_pause(monde):
    dossier, c, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", -70, [("charbon", "7"), VIDE, VIDE, VIDE]),
                                  ("Storage", 60, [("suif", "40"), VIDE, VIDE, VIDE])])
    m = missions.Mission(missions.Reperage(dossier), stockage.Lecteur(c), c.objets["suif"], 12)
    for k in range(1500):
        if 30 <= k < 40:  # le joueur reprend la main et se déplace
            m.pause()
            jeu.jouer({"D"}, None)
            continue
        touches, _, vise = m.decider(jeu.image(), k == 40)
        jeu.jouer(touches, vise)
        if m.resultat:
            break
    assert m.pris == 40 and "C'est fait" in m.resultat


def test_dialogue(fenetre, catalogue):  # noqa: F811
    d = interface.DialogueMission(fenetre, catalogue[0])
    assert d.liste.count() == 4 and not d.ok.isEnabled()
    d.cherche.setText("suif")
    assert d.ok.isEnabled() and (d.choix()[0].cle, d.choix()[1]) == ("suif", 12)
    d.cherche.setText("introuvable")
    assert not d.ok.isEnabled()


def test_touches_de_marche(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "lister", lambda jeu: [{"auteur": "humain", "touches": [{"nom": "A", "appuis": 9}]}])
    assert missions.touches_marche("X") == ("A", "D")
    monkeypatch.setattr(sessions, "lister", lambda jeu: [])
    assert missions.touches_marche("X") == ("Q", "D")
