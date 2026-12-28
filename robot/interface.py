"""Fenêtre principale : page Jouer et page Analyses."""
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import analyses, experts, sessions
from .analyses import format_duree, nombre
from .cerveau import Cerveau
from .graphiques import NOM, BarresTouches, CarteActivite, Chronologie
from .moteur import IPS, Capteur, Moteur
from .systeme import creer_systeme
from .touches import NOMS, etiquette
from .vie import Jauge

STYLE = """
* { font-family: "Segoe UI", "Inter", "DejaVu Sans"; font-size: 13px; color: #efefef; }
QMainWindow, QDialog, QScrollArea, #page { background: #0b0b0b; border: 0; }
#barre { background: #131313; border-right: 1px solid #262626; }
#logo { font-size: 20px; font-weight: 700; }
#titre { font-size: 22px; font-weight: 600; }
#carte { background: #191919; border: 1px solid #262626; border-radius: 12px; }
#carte[courante="true"] { border: 1px solid #338ced; }
#soustitre { font-size: 14px; font-weight: 600; }
#doux { color: #9c9c9c; }
#valeur { font-size: 24px; font-weight: 600; }
#etat { font-size: 14px; }
#etat[erreur="true"] { color: #f18a59; }
#ecran { background: #0b0b0b; border-radius: 8px; color: #9c9c9c; }
QPushButton { background: #262626; border: 1px solid #363636; border-radius: 8px; padding: 8px 14px; }
QPushButton:hover { background: #303030; }
QPushButton:focus { border: 1px solid #84b9f3; }
QPushButton:disabled { color: #6b6b6b; background: #1c1c1c; border-color: #262626; }
QPushButton#principal { background: #1b64be; border-color: #1b64be; font-weight: 600; }
QPushButton#principal:hover { background: #2370cd; }
QPushButton#principal:disabled { background: #1c1c1c; border-color: #262626; color: #6b6b6b; }
QPushButton#stop { background: #b52f30; border-color: #b52f30; font-weight: 600; }
QPushButton#stop:hover { background: #dc3c3d; }
QPushButton#stop:disabled { background: #1c1c1c; border-color: #262626; color: #6b6b6b; }
QPushButton#nav { text-align: left; background: transparent; border: 0; padding: 10px 14px; font-size: 14px; }
QPushButton#nav:hover { background: #1f1f1f; }
QPushButton#nav:checked { background: #262626; font-weight: 600; }
QComboBox { background: #262626; border: 1px solid #363636; border-radius: 8px; padding: 7px 10px; }
QComboBox:focus { border-color: #84b9f3; }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView { background: #262626; border: 1px solid #363636; selection-background-color: #1b64be; }
QProgressBar { background: #0e2a4d; border: 0; border-radius: 4px; max-height: 8px; min-height: 8px; }
QProgressBar::chunk { background: #338ced; border-radius: 4px; }
QListWidget { background: transparent; border: 0; outline: 0; }
QListWidget::item { border-radius: 8px; padding: 8px 10px; margin-bottom: 2px; }
QListWidget::item:hover { background: #1f1f1f; }
QListWidget::item:selected { background: #262626; }
QTableWidget { background: transparent; border: 0; gridline-color: #303030; }
QHeaderView::section { background: #191919; color: #9c9c9c; border: 0; border-bottom: 1px solid #474747; padding: 6px; }
QToolTip { background: #262626; color: #efefef; border: 1px solid #474747; padding: 6px; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #363636; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
"""


def texte(contenu="", nom="", retour=False):
    t = QLabel(contenu)
    t.setObjectName(nom)
    t.setWordWrap(retour)
    t.setTextFormat(Qt.TextFormat.PlainText)
    return t


def qui(s):
    return "Bot expert" if s["expert"] else NOM[s["auteur"]]


def bouton(contenu, action, nom=""):
    b = QPushButton(contenu)
    b.setObjectName(nom)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda: action())
    return b


def changer(widget, propriete, valeur):
    if widget.property(propriete) != valeur:
        widget.setProperty(propriete, valeur)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class Carte(QFrame):
    def __init__(self, titre="", sous=""):
        super().__init__()
        self.setObjectName("carte")
        self.corps = QVBoxLayout(self)
        self.corps.setContentsMargins(16, 14, 16, 14)
        self.corps.setSpacing(8)
        self.titre = texte(titre, "soustitre")
        if titre:
            self.corps.addWidget(self.titre)
        if sous:
            self.corps.addWidget(texte(sous, "doux", True))


class Tuile(Carte):
    def __init__(self, nom):
        super().__init__()
        self.corps.setSpacing(2)
        self.valeur = texte("–", "valeur")
        self.corps.addWidget(texte(nom, "doux"))
        self.corps.addWidget(self.valeur)


def en_pixmap(image):
    octets = image.tobytes()
    return QPixmap.fromImage(QImage(octets, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888))


class ChoixZone(QLabel):
    """Capture du jeu sur laquelle on trace un rectangle à la souris."""

    def __init__(self, image, taille_max, fini):
        super().__init__()
        self.setPixmap(en_pixmap(image).scaled(taille_max, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        self.setFixedSize(self.pixmap().size())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.debut, self.zone, self.fini = None, QRect(), fini

    def mousePressEvent(self, e):
        self.debut, self.zone = e.position().toPoint(), QRect()
        self.update()

    def mouseMoveEvent(self, e):
        if self.debut is not None:
            self.zone = QRect(self.debut, e.position().toPoint()).normalized() & self.rect()
            self.update()

    def mouseReleaseEvent(self, _):
        self.debut = None
        self.fini()

    def fractions(self):
        l, h, z = self.width(), self.height(), self.zone
        return z.x() / l, z.y() / h, (z.x() + z.width()) / l, (z.y() + z.height()) / h

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.zone.isEmpty():
            p = QPainter(self)
            p.setPen(QPen(QColor("#0b0b0b"), 4))
            p.drawRect(self.zone)
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawRect(self.zone)


class DialogueVie(QDialog):
    def __init__(self, parent, image):
        super().__init__(parent)
        self.setWindowTitle("Ta barre de vie")
        self.image, self.jauge = image, None
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)
        v.addWidget(texte("Entoure ta barre de vie à la souris", "soustitre"))
        v.addWidget(texte("Au plus près de la barre ou des cœurs, sans le reste. Ta vie doit être pleine, ou presque.",
                          "doux", True))
        place = (parent.screen() if parent else QApplication.primaryScreen()).availableSize()
        self.choix = ChoixZone(image, QSize(int(place.width() * 0.75), int(place.height() * 0.65)), self._tracee)
        v.addWidget(self.choix)
        self.etat = texte("", "etat", True)
        v.addWidget(self.etat)
        ligne = QHBoxLayout()
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        self.ok = bouton("C'est bon", self.accept, "principal")
        self.ok.setEnabled(False)
        ligne.addWidget(self.ok)
        v.addLayout(ligne)

    def _tracee(self):
        self.jauge = None
        z = self.choix.zone
        if z.width() >= 6 and z.height() >= 2:
            try:
                self.jauge = Jauge.etalonner(self.image, self.choix.fractions())
                self.etat.setText("Barre repérée !")
            except ValueError as x:
                self.etat.setText(str(x))
        else:
            self.etat.setText("Trop petit : clique, garde appuyé et tire un rectangle.")
        changer(self.etat, "erreur", self.jauge is None)
        self.ok.setEnabled(self.jauge is not None)


class Ecran(QLabel):
    """Aperçu du jeu, redimensionné sans déformer."""

    def __init__(self):
        super().__init__("L'aperçu du jeu s'affichera ici")
        self.setObjectName("ecran")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(320, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def montrer(self, image):
        self.setPixmap(en_pixmap(image).scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))


class PageJouer(QWidget):
    def __init__(self, moteur, systeme):
        super().__init__()
        self.setObjectName("page")
        self.moteur, self.systeme = moteur, systeme
        self.apercu_vu, self.nom_auto = None, ""
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(14)
        v.addWidget(texte("Jouer", "titre"))

        choix = Carte()
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        self.fenetres, self.jeu = QComboBox(), QComboBox()
        self.jeu.setEditable(True)
        self.jeu.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.jeu.lineEdit().setPlaceholderText("Nom du jeu")
        for c in (self.fenetres, self.jeu):
            c.setMinimumWidth(120)
            c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        g.addWidget(texte("Fenêtre du jeu", "doux"), 0, 0)
        g.addWidget(texte("Nom du profil (un cerveau par jeu)", "doux"), 0, 2)
        g.addWidget(self.fenetres, 1, 0)
        self.b_actualiser = bouton("Actualiser", self.actualiser)
        g.addWidget(self.b_actualiser, 1, 1)
        g.addWidget(self.jeu, 1, 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(2, 1)
        choix.corps.addLayout(g)
        vie = QHBoxLayout()
        self.info_vie = texte("", "doux", True)
        self.b_vie = bouton("Montrer ma barre de vie", self.montrer_vie)
        vie.addWidget(self.info_vie, 1)
        vie.addWidget(self.b_vie)
        choix.corps.addLayout(vie)
        v.addWidget(choix)

        milieu = QHBoxLayout()
        milieu.setSpacing(14)
        vue = Carte()
        self.ecran = Ecran()
        vue.corps.addWidget(self.ecran, 1)
        self.etat = texte("Choisis la fenêtre du jeu pour commencer.", "etat", True)
        vue.corps.addWidget(self.etat)
        self.barre = QProgressBar()
        self.barre.setRange(0, 1000)
        self.barre.setTextVisible(False)
        self.barre.hide()
        vue.corps.addWidget(self.barre)
        milieu.addWidget(vue, 3)

        etapes = QVBoxLayout()
        etapes.setSpacing(10)
        self.c_voir = Carte("1. Montre-lui", "Joue 10 minutes ou plus. F2 : oups.")
        self.b_voir = bouton("Regarde-moi jouer", self.observer, "principal")
        self.c_apprendre = Carte("2. Il s'entraîne")
        self.infos = texte("", "doux", True)
        self.c_apprendre.corps.addWidget(self.infos)
        self.b_apprendre = bouton("Entraîne-toi", self.apprendre, "principal")
        self.c_jouer = Carte("3. Il joue", "F9 : corrige-le. F2 : oups. F8 : stop.")
        self.joueur = QComboBox()
        self.joueur.currentIndexChanged.connect(lambda _: self.boutons())
        self.c_jouer.corps.addWidget(self.joueur)
        self.b_jouer = bouton("À toi de jouer !", self.jouer, "principal")
        for c, b in ((self.c_voir, self.b_voir), (self.c_apprendre, self.b_apprendre),
                     (self.c_jouer, self.b_jouer)):
            c.corps.addWidget(b)
            etapes.addWidget(c)
        self.b_stop = bouton("Arrêter (F8)", moteur.arreter, "stop")
        etapes.addWidget(self.b_stop)
        etapes.addStretch()
        colonne = QWidget()
        colonne.setLayout(etapes)
        etapes.setContentsMargins(0, 0, 0, 0)
        colonne.setFixedWidth(290)
        milieu.addWidget(colonne)
        v.addLayout(milieu, 1)

        ligne = QHBoxLayout()
        ligne.setSpacing(14)
        self.t_duree, self.t_appuis = Tuile("Temps joué"), Tuile("Appuis par minute")
        self.t_certitude, self.t_touches = Tuile("Certitude du robot"), Tuile("Touches enfoncées")
        self.t_coups = Tuile("Coups reçus")
        for t in (self.t_duree, self.t_coups, self.t_appuis, self.t_certitude, self.t_touches):
            ligne.addWidget(t, 1)
        v.addLayout(ligne)

        self.fenetres.currentIndexChanged.connect(self._proposer_nom)
        self.jeu.currentTextChanged.connect(lambda _: self.rafraichir())
        self.actualiser()

    # --- choix du jeu ---
    def actualiser(self):
        avant = self.fenetres.currentData()
        self.fenetres.blockSignals(True)
        self.fenetres.clear()
        self.fenetres.addItem("Choisir une fenêtre…", None)
        for i, titre in self.systeme.lister_fenetres():
            self.fenetres.addItem(titre, i)
        self.fenetres.setCurrentIndex(max(0, self.fenetres.findData(avant)))
        self.fenetres.blockSignals(False)
        nom = self.jeu.currentText()
        self.jeu.blockSignals(True)
        self.jeu.clear()
        self.jeu.addItems(sessions.lister_jeux())
        self.jeu.setCurrentText(nom)
        self.jeu.blockSignals(False)
        self._proposer_nom()

    def _proposer_nom(self):
        # Ne remplace pas un nom choisi à la main.
        if self.fenetres.currentData() is not None and self.jeu.currentText() in ("", self.nom_auto):
            self.nom_auto = sessions.nettoyer_nom(self.fenetres.currentText())
            self.jeu.setCurrentText(self.nom_auto)
        self.rafraichir()

    def nom_jeu(self):
        n = self.jeu.currentText().strip()
        return sessions.nettoyer_nom(n) if n else ""

    def rafraichir(self):
        """Relit le disque : à appeler quand le jeu change ou qu'une tâche se termine."""
        jeu = self.nom_jeu()
        vues = sum(s["images_humaines"] for s in sessions.lister(jeu)) if jeu else 0
        self.a_des_parties = vues > 0
        self.a_un_cerveau = bool(jeu) and Cerveau.chemin(jeu).exists()
        if vues:
            t = f"{format_duree(vues / IPS)} de jeu à étudier."
            if self.a_un_cerveau:
                c = Cerveau.charger(jeu)
                t += f"\nFidélité à ton style : {c.fidelite * 100:.0f} %."
                if c.images_vues < vues:
                    t += "\nDu nouveau l'attend : entraîne-le !"
        else:
            t = "Aucune partie à étudier pour l'instant."
        self.infos.setText(t)
        self.a_sa_vie = bool(jeu) and sessions.fichier_vie(jeu).exists()
        self.info_vie.setText(
            "Je surveille ta barre de vie : chaque coup reçu devient une leçon." if self.a_sa_vie else
            "Je connais déjà la barre de vie de ce jeu, rien à régler." if jeu and experts.connait_la_vie(jeu) else
            "Montre-moi ta barre de vie : je saurai quand tu prends un coup, et je ne referai pas la même erreur.")
        self.b_vie.setText("Changer" if self.a_sa_vie else "Montrer ma barre de vie")
        choix = [("Robot qui apprend", "robot")] * self.a_un_cerveau
        choix += [("Bot expert", "expert")] * bool(jeu and experts.trouver(jeu))
        avant = self.joueur.currentData()
        self.joueur.blockSignals(True)
        self.joueur.clear()
        for titre, cle in choix or [("Personne n'est prêt", None)]:
            self.joueur.addItem(titre, cle)
        self.joueur.setCurrentIndex(max(0, self.joueur.findData(avant)))
        self.joueur.blockSignals(False)
        self.boutons()

    def boutons(self):
        libre, fen, jeu = not self.moteur.occupe, self.fenetres.currentData() is not None, bool(self.nom_jeu())
        self.b_voir.setEnabled(libre and fen and jeu)
        self.b_vie.setEnabled(libre and fen and jeu)
        self.b_apprendre.setEnabled(libre and self.a_des_parties)
        self.b_jouer.setEnabled(libre and fen and self.joueur.currentData() is not None)
        self.b_stop.setEnabled(not libre)
        for w in (self.fenetres, self.jeu, self.b_actualiser, self.joueur):
            w.setEnabled(libre)

    # --- actions ---
    def montrer_vie(self):
        fen = self.fenetres.currentData()
        self.systeme.activer(fen)
        QTimer.singleShot(500, lambda: self._capturer_vie(fen))  # le temps que le jeu passe devant

    def _capturer_vie(self, fen):
        zone = self.systeme.zone(fen) if self.systeme.existe(fen) else None
        image = Capteur().capturer(zone) if zone else None
        self.window().activateWindow()
        if image is None:
            self.moteur.etat.message = "Je ne vois pas la fenêtre du jeu. Est-elle réduite ou fermée ?"
            return
        d = DialogueVie(self.window(), image)
        if d.exec() == QDialog.DialogCode.Accepted:
            d.jauge.sauver(sessions.fichier_vie(self.nom_jeu()))
            self.rafraichir()

    def observer(self):
        self.moteur.observer(self.fenetres.currentData(), self.nom_jeu())
        self.boutons()

    def apprendre(self):
        self.moteur.apprendre(self.nom_jeu())
        self.boutons()

    def jouer(self):
        action = self.moteur.jouer_expert if self.joueur.currentData() == "expert" else self.moteur.jouer
        action(self.fenetres.currentData(), self.nom_jeu())
        self.boutons()

    # --- affichage en direct ---
    def tic(self):
        e = self.moteur.etat
        if e.mode == "repos":
            message = e.message or "Choisis la fenêtre du jeu pour commencer."
        elif e.message:
            message = e.message
        elif e.mode == "apprentissage":
            message = f"Entraînement en cours : {e.progres * 100:.0f} %."
        elif e.en_pause:
            message = "En pause : clique dans la fenêtre du jeu pour reprendre."
        elif e.mode == "observation":
            message = "Je te regarde jouer… F2 si tu te loupes, F8 quand tu as fini."
        elif e.main_humaine:
            message = "Tu as la main, je prends des notes. F2 si tu te loupes, F9 pour me la rendre."
        else:
            message = "Je joue ! F9 pour me corriger, F8 pour m'arrêter."
        if e.oups and e.mode in ("observation", "jeu"):
            message += f" Ratés oubliés : {e.oups:.0f} s."
        self.etat.setText(message)
        changer(self.etat, "erreur", e.erreur)
        for c, m in ((self.c_voir, "observation"), (self.c_apprendre, "apprentissage"), (self.c_jouer, "jeu")):
            changer(c, "courante", e.mode == m)
        self.barre.setVisible(e.mode == "apprentissage")
        self.barre.setValue(int(e.progres * 1000))
        if e.apercu is not None and e.apercu is not self.apercu_vu:
            self.apercu_vu = e.apercu
            self.ecran.montrer(e.apercu)
        if e.mode in ("observation", "jeu"):
            self.t_duree.valeur.setText(format_duree(e.duree))
            self.t_appuis.valeur.setText(nombre(e.appuis_minute))
            self.t_coups.valeur.setText("–" if e.coups is None else str(e.coups))
            self.t_certitude.valeur.setText("–" if e.certitude is None else f"{e.certitude * 100:.0f} %")
            self.t_touches.valeur.setText("  ".join(etiquette(n) for n in NOMS if n in e.touches) or "–")
        elif self.t_touches.valeur.text() != "–":
            self.t_touches.valeur.setText("–")


class GalerieCoups(QWidget):
    """Les coups les plus douloureux : l'écran juste avant, l'heure, la perte et les touches tenues."""
    COLONNES, MAXI = 3, 6

    def __init__(self):
        super().__init__()
        self.grille = QGridLayout(self)
        self.grille.setContentsMargins(0, 0, 0, 0)
        self.grille.setSpacing(14)
        for c in range(self.COLONNES):
            self.grille.setColumnStretch(c, 1)

    def montrer(self, coups, dossier):
        while self.grille.count():
            w = self.grille.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        pires = sorted(sorted(coups, key=lambda c: -c["perte"])[:self.MAXI], key=lambda c: c["image"])
        for k, c in enumerate(pires):
            case = QWidget()
            v = QVBoxLayout(case)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(6)
            image = QPixmap(str(Path(dossier) / c["capture"])) if c["capture"] else QPixmap()
            if not image.isNull():
                vue = QLabel()
                vue.setPixmap(image.scaledToWidth(205, Qt.TransformationMode.SmoothTransformation))
                v.addWidget(vue)
            v.addWidget(texte(f"À {format_duree(c['temps'])} : {nombre(c['perte'])} % de vie en moins"))
            tenues = " + ".join(etiquette(t) for t in c["touches"]) or "rien"
            v.addWidget(texte(f"Touches tenues juste avant : {tenues}", "doux", True))
            v.addStretch()
            self.grille.addWidget(case, k // self.COLONNES, k % self.COLONNES)


class PageAnalyses(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.toutes, self.courante = [], None
        h = QHBoxLayout(self)
        h.setContentsMargins(24, 20, 0, 20)
        h.setSpacing(14)

        gauche = QVBoxLayout()
        gauche.setSpacing(12)
        gauche.addWidget(texte("Analyses", "titre"))
        self.jeux = QComboBox()
        self.jeux.currentTextChanged.connect(lambda _: self._charger_liste())
        gauche.addWidget(self.jeux)
        self.liste = QListWidget()
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.liste.currentRowChanged.connect(self._montrer)
        gauche.addWidget(self.liste, 1)
        self.b_suppr = bouton("Supprimer cette session", self.supprimer)
        gauche.addWidget(self.b_suppr)
        col = QWidget()
        col.setLayout(gauche)
        gauche.setContentsMargins(0, 0, 0, 0)
        col.setFixedWidth(230)
        h.addWidget(col)

        contenu = QWidget()
        contenu.setObjectName("page")
        v = QVBoxLayout(contenu)
        v.setContentsMargins(0, 0, 24, 0)
        v.setSpacing(14)
        self.entete = texte("", "soustitre")
        v.addWidget(self.entete)
        tuiles = QHBoxLayout()
        tuiles.setSpacing(14)
        self.t = {k: Tuile(n) for k, n in (("duree", "Temps joué"), ("coups", "Coups reçus"), ("appuis", "Appuis par minute"),
                                          ("actif", "Temps actif"), ("dernier", "Certitude moyenne"))}
        for t in self.t.values():
            tuiles.addWidget(t, 1)
        v.addLayout(tuiles)

        r = Carte("Ce qu'il faut retenir")
        self.remarques = texte("", "", True)
        r.corps.addWidget(self.remarques)
        v.addWidget(r)

        self.c_coups = Carte("Où et comment les coups sont tombés",
                             "L'écran juste avant les coups qui ont fait le plus mal")
        self.g_coups = GalerieCoups()
        self.c_coups.corps.addWidget(self.g_coups)
        v.addWidget(self.c_coups)

        rythme = Carte("Rythme de jeu", "Appuis par minute au fil de la session")
        self.g_appuis = Chronologie("appuis par minute")
        rythme.corps.addWidget(self.g_appuis, 1)
        action = Carte("Action à l'écran", "Quantité de changement dans l'image, en %")
        self.g_mouvement = Chronologie("% de changement", 1)
        action.corps.addWidget(self.g_mouvement, 1)
        ligne = QHBoxLayout()
        ligne.setSpacing(14)
        ligne.addWidget(rythme, 1)
        ligne.addWidget(action, 1)
        v.addLayout(ligne)

        touches = Carte("Touches utilisées")
        self.sous_touches = texte("", "doux", True)
        touches.corps.addWidget(self.sous_touches)
        self.g_touches = BarresTouches()
        touches.corps.addWidget(self.g_touches)
        touches.corps.addStretch()
        carte = Carte("Où ça bouge", "Les zones de l'écran les plus animées")
        self.g_carte = CarteActivite()
        carte.corps.addWidget(self.g_carte, 1)
        ligne = QHBoxLayout()
        ligne.setSpacing(14)
        ligne.addWidget(touches, 1)
        ligne.addWidget(carte, 1)
        v.addLayout(ligne)

        detail = Carte()
        self.b_table = bouton("Voir le tableau des touches", self._basculer_table)
        detail.corps.addWidget(self.b_table, 0, Qt.AlignmentFlag.AlignLeft)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Touche", "Appuis", "Enfoncée (% du temps)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.hide()
        detail.corps.addWidget(self.table)
        v.addWidget(detail)
        v.addStretch()

        defile = QScrollArea()
        defile.setWidgetResizable(True)
        defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        defile.setWidget(contenu)
        self.vide = texte("Aucune session pour l'instant.\nVa dans « Jouer » et montre-lui de quoi tu es capable !",
                          "doux")
        self.vide.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pile = QStackedWidget()
        self.pile.addWidget(self.vide)
        self.pile.addWidget(defile)
        h.addWidget(self.pile, 1)

    def ouvrir(self, jeu=""):
        jeu = jeu or self.jeux.currentText()
        self.jeux.blockSignals(True)
        self.jeux.clear()
        self.jeux.addItems(sessions.lister_jeux())
        self.jeux.setCurrentIndex(max(0, self.jeux.findText(jeu)))
        self.jeux.blockSignals(False)
        self._charger_liste()

    def _charger_liste(self):
        self.toutes = sessions.lister(self.jeux.currentText())[::-1] if self.jeux.currentText() else []
        self.liste.blockSignals(True)
        self.liste.clear()
        for s in self.toutes:
            quand = datetime.fromisoformat(s["date"])
            i = QListWidgetItem(f"{qui(s)}, {format_duree(s['duree'])}\n{quand:%d/%m/%Y à %H:%M}")
            i.setSizeHint(QSize(0, 54))
            self.liste.addItem(i)
        self.liste.blockSignals(False)
        self.b_suppr.setEnabled(bool(self.toutes))
        self.pile.setCurrentIndex(1 if self.toutes else 0)
        if self.toutes:
            self.liste.setCurrentRow(0)
            self._montrer(0)

    def _montrer(self, rang):
        if not 0 <= rang < len(self.toutes):
            return
        s = self.courante = self.toutes[rang]
        auteur = s["auteur"]
        autre = "robot" if auteur == "humain" else "humain"
        autres = [a for a in self.toutes if a["auteur"] == autre and not a["expert"]]
        quand = datetime.fromisoformat(s["date"])
        self.entete.setText(f"{'Ta partie' if auteur == 'humain' else 'Partie du bot expert' if s['expert'] else 'Partie du robot'} du {quand:%d/%m/%Y à %H:%M}")
        self.t["duree"].valeur.setText(format_duree(s["duree"]))
        self.t["appuis"].valeur.setText(nombre(s["appuis_minute"]))
        self.t["coups"].setVisible(s["coups"] is not None)
        self.t["coups"].valeur.setText(str(len(s["coups"] or [])))
        self.c_coups.setVisible(bool(s["coups"]))
        self.g_coups.montrer(s["coups"] or [], s["dossier"])
        self.t["actif"].valeur.setText(f"{nombre(s['temps_actif'])} %")
        self.t["dernier"].setVisible(s["certitude"] is not None)
        self.t["dernier"].valeur.setText(f"{nombre(s['certitude'] or 0)} %")
        self.remarques.setText("\n".join(analyses.remarques(s, autres)))
        self.g_appuis.montrer(s["chrono_appuis"], s["tranche_s"], auteur)
        self.g_mouvement.montrer(s["chrono_mouvement"], s["tranche_s"], auteur)
        series = [(auteur, analyses.profil([s]))]
        if autres:
            series.append((autre, analyses.profil(autres)))
            series.sort(key=lambda x: x[0])  # toi d'abord, le robot ensuite
        self.sous_touches.setText("Part du temps où chaque touche est enfoncée" + (
            f", face à la moyenne {'du robot' if autre == 'robot' else 'de tes parties'}" if autres else ""))
        self.g_touches.montrer(series)
        self.g_carte.montrer(s["carte"], str(Path(s["dossier"]) / "ecran.jpg"))
        self.table.setRowCount(len(s["touches"]))
        for i, t in enumerate(s["touches"]):
            for j, x in enumerate((etiquette(t["nom"]), str(t["appuis"]), nombre(t["tenue"], 1))):
                self.table.setItem(i, j, QTableWidgetItem(x))
        self.table.setFixedHeight(36 + 30 * len(s["touches"]))

    def _basculer_table(self):
        montrer = self.table.isHidden()
        self.table.setVisible(montrer)
        self.b_table.setText("Masquer le tableau" if montrer else "Voir le tableau des touches")

    def supprimer(self):
        if self.courante and QMessageBox.question(
                self, "Supprimer", "Supprimer définitivement cette session ?") == QMessageBox.StandardButton.Yes:
            sessions.supprimer(self.courante["dossier"])
            self.ouvrir()


class Fenetre(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RBT-TAS")
        self.resize(1180, 780)
        self.moteur = Moteur()
        self.fini_vu = 0
        self.jouer, self.analyses = PageJouer(self.moteur, creer_systeme()), PageAnalyses()
        self.pages = QStackedWidget()
        self.pages.addWidget(self.jouer)
        self.pages.addWidget(self.analyses)

        barre = QWidget()
        barre.setObjectName("barre")
        barre.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        barre.setFixedWidth(180)
        b = QVBoxLayout(barre)
        b.setContentsMargins(12, 22, 12, 16)
        logo = texte("RBT-TAS", "logo")
        logo.setContentsMargins(12, 0, 0, 12)
        b.addWidget(logo)
        self.nav = [bouton("Jouer", lambda: self.aller(0), "nav"),
                    bouton("Analyses", lambda: self.aller(1), "nav")]
        for n in self.nav:
            n.setCheckable(True)
            b.addWidget(n)
        b.addStretch()
        note = texte("Jeux solo uniquement : en ligne, c'est le ban.", "doux", True)
        note.setContentsMargins(12, 0, 0, 0)
        b.addWidget(note)

        centre = QWidget()
        h = QHBoxLayout(centre)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(barre)
        h.addWidget(self.pages, 1)
        self.setCentralWidget(centre)
        self.aller(0)
        self.minuteur = QTimer(self, interval=100, timeout=self.tic)
        self.minuteur.start()

    def aller(self, i):
        self.pages.setCurrentIndex(i)
        for k, n in enumerate(self.nav):
            n.setChecked(k == i)
        if i == 1:
            self.analyses.ouvrir(self.jouer.nom_jeu())

    def tic(self):
        self.jouer.tic()
        e = self.moteur.etat
        if e.fini != self.fini_vu and not self.moteur.occupe:
            self.fini_vu = e.fini
            self.jouer.rafraichir()
            if e.derniere_session:  # une partie vient de finir : place aux analyses
                self.aller(1)

    def closeEvent(self, ev):
        self.moteur.arreter(attendre=True)  # relâche les touches et sauve la session
        ev.accept()


def lancer():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    f = Fenetre()
    f.show()
    return app.exec()
