"""Le but du joueur et l'IA : une fausse IA répond, jamais internet."""
import io
import json
import random
import time
import urllib.error

import numpy as np
import pytest
from PIL import Image

from robot import archives, but, consignes, diagnostic, ia, reglages, sessions
from robot.touches import NOMS

CLE = "fausse-cle-0123456789-abcdef"


@pytest.fixture(autouse=True)
def chez_moi(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    monkeypatch.setattr(ia, "_recents", {})
    monkeypatch.setattr(ia, "_finis", {})
    monkeypatch.setattr(ia, "_fatigues", {})
    sessions._lues.clear()


def montrer(jeu="Jeu", **appuis):
    """Une partie du joueur où chaque touche est pressée tant de fois."""
    n = 2 * max(appuis.values()) + 2
    t = np.zeros((n, len(NOMS)), np.uint8)
    for nom, k in appuis.items():
        t[1:2 * k:2, NOMS.index(nom)] = 1
    sessions.enregistrer(jeu, "humain", np.zeros((n, 84, 84), np.uint8), t, np.arange(n) / 15, np.ones(n, int), NOMS, np.array([]),
                         Image.new("RGB", (64, 48)), 15)


def reponse(*gestes, **k):
    r = {"vu": "", "resultat": "premier_regard", "etape_finie": False, "but_atteint": False, "notes": "", "conseil": "va à droite",
         "gestes": [dict(zip(("nom", "secondes", "x", "y"), g)) for g in gestes]}
    return {**r, **k}


class FausseIA:
    def __init__(self, monkeypatch, *reponses):
        self.reponses, self.recues = list(reponses), []
        monkeypatch.setattr(ia, "demander", self)

    def __call__(self, texte, images=(), schema=None, modele=ia.RAPIDE, **k):
        self.recues.append((texte, images, modele))
        r = self.reponses.pop(0) if self.reponses else reponse(("aller_droite", 2))
        if isinstance(r, Exception):
            raise r
        return r


IMAGE = Image.new("RGB", (1920, 1080), (40, 60, 80))
IMAGE_PETITE = Image.new("RGB", (64, 48))


def tour(p, t, touches=(), **k):
    """Une image de jeu, en laissant à l'IA le temps de répondre."""
    p.file = [] if p.file and t - p._debut > 20 else p.file
    p.regarder(IMAGE, t)
    if p._fil:
        p._fil.join(5)
    p.regarder(IMAGE, t + 0.01)
    return p.appliquer(set(touches), t + 0.02, **k)[0]


def pilote(etapes=("un", "deux", "trois"), b=None, **k):
    return but.Pilote("Jeu", b or but.But("gagner", list(etapes)), **k)


# ---------------------------------------------------------------- la clé

def test_la_cle_se_garde_et_s_oublie():
    assert ia.cle() == ""
    ia.changer_cle(f"  {CLE}\n")
    assert ia.cle() == CLE
    ia.changer_cle("")
    assert ia.cle() == "" and not (sessions.RACINE / "cle_ia.bin").exists()


@pytest.mark.parametrize("mauvaise", ["court", "é" * 30, "a" * 400])
def test_ce_qui_n_est_pas_une_cle_est_refuse(mauvaise):
    with pytest.raises(ValueError):
        ia.changer_cle(mauvaise)
    assert ia.cle() == ""


def test_un_fichier_de_cle_abime_ne_bloque_rien():
    (sessions.RACINE / "cle_ia.bin").write_bytes(b"\xff\x00\xfe" * 9)
    assert ia.cle() == ""


def test_sous_windows_la_cle_est_chiffree():
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows seulement")
    ia.changer_cle(CLE)
    assert CLE.encode() not in (sessions.RACINE / "cle_ia.bin").read_bytes()


def test_la_cle_ne_sort_jamais(monkeypatch, tmp_path):
    """Ni dans une sauvegarde de jeu, ni dans le rapport, ni dans une erreur, même si Google la recopie."""
    import zipfile
    montrer(DROITE=5)
    ia.changer_cle(CLE)
    but.sauver("Jeu", but.But("gagner"))
    archives.exporter("Jeu", tmp_path / "x.zip")
    with zipfile.ZipFile(tmp_path / "x.zip") as z:
        assert not any(CLE.encode() in z.read(n) or "cle" in n for n in z.namelist())
    erreur(monkeypatch, 400, f"API key not valid: {CLE}")
    try:
        ia.demander("?")
    except ia.Panne as x:
        assert CLE not in str(x) and x.__suppress_context__
        diagnostic.noter_erreur("essai")
    assert CLE not in diagnostic.rapport([]) and CLE not in diagnostic.derniere_erreur()


# ---------------------------------------------------------------- parler à Google

def erreur(monkeypatch, code, corps):
    def ouvrir(requete, timeout):
        raise urllib.error.HTTPError(ia.URL, code, "", {}, io.BytesIO(corps.encode()))
    monkeypatch.setattr(ia.urllib.request, "urlopen", ouvrir)


def repond(monkeypatch, contenu):
    envoyees = []

    def ouvrir(requete, timeout):
        envoyees.append(requete)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": contenu}}]}).encode())
    monkeypatch.setattr(ia.urllib.request, "urlopen", ouvrir)
    return envoyees


def test_la_question_part_bien(monkeypatch):
    envoyees = repond(monkeypatch, '{"a": 1}')
    assert ia.demander("salut", [IMAGE], {"type": "object"}, cle_=CLE) == {"a": 1}
    d = json.loads(envoyees[0].data)
    assert envoyees[0].get_header("Authorization") == f"Bearer {CLE}" and d["model"] == ia.RAPIDE
    assert d["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert d["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert ia.utilisees() == {ia.RAPIDE: 1}
    assert IMAGE.size == (1920, 1080)       # l'image du jeu n'est pas abîmée


@pytest.mark.parametrize("code,corps,genre", [
    (401, "", "cle"), (403, "denied", "cle"), (400, "API key not valid. Please pass a valid API key.", "cle"),
    (429, "Quota exceeded for metric generate_requests_per_model_per_day", "jour"),
    (429, '"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"', "jour"),
    (429, "GenerateRequestsPerMinutePerProject. Please retry in 32.5s.", "minute"), (429, "", "minute"),
    (503, "overloaded", "reseau"), (500, "", "reseau"), (404, "model not found", "retire"), (400, "bad schema", "autre")])
def test_chaque_panne_est_reconnue(monkeypatch, code, corps, genre):
    erreur(monkeypatch, code, corps)
    with pytest.raises(ia.Panne) as x:
        ia.demander("?", cle_=CLE)
    assert x.value.genre == genre and x.value.attendre <= 90
    if "32.5" in corps:
        assert x.value.attendre == 33.5


@pytest.mark.parametrize("contenu", ["", "pas du json", "[1, 2]", "null"])
def test_une_reponse_de_travers_est_une_panne(monkeypatch, contenu):
    repond(monkeypatch, contenu)
    with pytest.raises(ia.Panne):
        ia.demander("?", schema={"type": "object"}, cle_=CLE)


def test_json_entoure_de_markdown(monkeypatch):
    repond(monkeypatch, '```json\n{"a": 2}\n```')
    assert ia.demander("?", schema={}, cle_=CLE) == '```json\n{"a": 2}\n```'      # sans schéma : le texte tel quel
    assert ia.demander("?", schema={"type": "object"}, cle_=CLE) == {"a": 2}


def test_pas_internet(monkeypatch):
    def ouvrir(*a, **k):
        raise urllib.error.URLError("pas de réseau")
    monkeypatch.setattr(ia.urllib.request, "urlopen", ouvrir)
    with pytest.raises(ia.Panne) as x:
        ia.demander("?", cle_=CLE)
    assert x.value.genre == "reseau"


def test_la_limite_par_minute_est_respectee(monkeypatch):
    envoyees = repond(monkeypatch, "ok")
    for _ in range(ia.PAR_MINUTE[ia.RAPIDE]):
        ia.demander("?", cle_=CLE)
    with pytest.raises(ia.Panne) as x:
        ia.demander("?", cle_=CLE)
    assert x.value.genre == "minute" and 50 < x.value.attendre <= 61
    assert len(envoyees) == ia.PAR_MINUTE[ia.RAPIDE]
    ia.demander("?", modele=ia.MALIN, cle_=CLE)     # l'autre modèle a son propre compte


def test_le_compteur_repart_chaque_jour(monkeypatch):
    repond(monkeypatch, "ok")
    ia.demander("?", cle_=CLE)
    monkeypatch.setattr(ia, "_jour", lambda: "2099-01-01")
    assert ia.utilisees() == {}


@pytest.mark.parametrize("panne", [ia.Panne("reseau", "débordée", 6), ia.Panne("minute", "trop vite", 30), ia.Panne("jour", "fini"),
                                   ia.Panne("retire", "404"), ia.Panne("autre", "de travers", 5)])
def test_un_autre_modele_prend_le_relais(monkeypatch, panne):
    f = FausseIA(monkeypatch, panne, {"a": 1}, {"a": 2})
    assert ia.insister("?") == {"a": 1}
    assert [m for *_, m in f.recues] == [ia.RAPIDE, ia.SECOURS[0]]
    assert ia.insister("?") == {"a": 2}
    # inutile de redemander tout de suite à un modèle épuisé ou débordé
    assert f.recues[-1][2] == (ia.RAPIDE if panne.genre == "autre" else ia.SECOURS[0])


def test_un_modele_deborde_repasse_premier_apres_un_repos(monkeypatch):
    f = FausseIA(monkeypatch, ia.Panne("reseau", "débordée", 6), {"a": 1}, {"a": 2})
    ia.insister("?")
    ia._fatigues[ia.RAPIDE] -= ia.REPOS
    ia.insister("?")
    assert f.recues[-1][2] == ia.RAPIDE


def _course(monkeypatch, **lenteurs):
    """Chaque modèle répond son nom après tant de secondes, ou tombe en panne si c'est négatif."""
    ordre, partis = (ia.RAPIDE, *ia.SECOURS), []

    def demander(texte, images=(), schema=None, modele=ia.RAPIDE, **k):
        partis.append(modele)
        d = lenteurs["abc"[ordre.index(modele)]]
        time.sleep(abs(d))
        if d < 0:
            raise ia.Panne("reseau", "débordée", 6)
        return {"qui": "abc"[ordre.index(modele)]}
    monkeypatch.setattr(ia, "demander", demander)
    return partis


@pytest.mark.parametrize("lenteurs,gagnant,partis,maxi", [
    (dict(a=0.05, b=0, c=0), "a", 1, 0.3),           # rapide : personne d'autre n'est dérangé, aucune question gâchée
    (dict(a=1.5, b=0.1, c=0), "b", 2, 0.8),          # il traîne : le deuxième gagne
    (dict(a=0.5, b=1.5, c=0), "a", 2, 0.9),          # le premier finit quand même devant
    (dict(a=1.5, b=-0.1, c=0.1), "c", 3, 1.0),       # le deuxième tombe : le troisième part
    (dict(a=-0.05, b=0.05, c=0), "b", 2, 0.4)])      # panne franche : relais immédiat
def test_la_premiere_bonne_reponse_gagne(monkeypatch, lenteurs, gagnant, partis, maxi):
    vus, t = _course(monkeypatch, **lenteurs), time.monotonic()
    assert ia.insister("?", relais=0.3)["qui"] == gagnant
    assert time.monotonic() - t < maxi and len(vus) == partis


def test_jamais_plus_de_deux_a_la_fois(monkeypatch):
    vus = _course(monkeypatch, a=0.8, b=0.9, c=0)
    assert ia.insister("?", relais=0.1)["qui"] == "a" and len(vus) == 2


def test_une_cle_refusee_arrete_la_course(monkeypatch):
    f = FausseIA(monkeypatch, ia.Panne("cle", "refusée"), {"a": 1})
    with pytest.raises(ia.Panne):
        ia.insister("?", relais=0.1)
    assert len(f.recues) == 1


def test_le_quota_n_est_fini_que_si_tous_le_sont(monkeypatch):
    FausseIA(monkeypatch, ia.Panne("jour", ""), ia.Panne("reseau", "débordée", 6), ia.Panne("jour", ""))
    with pytest.raises(ia.Panne) as x:
        ia.insister("?")
    assert x.value.genre == "reseau"
    FausseIA(monkeypatch, ia.Panne("jour", ""))
    with pytest.raises(ia.Panne) as x:
        ia.insister("?")
    assert x.value.genre == "jour"


# ---------------------------------------------------------------- les gestes permis

def test_seules_les_touches_du_joueur_sont_permises():
    montrer(DROITE=20, GAUCHE=10, J=9, ESPACE=4)
    g = but.gestes_du_jeu("Jeu")
    tenues = {t for x in g.values() for t in (*x.touches, *([x.saute] if x.saute else []))}
    assert tenues == {"DROITE", "GAUCHE", "HAUT", "BAS", "J", "ESPACE"}
    assert "cliquer" not in g and "touche_E" not in g and g["sauter_droite"].saute == "ESPACE"


@pytest.mark.parametrize("touches,gauche,droite", [({"Q": 9, "D": 9, "Z": 4}, "Q", "D"), ({"A": 9, "D": 9, "W": 4}, "A", "D"),
                                                   ({"GAUCHE": 9, "DROITE": 9, "A": 3}, "GAUCHE", "DROITE")])
def test_il_trouve_comment_le_joueur_marche(touches, gauche, droite):
    montrer(**touches)
    g = but.gestes_du_jeu("Jeu")
    assert g["aller_gauche"].touches == (gauche,) and g["aller_droite"].touches == (droite,)


def test_les_touches_apprises_ont_un_nom():
    montrer(D=9, Q=9, R=5)
    consignes.sauver("Jeu", "recharger = R")
    g = but.gestes_du_jeu("Jeu")
    assert g["recharger"].touches == ("R",) and "touche_R" not in g


def test_netherion_connait_ses_actions():
    g = but.gestes_du_jeu("Nétherion")
    assert g["attaquer"].touches == ("J",) and g["soigner"].tenir > 2 and g["sauter_gauche"].saute == "ESPACE"


def test_un_geste_hors_liste_ou_idiot_est_ignore(monkeypatch):
    montrer(DROITE=9, CLIC_G=9)
    FausseIA(monkeypatch, reponse(("formater_le_disque", 2), ("cliquer", 1, 5000, 10), ("cliquer", 1), ("aller_droite", 9999),
                                  ("aller_gauche", "beaucoup")))
    p = pilote()
    tour(p, 100)
    assert p.faits == [("aller_droite", but.LONG)]


@pytest.mark.parametrize("gestes", [None, [], "droite", [3], [{"nom": "aller_droite"}]])
def test_une_reponse_bancale_n_arrete_rien(monkeypatch, gestes):
    montrer(DROITE=9)
    FausseIA(monkeypatch, {"gestes": gestes})
    p = pilote()
    assert tour(p, 100, {"J"}) >= {"J"} or p.file
    tour(p, 200)


# ---------------------------------------------------------------- suivre les conseils

def test_il_fait_les_gestes_dans_l_ordre(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, ESPACE=9, E=5)
    FausseIA(monkeypatch, reponse(("aller_droite", 2), ("touche_E", 0.2), ("attendre", 1)))
    p = pilote()
    assert tour(p, 100, {"GAUCHE", "J"}) == {"DROITE", "J"}     # il tape toujours, mais va du bon côté
    fait = lambda t: p.appliquer({"GAUCHE", "J"}, t)[0]
    assert fait(101.9) == {"DROITE", "J"}
    assert fait(102.3) == {"E"}         # un appui seul
    assert fait(102.3 + but.TAPE + 0.05) == {"J"}      # E relâchée, et il peut déjà taper
    assert fait(102.8) == set()         # attendre
    assert fait(104.1) == {"GAUCHE", "J"} and not p.file       # fini : il rejoue comme il a appris


def test_il_saute_en_rythme(monkeypatch):
    montrer(DROITE=9, ESPACE=9)
    FausseIA(monkeypatch, reponse(("sauter_droite", 3)))
    p = pilote()
    tour(p, 100)
    sauts = ["ESPACE" in p.appliquer(set(), 100.1 + k / 15)[0] for k in range(40)]
    assert 2 <= sum(a and not b for a, b in zip(sauts, [False] + sauts)) <= 5 and not all(sauts)


def test_un_coup_recu_rend_la_main_aux_reflexes(monkeypatch):
    montrer(DROITE=9)
    FausseIA(monkeypatch, reponse(("aller_droite", 2)))
    p = pilote()
    tour(p, 100)
    assert p.appliquer({"GAUCHE", "J"}, 101, coup=100.5)[0] == {"GAUCHE", "J"}
    p.appliquer(set(), 102.4, coup=100.5)
    assert p.appliquer({"GAUCHE"}, 103, coup=100.5)[0] == {"DROITE"}        # puis il reprend le conseil


def test_il_garde_le_cap_sans_se_coller_au_mur(monkeypatch):
    montrer(DROITE=9, GAUCHE=9)
    FausseIA(monkeypatch, reponse(("jouer_seul", 1), cap="droite"), reponse(cap="aucun"))
    p = pilote(rythme="eco")
    p.coince("perdu")
    tour(p, 100)
    fait = lambda t, **k: p.appliquer({"GAUCHE", "J"}, t, **k)[0]
    assert fait(100.5) == {"GAUCHE", "J"}       # d'abord le geste demandé
    fait(101.4)
    assert fait(110) == {"DROITE", "J"}
    assert fait(111, coup=110.5) == {"GAUCHE", "J"}     # on le tape : ses réflexes
    p.coince("il est coincé")
    assert fait(115) == {"GAUCHE", "J"}


def test_sur_place_ne_dure_jamais(monkeypatch):
    montrer(DROITE=9, GAUCHE=9)
    f = FausseIA(monkeypatch, *[reponse(("aller_droite", 0.5), cap="sur_place", resultat="rien_change")] * 60)
    p = pilote()
    tour(p, 100)
    p.appliquer(set(), 101)
    assert p.appliquer({"GAUCHE", "J"}, 101.5)[0] == {"J"}                    # il attend sans partir, mais se défend
    assert p.appliquer({"GAUCHE"}, 101.5, coup=101.2)[0] == {"GAUCHE"}        # et s'écarte si on le tape
    assert p.appliquer({"GAUCHE"}, 100 + but.PATIENCE + 0.5)[0] == {"GAUCHE"}     # l'IA tarde : il rejoue
    fige = 0
    for k in range(1, 15 * 60):
        t = 103 + k / 15
        p.regarder(IMAGE, t)
        p._fil and p._fil.join(5)
        fige += p.appliquer({"GAUCHE"}, t)[0] == set()
    assert fige < 15 * 60 / 3       # même si l'IA insiste, il joue la plupart du temps


class Monde:
    """Une salle toute simple, à une vitesse que le robot ne connaît pas. L'IA y met `retard` secondes à répondre, comme la vraie."""

    def __init__(self, monkeypatch, vitesse, x=0.1, cible=0.8, retard=2.5, erreur=0.0, mur=None, **k):
        self.v, self.x, self.cible, self.retard, self.mur = vitesse, x, cible, retard, mur
        self.h, self.erreur, self.appuis, self.immobile, self.vues = random.Random(3), erreur, [], 0, 0
        self.p, self.t, self.occupe = pilote(**k), 100.0, None
        monkeypatch.setattr(ia, "demander", self.voit)

    def voit(self, texte, *a, **k):
        self.vues += 1
        x = self.x + self.h.uniform(-self.erreur, self.erreur)
        return reponse(("aller_droite" if x < self.cible else "aller_gauche", 7), ("touche_E", 0.1), cap="aucun",
                       perso={"x": min(1000, max(0, x * 1000)), "y": 500}, cible={"nom": "la porte", "x": self.cible * 1000, "y": 500})

    def jouer(self, secondes, habitude=()):
        """Renvoie le moment du premier appui sur E assez près de la cible."""
        debut = self.t
        for _ in range(int(15 * secondes)):
            self.t += 1 / 15
            en_route = self.p._fil
            if self.p._reponse is None or self.t >= self.pret:
                self.p.regarder(IMAGE, self.t)
            else:       # la réponse est en chemin : le robot, lui, continue
                garde, self.p._reponse = self.p._reponse, None
                fil, self.p.dernier, avant = self.p._fil, 1e9, self.p.dernier
                self.p.regarder(IMAGE, self.t)
                self.p._reponse, self.p.dernier = garde, avant
            if self.p._fil is not en_route:
                self.p._fil.join(5)
                self.pret = self.t + self.retard
            touches = self.p.appliquer(set(habitude), self.t)[0]
            pas = self.v / 15 * (("DROITE" in touches) - ("GAUCHE" in touches))
            if self.mur is None or not (self.x < self.mur <= self.x + pas):
                self.x = min(1.0, max(0.0, self.x + pas))
            self.immobile += not touches
            if "E" in touches:
                self.appuis.append((round(self.t - debut, 1), self.x))
                if abs(self.x - self.cible) <= 0.04:
                    return self.t - debut
        return None


@pytest.mark.parametrize("vitesse", [0.06, 0.1, 0.2, 0.35, 0.5])
@pytest.mark.parametrize("x,cible", [(0.1, 0.8), (0.9, 0.3), (0.5, 0.58), (0.5, 0.5)])
def test_il_court_a_la_cible_et_agit_dessus(monkeypatch, vitesse, x, cible):
    montrer(DROITE=9, GAUCHE=9, E=5)
    m = Monde(monkeypatch, vitesse, x, cible)
    quand = m.jouer(40)
    assert quand is not None, (m.appuis, m.x, m.p.but.vitesse)
    assert all(abs(a - cible) <= 0.1 for _, a in m.appuis)           # il n'a pas pressé E au milieu de nulle part
    assert quand <= abs(x - cible) / vitesse + 12


def test_une_fois_sa_vitesse_connue_il_ne_s_arrete_plus(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5)
    for retard in (1.5, 3.0, 5.0):      # même avec une IA lente
        m = Monde(monkeypatch, 0.2, 0.1, 0.8, retard=retard, b=but.But("but", ["étape"], vitesse=0.2))
        quand = m.jouer(30)
        trajet = 0.7 / 0.2
        assert quand is not None and quand <= retard + trajet + 1.5 + (retard if retard > trajet else but.PRESSE + 1), (retard, quand)
        assert m.immobile / 15 <= retard + 2 * but.PATIENCE + 0.5


def test_la_vitesse_apprise_sert_aux_parties_suivantes(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5)
    b = but.But("but", ["étape"])
    Monde(monkeypatch, 0.15, b=b).jouer(30)
    assert abs(but.charger("Jeu").vitesse - 0.15) < 0.03
    assert but.changer("Jeu", "un autre but").vitesse == b.vitesse


def test_changer_de_cible_ne_fausse_pas_sa_vitesse(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5)
    p = pilote(b=but.But("but", ["étape"], vitesse=0.2))
    for k, (nom, x) in enumerate([("porte", 0.9), ("clé", 0.55), ("Porte ", 0.3), ("coffre", 0.5)]):
        p.faits, p.file = [], []
        p._viser((0.1, 0.5), (x, 0.5), 2.0 * k, 100 + k, but._nom({"nom": nom}))
    assert p.but.vitesse == 0.2
    p._viser((0.1, 0.5), (0.9, 0.5), 10, 110, "porte")
    p._viser((0.3, 0.5), (0.9, 0.5), 11.5, 112, "porte")
    assert abs(p.but.vitesse - 0.2 / 1.5) < 0.01


def test_l_ia_pointe_de_travers_il_trouve_quand_meme(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5)
    assert Monde(monkeypatch, 0.2, erreur=0.02).jouer(45) is not None


def test_un_mur_ne_le_rend_pas_fou(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5)
    m = Monde(monkeypatch, 0.2, mur=0.5)
    m.jouer(40, habitude={"J"})
    assert m.x < 0.5 and m.vues <= 40 / but.VITE / 2        # il ne vide pas le quota contre un mur
    m.p.coince("il est coincé")
    assert m.p.vers is None and m.p._appliquer({"GAUCHE"}, m.t + 3, -1e9)[0] == {"GAUCHE"}


def test_il_se_bat_en_chemin(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5, J=9)
    m = Monde(monkeypatch, 0.1, b=but.But("but", ["étape"], vitesse=0.1))
    m.jouer(5)
    assert m.p.vers and m.p.appliquer({"J", "GAUCHE"}, m.t + 0.1)[0] == {"J", "DROITE"}           # il tape en avançant
    assert "E" not in m.p.appliquer({"E"}, m.t + 0.1)[0]                 # pas d'action avant d'y être
    assert m.p.appliquer({"J", "GAUCHE"}, m.t + 0.2, coup=m.t)[0] == {"J", "GAUCHE"}              # on le tape : ses réflexes d'abord


def test_un_conseil_d_avant_son_action_est_jete(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, E=5)
    FausseIA(monkeypatch, reponse(("touche_E", 0.1)), reponse(("touche_E", 0.1)))
    p = pilote()
    tour(p, 100)
    p.coince("il est coincé")
    p.regarder(IMAGE, 105)          # une image part, puis il presse E
    p._fil.join(5)
    p._debut = 105
    assert any(["E" in p.appliquer(set(), 105 + k / 15)[0] for k in range(20)])
    assert not p.file
    p.regarder(IMAGE, 107)
    assert not p.file               # le second E répondait à l'écran d'avant


@pytest.mark.parametrize("perso,cible", [(None, None), ({"x": 1}, {"x": 5, "y": 5}), ({"x": "a", "y": 1}, {"x": 5, "y": 5}),
                                         ({"x": 100, "y": 100}, {"x": 9000, "y": 5}), ("là", ["ici"])])
def test_une_cible_bancale_est_ignoree(monkeypatch, perso, cible):
    montrer(DROITE=9)
    FausseIA(monkeypatch, reponse(("aller_droite", 3), perso=perso, cible=cible))
    p = pilote()
    tour(p, 100)
    assert p.faits == [("aller_droite", 3.0)] and not p.attend and not p.vers


def test_il_ne_reste_pas_plante_si_l_ia_se_tait(monkeypatch):
    montrer(DROITE=9, GAUCHE=9)
    FausseIA(monkeypatch, reponse(("aller_droite", 0.5), cap="sur_place"), *[ia.Panne("reseau", "débordée", 6)] * 9)
    p = pilote()
    tour(p, 100)
    p.appliquer(set(), 101)
    tour(p, 105)
    assert p.appliquer({"GAUCHE"}, 105.5)[0] == {"GAUCHE"}


def test_il_clique_ou_l_ia_le_dit(monkeypatch):
    montrer(CLIC_G=9, DROITE=2)
    FausseIA(monkeypatch, reponse(("cliquer", 1, 250, 750)))
    p = pilote()
    tour(p, 100)
    assert p.appliquer(set(), 100.05) == ({"CLIC_G"}, (0.25, 0.75))


def test_il_demande_au_bon_moment(monkeypatch):
    montrer(DROITE=9)
    f = FausseIA(monkeypatch)
    p = pilote(rythme="normal")
    for t in range(0, 100):
        tour(p, 1000 + t)
    assert 7 <= len(f.recues) <= 9          # toutes les 12 s
    f.recues.clear()
    p = pilote(rythme="eco")
    for t in range(0, 100):
        if t == 50:
            p.coince("il est coincé")
        tour(p, 1000 + t)
    assert len(f.recues) == 1 and "il est coincé" in f.recues[0][0]


def test_coince_sans_arret_ne_vide_pas_le_quota(monkeypatch):
    montrer(DROITE=9)
    f = FausseIA(monkeypatch)
    p = pilote(maxi=20)
    for k in range(3000):
        p.coince("il est coincé")
        tour(p, 1000 + k / 15)
    assert len(f.recues) == 20 and p.arrete and "continue sans elle" in p.souci


def test_les_etapes_avancent_et_se_gardent(monkeypatch):
    montrer(DROITE=9)
    FausseIA(monkeypatch, reponse(("aller_droite", 1), etape_finie=True, notes="la clé est à gauche"), reponse(("aller_droite", 1), etape_finie=True),
             reponse(("aller_droite", 1), etape_finie=True))
    p = pilote()
    for k in range(3):
        tour(p, 100 + 30 * k)
    b = but.charger("Jeu")
    assert b.faites == 2 and b.memo == "la clé est à gauche" and not b.atteint      # la dernière étape, c'est le but : il faut le prouver


def test_le_but_doit_etre_vu_deux_fois(monkeypatch):
    montrer(DROITE=9)
    f = FausseIA(monkeypatch, reponse(but_atteint=True), reponse(), reponse(but_atteint=True), reponse(but_atteint=True))
    p = pilote(("la seule étape",))
    for k in range(3):
        tour(p, 100 + 30 * k)
    assert not p.fini
    tour(p, 200)
    assert p.fini and but.charger("Jeu").atteint and "vérifie" in p.bilan_ecrit()
    tour(p, 400)
    assert len(f.recues) == 4       # plus de question une fois le but atteint


def test_une_porte_lumineuse_n_est_pas_la_victoire(monkeypatch):
    """Vu en vrai : au bout de 15 secondes, sur la première étape, l'IA croyait la zone finie."""
    montrer(DROITE=9)
    FausseIA(monkeypatch, *[reponse(("aller_droite", 1), but_atteint=True)] * 4)
    p = pilote()
    for k in range(4):
        tour(p, 100 + 30 * k)
    assert not p.fini and p.bilan_ecrit().startswith(" L'IA a regardé 4 fois : étape 1 sur 3")
    FausseIA(monkeypatch, *[reponse(but_atteint=True)] * 20)        # mais si elle insiste, longtemps, elle a sûrement raison
    for k in range(6):
        tour(p, 300 + 30 * k)
    assert p.fini


def test_une_cinematique_ne_suffit_pas(monkeypatch):
    montrer(DROITE=9)
    FausseIA(monkeypatch, reponse(but_atteint=True), reponse(but_atteint=True), reponse())
    p = pilote(("la seule étape",))
    for t in (100, 104.5, 109):
        tour(p, t)
    assert not p.fini


def test_une_action_puis_un_trajet(monkeypatch):
    """Vu en vrai : « interagis, puis va à droite » avec une cible arrêtait la partie."""
    montrer(DROITE=9, GAUCHE=9, E=5)
    FausseIA(monkeypatch, reponse(("touche_E", 0.1), ("aller_droite", 2), ("touche_E", 0.1), perso={"x": 300, "y": 500},
                                  cible={"nom": "porte", "x": 340, "y": 500}))
    p = pilote(b=but.But("but", ["étape"], vitesse=0.2))
    tour(p, 100)
    vus = []
    for k in range(45):
        p._vu = 100 + k / 15        # sans nouvelle question
        touches = p.appliquer(set(), 100 + k / 15)[0]
        p.pas += ("DROITE" in touches) / 15
        vus += [x for x in touches if not vus or vus[-1] != x]
    assert vus == ["E", "DROITE", "E"]


@pytest.mark.parametrize("graine", range(40))
def test_aucune_reponse_ne_plante_la_partie(monkeypatch, graine):
    """Des réponses au hasard, tordues ou non, et tout ce qui peut arriver pendant ce temps."""
    montrer(DROITE=9, GAUCHE=9, ESPACE=9, E=5, J=9, CLIC_G=5)
    h = random.Random(graine)
    p = pilote(rythme=h.choice(["eco", "normal", "souvent"]), b=but.But("but", ["a", "b", "c"], vitesse=h.choice([0.0, 0.2])))
    noms = [*p.gestes, "inconnu", None] + ["aller_droite", "aller_gauche", "touche_E", "touche_E"] * 4

    def point():
        bon = {"x": h.uniform(0, 1000), "y": 500, "nom": "porte"}
        return h.choice([bon, bon, bon, None, {}, "là", {"x": h.uniform(-50, 1050), "y": h.uniform(0, 1000), "nom": h.choice(["porte", "clé", None, 3])}])

    def voit(*a, **k):
        if h.random() < 0.15:
            raise ia.Panne(h.choice(["reseau", "minute", "autre"]), "panne", h.uniform(0, 8))
        return reponse(*[(h.choice(noms), h.choice([0, 0.1, 2, 9, -1, "x", None]), h.uniform(-9, 1009), h.uniform(0, 1000)) for _ in range(h.randrange(5))],
                       cap=h.choice(["droite", "gauche", "aucun", "sur_place", None, 7]), perso=point(), cible=point(),
                       resultat=h.choice(["ca_avance", "rien_change", "premier_regard", None]), etape_finie=h.random() < 0.1,
                       but_atteint=h.random() < 0.05, notes=h.choice(["", None, 5, "note"]), conseil=h.choice(["va", None, 4]))
    monkeypatch.setattr(ia, "demander", voit)
    monkeypatch.setattr(ia, "insister", lambda *a, **k: voit())
    monkeypatch.setattr(but, "demander_plan", lambda *a, **k: ["un", "deux"])
    monkeypatch.setattr(but, "sauver", lambda *a: None)
    t, coup = 100.0, -1e9
    for _ in range(15 * 90):
        t += h.choice([1 / 15, 1 / 15, 1 / 15, 0.3])
        p.regarder(IMAGE_PETITE, t)
        if p._fil and h.random() < 0.5:
            p._fil.join(5)
        assert not (p._reponse and p._reponse[0] == "panne" and "embrouillé" in str(p._reponse[1])), str(p._reponse[1])
        coup = t if h.random() < 0.01 else coup
        h.random() < 0.01 and p.coince("il est coincé")
        h.random() < 0.005 and p.reprendre()
        touches, point_clic = p.appliquer({x for x in ("GAUCHE", "J", "E") if h.random() < 0.3}, t, coup)
        assert all(x in NOMS for x in touches) and not {"DROITE", "GAUCHE"} <= touches


def test_un_combat_ne_vide_pas_le_quota(monkeypatch):
    montrer(DROITE=9, GAUCHE=9, J=9)
    f = FausseIA(monkeypatch, *[reponse(("jouer_seul", 3), perso={"x": 300, "y": 500}, cible={"nom": "coffre", "x": 700, "y": 500})] * 90)
    p = pilote()
    for k in range(15 * 60):
        t = 100 + k / 15
        p.regarder(IMAGE, t)
        p._fil and p._fil.join(5)
        assert p.appliquer({"J"}, t)[0] == {"J"}
    assert len(f.recues) <= 60 / 12 + 2


def test_sans_etapes_il_fait_un_plan(monkeypatch):
    montrer(DROITE=9)
    f = FausseIA(monkeypatch, {"vu": "", "etapes": ["trouver la clé", "s", "ouvrir la porte"]}, reponse(("aller_droite", 1)))
    p = pilote(())
    tour(p, 100)
    assert p.but.etapes == ["trouver la clé", "ouvrir la porte"]
    tour(p, 101)
    assert p.pense == "va à droite" and len(f.recues) == 2      # il n'attend pas 20 s pour commencer


def test_dans_une_impasse_il_change_de_plan(monkeypatch):
    montrer(DROITE=9)
    rate = reponse(("aller_droite", 1), resultat="rien_change")
    f = FausseIA(monkeypatch, *[rate] * 5, ia.Panne("reseau", "débordée"), {"etapes": ["essayer à gauche"]})
    p = pilote()
    for k in range(6):
        tour(p, 100 + 30 * k)
    assert [m for *_, m in f.recues[5:7]] == [ia.MALIN, ia.RAPIDE] and p.but.etapes == ["essayer à gauche"]
    assert "va à droite" in f.recues[6][0]      # l'IA sait ce qui n'a pas marché


@pytest.mark.parametrize("genre,fin", [("cle", True), ("jour", True), ("reseau", False), ("minute", False)])
def test_sans_ia_il_joue_quand_meme(monkeypatch, genre, fin):
    montrer(DROITE=9)
    f = FausseIA(monkeypatch, *[ia.Panne(genre, "souci", 10)] * 3)
    p = pilote()
    assert tour(p, 100, {"J", "GAUCHE"}) == {"J", "GAUCHE"}
    assert p.arrete == fin and ("souci" in p.souci or "quota" in p.souci)
    assert len(f.recues) == (1 if genre == "cle" else 3)        # une mauvaise clé l'est pour tous les modèles
    tour(p, 130)
    assert p.questions == (1 if fin else 2)


def test_une_ia_folle_ne_casse_pas_la_partie(monkeypatch):
    montrer(DROITE=9)
    FausseIA(monkeypatch, RuntimeError("boum"))
    p = pilote()
    assert tour(p, 100, {"J"}) == {"J"} and not p.arrete


def test_le_joueur_reprend_la_main(monkeypatch):
    montrer(DROITE=9)
    FausseIA(monkeypatch, reponse(("aller_droite", 5)))
    p = pilote()
    tour(p, 100)
    p.reprendre()
    assert p.appliquer({"GAUCHE"}, 101)[0] == {"GAUCHE"}


# ---------------------------------------------------------------- le fichier

def test_changer_de_but_efface_les_vieilles_notes():
    but.sauver("Jeu", but.But("a", ["x", "y"], 1, "notes", True))
    assert but.changer("Jeu", "a", ["x", "y"]).faites == 1
    b = but.changer("Jeu", "b")
    assert (b.etapes, b.faites, b.memo, b.atteint) == ([], 0, "", False)
    assert but.charger("Jeu") == b


@pytest.mark.parametrize("contenu", ["", "[]", "{", '{"but": 3, "etapes": "x", "faites": 99}', '{"etapes": [1], "faites": -5}'])
def test_fichier_bricole(contenu):
    but._fichier("Jeu").parent.mkdir(parents=True)
    but._fichier("Jeu").write_text(contenu)
    b = but.charger("Jeu")
    assert isinstance(b.but, str) and 0 <= b.faites <= len(b.etapes)


def test_reglages_de_l_ia():
    assert reglages.charger()["ia_rythme"] == "normal"
    reglages.changer(ia_rythme="eco", ia_maxi=250)
    assert reglages.charger()["ia_maxi"] == 250


def test_regarder_ne_ralentit_pas_le_jeu(monkeypatch):
    montrer(DROITE=9)
    monkeypatch.setattr(ia, "demander", lambda *a, **k: time.sleep(1) or reponse(("aller_droite", 1)))
    p = pilote()
    t0 = time.perf_counter()
    for k in range(5):
        p.regarder(IMAGE, 100 + k)
        p.appliquer(set(), 100 + k)
    assert time.perf_counter() - t0 < 0.6       # la question part dans son coin


# ---------------------------------------------------------------- l'interface

@pytest.fixture
def fenetre(monkeypatch):
    import sys

    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from robot import interface

    class SystemeVide:
        def lister_fenetres(self):
            return [(1, "Jeu")]

    monkeypatch.setattr(interface, "creer_systeme", SystemeVide)
    app = QApplication.instance() or QApplication(sys.argv)
    if app.styleSheet() != interface.STYLE:
        app.setStyleSheet(interface.STYLE)
    f = interface.Fenetre()
    f.minuteur.stop()
    f.show()
    yield f
    f.close()
    f.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def attendre(app_pret):
    from PySide6.QtTest import QTest
    for _ in range(100):
        if app_pret():
            return
        QTest.qWait(30)
    raise AssertionError("trop long")


@pytest.mark.parametrize("reponse_ia,gardee", [(None, True), (ia.Panne("cle", "Google refuse la clé."), False),
                                               (ia.Panne("reseau", "Pas d'internet."), False), (ia.Panne("jour", "Quota fini."), True)])
def test_la_cle_est_essayee_avant_d_etre_gardee(fenetre, monkeypatch, reponse_ia, gardee):
    def demander(*a, cle_=None, **k):
        assert cle_ == CLE
        if reponse_ia:
            raise reponse_ia
        return "ok"
    monkeypatch.setattr(ia, "demander", demander)
    r = fenetre.reglages
    r.cle.setText(f" {CLE} ")
    r.garder_cle()
    attendre(lambda: r.essai_ia is None)
    assert ia.cle() == (CLE if gardee else "") and r.b_cle.isEnabled()
    assert (r.cle.text() == "") == gardee and CLE not in r.dit_ia.text()
    if gardee:
        r.b_sans_cle.click()
        assert ia.cle() == ""


def test_donner_un_but(fenetre):
    from robot import interface
    montrer(DROITE=9)
    d = interface.DialogueBut(fenetre, "Jeu")
    d.but.setPlainText("trouver\nla clé")
    d.etapes.setPlainText("va à gauche\n\nparle au forgeron")
    d.accept()
    b = but.charger("Jeu")
    assert (b.but, b.etapes, b.actif) == ("trouver la clé", ["va à gauche", "parle au forgeron"], True)
    b.faites, b.memo = 1, "il est parti"
    but.sauver("Jeu", b)
    d = interface.DialogueBut(fenetre, "Jeu")
    assert "étape 2 sur 2" in d.avance.text() and "il est parti" in d.avance.text()
    d.b_zero.click()
    d.accept()
    assert but.charger("Jeu").faites == 0 and but.charger("Jeu").memo == ""


def test_on_voit_pourquoi_elle_est_eteinte(fenetre):
    p, e = fenetre.jouer, fenetre.moteur.etat
    e.mode, e.ia = "jeu", "IA éteinte : ton but est en pause."
    p.tic()
    assert p.suivi.isVisible() and "en pause" in p.suivi.text()
    e.ia = ""
    p.tic()
    assert not p.suivi.isVisible()


def test_on_voit_ou_il_en_est(fenetre):
    p, e = fenetre.jouer, fenetre.moteur.etat
    e.mode, e.but, e.ia = "jeu", but.But("gagner", ["a", "b"], 1), "3 sur 60"
    p.tic()
    assert p.suivi.isVisible() and "Étape 2 sur 2 : b" in p.suivi.text() and "3 sur 60" in p.suivi.text()
    e.mode = "repos"
    p.tic()
    assert not p.suivi.isVisible()


# ---------------------------------------------------------------- dans la partie

def test_pas_de_pilote_sans_but_ni_cle():
    from robot.moteur import Moteur
    m = Moteur()
    montrer(DROITE=9)
    assert m._pilote("Jeu") is None
    but.changer("Jeu", "gagner")
    assert m._pilote("Jeu") is None         # il manque la clé
    ia.changer_cle(CLE)
    assert m._pilote("Jeu") and m.etat.but.but == "gagner"
    b = but.charger("Jeu")
    b.actif = False
    but.sauver("Jeu", b)
    assert m._pilote("Jeu") is None and m.etat.but is None


def test_un_pilote_qui_plante_n_arrete_pas_la_partie(monkeypatch):
    from types import SimpleNamespace
    from robot.moteur import Moteur
    montrer(DROITE=9)
    m, p = Moteur(), pilote()
    monkeypatch.setattr(p, "appliquer", lambda *a: 1 / 0)
    calme = SimpleNamespace(bilan={"figes": 0, "boucles": 0}, occupe=lambda t: False, coup=-1e9)
    p.arrete = True
    for k in range(3):
        assert m._suivre(p, {"J"}, IMAGE, 100 + k, calme, {"figes": 0, "boucles": 0}, False) == ({"J"}, None)
    assert "sans elle" in m.etat.ia and "sans elle" in (p.questions and p.bilan_ecrit() or p.souci)


def test_le_moteur_previent_l_ia_quand_il_coince(monkeypatch):
    from types import SimpleNamespace

    from robot.moteur import Moteur
    montrer(DROITE=9)
    ia.changer_cle(CLE)
    but.changer("Jeu", "gagner", ["sortir"])
    reglages.changer(ia_rythme="eco")
    f = FausseIA(monkeypatch, reponse(("aller_droite", 4)))
    m = Moteur()
    p, m._perdu_vu = m._pilote("Jeu"), 0.0
    r = SimpleNamespace(bilan={"figes": 0, "boucles": 0}, bloquees=[], coup=-1e9, occupe=lambda t: False)
    assert m._suivre(p, {"J"}, IMAGE, 100, r, {"figes": 0, "boucles": 0}, False) == ({"J"}, None) and not f.recues
    r.bilan["figes"] = 1
    m._suivre(p, {"J"}, IMAGE, 101, r, {"figes": 0, "boucles": 0}, False)
    p._fil.join(5)
    assert m._suivre(p, {"J"}, IMAGE, 101.1, r, r.bilan, False)[0] == {"J", "DROITE"}
    assert "coincé" in f.recues[0][0] and m.etat.ia == "1 sur 120"
    r.occupe = lambda t: True       # il se soigne : ce n'est pas le moment de bouger
    assert m._suivre(p, {"E"}, IMAGE, 101.2, r, r.bilan, False)[0] == {"E"}


def test_l_ia_ne_reste_jamais_eteinte_en_silence(monkeypatch):
    from robot.moteur import Moteur
    montrer(DROITE=9)
    m = Moteur()

    def dit():
        p = m._pilote("Jeu")
        assert (p is None) == bool(but.eteinte("Jeu")) and (p is not None or not but.voulue("Jeu") or m.etat.ia.startswith("IA éteinte : "))
        assert any(("éteinte" in phrase) == (p is None) for _, phrase in diagnostic.verifier(jeu="Jeu") if "L'IA est" in phrase)
        return m.etat.ia
    assert dit() == ""              # il n'utilise pas l'IA : on ne l'embête pas
    but.changer("Jeu", "gagner")
    assert "clé" in dit()
    but.changer("Jeu", "")
    ia.changer_cle(CLE)
    assert "aucun but pour « Jeu »" in dit()
    b = but.changer("Jeu", "gagner")
    assert dit() == ""
    b.actif = False
    but.sauver("Jeu", b)
    assert "pause" in dit()
    b.actif, b.atteint = True, True
    but.sauver("Jeu", b)
    assert "Reprendre du début" in dit()
    assert CLE not in diagnostic.rapport(diagnostic.verifier(jeu="Jeu"))
