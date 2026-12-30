import pytest
from PIL import Image, ImageDraw

from robot import garde


def scene(bete=None, mur=False, l=800, h=600):
    im = Image.new("RGB", (l, h), (60, 80, 50))
    d = ImageDraw.Draw(im)
    k = l / 800
    for i in range(12):
        d.ellipse([k * v for v in (i * 67, 40 + i * 41 % 500, i * 67 + 50, 60 + i * 41 % 500)], fill=(66, 88, 54))
    if bete:
        x, y, sens = bete
        def b(x1, y1, x2, y2, c, f=d.rectangle):
            xs = sorted((x + sens * x1, x + sens * x2))
            f([k * v for v in (xs[0], y + y1, xs[1], y + y2)], fill=c)
        b(-20, -10, 14, 12, (140, 140, 150), d.ellipse)
        b(8, -16, 26, 2, (215, 215, 220), d.ellipse)
        b(13, -11, 25, -6, (20, 20, 25))
        b(-32, -8, -22, 0, (40, 40, 45))
    if mur:
        d.ellipse([k * v for v in (700, 20, 730, 50)], fill=(220, 40, 40))
        d.rectangle([k * v for v in (706, 32, 724, 38)], fill="white")
    return im


def reglage(**k):
    x, y = 300, 300
    e = garde.nouvel_exemple(scene((x, y, 1)), ((x - 32) / 800, (y - 17) / 600, (x + 27) / 800, (y + 13) / 600), "Raton")
    return garde.Reglage(exemples=[e], **k)


def test_detection():
    d = garde.Detecteur(reglage(zone=(0.0, 0.2, 1.0, 1.0)))
    for x, y, sens in ((500, 400, 1), (120, 250, -1)):  # retourné aussi
        nom, (vx, vy), _ = d.chercher(scene((x, y, sens)))
        assert nom == "Raton" and vx * 800 == pytest.approx(x, abs=8) and vy * 600 == pytest.approx(y, abs=8)
    assert d.chercher(scene()) is None
    assert d.chercher(scene((400, 60, 1))) is None            # hors de la zone surveillée
    _, (vx, vy), _ = d.chercher(scene((500, 400, 1), l=1200, h=900))  # fenêtre agrandie
    assert (vx * 800, vy * 600) == pytest.approx((500, 400), abs=8)


def test_le_garde_sort_son_arme_puis_tire():
    g = garde.Garde(reglage(arme="2"))
    assert g.decider(scene())[0] == set()
    im = scene((500, 400, 1))
    actions = [g.decider(im)[0] for _ in range(8)]
    assert actions[0] == set() and actions[1] == {"2"} and actions[-1] == {"CLIC_G"}
    assert g.decider(scene())[0] == set()                      # plus de cible : on ne tire pas dans le vide
    assert g.alertes == {"Raton": 1}


def test_mur_devant():
    r = reglage()
    r.exemples.append(garde.nouvel_exemple(scene(mur=True), (696 / 800, 16 / 600, 734 / 800, 54 / 600), "Mur", True))
    g = garde.Garde(r)
    assert not any(g.decider(scene((500, 400, 1), mur=True))[0] for _ in range(30))
    g = garde.Garde(r)
    assert any(g.decider(scene((500, 400, 1)))[0] for _ in range(10))


def test_cible_intouchable_abandonnee():
    g = garde.Garde(reglage())
    im = scene((500, 400, 1))
    tirs = [bool(g.decider(im)[0]) for _ in range(120)]
    assert any(tirs[:40]) and not any(tirs[60:])


def test_exemples_refuses():
    with pytest.raises(ValueError):
        garde.nouvel_exemple(Image.new("RGB", (800, 600)), (0.1, 0.1, 0.3, 0.3), "Vide")


def poule(im, x, y):
    d = ImageDraw.Draw(im)
    d.ellipse((x - 15, y - 8, x + 13, y + 10), fill=(244, 239, 226))
    d.ellipse((x + 7, y - 17, x + 19, y - 3), fill=(244, 239, 226))
    d.rectangle((x + 10, y - 21, x + 17, y - 16), fill=(211, 50, 43))
    return im


def test_un_ami_dans_la_ligne_de_mire_n_est_jamais_touche(tmp_path, monkeypatch):
    from robot import sessions
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    r = reglage()
    r.exemples.append(garde.nouvel_exemple(poule(scene(), 500, 200), (483 / 800, 178 / 600, 521 / 800, 212 / 600), "Poule", ami=True))
    garde.sauver("Jeu", r)
    r = garde.charger("Jeu")
    assert [e.ami for e in r.exemples] == [False, True]

    def tirs(images):
        g = garde.Garde(r)
        return ["CLIC_G" in g.decider(im)[0] for im in images], g
    libre = [scene((400, 300, 1))] * 6
    assert any(tirs(libre)[0])
    t, g = tirs([poule(scene((400, 300, 1)), 384, 320)] * 7)
    assert not any(t) and g.epargnes == 1
    # Loin de la cible, il ne gêne pas ; et seul à l'écran, il ne risque rien.
    assert any(tirs([poule(scene((400, 300, 1)), 600, 305)] * 6)[0])
    assert not any(tirs([poule(scene(), 400, 300)] * 20)[0])
    # Il passe derrière le raton, invisible : le garde s'en souvient et attend qu'il soit ressorti.
    passage = [poule(scene((400, 300, 1)), x, 302) for x in range(330, 380, 7)] + [scene((400, 300, 1))] * 5
    assert not any(tirs(passage)[0][-5:])
    # Un ami sans monstre ne suffit pas à monter la garde.
    garde.sauver("Autre", garde.Reglage(exemples=r.exemples[1:]))
    assert not garde.pret("Autre") and garde.pret("Jeu")


def test_reglage_d_avant_les_amis(tmp_path, monkeypatch):
    import json
    from robot import sessions
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    garde.sauver("Jeu", reglage())
    f = sessions.dossier_jeu("Jeu") / "garde" / "reglage.json"
    d = json.loads(f.read_text(encoding="utf8"))
    del d["exemples"][0]["ami"]
    f.write_text(json.dumps(d), encoding="utf8")
    assert garde.pret("Jeu")
