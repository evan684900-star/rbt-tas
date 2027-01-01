"""Les boucles qui tournent en arrière-plan : observer, apprendre, jouer.

L'interface lit simplement `moteur.etat` plusieurs fois par seconde.
"""
import shutil
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field

import mss
import numpy as np
from PIL import Image

from . import but, carte, consignes, diagnostic, ecrit, experts, garde, ia, infos, manette, questions, raisons, reglages, sessions, sons, souvenirs
from .cerveau import IPS, PILE, Cerveau, DonneesInsuffisantes, cadences, en_pause, entrainer
from .secours import Secours
from .systeme import creer_systeme
from .touches import CLICS, NOMS, etiquette
from .vie import coups

TAILLE = 84
OUPS = 3 * IPS      # F2 efface les 3 dernières secondes
MAX_VUES = 80       # captures de coups gardées par session
MAX_MINUTES = 45    # au-delà, la partie est rangée en plusieurs morceaux : tout garder en mémoire serait trop lourd
ABRI = 60 * IPS     # la partie en cours est mise à l'abri chaque minute
PLACE = 150_000_000 # octets libres exigés avant de commencer


@dataclass
class Etat:
    mode: str = "repos"         # repos, observation, apprentissage, jeu
    message: str = ""
    erreur: bool = False
    main_humaine: bool = False  # le joueur a repris la main avec F9
    oups: float = 0.0           # secondes marquées comme ratées
    coups: int | None = None    # coups reçus, None si la barre de vie n'est pas réglée
    infos: list = field(default_factory=list)  # [(zone, valeur ou None)] lues à l'écran
    en_pause: bool = False      # la fenêtre du jeu n'est pas au premier plan
    duree: float = 0.0
    appuis_minute: float = 0.0
    touches: set = field(default_factory=set)
    certitude: float | None = None
    perdu: float = 0.0          # secondes passées devant des écrans que le joueur n'a jamais montrés
    alerte: str = ""            # ce qui empêche le robot de bien voir
    pense: str = ""             # pourquoi le robot fait ce qu'il fait
    progres: float = 0.0
    reste: float = None         # secondes d'entraînement encore à faire, une fois estimées
    apercu: Image.Image | None = None
    derniere_session: str | None = None
    but: object = None          # le but suivi avec l'IA, ou None
    ia: str = ""                # où en est l'IA : « 3/60 », ou ce qui l'empêche d'aider
    questions: int = 0          # ce que le robot veut demander après sa partie
    fini: int = 0               # augmente à chaque fin de tâche


class Capteur:
    def __init__(self):
        self.mss = mss.mss()

    def capturer(self, zone):
        x, y, l, h = zone
        brut = self.mss.grab({"left": x, "top": y, "width": l, "height": h})
        return Image.frombytes("RGB", brut.size, brut.bgra, "raw", "BGRX")

    @staticmethod
    def reduire(image):
        petite = image.resize((TAILLE, TAILLE), Image.Resampling.BILINEAR, reducing_gap=2.0)
        return np.asarray(petite.convert("L"), np.uint8)


def _verifier_place():
    racine = sessions.RACINE if sessions.RACINE.exists() else sessions.RACINE.parent
    if shutil.disk_usage(racine).free < PLACE:
        raise DonneesInsuffisantes("Il ne reste presque plus de place sur le disque. Va dans « Réglages », « Faire de la place », ou supprime "
                                   "des fichiers, sinon la partie serait perdue.")


class Prise:
    """Tout ce qui est noté pendant une partie."""

    def __init__(self, jeu, auteur, expert, garde):
        self.jeu, self.auteur, self.expert, self.garde = jeu, auteur, expert, garde
        self.images, self.touches, self.temps, self.segments, self.humain, self.rates = [], [], [], [], [], []
        self.souris, self.lectures, self.certitudes = [], [], []
        self.film, self.vues, self.ecran = deque(maxlen=IPS), [], None
        self.zones, self.zone_vie, self.secours, self.erreur, self.dossier = [], None, None, None, None
        self.avant, self.coups_avant, self.oups_avant = 0.0, 0, 0.0     # ce que comptaient les morceaux précédents

    def ouvrir(self, zones, zone_vie):
        self.zones, self.zone_vie = zones, zone_vie
        self.secours = Secours(self.jeu, self.auteur, NOMS, zones, IPS, self.expert, self.garde)

    def suite(self):
        """Un nouveau morceau de la même partie."""
        p = Prise(self.jeu, self.auteur, self.expert, self.garde)
        p.avant, p.oups_avant = self.avant + len(self.images) / IPS, self.oups_avant + sum(self.rates) / IPS
        p.coups_avant = self.coups_avant + (self.compter_coups() if self.zone_vie else 0)
        p.ouvrir(self.zones, self.zone_vie)
        return p

    def noter(self, image, touches, temps, segment, humain, souris, lues):
        self.images.append(image)
        self.touches.append(touches)
        self.temps.append(temps)
        self.segments.append(segment)
        self.humain.append(humain)
        self.rates.append(False)
        self.souris.append(souris)
        self.lectures.append(lues)

    def abriter(self):
        if self.secours:
            self.secours.abriter(images=self.images, touches=self.touches, temps=self.temps, segments=self.segments, humain=self.humain,
                                 rates=self.rates, souris=self.souris, lectures=self.lectures)

    def jeter(self):
        if self.secours:
            self.secours.finir()

    def _vies(self):
        return np.array([l[self.zones.index(self.zone_vie)] for l in self.lectures], np.float32)

    def compter_coups(self):
        """Nombre de coups reçus. Garde aussi l'écran d'un tiers de seconde avant chaque nouveau coup."""
        recus = [i for i, _ in coups(self._vies(), self.zone_vie.type == "nombre")]
        for i in recus:
            if self.film and i - 5 >= self.film[0][0] and len(self.vues) < MAX_VUES and not any(abs(i - k) < 6 for k, _ in self.vues):
                self.vues.append((i, min(self.film, key=lambda f: abs(f[0] - (i - 5)))[1]))
        return len(recus)

    def enregistrer(self):
        """Renvoie le dossier, ou None si le disque refuse : les morceaux à l'abri restent alors pour la prochaine fois."""
        try:
            self.dossier = str(sessions.enregistrer(
                self.jeu, self.auteur, np.stack(self.images), np.array(self.touches, np.uint8), np.array(self.temps),
                np.array(self.segments), NOMS, np.array(self.certitudes, np.float32), self.ecran, IPS, np.array(self.humain), self.expert,
                np.array(self.rates), self._vies() if self.zone_vie else None, self.vues, bool(self.zone_vie) and self.zone_vie.type == "nombre",
                list(zip(self.zones, np.array(self.lectures, np.float32).T)), self.souris, self.garde))
        except OSError as x:
            self.erreur = x
            self.abriter()
            self.secours.finir(garder=True)
            return None
        self.secours.finir()
        return self.dossier


class Moteur:
    def __init__(self):
        self._guide_ia = None       # celui qui suit le but avec l'IA, pendant une partie
        self.etat = Etat()
        self._stop = threading.Event()
        self._fil = None

    @property
    def occupe(self):
        return self._fil is not None and self._fil.is_alive()

    def arreter(self, attendre=False):
        self._stop.set()
        if attendre:
            self.attendre()

    def attendre(self):
        if self._fil:
            self._fil.join()

    def observer(self, fenetre, jeu):
        self._lancer("observation", self._boucle, fenetre, jeu, None)

    def jouer(self, fenetre, jeu):
        self._lancer("jeu", self._jouer, fenetre, jeu)

    def jouer_expert(self, fenetre, jeu):
        self._lancer("jeu", self._jouer_expert, fenetre, jeu)

    def garder(self, fenetre, jeu):
        self._lancer("jeu", self._garder, fenetre, jeu)

    def chercher(self, fenetre, jeu, mission):
        self._lancer("jeu", self._chercher, fenetre, jeu, mission)

    def apprendre(self, jeu):
        self._lancer("apprentissage", self._apprendre, jeu)

    def _lancer(self, mode, cible, *args):
        if self.occupe:
            return
        self._stop.clear()
        self.etat = Etat(mode=mode, fini=self.etat.fini)

        def tourner():
            e = self.etat
            try:
                cible(*args)
            except DonneesInsuffisantes as x:
                e.message, e.erreur = str(x), True
            except Exception as x:  # l'appli doit survivre et dire ce qui cloche
                traceback.print_exc()
                diagnostic.noter_erreur(mode)
                e.message, e.erreur = f"Aïe, une erreur : {x}. Clique sur « Tout vérifier » dans « Réglages » pour copier le rapport.", True
            e.mode, e.touches = "repos", set()
            e.fini += 1

        self._fil = threading.Thread(target=tourner, daemon=True)
        self._fil.start()

    def _apprendre(self, jeu):
        e = self.etat

        debut, depart = time.monotonic(), []

        def progres(part):
            e.progres = part
            passe = time.monotonic() - debut
            if not depart:          # un entraînement repris ne part pas de zéro
                depart.append(part)
            if passe > 5 and part > depart[0]:
                e.reste = passe * (1 - part) / (part - depart[0])

        c = entrainer(jeu, progres, self._stop.is_set, doux=reglages.charger()["doux"])
        trouvees = [] if c is None else raisons.comprendre(jeu, self._stop.is_set)
        if c is not None:
            carte.Carte.du_jeu(jeu, self._stop.is_set)      # prête d'avance : il jouera sans attendre
        if c is None:
            part = en_pause(jeu)
            e.message = (f"Entraînement en pause à {part * 100:.0f} %. Clique sur « Entraîne-toi » pour le reprendre là."
                         if part else "Entraînement arrêté.")
            return
        e.message = (("J'ai appris !" if c.meilleur else "Mon ancien cerveau reste meilleur sur les passages de contrôle : je le garde.")
                     + ("" if c.fidelite is None else f" Fidélité à ton style : {c.fidelite * 100:.0f} %." if c.meilleur else "")
                     + (f" Tu réagis en {c.retard / IPS:.2f} s environ, j'en tiens compte.".replace(".", ",", 1) if c.retard else "")
                     + (f" J'ai écarté {c.ecartees / IPS:.0f} s de ratés." if c.ecartees else "")
                     + (f" Je vise à {c.precision * 100:.0f} % de l'écran près." if c.precision is not None else "")
                     + (f" Coups reçus étudiés : {c.coups}." if c.coups else "")
                     + (f" J'ai compris {len(trouvees)} de tes raisons." if len(trouvees) > 1 else
                        " J'ai compris une de tes raisons." if trouvees else ""))

    def _jouer(self, fenetre, jeu):
        cerveau = Cerveau.charger(jeu)
        if cerveau is None:
            raise DonneesInsuffisantes("Je n'ai encore rien appris sur ce jeu.")
        if not raisons.existe(jeu):     # entraîné avec une version qui ne cherchait pas les raisons
            self.etat.message = "Je réfléchis à tes parties…"
            raisons.comprendre(jeu, self._stop.is_set)
            self.etat.message = ""
        self.etat.message = "Je regarde ma carte…"
        guide = carte.Guide.du_jeu(jeu, self._stop.is_set)
        self.etat.message = ""
        cerveau.leger()
        cerveau.audace = reglages.CARACTERES[reglages.du_jeu(jeu)["caractere"]]
        cerveau.cadences = cadences(jeu)
        reflexion, pile, dit = raisons.Reflexion.du_jeu(jeu), deque(maxlen=PILE), 0.0
        memoire, carnet, vus = souvenirs.Souvenirs.du_jeu(jeu), questions.Carnet(), dict(reflexion.bilan)
        if memoire:
            memoire.ajouter(questions.ecrans_connus(jeu))
        pilote = self._guide_ia = self._pilote(jeu)
        vise_ia, self._perdu_vu = None, 0.0
        aide = f"Tu ne m'as jamais montré ça : je ne sais pas quoi faire. {reglages.touche('reprise')} pour me montrer."

        def decider(image, petite, reprise, lues):
            nonlocal dit
            if reprise:
                pile.clear()
                cerveau.oublier()
            pile.append(petite)
            while len(pile) < PILE:
                pile.append(petite)
            perdu = prudent = False
            if reprise or self.etat.main_humaine:
                reflexion.reprendre()
                guide.reprendre()
                if pilote:
                    pilote.reprendre()
                if memoire:
                    memoire.reprendre()
            elif memoire:
                perdu = self._perdu = memoire.regarder(petite, time.perf_counter())
                prudent = memoire.prudent(time.perf_counter())
                self.etat.perdu += perdu / IPS
                if perdu:
                    carnet.noter("inconnu", image, petite, 1 / IPS)
            touches, certitude, vise = cerveau.decider(np.stack(pile), lues, prudent)
            if not self.etat.main_humaine:
                t = time.perf_counter()
                vie = next((z.nom for z, _ in self.etat.infos if z.role == "vie"), None)
                touches = reflexion.appliquer(touches, petite, {z.nom: v for z, v in self.etat.infos}, t, vie)
                if guide.actif and not reflexion.occupe(t):
                    touches = guide.appliquer(touches, petite, t, t < reflexion.sortie[0])
                    reflexion.pense = guide.pense or reflexion.pense
                if reflexion.bilan["figes"] > vus["figes"]:
                    carnet.noter("bloque", image, petite)
                if reflexion.bilan["boucles"] > vus["boucles"]:
                    carnet.noter("boucle", image, petite, touche=reflexion.bloquees[-1][1])
                if pilote:
                    touches, vise_ia = self._suivre(pilote, touches, image, t, reflexion, vus, perdu)
                    vise = vise_ia or vise
                vus.update(reflexion.bilan)
                if pilote and pilote.file and t - pilote.dernier < 12:
                    self.etat.pense, dit = pilote.pense, t
                elif reflexion.pense:
                    self.etat.pense, dit = reflexion.pense, t
                elif perdu:
                    self.etat.pense = aide
                elif t - dit > 2:       # le temps de lire
                    self.etat.pense = ""
            return touches, certitude, vise

        try:
            self._obeir(fenetre, jeu, decider)
        finally:
            self._guide_ia = None
        self.etat.message += reflexion.bilan_ecrit() + guide.bilan_ecrit() + (pilote.bilan_ecrit() if pilote else "")
        if self.etat.perdu >= 3:
            self.etat.message += f" J'étais perdu pendant {self.etat.perdu:.0f} s."
        if self.etat.derniere_session:
            self.etat.questions = n = questions.preparer(jeu, carnet, self.etat.derniere_session)
            if n:
                self.etat.message += f" J'ai {n} question{'s' if n > 1 else ''} pour toi !"

    def _pilote(self, jeu):
        """Celui qui suit le but du joueur avec l'IA, ou None s'il n'y a ni but ni clé."""
        b, r = but.charger(jeu), reglages.charger()
        self.etat.but, pourquoi = None, but.eteinte(jeu)
        self.etat.ia = f"IA éteinte : {pourquoi}" if pourquoi and but.voulue(jeu) else ""
        if pourquoi:
            return None
        self.etat.but = b
        return but.Pilote(jeu, b, r["ia_rythme"], r["ia_maxi"])

    def _suivre(self, pilote, touches, image, t, reflexion, vus, perdu):
        """Les conseils de l'IA. Si quelque chose cloche de ce côté, la partie continue sans elle."""
        if pilote.casse:
            return touches, None
        try:
            return self._conseiller(pilote, touches, image, t, reflexion, vus, perdu)
        except Exception as x:
            pilote.casse, pilote.file = True, []
            pilote.souci = self.etat.ia = f"L'IA m'a embrouillé ({type(x).__name__}), je continue sans elle."
            return touches, None

    def _conseiller(self, pilote, touches, image, t, reflexion, vus, perdu):
        b = reflexion.bilan
        if b["figes"] > vus["figes"]:
            pilote.coince("il est coincé, l'écran ne change plus")
        elif b["boucles"] > vus["boucles"]:
            pilote.coince(f"il insiste sur {etiquette(reflexion.bloquees[-1][1])} et rien ne change")
        elif perdu and self.etat.perdu > self._perdu_vu + 4:
            self._perdu_vu = self.etat.perdu
            pilote.coince("le joueur ne lui a jamais montré cet écran")
        pilote.regarder(image, t)
        self.etat.ia = pilote.souci or f"{pilote.questions} sur {pilote.maxi}"
        if reflexion.occupe(t):
            return touches, None
        return pilote.appliquer(touches, t, reflexion.coup)

    def _jouer_expert(self, fenetre, jeu):
        expert = experts.charger(jeu)
        if but.voulue(jeu):
            self.etat.ia = "IA éteinte : le bot expert joue sans elle. Pour suivre ton but, choisis « Robot qui apprend »."
        self._obeir(fenetre, jeu, lambda image, petite, reprise, lues: (expert(np.asarray(image)), None, None), True)

    def _obeir(self, fenetre, jeu, decider, expert=False):
        """Boucle de jeu où les consignes écrites du joueur corrigent les décisions du robot."""
        c, dit = questions.completer(jeu, consignes.Consignes.du_jeu(jeu)), 0.0
        self._perdu = False
        yeux = ecrit.Yeux() if any(r.lit for r in c.regles) else None

        def corrige(image, petite, reprise, lues):
            nonlocal dit
            touches, certitude, vise = decider(image, petite, reprise, lues)
            if c.regles and not self.etat.main_humaine:
                t = time.perf_counter()
                if yeux:
                    yeux.montrer(image, t)
                c.perdu, c.photo = self._perdu, image
                touches = c.appliquer(touches, {z.nom: v for z, v in self.etat.infos}, t, yeux, petite)
                vise = c.vise or vise
                if c.dit:
                    self.etat.pense, dit = c.dit, t
                elif expert and t - dit > 2:    # le temps de lire
                    self.etat.pense = ""
                if c.arret:
                    self._stop.set()
            if self._guide_ia:
                self._guide_ia.tenues = set(touches)        # ses consignes ont pu changer ce que l'IA voulait
            return touches, certitude, vise

        try:
            self._boucle(fenetre, jeu, corrige, expert, minutes=reglages.charger()["duree"])
        finally:
            if yeux:
                yeux.fermer()
        if yeux and yeux.erreur:
            self.etat.message += f" Je n'ai pas réussi à lire l'écran : {yeux.erreur}"
        if c.arret:
            self.etat.message = f"Je me suis arrêté, comme demandé : {c.arret}"

    def _garder(self, fenetre, jeu):
        reglage = garde.charger(jeu)
        if not reglage.exemples:
            raise DonneesInsuffisantes("Montre-moi d'abord sur quoi tirer.")
        g = garde.Garde(reglage)
        self._boucle(fenetre, jeu, lambda image, petite, reprise, lues: g.decider(image, reprise), True, True)
        vus = ", ".join(f"{n} fois {nom}" for nom, n in g.alertes.items()) or "rien à signaler"
        self.etat.message += f" Garde terminée : {vus}."

    def _chercher(self, fenetre, jeu, mission):
        def decider(image, petite, reprise, lues):
            if self.etat.main_humaine:
                mission.pause()
                self.etat.message = f"À toi ! {reglages.touche('reprise')} pour que je reprenne la mission."
                return set(), None, None
            choix = mission.decider(image, reprise)
            self.etat.message = mission.dit
            if mission.resultat:
                self._stop.set()
            return choix

        self._boucle(fenetre, jeu, decider, True)
        self.etat.message = mission.resultat or "Mission interrompue."

    def _boucle(self, fenetre, jeu, decider, expert=False, en_garde=False, minutes=0):
        """Boucle commune. Sans `decider` on note les touches du joueur, avec on joue.

        En jeu, la touche « reprendre la main » donne le clavier au joueur puis le reprend : ses corrections
        servent ensuite d'exemples, pile là où le robot se trompait. minutes : durée de la partie, 0 sans limite.
        """
        e, sys_, capteur, regles = self.etat, creer_systeme(), Capteur(), reglages.charger()
        _verifier_place()
        pad, traduction, pad_vu = manette.Manette(), manette.charger(jeu), False
        p, faites, rangements = Prise(jeu, "robot" if decider else "humain", expert, en_garde), 0, []
        lecteur, zone_vie = None, None
        avant, f9_avant, f2_avant, dernier_oups = set(), False, False, -99
        e.main_humaine = decider is None
        recents, rythme = deque(), deque(maxlen=5 * IPS)
        tenues, segment, en_cours, unies, uniformes = set(), 0, False, 0, 0
        depart = prochain = time.perf_counter()
        raison, sonnee = "", -99.0

        def son(nom):
            sons.jouer(nom, regles["sons"])

        def relacher():
            for t in list(tenues):
                sys_.envoyer(t, False)
            tenues.clear()

        sys_.arret_demande()  # oublie un vieil appui sur nos touches
        sys_.reprise_enfoncee()
        sys_.oups_enfoncee()
        sys_.activer(fenetre)
        son("depart")
        try:
            while not self._stop.is_set():
                prochain += 1 / IPS
                attente = prochain - time.perf_counter()
                if attente > 0:
                    time.sleep(attente)
                else:
                    prochain = time.perf_counter()
                if sys_.arret_demande():
                    break
                if not sys_.existe(fenetre):
                    raison = "La fenêtre du jeu s'est fermée. "
                    break
                zone = sys_.zone(fenetre)
                if zone is None or not sys_.est_active(fenetre):
                    # Jamais de touche lue ni envoyée en dehors du jeu.
                    relacher()
                    e.en_pause, e.touches, en_cours = True, set(), False
                    rythme.clear()
                    continue
                f9 = sys_.reprise_enfoncee()
                if decider and f9 and not f9_avant:
                    relacher()
                    e.main_humaine = not e.main_humaine
                    son("a_toi" if e.main_humaine else "a_moi")
                    sys_.touches_enfoncees(NOMS)
                f9_avant = f9
                f2 = sys_.oups_enfoncee()
                if f2 and not f2_avant:
                    # Deux appuis de suite : on remonte 3 secondes plus loin.
                    fin = len(p.rates)
                    if fin - dernier_oups < IPS:
                        while fin and (p.rates[fin - 1] or not p.humain[fin - 1] or fin > dernier_oups):
                            fin -= 1
                    for k in range(max(0, fin - OUPS), len(p.rates)):
                        p.rates[k] = p.humain[k]
                    dernier_oups = len(p.rates)
                    e.oups = p.oups_avant + sum(p.rates) / IPS
                    son("oups")
                f2_avant = f2
                reprise = not en_cours
                if not en_cours:
                    en_cours, e.en_pause = True, False
                    segment += 1
                    avant = set()
                    sys_.touches_enfoncees(NOMS)  # oublie ce qui a été tapé ailleurs

                image = capteur.capturer(zone)
                petite = capteur.reduire(image)
                if lecteur is None:
                    lecteur = infos.Lecteur(infos.a_surveiller(jeu, image.size))
                    echelle = infos.Echelle(jeu, lecteur.zones)
                    zone_vie = next((z for z in lecteur.zones if z.role == "vie"), None)
                    p.ouvrir(lecteur.zones, zone_vie)
                lues = lecteur.lire(image)
                vraies = echelle.appliquer(lues)
                e.infos = [(z, vraies[z.nom]) for z in lecteur.zones]
                maintenant = time.perf_counter()
                if decider:
                    voulues, certitude, vise = decider(image, petite, reprise, lues)
                if not e.main_humaine:
                    if vise and sys_.est_active(fenetre) and not self._stop.is_set():
                        self._viser(sys_, zone, vise, bool((voulues - tenues) & CLICS))
                    if voulues & CLICS and not self._curseur_dans(sys_, zone):
                        voulues -= CLICS
                    # Le jeu a pu perdre le premier plan pendant la réflexion.
                    if not sys_.est_active(fenetre) or self._stop.is_set():
                        continue
                    for t in tenues - voulues:
                        sys_.envoyer(t, False)
                    for t in sorted(voulues - tenues, key=lambda t: t not in ("MAJ", "CTRL")):     # « Maj + E » : Maj d'abord
                        sys_.envoyer(t, True)
                    tenues.clear()
                    tenues.update(voulues)
                    if certitude is not None:
                        p.certitudes.append(certitude)
                        e.certitude = certitude
                else:
                    voulues = sys_.touches_enfoncees(NOMS)
                    if voulues & CLICS and not self._curseur_dans(sys_, zone):
                        voulues -= CLICS
                    boutons = pad.tenues()
                    pad_vu |= bool(boutons)
                    voulues |= manette.traduire(boutons, traduction)

                if zone_vie and len(p.images) % 3 == 0:
                    p.film.append((len(p.images), image.resize((400, max(1, round(400 * image.height / image.width))),
                                                               Image.Resampling.BILINEAR, reducing_gap=1.5)))
                x, y = sys_.curseur()
                x, y = (x - zone[0]) / zone[2], (y - zone[1]) / zone[3]
                p.noter(petite, [n in voulues for n in NOMS], maintenant - depart, segment, e.main_humaine,
                        (x, y) if 0 <= x < 1 and 0 <= y < 1 else (np.nan, np.nan), [np.nan if v is None else v for v in lues.values()])
                n = len(p.images)

                recents.extend([maintenant] * len(voulues - avant))
                while recents and recents[0] < maintenant - 10:
                    recents.popleft()
                avant = set(voulues)
                e.touches = avant
                e.duree = p.avant + n / IPS
                if zone_vie and n % IPS == 0:
                    e.coups = p.coups_avant + p.compter_coups()
                e.appuis_minute = len(recents) * 60 / min(10, max(e.duree, 1))

                rythme.append(maintenant)
                unie = int(petite.max()) - int(petite.min()) <= 3
                unies, uniformes = (unies + 1 if unie else 0), uniformes + unie
                alerte = ""
                if unies >= 5 * IPS:
                    alerte = ("Je ne vois qu'un écran noir ou uni. Mets le jeu en mode fenêtré, ou fenêtré sans bordure : "
                              "en vrai plein écran, Windows me cache l'image.")
                elif len(rythme) == rythme.maxlen and (maintenant - rythme[0]) > 1.3 * (len(rythme) - 1) / IPS:
                    alerte = (f"Ton PC a du mal à suivre : je vois {(len(rythme) - 1) / (maintenant - rythme[0]):.0f} images par seconde au lieu de "
                              f"{IPS}. Ferme d'autres applis ou réduis la fenêtre du jeu.")
                if alerte and not e.alerte and maintenant - sonnee > 60:    # prévenir, pas agacer
                    sonnee = maintenant
                    son("alerte")
                e.alerte = alerte

                if n % 3 == 1:
                    image.thumbnail((640, 640), Image.Resampling.BILINEAR, reducing_gap=1.5)
                    e.apercu = image
                    if p.ecran is None or n % (IPS * 20) == 1:
                        p.ecran = image
                if minutes and e.duree >= minutes * 60:
                    raison = f"J'ai joué {minutes} minutes, comme prévu. "
                    break
                if n % ABRI == 0:
                    p.abriter()
                if n >= MAX_MINUTES * 60 * IPS:
                    # Partie très longue : on range ce morceau à part et on continue sans s'arrêter.
                    p, plein = p.suite(), p
                    faites += 1
                    dernier_oups, depart = -99, time.perf_counter()
                    rangements.append(threading.Thread(target=plein.enregistrer))
                    rangements[-1].start()
        finally:
            relacher()
            e.alerte = ""
            for r in rangements:
                r.join()
            if len(p.images) >= IPS * 2:
                e.message = "Sauvegarde de la session…"
                if zone_vie:
                    e.coups = p.coups_avant + p.compter_coups()
                e.derniere_session = p.enregistrer()
                if p.erreur:
                    e.erreur = True
                    e.message = raison + ("Je n'ai pas réussi à enregistrer la partie : le disque est sans doute plein. Fais de la place, puis "
                                          "relance l'appli : je la retrouverai.")
                else:
                    e.message = raison + ("Session enregistrée." if not faites else f"Longue partie enregistrée en {faites + 1} morceaux.")
                if not decider and not np.any(p.touches) and not faites:
                    e.message += (" Mais aucun bouton de ta manette ne correspond à une touche : règle ça dans « Ma manette »."
                                  if pad_vu else " Mais je n'ai vu aucune touche, elle ne m'apprendra rien. Tu jouais à la "
                                                 "manette ? Vérifie dans « Ma manette » que je la vois.")
                elif uniformes > 0.9 * e.duree * IPS:
                    e.message += " Mais l'écran était noir ou uni presque tout le temps : passe le jeu en mode fenêtré et recommence."
            else:
                p.jeter()
                e.derniere_session = plein.dossier if faites else None
                e.message = raison + ("Session trop courte, je ne la garde pas." if not faites else "Longue partie enregistrée.")
            son("fin")

    @staticmethod
    def _viser(sys_, zone, vise, tout_de_suite):
        """Glisse vers le point visé, et s'y pose net au moment de cliquer."""
        x, y = sys_.curseur()
        dx, dy = zone[0] + vise[0] * zone[2] - x, zone[1] + vise[1] * zone[3] - y
        if tout_de_suite or max(abs(dx), abs(dy)) > 2:
            part = 1.0 if tout_de_suite else 0.6
            sys_.bouger(round(x + part * dx), round(y + part * dy))

    @staticmethod
    def _curseur_dans(sys_, zone):
        x, y = sys_.curseur()
        return zone[0] <= x < zone[0] + zone[2] and zone[1] <= y < zone[1] + zone[3]
