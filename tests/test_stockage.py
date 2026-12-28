import json

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from robot import garde, interface, objets, sessions, stockage
from test_interface import fenetre  # noqa: F401
from test_objets import catalogue  # noqa: F401


def capture(base, contenu, colonnes=4, coin=(300, 200), taille=(1000, 700)):
    """Faux stockage dessiné comme dans le jeu : cadre clair, fond sombre, icône doublée, étiquette en bas."""
    im = Image.new("RGB", taille, (110, 112, 130))
    d = ImageDraw.Draw(im)
    for k in range(3):  # une barre d'objets ailleurs à l'écran, qu'il ne faut pas confondre
        _case(im, d, base, 20 + 48 * k, 640, None, None)
    for k, (cle, n) in enumerate(contenu):
        _case(im, d, base, coin[0] + 48 * (k % colonnes), coin[1] + 48 * (k // colonnes), cle, n)
    return im


def _case(im, d, base, x, y, cle, n):
    d.rectangle((x - 4, y - 4, x + 43, y + 43), fill=(31, 32, 28))
    d.rectangle((x - 2, y - 2, x + 41, y + 41), fill=(128, 134, 114))
    d.rectangle((x, y, x + 39, y + 39), fill=(41, 40, 43))
    if cle:
        i = Image.open(base / f"resource.{cle}.png").crop((0, 0, 16, 16)).resize((32, 32), 0)
        im.paste(i, (x + 4, y + 5), i)
        d.rectangle((x + 2, y + 26, x + 1 + stockage._largeur_etiquette(n) - 3, y + 38), fill=(13, 13, 13))
        d.text((x + 3, y + 25), n, fill=(200, 195, 180), font=ImageFont.load_default(12))


def test_lire_un_stockage(catalogue):  # noqa: F811
    c, base = catalogue
    im = capture(base, [("suif", "12"), ("charbon", "7"), (None, ""), ("acier", "40"),
                        ("cuivre", "3"), ("suif", "8"), (None, ""), (None, "")])
    cases = stockage.Lecteur(c).lire(im)
    assert [x.zone[:2] for x in cases[:2]] == [(300, 200), (348, 200)] and len(cases) == 8
    assert [x.objet and x.objet.cle for x in cases] == ["suif", "charbon", None, "acier", "cuivre", "suif", None, None]
    assert [x.vide for x in cases] == [False, False, True, False, False, False, True, True]
    assert stockage.resumer(cases)["suif"] == 20
    assert stockage.trouver_cases(Image.new("RGB", (800, 600), (90, 100, 80))) == []


def test_noms_francais_et_dossier(catalogue, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sessions, "RACINE", tmp_path / "parties")
    (tmp_path / "traduction_fr").mkdir()
    (tmp_path / "traduction_fr" / "fr.json").write_text(json.dumps({"textes": {"Bloc de suif": "Motte de Gras fumé"}}), encoding="utf8")
    c = objets.Catalogue(tmp_path)
    assert [o.cle for o in c.nommes("gras fume")] == ["suif"] == [o.cle for o in c.nommes("bloc de suif")]
    (tmp_path / "mods" / "TC2.Base" / "content").mkdir(parents=True)
    objets.retenir_jeu(tmp_path)
    assert objets.trouver_jeu() == tmp_path


def test_dialogue_des_stockages(fenetre, catalogue):  # noqa: F811
    c, base = catalogue
    d = interface.DialogueStockage(fenetre, "TC2", stockage.Lecteur(c), None, lambda delai, suite: None)
    assert "Je ne vois pas" in d.etat.text() and d.table.rowCount() == 0
    d.lire(capture(base, [("suif", "12"), ("charbon", "7"), ("acier", "40"), ("cuivre", "3")]))
    assert "4 cases" in d.etat.text() and d.table.rowCount() == 4
    d.cherche.setText("suif")
    assert [d.table.item(0, k).text() for k in range(3)] == ["Bloc de suif", "12", "Stockage 1"] and d.table.rowCount() == 1
    d.close()


def test_garde_reclique_sur_chaque_monstre(monkeypatch):
    """Deux monstres à la fois : après le premier, il faut relâcher puis recliquer sur le second."""
    g = garde.Garde(garde.Reglage(exemples=[garde.Exemple("Raton", Image.new("RGB", (20, 20)), 600, 0.6)]))
    ou = [0.2]
    monkeypatch.setattr(g.detecteur, "chercher", lambda image, bloque=False, ignorer=(): ("Raton", (ou[0], 0.5), 0.3))
    premiers = [g.decider(None)[0] for _ in range(5)]
    ou[0] = 0.8
    suite = [g.decider(None)[0] for _ in range(20)]
    assert premiers[-1] == {"CLIC_G"} and suite[0] == set() and suite[1] == {"CLIC_G"}
    assert suite.count(set()) >= 3  # il relâche aussi de temps en temps sur la même cible
