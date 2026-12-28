import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from robot import interface, missions, objets, recettes, sessions, stockage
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
        self.plein, self.caisses, self.panneau, self.invisibles, self.touche_e = False, [], False, (), True
        r = np.random.default_rng(5)
        blocs = np.repeat(np.repeat(r.integers(-20, 20, (10, 500, 1)), 8, 0), 8, 1)
        self.sol = Image.fromarray(np.clip(blocs + [80, 60, 50], 0, 255).astype(np.uint8))
        self.curseur, self.ouvert, self.avant, self.sac = [0.5, 0.5], None, set(), []

    def camera(self):
        return self.x + 40 * (self.curseur[0] - 0.5)

    def image(self):
        l, h = L // ZOOM, H // ZOOM
        im = Image.new("RGB", (l, h), (96, 90, 104))
        d = ImageDraw.Draw(im)
        im.paste(self.sol.crop((round(self.camera()) + 2000 - l // 2, 0, round(self.camera()) + 2000 - l // 2 + l, h - 150)), (0, 150))
        ecran = lambda x: round(x - self.camera() + l / 2)
        for k, (nom, bx, _) in enumerate(self.batiments):
            if k in self.invisibles:
                continue
            s = self.sprites[nom.lower()]
            im.paste(s, (ecran(bx) - s.width // 2, 150 - s.height), s)
        for g, dr in self.caisses:
            d.rectangle((ecran(g), 112, ecran(dr), 149), fill=(120, 100, 60), outline=(40, 30, 20))
        d.rectangle((ecran(self.x) - 4, 132 - self.y, ecran(self.x) + 4, 149 - self.y), fill=(200, 170, 140))
        im = im.resize((L, H), Image.Resampling.NEAREST)
        d = ImageDraw.Draw(im)
        for k in range(8):  # barre d'objets toujours affichée
            _case(im, d, self.base, 60 + 48 * k, 630, *(self.sac[k] if k < len(self.sac) else VIDE))
        if self.panneau:
            d.text((902, 40), "INTERACTIONS", font=ImageFont.load_default(22), fill=(240, 230, 210))
            for n, k in enumerate(self.a_portee()):
                x, y = 900 + 56 * (n % 3), 76 + 56 * (n // 3)
                d.rectangle((x, y, x + 51, y + 51), fill=(23, 24, 20), outline=(109, 114, 97), width=2)
                s = self.sprites[self.batiments[k][0].lower()]
                g, h = s.width // 2 - 11, s.height // 2 - 11
                im.paste(s.crop((g, h, g + 22, h + 22)).resize((44, 44), Image.Resampling.NEAREST), (x + 4, y + 4))
        if self.ouvert is not None:
            for k, (cle, n) in enumerate(self.batiments[self.ouvert][2]):
                _case(im, d, self.base, 420 + 48 * (k % 4), 200 + 48 * (k // 4), cle, n)
        return im

    def a_portee(self):
        return [k for k, (_, bx, _) in enumerate(self.batiments) if abs(bx - self.x) < 50]

    def jouer(self, touches, vise):
        if vise:
            self.curseur = [c + 0.6 * (v - c) for c, v in zip(self.curseur, vise)]
        if self.ouvert is None:
            x = self.x + 3 * (("D" in touches) - ("Q" in touches))
            self.y = 12 if "ESPACE" in touches else 0
            if not (self.mur is not None and min(self.x, x) <= self.mur <= max(self.x, x) and not self.y):
                self.x = x
        nouvelles = touches - self.avant
        x, y = self.curseur[0] * L, self.curseur[1] * H
        if "CLIC_G" in nouvelles and self.panneau and x > 890 and y < 400:
            k = self.a_portee()[int((x - 900) // 56) + 3 * int((y - 76) // 56)]
            self.ouvert = None if self.ouvert == k else k
            self.avant = set(touches)
            return
        if "E" in nouvelles and self.touche_e:
            pres = [k for k, (_, bx, _) in enumerate(self.batiments) if abs(bx - self.x) < 30]
            self.ouvert = None if self.ouvert is not None else pres[0] if pres else None
        if "CLIC_G" in nouvelles and self.ouvert is not None and not self.plein:
            assert "MAJ" in touches
            contenu = self.batiments[self.ouvert][2]
            if self.curseur[1] * H > 600:  # depuis la barre d'objets : ça part dans le bâtiment
                k = int((self.curseur[0] * L - 58) // 48)
                contenu[contenu.index(VIDE)], self.sac[k] = self.sac[k], VIDE
                self.avant = set(touches)
                return
            k = int((self.curseur[0] * L - 418) // 48) + 4 * int((self.curseur[1] * H - 198) // 48)
            self.sac.append(contenu[k])
            contenu[k] = (None, None)
        self.avant = set(touches)


VIDE = (None, None)


def lancer(monde, jeu, besoins, destination=None, maxi=2500):
    dossier, c, _ = monde
    besoins = besoins if isinstance(besoins, dict) else {"suif": besoins}
    m = missions.Mission(missions.Reperage(dossier), stockage.Lecteur(c), [(c.objets[k], n) for k, n in besoins.items()],
                         destination=destination)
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


def test_batiments_en_partie_caches(monde):
    """Une caisse devant chaque bâtiment, dès le départ : il faut trouver le zoom et les bâtiments quand même."""
    dossier, c, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", -70, [("charbon", "7"), VIDE, VIDE, VIDE]),
                                  ("Storage", 60, [("suif", "40"), VIDE, VIDE, VIDE])])
    jeu.caisses = [(-94, -74), (58, 78)]
    m = lancer(monde, jeu, 12)
    assert m.pris == {"suif": 40} and "C'est fait" in m.resultat and len(m.batiments) == 2


def test_stockage_invisible_ouvert_par_le_panneau(monde):
    """Le stockage qui a tout est totalement caché, et E ne marche pas : le panneau « Interactions » suffit."""
    dossier, c, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", 10, [("charbon", "7"), VIDE, VIDE, VIDE]),
                                  ("Kitchen", 30, [VIDE] * 4), ("Storage", 40, [("suif", "40"), VIDE, VIDE, VIDE])])
    jeu.panneau, jeu.invisibles, jeu.touche_e = True, (2,), False
    m = lancer(monde, jeu, 12)
    assert m.pris == {"suif": 40} and "C'est fait" in m.resultat and jeu.ouvert is None


def test_rien_de_visible_mais_panneau(monde):
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", 20, [("suif", "40"), VIDE, VIDE, VIDE])])
    jeu.panneau, jeu.invisibles = True, (0,)
    assert lancer(monde, jeu, 12).pris == {"suif": 40}


def test_livraison_par_le_panneau(monde):
    """La destination s'ouvre et se referme par le panneau, sans qu'on lui reprenne ce qu'elle a déjà."""
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Kitchen", 0, [("suif", "5"), VIDE, VIDE, VIDE]),
                                  ("Storage", 120, [("suif", "40"), VIDE, VIDE, VIDE])])
    jeu.panneau, jeu.touche_e = True, False
    m = lancer(monde, jeu, 12, "Kitchen")
    assert "Tout y est" in m.resultat and ("suif", "40") in jeu.batiments[0][2] and ("suif", "5") in jeu.batiments[0][2]


def test_deux_cuisines_cote_a_cote(monde):
    """On livre dans la première ; le suif de la seconde est pris, celui de la première reste en place."""
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Kitchen", -25, [("suif", "5"), VIDE, VIDE, VIDE]),
                                  ("Kitchen", 25, [("suif", "40"), VIDE, VIDE, VIDE]), ("Storage", 100, [VIDE] * 4)])
    jeu.panneau, jeu.touche_e = True, False
    m = lancer(monde, jeu, 12, "Kitchen")
    assert m.pris == {"suif": 40} and "Tout y est" in m.resultat
    assert ("suif", "5") in jeu.batiments[0][2] and ("suif", "40") in jeu.batiments[0][2]


def test_va_chercher_dans_le_bon_batiment(monde):
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", -70, [("charbon", "7"), ("acier", "40"), VIDE, VIDE]),
                                  ("Kitchen", 40, [("cuivre", "3"), VIDE, VIDE, VIDE]),
                                  ("Storage", 230, [("acier", "9"), ("suif", "8"), ("suif", "40"), VIDE])], mur=130)
    m = lancer(monde, jeu, 12)
    assert jeu.sac == [("suif", "40")] and m.pris == {"suif": 40} and "C'est fait" in m.resultat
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
    assert m.pris == {"suif": 0} and "inventaire plein" in m.resultat


def test_reprise_apres_une_pause(monde):
    dossier, c, base = monde
    jeu = FauxTC2(dossier, base, [("Storage", -70, [("charbon", "7"), VIDE, VIDE, VIDE]),
                                  ("Storage", 60, [("suif", "40"), VIDE, VIDE, VIDE])])
    m = missions.Mission(missions.Reperage(dossier), stockage.Lecteur(c), [(c.objets["suif"], 12)])
    for k in range(1500):
        if 30 <= k < 40:  # le joueur reprend la main et se déplace
            m.pause()
            jeu.jouer({"D"}, None)
            continue
        touches, _, vise = m.decider(jeu.image(), k == 40)
        jeu.jouer(touches, vise)
        if m.resultat:
            break
    assert m.pris == {"suif": 40} and "C'est fait" in m.resultat


def test_recette_rapportee_de_loin(monde):
    """Deux ingrédients loin de la cuisine, hors de vue ; le troisième y est déjà en partie."""
    dossier, _, base = monde
    cuisine = [("cuivre", "3"), VIDE, VIDE, VIDE]
    jeu = FauxTC2(dossier, base, [("Kitchen", -60, cuisine), ("Storage", 20, [("cuivre", "9"), VIDE, VIDE, VIDE]),
                                  ("Storage", 450, [("suif", "40"), ("acier", "5"), ("charbon", "7"), VIDE])])
    m = lancer(monde, jeu, {"suif": 12, "acier": 5, "cuivre": 10}, "Kitchen")
    assert m.pris == {"suif": 40, "acier": 5, "cuivre": 9} == m.depose and "Tout y est" in m.resultat
    assert jeu.ouvert == 0 and sorted(jeu.batiments[0][2]) == [("acier", "5"), ("cuivre", "3"), ("cuivre", "9"), ("suif", "40")]


def test_recette_deja_prete_ou_incomplete(monde):
    dossier, _, base = monde
    jeu = FauxTC2(dossier, base, [("Kitchen", -60, [("suif", "40"), VIDE, VIDE, VIDE]), ("Storage", 60, [VIDE] * 4)])
    assert "déjà dans Kitchen" in lancer(monde, jeu, 12, "Kitchen").resultat and jeu.sac == []
    jeu = FauxTC2(dossier, base, [("Kitchen", -60, [VIDE] * 4), ("Storage", 60, [("suif", "8"), VIDE, VIDE, VIDE])])
    m = lancer(monde, jeu, {"suif": 8, "acier": 5}, "Kitchen")
    assert jeu.batiments[0][2][0] == ("suif", "8") and "Il manque : 5 « Bloc de acier »" in m.resultat


RECETTE = """{
	name: "Bougie"
	type: workshop
	tags: simple, cooking
	stages:
	[
		{
			name: "Base"
			options:
			[
				{
					name: "Grasse"
					requirements:
					[
						{ type: "resource", material: "suif", amount: 2.5 }
						{ type: "work", work: "slicing", amount: 90 }
					]
				}
				{
					name: "Noire"
					requirements:
					[
						{ type: "resource", material: "suif", amount: 1 }
						{ type: "resource", material: "charbon", amount: 0.3 }
						{ type: "resource", material: "inconnu", amount: 1 }
					]
				}
			]
		}
	]
}"""


def test_livre_de_recettes(monde, fenetre):  # noqa: F811
    dossier, c, _ = monde
    d = dossier / "mods" / "TC2.Base" / "content"
    (d / "recipe.bougie.hjson").write_text("\ufeff" + RECETTE, encoding="utf8")
    (d / "recipe.abimee.hjson").write_text("{ name: [", encoding="utf8")
    p = d / "Buildings" / "Kitchen" / "prefab.kitchen.hjson"
    p.write_text(p.read_text(encoding="utf8") + "shop:\n{\n\ttags_filter:\n\t{\n\t\tinclude: organic, cooking\n\t}\n}\n", encoding="utf8")
    livre = recettes.Livre(dossier)
    r, = livre.recettes
    assert r.besoins() == ({"suif": 3}, []) and r.besoins([1], 4) == ({"suif": 4, "charbon": 2, "inconnu": 4}, [])
    assert livre.convient(r, "Kitchen") and not livre.convient(r, "Storage")
    b = interface.DialogueRecette(fenetre, c, livre, [("Storage", "Stockage"), ("Kitchen", "Cuisine")])
    assert not b.ok.isEnabled()
    b.cherche.setText("bougie")
    assert b.ok.isEnabled() and b.destination() == "Kitchen" and "3 Bloc de suif" in b.resume.text()
    b.variantes[0].setCurrentIndex(1)
    b.fois.setValue(2)
    assert [(o.cle, n) for o, n in b.besoins()[0]] == [("suif", 2), ("charbon", 1)] and "inconnu" in b.resume.text()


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
