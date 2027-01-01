from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from robot import analyses, cerveau, chiffres, experts, infos, sessions, vie
from robot.touches import NOMS


@pytest.fixture(autouse=True)
def racine(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)


def fausse_partie(n=1500, graine=0):
    """Un carré blanc à gauche ou à droite ; le joueur presse la flèche du même côté."""
    h = np.random.default_rng(graine)
    images = h.integers(0, 30, (n, 84, 84), np.uint8)
    touches = np.zeros((n, len(NOMS)), np.uint8)
    for i in range(n):
        droite = (i // 20) % 2
        images[i, 30:50, 60 * droite:60 * droite + 20] = 255
        touches[i, NOMS.index("DROITE" if droite else "GAUCHE")] = 1
    return images, touches, np.arange(n) / 15, np.ones(n, int)


def sauver(jeu, auteur="humain", **k):
    im, t, h, s = fausse_partie(**k)
    return sessions.enregistrer(jeu, auteur, im, t, h, s, NOMS, np.array([]), Image.new("RGB", (64, 48)), 15)


def test_nettoyer_nom():
    assert sessions.nettoyer_nom('Mario: "3/4" ?') == "Mario 3 4"
    assert sessions.nettoyer_nom("...") == "Mon jeu"
    assert sessions.nettoyer_nom("con") == "_con"
    assert sessions.nettoyer_nom("../../etc") == "etc"


def test_analyse():
    t = np.zeros((90, 2), np.uint8)
    t[10:20, 0] = 1                   # un appui de 10 images
    t[30, 1] = t[32, 1] = 1           # deux appuis brefs
    im = np.zeros((90, 84, 84), np.uint8)
    im[45:, :4, :4] = 255             # un seul coin de l'écran bouge
    a = analyses.analyser(im, t, np.arange(90) / 15, np.ones(90, int), ["GAUCHE", "A"], np.array([]), 15)
    assert a["duree"] == pytest.approx(6)
    assert a["appuis"] == 3 and a["appuis_minute"] == pytest.approx(30)
    assert a["touches"][0]["nom"] == "GAUCHE" and a["touches"][0]["appuis"] == 1
    assert a["pause_max"] == pytest.approx(57 / 15, abs=0.1)
    c = np.array(a["carte"])
    assert c[0, 0] == 1 and c.sum() == 1


def test_analyse_ignore_les_pauses():
    t = np.ones((60, 1), np.uint8)
    h = np.concatenate([np.arange(30) / 15, 100 + np.arange(30) / 15])
    im = np.zeros((60, 84, 84), np.uint8)
    im[30:] = 255
    a = analyses.analyser(im, t, h, np.repeat([1, 2], 30), ["A"], np.array([]), 15)
    assert a["duree"] == pytest.approx(4)
    assert a["appuis"] == 2               # nouvelle période, nouvel appui
    assert max(a["chrono_mouvement"]) == 0


def test_ressemblance():
    assert analyses.ressemblance({"A": 50}, {"A": 20}) == 100
    assert analyses.ressemblance({"A": 50}, {"B": 50}) == 0
    assert analyses.ressemblance({}, {"B": 50}) is None


def test_pile_ne_franchit_pas_les_pauses():
    p = cerveau.indices_pile(np.array([1, 1, 1, 2, 2]))
    assert p[2].tolist() == [0, 0, 1, 2]
    assert p[3].tolist() == [3, 3, 3, 3]


def test_sessions_liste_et_suppression(tmp_path):
    d = sauver("Jeu", n=100)
    assert sessions.lister_jeux() == ["Jeu"]
    assert [s["auteur"] for s in sessions.lister("Jeu")] == ["humain"]
    with pytest.raises(ValueError):
        sessions.supprimer(tmp_path)
    sessions.supprimer(d)
    assert sessions.lister("Jeu") == []


def test_apprentissage():
    sauver("Jeu")
    c = cerveau.entrainer("Jeu", pas=300)
    assert c.fidelite > 0.95
    relu = cerveau.Cerveau.charger("Jeu")
    im, *_ = fausse_partie(n=60, graine=9)
    assert relu.decider(im[10:14])[0] == {"GAUCHE"}
    assert relu.decider(im[30:34])[0] == {"DROITE"}


def test_le_robot_n_apprend_pas_de_ses_propres_parties():
    sauver("Jeu", auteur="robot")
    with pytest.raises(cerveau.DonneesInsuffisantes):
        cerveau.entrainer("Jeu")


def test_trop_court():
    sauver("Jeu", n=100)
    with pytest.raises(cerveau.DonneesInsuffisantes):
        cerveau.entrainer("Jeu")


def test_les_corrections_servent_d_exemples():
    im, t, h, s = fausse_partie()
    humain = np.arange(len(im)) >= 750  # le joueur reprend la main à mi-partie
    t[~humain] = 0
    t[~humain, NOMS.index("ESPACE")] = 1  # bêtises du robot : à ne pas apprendre
    sessions.enregistrer("Jeu", "robot", im, t, h, s, NOMS, np.array([0.5]), None, 15, humain)
    ex = cerveau.charger_exemples("Jeu")
    noms, controle, poids = ex.noms, ex.controle, ex.poids
    assert noms == ["DROITE", "GAUCHE"]
    assert not poids[:750].any() and not controle[:750].any()
    assert poids[750:].max() == cerveau.POIDS_CORRECTION


def test_arret_de_l_entrainement():
    sauver("Jeu")
    assert cerveau.entrainer("Jeu", stop=lambda: True) is None
    assert cerveau.Cerveau.charger("Jeu") is None


def test_bot_expert(tmp_path, monkeypatch):
    f = tmp_path / "x.py"
    f.write_text('NOM = "Mon jeu"\ndef decider(image):\n    return {"TOUCHE_BIDON"}\n', encoding="utf8")
    monkeypatch.setattr(experts, "DOSSIER", tmp_path)
    assert experts.trouver("Autre") is None
    with pytest.raises(ValueError):
        experts.charger("Mon jeu")(None)


def test_un_essai_refait_autrement_remplace_le_premier():
    n = 300
    im = np.zeros((n, 84, 84), np.uint8)
    for i in range(n):  # le décor défile 2 fois à l'identique : essai raté, puis essai réussi
        x = (i % 150) // 2
        im[i, 40:48, x:x + 8] = 255
    t = np.zeros((n, 2), np.uint8)
    t[40:50, 0] = 1    # 1er essai : saute trop tôt
    t[220:230, 0] = 1  # 2e essai : saute 2 s plus tard dans le même décor
    e = cerveau.essais_remplaces(im, t, np.ones(n, bool))
    assert e[42:48].all() and e[72:78].all()       # les deux moments où l'essai 1 diffère
    assert not e[:35].any() and not e[150:].any()  # le reste sert toujours


def test_les_rates_ne_sont_pas_appris():
    im, t, h, s = fausse_partie()
    rates = np.arange(len(im)) < 700
    t[rates] = 0
    t[rates, NOMS.index("ESPACE")] = 1
    sessions.enregistrer("Jeu", "humain", im, t, h, s, NOMS, np.array([]), None, 15, rates=rates)
    ex = cerveau.charger_exemples("Jeu")
    noms, poids, ecartees = ex.noms, ex.poids, ex.ecartees
    assert noms == ["DROITE", "GAUCHE"] and not poids[:700].any() and ecartees == 700


def test_lecture_de_la_vie():
    def ecran(part, couleur=(236, 60, 40)):
        im = Image.new("RGB", (400, 300), (20, 25, 50))
        im.paste((40, 10, 10), (20, 20, 120, 30))
        im.paste(couleur, (20, 20, 20 + int(100 * part), 30))
        return im

    j = vie.Jauge.etalonner(ecran(1), (20 / 400, 20 / 300, 120 / 400, 30 / 300))
    for part in (1, 0.6, 0.2, 0):
        assert j.lire(ecran(part)) == pytest.approx(part, abs=0.03)
    assert j.lire(ecran(0.5, (230, 200, 40))) == pytest.approx(0.5, abs=0.03)  # la barre vire au jaune
    grande = ecran(0.6).resize((1200, 900))
    assert j.lire(grande) == pytest.approx(0.6, abs=0.03)
    with pytest.raises(ValueError):
        vie.Jauge.etalonner(ecran(1), (0.5, 0.5, 0.8, 0.8))


def test_coups():
    v = np.ones(300)
    v[50:] = 0.8                       # un coup
    v[50:56:2] = 0                     # la barre clignote
    v[98:130] = 0                      # menu : la barre disparaît
    v[95:98] = 0.6, 0.3, 0.1           # en fondu
    v[150:] = np.linspace(0.8, 0.95, 150)  # soin
    v[220:] = 0.3                      # gros coup
    v[260:] = 0                        # mort
    recus = vie.coups(v)
    assert [i for i, _ in recus] == pytest.approx([50, 220, 260], abs=8)
    assert recus[0][1] == pytest.approx(0.2 / 0.95, abs=0.06)
    assert not vie.coups(np.zeros(100)) and not vie.coups([])
    m = vie.avant_un_coup(10, [6], np.array([1] * 4 + [2] * 6))
    assert m.tolist() == [False] * 4 + [True] * 3 + [False] * 3


def test_la_seconde_avant_un_coup_n_est_pas_apprise():
    im, t, h, s = fausse_partie()
    v = np.ones(len(im))
    v[700:] = 0.7
    d = sessions.enregistrer("Jeu", "humain", im, t, h, s, NOMS, np.array([]), None, 15, vie=v,
                             vues=[(700, Image.new("RGB", (40, 30)))])
    [a] = sessions.lister("Jeu")
    [c] = a["coups"]
    assert abs(c["image"] - 700) <= 3 and c["perte"] == pytest.approx(30, abs=1) and c["touches"]
    assert (d / c["capture"]).exists()
    assert "1 coup reçu" in " ".join(analyses.remarques(a, []))
    poids = cerveau.charger_exemples("Jeu").poids
    assert not poids[688:700].any() and poids[600:670].any()
    assert a["images_humaines"] == len(im) - 16


def test_nombres_ecrits():
    v = chiffres.valeur
    assert [v(t) for t in ("29", "29/150", "1:30", "12,500", "3.5", "1,234,567", "85%", "", "/")] == [
        29, 29, 90, 12500, 3.5, 1234567, 85, None, None]


def ecran_munitions(n):
    im = Image.new("RGB", (400, 300), (40, 60, 50))
    if n is not None:
        ImageDraw.Draw(im).text((300, 250), f"{n}/30", fill="white", font=ImageFont.load_default(26))
    return im


MUNITIONS = (290 / 400, 245 / 300, 1, 285 / 300)


def test_lecture_des_nombres():
    z = infos.reperer(ecran_munitions(30), MUNITIONS, "Munitions")
    assert z.type == "nombre"
    lecteur = infos.Lecteur([z])
    for n in (30, 29, 7, 0, 12):
        assert lecteur.lire(ecran_munitions(n)) == {"Munitions": n}
    for _ in range(infos.MEMOIRE):  # caché un instant : on garde la dernière valeur
        assert lecteur.lire(ecran_munitions(None))["Munitions"] == 12
    assert lecteur.lire(ecran_munitions(None))["Munitions"] is None
    assert lecteur.lire(ecran_munitions(5))["Munitions"] == 5
    with pytest.raises(ValueError):
        infos.reperer(ecran_munitions(None), MUNITIONS)


def test_vie_en_chiffres():
    v = np.full(200, 100.0)
    v[60:], v[120:], v[150:] = 70, 0, 100
    v[20:30] = np.nan                  # menu
    assert [i for i, _ in vie.coups(v, True)] == pytest.approx([60, 120], abs=4)


def test_ancien_reglage_de_la_vie(tmp_path):
    vie.Jauge((0, 0, 0.5, 0.1), 200.0, 230.0).sauver(sessions.fichier_vie("Jeu"))
    [z] = infos.charger("Jeu")
    assert (z.nom, z.role, z.type) == ("Ma vie", "vie", "barre")


def test_le_robot_se_sert_des_infos():
    """Recharger quand il n'y a plus de munitions : impossible à deviner sans lire le nombre."""
    im, t, h, s = fausse_partie()
    n = np.repeat(np.random.default_rng(1).integers(0, 4, len(im) // 10 + 1), 10)[:len(im)]
    t[:, NOMS.index("R")] = n == 0
    z = infos.Zone("Munitions", "info", "nombre", MUNITIONS)
    infos.sauver("Jeu", [z])
    sessions.enregistrer("Jeu", "humain", im, t, h, s, NOMS, np.array([]), None, 15, infos=[(z, n)])
    c = cerveau.entrainer("Jeu", pas=300)
    assert c.fidelite > 0.9
    relu = cerveau.Cerveau.charger("Jeu")
    assert "R" in relu.decider(im[10:14], {"Munitions": 0})[0]
    assert "R" not in relu.decider(im[10:14], {"Munitions": 1})[0]
    assert "R" not in relu.decider(im[10:14], {"Munitions": 3})[0]
    relu.decider(im[10:14], {"Munitions": None})


def test_lecture_avec_les_polices_du_systeme():
    """Petits chiffres isolés, comme dans un vrai jeu : tout doit être lu juste, à 1 % près."""
    dossiers = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts")]
    voulues = {"segoeui.ttf", "segoeuib.ttf", "arial.ttf", "arialbd.ttf", "consola.ttf", "verdana.ttf", "tahoma.ttf",
               "impact.ttf", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "Carlito-Regular.ttf"}
    polices = [f for d in dossiers for f in d.rglob("*") if f.name in voulues]
    if not polices:
        pytest.skip("aucune police connue")
    rates, n = [], 0
    for f in polices:
        for taille in (14, 16, 24):
            police = ImageFont.truetype(str(f), taille)
            for nombre in (0, 1, 2, 3, 7, 8, 10, 11, 29, 100):
                for texte in (f"{nombre}", f"Ratées : {nombre}"):
                    g, h, d, b = police.getbbox(texte)
                    im = Image.new("RGB", (d - g + 12, b - h + 10), "#14213d")
                    ImageDraw.Draw(im).text((6 - g, 5 - h), texte, font=police, fill="#8d99ae")
                    lu, n = chiffres.lire_texte(im), n + 1
                    if chiffres.valeur(lu) != nombre:
                        rates.append((f.stem, taille, texte, lu))
    assert len(rates) <= n * 0.01, f"{len(rates)} sur {n} : {rates[:40]}"


def test_carte_de_visee():
    xy = cerveau.torch.tensor([[0.5, 0.5], [0.03, 0.97], [0.31, 0.77]])
    retour = cerveau.lire_visee(cerveau.cible_visee(xy).clamp(min=1e-9).log())
    assert np.abs(retour.numpy() - xy.numpy()).max() < 0.015


def test_curseur_stable():
    """Deux cibles presque aussi tentantes et du bruit : le curseur en choisit une et ne tremble pas."""
    r = np.random.default_rng(0)
    deux = cerveau.cible_visee(cerveau.torch.tensor([[0.2, 0.5], [0.8, 0.5]]))
    cartes = [(deux[0] * r.uniform(0.8, 1.2) + deux[1] * r.uniform(0.8, 1.2)).clamp(min=1e-9).log()[None] for _ in range(60)]
    c = cerveau.Cerveau(["CLIC_G"], cerveau.reseau(1, 0), np.array([0.5], np.float32), visee=cerveau.Visee())
    pile = np.zeros((4, 84, 84), np.uint8)

    def suivre(suite):
        points = []
        for carte in suite:
            c.visee.forward = lambda x, carte=carte: carte
            points.append(c._suivre(pile, set()))
        return np.array(points)

    assert np.ptp(suivre(cartes), axis=0).max() < 0.01
    nette = cerveau.cible_visee(cerveau.torch.tensor([[0.5, 0.2]])).clamp(min=1e-9).log()
    assert np.abs(suivre([nette] * 8)[-1] - (0.5, 0.2)).max() < 0.04  # une vraie nouvelle cible, il y va


def test_apprendre_a_viser():
    """Une cible claire se promène, le joueur garde le curseur dessus."""
    r = np.random.default_rng(3)
    n = 1500
    xy = np.repeat(r.uniform(0.1, 0.9, (n // 10, 2)), 10, axis=0).astype(np.float32)
    im = np.full((n, 84, 84), 30, np.uint8)
    for k, (x, y) in enumerate(xy):
        im[k, int(y * 84) - 3: int(y * 84) + 4, int(x * 84) - 3: int(x * 84) + 4] = 220
    t = np.zeros((n, len(NOMS)), np.uint8)
    t[:, NOMS.index("CLIC_G")] = np.arange(n) % 10 > 5
    sessions.enregistrer("Jeu", "humain", im, t, np.arange(n) / 15, np.ones(n, int), NOMS, np.array([]), None, 15,
                         souris=xy)
    assert cerveau.entrainer("Jeu", pas=300).precision < 0.04
    relu = cerveau.Cerveau.charger("Jeu")
    vise = relu.decider(im[[1007] * 4])[2]
    assert np.hypot(*(np.array(vise) - xy[1007])) < 0.06


def test_pas_de_souris_dans_un_jeu_au_clavier():
    sauver("Jeu")
    assert cerveau.entrainer("Jeu", pas=20).visee is None


def test_cliquer_au_rythme_du_joueur():
    """Des clics au hasard, 10 % du temps : impossible à prévoir, mais il doit en faire à peu près autant."""
    im, t, h, s = fausse_partie()
    r = np.random.default_rng(5)
    for k in np.flatnonzero(r.random(len(im)) < 0.05):
        t[k: k + 2, NOMS.index("CLIC_G")] = 1
    sessions.enregistrer("Jeu", "humain", im, t, h, s, NOMS, np.array([]), None, 15)
    cerveau.entrainer("Jeu", pas=300)
    c = cerveau.Cerveau.charger("Jeu")
    assert list(c.rythmes) == ["CLIC_G"]
    part = np.mean(["CLIC_G" in c.decider(im[k: k + 4])[0] for k in range(600)])
    assert 0.03 < part < 0.25


def test_il_garde_le_rythme_du_joueur():
    """Devant une scène nouvelle le réseau n'est sûr de rien : il tape quand même, aux moments les plus propices."""
    def partie(audace, cadence):
        h = np.random.default_rng(0)
        c = cerveau.Cerveau(["J"], cerveau.reseau(1), np.array([0.5], np.float32))
        c.audace, c.cadences = audace, {"J": (cadence, 2)} if cadence else {}
        x, avant, coups, bons = 0.0, False, 0, 0
        for _ in range(120 * cerveau.IPS):
            x = 0.95 * x + h.normal() * 0.3
            c.probabilites = lambda *_, v=0.2 / (1 + np.exp(-x)): np.array([[v]], np.float32)
            tape = "J" in c.decider(np.zeros((4, 84, 84), np.uint8))[0]
            coups += tape and not avant
            bons += tape and not avant and x > 0
            avant = tape
        return coups / 2, bons / max(coups, 1)
    assert partie(0.75, 0)[0] == 0 and partie(1.0, 30)[0] == 0       # « Posé » n'agit que s'il est sûr
    rythme, propices = partie(0.75, 30)
    assert 12 <= rythme <= 33 and propices > 0.8
    assert partie(0.55, 30)[0] >= rythme


def test_cadences_de_vieilles_parties(monkeypatch):
    t = [{"nom": "J", "appuis": 100, "tenue": 10.0, "duree": None}, {"nom": "DROITE", "appuis": 100, "tenue": 50.0, "duree": None},
         {"nom": "E", "appuis": 3, "tenue": 1.0, "duree": None}]
    s = {"auteur": "humain", "valeur": "normale", "duree": 120.0, "touches": t}
    monkeypatch.setattr(cerveau.sessions, "lister", lambda jeu: [s, {**s, "valeur": "ignoree", "duree": 1e5}])
    assert cerveau.cadences("Jeu") == {"J": (50.0, 2)}      # ni la marche, ni les gestes rares
