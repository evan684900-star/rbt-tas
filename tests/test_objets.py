import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from robot import objets


@pytest.fixture
def catalogue(tmp_path):
    """Faux dossier de jeu : quatre objets, dont deux de même forme mais de teinte différente."""
    r, base = np.random.default_rng(3), tmp_path / "mods" / "Jeu"
    base.mkdir(parents=True)
    forme = r.integers(60, 200, (16, 16, 1))
    dessins = {"suif": r.integers(0, 255, (16, 16, 3)), "charbon": r.integers(0, 255, (16, 16, 3)),
               "acier": forme + [0, 0, 0], "cuivre": forme + [50, 0, -50]}
    for cle, d in dessins.items():
        a = np.dstack([np.clip(d, 0, 255), np.full((16, 16), 255)]).astype(np.uint8)
        a[:3, :3, 3] = 0
        Image.fromarray(np.hstack([a, np.zeros_like(a)])).save(base / f"resource.{cle}.png")
        (base / f"material.{cle}.hjson").write_text(
            f'\ufeff{{\n\tname: "Bloc de {cle}"\n\ticon:\n\t{{\n\t\ttexture: resource.{cle}\n\t\tsize: [16, 16]\n\t\tframe: [0, 0]\n\t}}\n}}', encoding="utf8")
    return objets.Catalogue(tmp_path), base


def ecran(base, places, echelle=2):
    im = Image.new("RGB", (400, 260), (30, 32, 28))
    d = ImageDraw.Draw(im)
    for cle, x, y, n in places:
        i = Image.open(base / f"resource.{cle}.png").crop((0, 0, 16, 16)).resize((16 * echelle,) * 2, 0)
        im.paste(i, (x, y), i)
        if n is not None:
            h = 16 * echelle
            d.rectangle((x, y + h * 0.62, x + h * 0.58, y + h), fill=(12, 14, 12))
            d.text((x + 2, y + h * 0.62), str(n), fill=(230, 220, 200), font=ImageFont.load_default(h * 0.33))
    return im


def test_trouver_un_objet_et_sa_quantite(catalogue):
    c, base = catalogue
    suif, = c.nommes("SUIF")
    im = ecran(base, [("charbon", 20, 20, 7), ("suif", 120, 60, 12), ("acier", 220, 60, None), ("suif", 300, 150, 40)], 4)
    t = sorted(c.chercher(im, suif), key=lambda t: t.zone)
    assert [x.zone[:2] for x in t] == [(120, 60), (300, 150)]
    assert [x.quantite for x in t] == [12, 40]
    assert c.chercher(ecran(base, [("charbon", 20, 20, 7)]), suif) == []


def test_ne_pas_confondre_deux_teintes(catalogue):
    c, base = catalogue
    im = ecran(base, [("acier", 40, 40, None), ("cuivre", 140, 40, None)])
    for cle, x in (("acier", 40), ("cuivre", 140)):
        assert [t.zone[0] for t in c.chercher(im, c.objets[cle])] == [x]
        assert c.reconnaitre(im.crop((x - 3, 37, x + 35, 75))).cle == cle
