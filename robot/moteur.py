"""Les boucles qui tournent en arrière-plan : observer, apprendre, jouer.

L'interface lit simplement `moteur.etat` plusieurs fois par seconde.
"""
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field

import mss
import numpy as np
from PIL import Image

from . import carte, consignes, ecrit, experts, garde, infos, manette, questions, raisons, sessions, souvenirs
from .cerveau import IPS, PILE, Cerveau, DonneesInsuffisantes, en_pause, entrainer
from .systeme import creer_systeme
from .touches import CLICS, NOMS
from .vie import coups

TAILLE = 84
OUPS = 3 * IPS      # F2 efface les 3 dernières secondes
MAX_VUES = 80       # captures de coups gardées par session
MAX_MINUTES = 45  # au-delà, la session prendrait trop de mémoire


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
    pense: str = ""             # pourquoi le robot fait ce qu'il fait
    progres: float = 0.0
    reste: float = None         # secondes d'entraînement encore à faire, une fois estimées
    apercu: Image.Image | None = None
    derniere_session: str | None = None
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


class Moteur:
    def __init__(self):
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
                e.message, e.erreur = f"Aïe, une erreur : {x}", True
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

        c = entrainer(jeu, progres, self._stop.is_set)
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
        reflexion, pile, dit = raisons.Reflexion.du_jeu(jeu), deque(maxlen=PILE), 0.0
        memoire, carnet, vus = souvenirs.Souvenirs.du_jeu(jeu), questions.Carnet(), dict(reflexion.bilan)
        if memoire:
            memoire.ajouter(questions.ecrans_connus(jeu))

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
                vus.update(reflexion.bilan)
                if reflexion.pense:
                    self.etat.pense, dit = reflexion.pense, t
                elif perdu:
                    self.etat.pense = "Tu ne m'as jamais montré ça : je ne sais pas quoi faire. F9 pour me montrer."
                elif t - dit > 2:       # le temps de lire
                    self.etat.pense = ""
            return touches, certitude, vise

        self._obeir(fenetre, jeu, decider)
        self.etat.message += reflexion.bilan_ecrit() + guide.bilan_ecrit()
        if self.etat.perdu >= 3:
            self.etat.message += f" J'étais perdu pendant {self.etat.perdu:.0f} s."
        if self.etat.derniere_session:
            self.etat.questions = n = questions.preparer(jeu, carnet, self.etat.derniere_session)
            if n:
                self.etat.message += f" J'ai {n} question{'s' if n > 1 else ''} pour toi !"

    def _jouer_expert(self, fenetre, jeu):
        expert = experts.charger(jeu)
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
            return touches, certitude, vise

        try:
            self._boucle(fenetre, jeu, corrige, expert)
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
                self.etat.message = "À toi ! F9 pour que je reprenne la mission."
                return set(), None, None
            choix = mission.decider(image, reprise)
            self.etat.message = mission.dit
            if mission.resultat:
                self._stop.set()
            return choix

        self._boucle(fenetre, jeu, decider, True)
        self.etat.message = mission.resultat or "Mission interrompue."

    def _boucle(self, fenetre, jeu, decider, expert=False, en_garde=False):
        """Boucle commune. Sans `decider` on note les touches du joueur, avec on joue.

        En jeu, F9 rend la main au joueur puis la reprend : ses corrections
        servent ensuite d'exemples, pile là où le robot se trompait.
        """
        e, sys_, capteur = self.etat, creer_systeme(), Capteur()
        pad, traduction, pad_vu = manette.Manette(), manette.charger(jeu), False
        images, touches, temps, segments, certitudes, humain, rates, souris = [], [], [], [], [], [], [], []
        lecteur, zone_vie, lectures, film, vues = None, None, [], deque(maxlen=IPS), []
        avant, f9_avant, f2_avant, dernier_oups = set(), False, False, -99
        e.main_humaine = decider is None
        recents = deque()
        tenues, segment, en_cours, ecran = set(), 0, False, None
        depart = prochain = time.perf_counter()
        raison = ""

        def relacher():
            for t in list(tenues):
                sys_.envoyer(t, False)
            tenues.clear()

        sys_.arret_demande()  # oublie un vieil appui sur F8 ou F9
        sys_.reprise_enfoncee()
        sys_.oups_enfoncee()
        sys_.activer(fenetre)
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
                    continue
                f9 = sys_.reprise_enfoncee()
                if decider and f9 and not f9_avant:
                    relacher()
                    e.main_humaine = not e.main_humaine
                    sys_.touches_enfoncees(NOMS)
                f9_avant = f9
                f2 = sys_.oups_enfoncee()
                if f2 and not f2_avant:
                    # Deux appuis de suite : on remonte 3 secondes plus loin.
                    fin = len(rates)
                    if fin - dernier_oups < IPS:
                        while fin and (rates[fin - 1] or not humain[fin - 1] or fin > dernier_oups):
                            fin -= 1
                    for k in range(max(0, fin - OUPS), len(rates)):
                        rates[k] = humain[k]
                    dernier_oups = len(rates)
                    e.oups = sum(rates) / IPS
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
                        certitudes.append(certitude)
                        e.certitude = certitude
                else:
                    voulues = sys_.touches_enfoncees(NOMS)
                    if voulues & CLICS and not self._curseur_dans(sys_, zone):
                        voulues -= CLICS
                    boutons = pad.tenues()
                    pad_vu |= bool(boutons)
                    voulues |= manette.traduire(boutons, traduction)

                lectures.append([np.nan if v is None else v for v in lues.values()])
                if zone_vie:
                    if len(images) % 3 == 0:
                        film.append((len(images), image.resize((400, max(1, round(400 * image.height / image.width))),
                                                               Image.Resampling.BILINEAR, reducing_gap=1.5)))
                x, y = sys_.curseur()
                x, y = (x - zone[0]) / zone[2], (y - zone[1]) / zone[3]
                souris.append((x, y) if 0 <= x < 1 and 0 <= y < 1 else (np.nan, np.nan))
                images.append(petite)
                touches.append([n in voulues for n in NOMS])
                humain.append(e.main_humaine)
                rates.append(False)
                temps.append(maintenant - depart)
                segments.append(segment)

                recents.extend([maintenant] * len(voulues - avant))
                while recents and recents[0] < maintenant - 10:
                    recents.popleft()
                avant = set(voulues)
                e.touches = avant
                e.duree = len(images) / IPS
                if zone_vie and len(images) % IPS == 0:
                    self._compter_coups(self._vies(lecteur, zone_vie, lectures), zone_vie, film, vues)
                e.appuis_minute = len(recents) * 60 / min(10, max(e.duree, 1))
                if len(images) % 3 == 1:
                    image.thumbnail((640, 640), Image.Resampling.BILINEAR, reducing_gap=1.5)
                    e.apercu = image
                    if ecran is None or len(images) % (IPS * 20) == 1:
                        ecran = image
                if len(images) >= MAX_MINUTES * 60 * IPS:
                    raison = f"Limite de {MAX_MINUTES} minutes atteinte. "
                    break
        finally:
            relacher()
            vies = self._vies(lecteur, zone_vie, lectures) if zone_vie and images else None
            if vies is not None:
                self._compter_coups(vies, zone_vie, film, vues)
            if len(images) >= IPS * 2:
                e.message = "Sauvegarde de la session…"
                e.derniere_session = str(sessions.enregistrer(
                    jeu, "robot" if decider else "humain", np.stack(images),
                    np.array(touches, np.uint8), np.array(temps), np.array(segments), NOMS,
                    np.array(certitudes, np.float32), ecran, IPS, np.array(humain), expert,
                    np.array(rates), vies, vues,
                    bool(zone_vie) and zone_vie.type == "nombre",
                    list(zip(lecteur.zones, np.array(lectures, np.float32).T)), souris, en_garde))
                e.message = raison + "Session enregistrée."
                if not decider and not np.any(touches):
                    e.message += (" Mais aucun bouton de ta manette ne correspond à une touche : règle ça dans « Ma manette »."
                                  if pad_vu else " Mais je n'ai vu aucune touche, elle ne m'apprendra rien. Tu jouais à la "
                                                 "manette ? Vérifie dans « Ma manette » que je la vois.")
            else:
                e.message = raison + "Session trop courte, je ne la garde pas."

    @staticmethod
    def _vies(lecteur, zone_vie, lectures):
        return np.array([l[lecteur.zones.index(zone_vie)] for l in lectures], np.float32)

    def _compter_coups(self, vies, zone_vie, film, vues):
        """Met à jour le compteur et garde l'écran d'un tiers de seconde avant chaque nouveau coup."""
        recus = [i for i, _ in coups(vies, zone_vie.type == "nombre")]
        self.etat.coups = len(recus)
        for i in recus:
            if film and i - 5 >= film[0][0] and len(vues) < MAX_VUES and not any(abs(i - k) < 6 for k, _ in vues):
                vues.append((i, min(film, key=lambda f: abs(f[0] - (i - 5)))[1]))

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
