"""Les gros essais : beaucoup de cas tirés au hasard, comparés à la vérité quand on la connaît."""
import json
import os
import queue
import random
import shutil
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from robot import (
    analyses, archives, carte, cerveau, combat, diagnostic, infos, interface, moteur, partage, progression, reglages, secours,
    sessions, sons)
from robot.touches import NOMS
from test_interface import fenetre  # noqa: F401
from test_moteur import FauxCapteur, attendre, jeu  # noqa: F401

VIE = infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1), 0.5, 0.5)
ENNEMI = infos.Zone("Vie de l'adversaire", "ennemi", "barre", (0, 0, 1, 1), 0.5, 0.5)


@pytest.fixture
def racine(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    return tmp_path


def partie(auteur="humain", n=300, touche="ESPACE", jeu="Jeu", graine=0, **k):
    g = np.random.default_rng(graine)
    t = np.zeros((n, len(NOMS)), np.uint8)
    t[5::20, NOMS.index(touche)] = 1
    im = np.kron(g.integers(0, 255, (n, 12, 12), np.uint8), np.ones((7, 7), np.uint8))
    return sessions.enregistrer(jeu, auteur, im, t, np.arange(n) / 15, np.ones(n, int), NOMS,
                                np.full(n, 0.8) if auteur == "robot" else np.array([]), None, 15, **k)


def duel_simule(g, n=1500):
    """Un combat dont on connaît la vérité : quand chacun touche, et avec quelle touche."""
    vie, ennemi, t = np.ones(n), np.ones(n), np.zeros((n, len(NOMS)), np.uint8)
    vrai = {"J": 0, "K": 0}
    donnes, recus, i = [], [], 30
    a, b = 1.0, 1.0
    while i < n - 40:
        if g.random() < 0.6:
            nom = "J" if g.random() < 0.7 else "K"
            t[i:i + 2, NOMS.index(nom)] = 1
            if g.random() < 0.6 and a > 0.25:
                a -= 0.08
                ennemi[i + 4:] = a
                donnes.append(i + 4)
                vrai[nom] += 1
        elif b > 0.25:
            b -= 0.1
            vie[i:] = b
            recus.append(i)
        i += int(g.integers(18, 45))
    return vie, ennemi, t, donnes, recus, vrai


# 1
def test_bilan_de_200_combats_contre_la_verite():
    justes = porte = 0
    for graine in range(200):
        vie, ennemi, t, donnes, recus, vrai = duel_simule(np.random.default_rng(graine))
        c = combat.analyser(vie, ennemi, t, np.ones(len(t), int), NOMS, 15)
        justes += (c["donnes"], c["recus"]) == (len(donnes), len(recus))
        porte += {x["nom"]: x["touche"] for x in c["touches"] if x["touche"]} == {k: v for k, v in vrai.items() if v}
    assert justes == 200 and porte == 200


# 2
def test_bilan_de_combat_avec_du_bruit_et_des_clignotements():
    ecarts = []
    for graine in range(100):
        g = np.random.default_rng(graine)
        vie, ennemi, t, donnes, recus, _ = duel_simule(g)
        vie, ennemi = (np.clip(v + g.normal(0, 0.006, len(v)), 0, 1) for v in (vie, ennemi))
        for d in g.integers(0, len(vie), 6):        # la barre clignote, ou une lecture manque
            ennemi[d:d + 2] = np.nan
        c = combat.analyser(vie, ennemi, t, np.ones(len(t), int), NOMS, 15)
        ecarts.append(abs(c["donnes"] - len(donnes)) + abs(c["recus"] - len(recus)))
    assert np.mean(ecarts) <= 0.3 and max(ecarts) <= 3


# 3
def test_duels_gagnes_et_perdus():
    for graine in range(60):
        g, morceaux, gagnes, perdus = np.random.default_rng(graine), [], 0, 0
        for _ in range(int(g.integers(1, 7))):
            moi = g.random() < 0.5
            gagnes, perdus = gagnes + moi, perdus + (not moi)
            chute, reste = np.repeat(np.linspace(1, 0, 11), 12), np.repeat(np.linspace(1, 0.5, 11), 12)
            morceaux.append((reste, chute) if moi else (chute, reste))
        vie, ennemi = (np.concatenate(x) for x in zip(*morceaux))
        c = combat.analyser(vie, ennemi, np.zeros((len(vie), len(NOMS)), np.uint8), np.ones(len(vie), int), NOMS, 15)
        assert (c["gagnes"], c["perdus"]) == (gagnes, perdus), graine


# 4
def test_combats_etranges_ne_plantent_pas():
    g = np.random.default_rng(4)
    for n in (1, 2, 11, 12, 40, 300):
        for faire in (np.zeros, np.ones, lambda n: np.full(n, np.nan), g.random):
            for avec_vie in (True, False):
                c = combat.analyser(faire(n) if avec_vie else None, faire(n), g.integers(0, 2, (n, len(NOMS))), np.arange(n) // 7, NOMS, 15)
                json.dumps(c)
                s = {"combat": c, "auteur": "robot", "duree": n / 15}
                assert all(isinstance(p, str) for p in combat.phrases(s, []) + combat.phrases(s, [s]))


# 5
def test_le_combat_se_voit_partout(racine):
    for k in range(4):
        for auteur in ("humain", "robot"):
            vie, ennemi, t, donnes, *_ = duel_simule(np.random.default_rng(k))
            if auteur == "robot":       # il attaque beaucoup moins
                ennemi = np.ones(len(ennemi))
                ennemi[700:] = 0.8
            sessions.enregistrer("Jeu", auteur, np.zeros((1500, 84, 84), np.uint8), t, np.arange(1500) / 15, np.ones(1500, int), NOMS,
                                 np.array([]), None, 15, vie=vie, infos=[(VIE, vie), (ENNEMI, ennemi)])
    liste = sessions.lister("Jeu")
    assert all(s["combat"] for s in liste)
    assert "Coups donnés par minute" in progression.courbes(liste)
    assert any("enchaînement" in r for r in progression.records(liste))
    assert any("n'attaque pas assez" in c for c in progression.conseils(liste, {}, 10**9, True))
    r = analyses.remarques(liste[-1], [s for s in liste if s["auteur"] == "humain"])
    assert any("donné" in x for x in r)


# 6
def test_plantage_a_n_importe_quel_moment(racine):
    """On coupe tout après un nombre d'images au hasard : ce qui était à l'abri revient à l'identique."""
    g = random.Random(6)
    for essai in range(25):
        n, faits = g.randint(40, 700), 0
        s = secours.Secours("Jeu", "humain", NOMS, [VIE], 15)
        r = np.random.default_rng(essai)
        notes = {"images": [r.integers(0, 255, (84, 84), np.uint8) for _ in range(n)], "touches": [r.integers(0, 2, len(NOMS)).tolist() for _ in range(n)],
                 "temps": [i / 15 for i in range(n)], "segments": [1 + i // 200 for i in range(n)], "humain": [True] * n,
                 "rates": [i % 50 < 5 for i in range(n)], "souris": [(0.5, 0.5)] * n, "lectures": [[0.9]] * n}
        k = 0
        while (k := min(n, k + g.randint(20, 200))) and faits < n:
            s.abriter(**{c: v[:k] for c, v in notes.items()})
            faits = k
            if g.random() < 0.2:
                break
        s.file.put(None)
        s.fil.join()                                # le PC s'éteint ici : finir() n'est jamais appelé
        [(jeu_, secondes)] = secours.recuperer(vivant=lambda pid: False)
        assert jeu_ == "Jeu" and secondes == pytest.approx(faits / 15)
        d = sessions.charger_donnees(sessions.lister("Jeu")[-1]["dossier"])
        assert (d["images"] == np.stack(notes["images"][:faits])).all() and (d["touches"] == np.array(notes["touches"][:faits])).all()
        assert not (racine / "Jeu" / "en_cours").exists()
        shutil.rmtree(racine / "Jeu")


# 7
def test_plantage_avec_un_morceau_abime(racine):
    for abime in range(4):
        s = secours.Secours("Jeu", "robot", NOMS, [], 15)
        n = 400
        notes = {"images": np.zeros((n, 84, 84), np.uint8), "touches": np.zeros((n, len(NOMS)), np.uint8), "temps": np.arange(n) / 15,
                 "segments": np.ones(n, int), "humain": np.zeros(n, bool), "rates": np.zeros(n, bool), "souris": np.zeros((n, 2)),
                 "lectures": np.zeros((n, 0))}
        for k in (100, 200, 300, 400):
            s.abriter(**{c: v[:k] for c, v in notes.items()})
        s.file.put(None)
        s.fil.join()
        f = s.dossier / f"{abime:04d}.npz"
        f.write_bytes(f.read_bytes()[: 50 + 30 * abime])
        r = secours.recuperer(vivant=lambda pid: False)
        assert r == ([("Jeu", pytest.approx(abime * 100 / 15))] if abime else [])
        shutil.rmtree(racine / "Jeu", ignore_errors=True)


# 8
def test_ne_vole_pas_la_partie_d_une_appli_ouverte(racine):
    s = secours.Secours("Jeu", "humain", NOMS, [], 15)
    n = 60
    s.abriter(images=[np.zeros((84, 84), np.uint8)] * n, touches=[[0] * len(NOMS)] * n, temps=list(range(n)), segments=[1] * n, humain=[True] * n,
              rates=[False] * n, souris=[(0, 0)] * n, lectures=[[]] * n)
    time.sleep(0.5)
    assert secours.recuperer() == [] and s.dossier.exists()     # ce programme tourne encore
    s.finir()
    assert not s.dossier.exists()
    assert secours._vivant(os.getpid()) and not secours._vivant(2 ** 22 + 12345)


# 9
def test_une_vraie_partie_coupee_net(jeu, monkeypatch):  # noqa: F811
    m, s = jeu
    monkeypatch.setattr(moteur, "ABRI", 10)
    vrai = sessions.enregistrer
    monkeypatch.setattr(sessions, "enregistrer", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "Disque plein")))
    m.observer(1, "Jeu")
    s.clavier = {"DROITE"}
    attendre(lambda: m.etat.duree > 3)
    s.f8 = True
    attendre(lambda: not m.occupe)
    assert m.etat.erreur and "disque" in m.etat.message and not sessions.lister("Jeu")
    monkeypatch.setattr(sessions, "enregistrer", vrai)      # on a fait de la place, l'appli est relancée
    [(_, secondes)] = secours.recuperer(vivant=lambda pid: False)
    assert secondes > 2.9 and sessions.lister("Jeu")[0]["touches"][0]["nom"] == "DROITE"


# 10
def test_disque_plein_pendant_l_ecriture_ne_laisse_rien(racine, monkeypatch):
    partie()
    avant = sorted(racine.rglob("*"))
    monkeypatch.setattr(Path, "write_text", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "Disque plein")))
    with pytest.raises(OSError):
        partie(graine=1)
    assert sorted(racine.rglob("*")) == avant


# 11
def test_partie_tres_longue_en_morceaux(jeu, monkeypatch):  # noqa: F811
    m, s = jeu
    monkeypatch.setattr(moteur, "MAX_MINUTES", 0.05)        # 3 secondes au lieu de 45 minutes
    m.observer(1, "Jeu")
    s.clavier = {"DROITE"}
    fin = time.time() + 20
    while m.etat.duree < 11.5:
        assert time.time() < fin and m.occupe
        time.sleep(0.05)
    s.f8 = True
    attendre(lambda: not m.occupe)
    liste = sessions.lister("Jeu")
    assert len(liste) == 4 and "4 morceaux" in m.etat.message
    assert sum(x["images"] for x in liste) == pytest.approx(m.etat.duree * 15, abs=1)
    assert not (sessions.RACINE / "Jeu" / "en_cours").exists()


# 12
def test_duree_choisie(jeu, monkeypatch):  # noqa: F811
    m, s = jeu
    vrai = m._boucle
    monkeypatch.setattr(m, "_boucle", lambda *a, minutes=0, **k: vrai(*a, minutes=minutes / 100, **k))
    monkeypatch.setitem(reglages._CHOIX, "duree", (0, 5))
    reglages.changer(duree=5)                               # 5 centièmes de minute ici
    m.jouer_expert(1, "Jeu")
    t = time.time()
    attendre(lambda: not m.occupe)
    assert 2.5 < time.time() - t < 5 and "comme prévu" in m.etat.message and not s.tenues()


# 13
def test_ecran_noir_et_pc_lent(jeu, monkeypatch):  # noqa: F811
    m, s = jeu
    noir = [True]
    vraie = FauxCapteur.capturer
    monkeypatch.setattr(FauxCapteur, "capturer", lambda self, zone: Image.new("RGB", (100, 100)) if noir[0] else vraie(self, zone))
    m.observer(1, "Jeu")
    fin = time.time() + 9
    while "écran noir" not in m.etat.alerte:
        assert time.time() < fin
        time.sleep(0.05)
    noir[0] = False
    attendre(lambda: not m.etat.alerte)
    monkeypatch.setattr(FauxCapteur, "capturer", lambda self, zone: (time.sleep(0.12), vraie(self, zone))[1])
    fin = time.time() + 15
    while "mal à suivre" not in m.etat.alerte:
        assert time.time() < fin
        time.sleep(0.05)
    s.f8 = True
    attendre(lambda: not m.occupe)
    assert not m.etat.alerte


# 14
def test_reglages_abimes_ou_bricoles(racine):
    f = racine / "reglages.json"
    g = random.Random(14)
    valeurs = [None, "F8", "F9", "F2", "F13", "", 0, 5, 7, -1, True, False, [], {}, "x" * 500, 1.5]
    for _ in range(600):
        f.write_text(json.dumps({k: g.choice(valeurs) for k in reglages.DEFAUTS if g.random() < 0.8}), encoding="utf8")
        d = reglages.charger()
        assert d["duree"] in reglages.DUREES and isinstance(d["sons"], bool)
        assert len({d[a] for a in reglages.ACTIONS}) == 3 and all(d[a] in reglages.RACCOURCIS for a in reglages.ACTIONS)
    for brut in (b"", b"{", b"[]", b"3", b"\xff\xfe\x00", b'"F8"', b"null"):
        f.write_bytes(brut)
        assert reglages.charger() == reglages.DEFAUTS


# 15
def test_toutes_les_combinaisons_de_raccourcis(racine):
    r = reglages.RACCOURCIS
    for a in r:
        for b in r:
            for c in r:
                if len({a, b, c}) == 3:
                    d = reglages.changer(stop=a, reprise=b, oups=c)
                    assert (d["stop"], d["reprise"], d["oups"]) == (a, b, c) == tuple(reglages.charger()[k] for k in reglages.ACTIONS)
                else:
                    with pytest.raises(ValueError):
                        reglages.changer(stop=a, reprise=b, oups=c)


# 16
def test_les_images_enlevees_ne_cassent_rien(racine):
    for k in range(6):
        partie("robot", graine=k)
    corrigee = partie("robot", graine=9, humain=np.arange(300) < 60)
    for k in range(3):
        partie("humain", graine=20 + k)
    c = carte.Carte.du_jeu("Jeu")
    avant = {s["dossier"]: s["appuis"] for s in sessions.lister("Jeu")}
    [(_, total, liberable)] = archives.place()
    assert 0 < liberable < total and archives.alleger("Jeu") == liberable
    apres = sessions.lister("Jeu")
    assert {s["dossier"]: s["appuis"] for s in apres} == avant          # les analyses restent toutes
    legeres = [s for s in apres if s["allegee"]]
    assert legeres and all(s["auteur"] == "robot" and not s["images_corrigees"] for s in legeres)
    assert not next(s for s in apres if s["dossier"] == str(corrigee))["allegee"]
    assert archives.alleger("Jeu") == 0
    assert set(carte.Carte.du_jeu("Jeu").etudiees) >= set(c.etudiees)
    assert len(cerveau.charger_exemples("Jeu").images) == 3 * 300 + 300
    assert progression.conseils(apres) and progression.courbes(apres) is not None


# 17
def test_sauvegarde_et_retour_a_l_identique(racine, tmp_path_factory):
    dehors = tmp_path_factory.mktemp("cle usb été")
    for k in range(3):
        partie("humain" if k else "robot", graine=k, jeu="Mon Jeu")
    reglages.changer_jeu("Mon Jeu", caractere="fonceur")
    infos.sauver("Mon Jeu", [VIE, ENNEMI])
    (racine / "Mon Jeu" / "en_cours" / "x").mkdir(parents=True)
    zip_ = dehors / "jeu.zip"
    assert archives.exporter("Mon Jeu", zip_) == zip_.stat().st_size
    for attendu in ("Mon Jeu (2)", "Mon Jeu (3)"):
        assert archives.importer(zip_) == attendu
    lire = lambda j: {p.relative_to(racine / j).as_posix(): p.read_bytes() for p in (racine / j).rglob("*") if p.is_file()}  # noqa: E731
    assert lire("Mon Jeu") == lire("Mon Jeu (2)") == lire("Mon Jeu (3)")
    assert infos.charger("Mon Jeu (2)") == [VIE, ENNEMI] and len(sessions.lister("Mon Jeu (2)")) == 3
    archives.exporter("Mon Jeu", dehors / "leger.zip", parties=False)
    assert not sessions.lister(archives.importer(dehors / "leger.zip"))


# 18
def test_sauvegardes_piegees_ou_abimees(racine, tmp_path_factory):
    dehors = tmp_path_factory.mktemp("pieges")
    partie()
    archives.exporter("Jeu", dehors / "bon.zip")
    avant = {p for p in racine.rglob("*")}
    pieges = ["../dehors.txt", "jeu/../../dehors.txt", "/etc/dehors", "C:/dehors", "jeu\\..\\dehors", "autre/x", "jeu"]
    for k, nom in enumerate(pieges):
        with zipfile.ZipFile(dehors / f"{k}.zip", "w") as z:
            z.writestr(archives.MARQUE, json.dumps({"jeu": "Jeu"}))
            z.writestr(nom, "piège")
        with pytest.raises(ValueError):
            archives.importer(dehors / f"{k}.zip")
    octets, g = (dehors / "bon.zip").read_bytes(), random.Random(18)
    for k in range(60):         # fichier coupé ou abîmé pendant une copie
        b = bytearray(octets[: g.randrange(len(octets))] if k % 2 else octets)
        for _ in range(0 if k % 2 else 40):
            b[g.randrange(len(b))] = g.randrange(256)
        (dehors / "x.zip").write_bytes(b)
        try:
            shutil.rmtree(racine / archives.importer(dehors / "x.zip"))
        except (ValueError, OSError):
            pass
    assert {p for p in racine.rglob("*")} == avant and not list(dehors.parent.glob("dehors*"))


# 19
def test_copier_les_reglages(racine):
    partie(jeu="A")
    partie(jeu="B")
    infos.sauver("A", [VIE])
    reglages.changer_jeu("A", caractere="fonceur")
    (racine / "A" / "consignes.txt").write_text("saute souvent", encoding="utf8")
    (racine / "A" / "garde").mkdir()
    (racine / "A" / "garde" / "reglage.json").write_text("{}", encoding="utf8")
    (racine / "A" / "cerveau.pt").write_bytes(b"x")
    assert set(archives.copier_reglages("A", "B")) == {"Infos à l'écran", "Consignes", "Garde", "Caractère"}
    assert infos.charger("B") == [VIE] and reglages.du_jeu("B")["caractere"] == "fonceur" and (racine / "B" / "garde" / "reglage.json").exists()
    assert not (racine / "B" / "cerveau.pt").exists() and len(sessions.lister("B")) == 1
    assert archives.copier_reglages("A", "A") == [] and infos.charger("A") == [VIE]
    assert archives.copier_reglages("A", "Neuf") and infos.charger("Neuf") == [VIE]


# 20
def test_partie_modele_et_partie_ignoree(racine):
    a, b, c = (partie(graine=k, touche=t) for k, t in enumerate(("ESPACE", "E", "A")))
    sessions.modifier(a, valeur="modele")
    sessions.modifier(b, valeur="ignoree", note="mal dormi")
    ex = cerveau.charger_exemples("Jeu")
    assert ex.poids[:300].max() == pytest.approx(cerveau.POIDS_MODELE * ex.poids[300:].max()) and len(ex.images) == 600
    assert sum(s["images_humaines"] for s in sessions.lister("Jeu")) == 600
    sessions.modifier(b, valeur="normale")
    [_, s, _] = sessions.lister("Jeu")
    assert s["note"] == "mal dormi" and s["images_humaines"] == 300
    with pytest.raises(ValueError):
        sessions.modifier(b, valeur="géniale")


# 21
def test_la_liste_en_memoire_suit_le_disque(racine):
    """400 opérations au hasard : la liste gardée en mémoire doit rester la même que celle relue du disque."""
    g = random.Random(21)
    dossiers = [partie(graine=k, n=40) for k in range(5)]
    for tour in range(400):
        d = g.choice(dossiers)
        x = g.random()
        if x < 0.5:
            sessions.modifier(d, note=str(tour))
        elif x < 0.8:
            sessions.modifier(d, valeur=g.choice(sessions.VALEURS))
        elif x < 0.9:
            sessions.marquer_rates(d, np.random.default_rng(tour).random(40) < 0.3)
        elif len(dossiers) > 2:
            sessions.supprimer(d)
            dossiers.remove(d)
        else:
            dossiers.append(partie(graine=tour, n=40))
        for f in racine.rglob("analyse.json"):
            os.utime(f, ns=(10**18, 10**18))        # le pire des cas : l'heure des fichiers ne bouge jamais
        memoire = sessions.lister("Jeu")
        sessions._lues.clear()
        assert memoire == sessions.lister("Jeu")


# 22
def test_liste_de_300_parties_rapide(racine):
    modele = partie(n=900)
    for k in range(299):
        shutil.copytree(modele, modele.parent / f"2020-01-01_{k // 60:02d}-{k % 60:02d}-00_robot", ignore=shutil.ignore_patterns("*.npz"))
    sessions.lister("Jeu")
    t = time.perf_counter()
    for _ in range(5):
        assert len(sessions.lister("Jeu")) == 300
    assert (time.perf_counter() - t) / 5 < 0.25


# 23
def test_deux_parties_dans_la_meme_seconde(racine):
    dossiers = [partie(graine=k, n=40) for k in range(8)]
    assert len(set(dossiers)) == 8 == len(sessions.lister("Jeu"))


# 24
def test_le_caractere_change_vraiment_son_jeu(racine):
    """Plus il est fonceur, plus il attaque. Ses déplacements ne changent pas."""
    g = np.random.default_rng(24)
    piles, appuis, marches = g.random((400, 2)), {}, {}
    for nom, a in reglages.CARACTERES.items():
        net = cerveau.Reseau(2).eval()
        c = cerveau.Cerveau(["J", "D"], net, np.array([0.5, 0.5], np.float32))
        c.audace, k = a, iter(piles)
        c.probabilites = lambda *_, k=k: next(k).astype(np.float32)[None]
        r = [c.decider(np.zeros((84, 84), np.uint8), False)[0] for _ in range(400)]
        appuis[nom], marches[nom] = sum("J" in x for x in r), sum("D" in x for x in r)
    assert appuis["pose"] < appuis["normal"] < appuis["fonceur"] and len(set(marches.values())) == 1
    c.audace = reglages.CARACTERES["normal"]
    assert c._ose("CLIC_G") == 1.0 > c._ose("J")        # tirer demande plus de soin
    c.audace = reglages.CARACTERES["fonceur"]
    assert c._ose("J") < c._ose("CLIC_G") < 1.0


# 25
def test_films(racine, tmp_path):
    g = np.random.default_rng(25)
    im, t = g.integers(0, 255, (600, 84, 84), np.uint8), g.integers(0, 2, (600, len(NOMS)))
    for k in range(20):
        a, b = sorted(g.integers(-50, 700, 2).tolist())
        f = tmp_path / f"{k}.gif"
        if min(b, 600) - max(a, 0) < 2:
            with pytest.raises(ValueError):
                partage.film(im, t, NOMS, 15, a, b, f)
            continue
        s = partage.film(im, t, NOMS, 15, a, b, f)
        with Image.open(f) as x:
            assert x.format == "GIF" and x.n_frames >= 1 and s <= partage.MAXI
            duree = 0
            for i in range(x.n_frames):
                x.seek(i)
                duree += x.info["duration"]
        assert duree / 1000 == pytest.approx(s, abs=0.15, rel=0.04)
        assert f.stat().st_size < 15_000_000      # du bruit pur, le pire des cas


# 26
def test_diagnostic(racine, monkeypatch):
    class Sys:
        def existe(self, f): return f == 1
        def zone(self, f): return (0, 0, 100, 100)

    class Casse:
        def __init__(self): raise RuntimeError(f"boum dans {Path.home()}")

    r = diagnostic.verifier(Sys, FauxCapteur, 1, "Jeu")
    assert r[0][0] != diagnostic.MAUVAIS and "Je vois le jeu" in r[0][1] and any("lire les nombres" in t and e == diagnostic.BON for e, t in r)
    assert diagnostic.verifier(Sys, FauxCapteur, 2)[0][0] == diagnostic.MAUVAIS
    monkeypatch.setattr(FauxCapteur, "capturer", lambda self, zone: Image.new("RGB", (100, 100)))
    assert "noir" in diagnostic.verifier(Sys, FauxCapteur, 1)[0][1]
    r = diagnostic.verifier(Sys, Casse, 1)
    assert r[0][0] == diagnostic.MAUVAIS and len(r) == 6
    t = diagnostic.rapport(r)
    assert "boum" in t and str(Path.home()) not in t        # rien de personnel dans le rapport
    for k in range(200):
        try:
            raise ValueError(k)
        except ValueError:
            diagnostic.noter_erreur("essai")
    assert (racine / "erreurs.log").stat().st_size <= diagnostic.TAILLE_JOURNAL + 1000 and "ValueError: 199" in diagnostic.derniere_erreur()


# 27
def test_les_sons_ne_font_jamais_attendre(monkeypatch):
    joues = []
    monkeypatch.setattr(sons.sys, "platform", "win32")
    faux = type("W", (), {"Beep": staticmethod(lambda f, d: (joues.append(f), time.sleep(0.02)))})
    monkeypatch.setitem(__import__("sys").modules, "winsound", faux)
    monkeypatch.setattr(sons, "_fil", None)
    monkeypatch.setattr(sons, "_file", queue.Queue(maxsize=4))      # le fil d'une partie précédente attend sur l'autre
    t = time.perf_counter()
    for _ in range(500):
        for nom in sons.AIRS:
            sons.jouer(nom)
        sons.jouer("fin", False)
    assert time.perf_counter() - t < 1
    time.sleep(1.2)
    assert 5 <= len(joues) < 60


# 28
def test_revoir_au_clavier(fenetre):  # noqa: F811
    v = np.ones(300)
    v[100:], v[200:] = 0.8, 0.5
    partie(vie=v, jeu="Mon Jeu")
    d = interface.DialogueRevoir(fenetre, sessions.lister("Mon Jeu")[0])
    d.show()
    g, i = random.Random(28), 0
    for _ in range(300):
        k, maj = g.choice((Qt.Key.Key_Left, Qt.Key.Key_Right)), g.random() < 0.3
        QTest.keyClick(d, k, Qt.KeyboardModifier.ShiftModifier if maj else Qt.KeyboardModifier.NoModifier)
        i = min(299, max(0, i + (75 if maj else 1) * (1 if k == Qt.Key.Key_Right else -1)))
        assert d.i == i
    QTest.keyClick(d, Qt.Key.Key_Home)
    QTest.keyClick(d, Qt.Key.Key_C)
    assert 0 < d.i < 100
    QTest.keyClick(d, Qt.Key.Key_R)
    QTest.keyClick(d, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(d, Qt.Key.Key_R)
    assert d.rates.sum() == 76
    temps = {}
    for k in range(d.vitesse.count()):
        d.vitesse.setCurrentIndex(k)
        temps[d.vitesse.currentData()] = d.minuteur.interval() / d.pas
    assert temps[0.5] > temps[1] > temps[2] > temps[4]
    QTest.keyClick(d, Qt.Key.Key_Home)
    QTest.keyClick(d, Qt.Key.Key_Space)
    fin = time.time() + 5
    while d.i <= 3:
        assert time.time() < fin
        QTest.qWait(20)
    QTest.keyClick(d, Qt.Key.Key_Space)
    assert not d.minuteur.isActive()
    d.garder_film(str(sessions.RACINE / "f.gif"))
    assert (sessions.RACINE / "f.gif").exists()
    d.accept()
    assert sessions.lister("Mon Jeu")[0]["images_ratees"] == 76


# 29
def test_la_page_analyses_dans_tous_les_sens(fenetre):  # noqa: F811
    """Filtres, notes, valeurs et suppressions au hasard : la page montre toujours la bonne partie."""
    for k in range(4):
        vie, ennemi, t, *_ = duel_simule(np.random.default_rng(k), 400)
        sessions.enregistrer("Mon Jeu", "robot" if k % 2 else "humain", np.zeros((400, 84, 84), np.uint8), t, np.arange(400) / 15, np.ones(400, int), NOMS,
                             np.full(400, 0.5) if k % 2 else np.array([]), None, 15, vie=vie, infos=[(VIE, vie), (ENNEMI, ennemi)])
    partie("robot", jeu="Mon Jeu")
    fenetre.jouer.fenetres.setCurrentIndex(1)
    fenetre.aller(1)
    a, g = fenetre.analyses, random.Random(29)
    for tour in range(120):
        x = g.random()
        if x < 0.4:
            a.filtre.setCurrentIndex(g.randrange(a.filtre.count()))
            assert all(interface.FILTRES[a.filtre.currentText()](s) for s in a.toutes) and a.liste.count() == len(a.toutes)
            assert (a.pile.currentIndex() == 0) == (not a.toutes)
        elif a.toutes:
            a.liste.setCurrentRow(g.randrange(len(a.toutes)))
            s = a.courante
            assert s is a.toutes[a.liste.currentRow()] and a.note.text() == s["note"] and a.valeur.currentData() == s["valeur"]
            assert a.t["donnes"].valeur.text() == (str(s["combat"]["donnes"]) if s["combat"] else "–")
            if x < 0.7:
                a.note.setText(f"note {tour}")
                a.noter()
                assert next(y for y in sessions.lister("Mon Jeu") if y["dossier"] == s["dossier"])["note"] == f"note {tour}"
            elif s["images_montrees"]:
                a.valeur.setCurrentIndex(g.randrange(3))
        if tour % 20 == 0:
            fenetre.grab()
    a.filtre.setCurrentIndex(0)
    a.garder_image(str(sessions.RACINE / "bilan.png"))
    with Image.open(sessions.RACINE / "bilan.png") as im:
        assert im.width > 500 and im.height > 900
    a.voir_progression()
    fenetre.grab()


# 30
def test_la_page_reglages(fenetre, monkeypatch, tmp_path_factory):  # noqa: F811
    monkeypatch.setattr(interface.QMessageBox, "question", lambda *a: interface.QMessageBox.StandardButton.Yes)
    for k in range(6):
        partie("robot", graine=k, jeu="Mon Jeu")
    partie("humain", jeu="Autre")
    reglages.changer_jeu("Mon Jeu", caractere="fonceur")
    f, r = fenetre, fenetre.reglages
    f.jouer.actualiser()
    f.jouer.fenetres.setCurrentIndex(1)
    assert f.jouer.caractere.currentData() == "fonceur"
    f.aller(2)
    assert r.table.rowCount() == 2 and r._jeu() == "Mon Jeu" and r.b_alleger.isEnabled()
    r.alleger()
    assert "libérés" in r.dit_jeux.text() and not r.b_alleger.isEnabled()
    zip_ = tmp_path_factory.mktemp("z") / "x.zip"
    r.exporter(str(zip_))
    r.importer(str(zip_))
    assert "Mon Jeu (2)" in r.dit_jeux.text() and r.table.rowCount() == 3
    zip_.write_bytes(b"rien")
    r.importer(str(zip_))
    assert "n'est pas une sauvegarde" in r.dit_jeux.text() and r.dit_jeux.property("erreur")
    r.copier("Autre")
    assert reglages.du_jeu("Autre")["caractere"] == "fonceur"
    r.touches["stop"].setCurrentIndex(r.touches["stop"].findData("F9"))       # déjà prise
    assert r.dit_touches.property("erreur") and reglages.charger()["stop"] == "F8"
    r.touches["stop"].setCurrentIndex(r.touches["stop"].findData("F4"))
    assert "F4" in f.jouer.b_stop.text() and "F4 : stop" in f.jouer.aide_jouer.text()
    for c, nom in ((r.sons, "sons"), (r.auto, "auto"), (r.doux, "doux")):
        avant = c.isChecked()
        c.click()
        assert reglages.charger()[nom] is not avant
    f.grab()


# 31
def test_il_retrouve_le_jeu_et_s_entraine_tout_seul(fenetre, monkeypatch):  # noqa: F811
    partie("humain", jeu="Mon Jeu à moi")
    reglages.changer(jeu="Mon Jeu à moi", fenetre="Mon Jeu", auto=True)
    f = interface.Fenetre()
    f.minuteur.stop()
    assert f.jouer.fenetres.currentData() == 1 and f.jouer.nom_jeu() == "Mon Jeu à moi"
    appels = []
    monkeypatch.setattr(f.moteur, "apprendre", appels.append)
    monkeypatch.setattr(f.moteur, "observer", lambda *a: None)
    f.jouer.observer()
    f.moteur.etat.derniere_session, f.moteur.etat.fini = "x", 1
    f.tic()
    assert appels == ["Mon Jeu à moi"]
    f.moteur.etat.fini = 2                  # une partie du robot, elle, ne relance rien
    f.tic()
    assert len(appels) == 1
    f.close()


# 32
def test_entrainement_doux_et_a_fond_apprennent_pareil(racine, monkeypatch):
    """Image claire : il faut sauter. Même en douceur, il l'apprend."""
    n, g = 900, np.random.default_rng(32)
    for doux in (False, True):
        jeu_ = f"Jeu {doux}"
        clair = np.repeat(g.random(n // 15) < 0.5, 15)
        im = np.where(clair[:, None, None], 200, 40).astype(np.uint8) + g.integers(0, 30, (n, 84, 84), np.uint8)
        t = np.zeros((n, len(NOMS)), np.uint8)
        t[:, NOMS.index("ESPACE")] = clair
        sessions.enregistrer(jeu_, "humain", im, t, np.arange(n) / 15, np.ones(n, int), NOMS, np.array([]), None, 15)
        c = cerveau.entrainer(jeu_, pas=250, doux=doux)
        assert cerveau.torch.get_num_threads() == (1 if doux else cerveau.COEURS)
        assert c.fidelite > 0.85


# 33
def test_il_joue_vraiment_avec_son_cerveau(jeu, monkeypatch):  # noqa: F811
    """Entraîné puis lancé pour de bon, sans rien remplacer : les trois caractères doivent jouer et enregistrer leur partie."""
    m, s = jeu
    for k in range(2):
        partie(graine=k)
    cerveau.entrainer("Jeu", pas=30).sauver("Jeu")
    for k, c in enumerate(reglages.CARACTERES, 1):
        reglages.changer_jeu("Jeu", caractere=c)
        s.f8 = False
        m.jouer(1, "Jeu")
        attendre(lambda: m.etat.duree > 2.5 or not m.occupe)
        s.f8 = True
        attendre(lambda: not m.occupe)
        assert not m.etat.erreur, m.etat.message
        assert sum(x["auteur"] == "robot" for x in sessions.lister("Jeu")) == k and not s.tenues()
        time.sleep(0.3)


# 34
def test_une_vieille_version_de_tes_parties_s_ouvre_encore(racine):
    """Les fichiers écrits avant cette version n'ont ni combat, ni note, ni valeur."""
    for k in range(3):
        d = partie("robot" if k else "humain", graine=k)
        f = d / "analyse.json"
        a = json.loads(f.read_text(encoding="utf8"))
        for cle in ("combat", "images_corrigees"):
            a.pop(cle)
        f.write_text(json.dumps(a), encoding="utf8")
    for s in sessions.lister("Jeu"):
        assert s["combat"] is None and s["note"] == "" and s["valeur"] == "normale" and not s["allegee"]
        assert analyses.remarques(s, []) and s["images_corrigees"] == (300 if s["auteur"] == "humain" else 0)
    assert archives.place()
    ancienne = infos.Zone(ENNEMI.nom, "info", "barre", (0, 0, 1, 1))
    infos.sauver("Jeu", [VIE, ancienne])
    assert [z.role for z in infos.charger("Jeu")] == ["vie", "ennemi"]       # le bilan des combats marche sans rien refaire
