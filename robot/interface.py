"""Fenêtre principale : page Jouer et page Analyses."""
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import archives, but, carte, analyses, consignes, diagnostic, ecrit, experts, garde, ia, infos, manette, maj, missions, objets, partage, progression, questions, recettes, raisons, reglages, secours, sessions, souvenirs, stockage
from .analyses import format_duree, nombre
from .cerveau import Cerveau, en_pause
from .graphiques import NOM, BarresTouches, CarteActivite, Chronologie, Evolution, Frise
from .moteur import IPS, Capteur, Moteur
from .systeme import creer_systeme
from .touches import CLICS, NOMS, etiquette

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
#retour { color: #7fd1a0; }
#retour[erreur="true"] { color: #f18a59; }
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
QLineEdit#cherche, QSpinBox, QPlainTextEdit { background: #262626; border: 1px solid #363636; border-radius: 8px; padding: 7px 10px; }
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
QCheckBox { spacing: 10px; padding: 3px 0; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #5a5a5a; border-radius: 5px; background: #262626; }
QCheckBox::indicator:checked { background: #338ced; border-color: #338ced; image: url("COCHE"); }
QTableWidget::item:selected { background: #1f3f66; color: #efefef; }
QCheckBox::indicator:focus { border-color: #84b9f3; }
QToolTip { background: #262626; color: #efefef; border: 1px solid #474747; padding: 6px; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #363636; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
""".replace("COCHE", (Path(__file__).parent / "coche.png").as_posix())


def texte(contenu="", nom="", retour=False):
    t = QLabel(contenu)
    t.setObjectName(nom)
    t.setWordWrap(retour)
    t.setTextFormat(Qt.TextFormat.PlainText)
    return t


_touches = {}


def relire_raccourcis():
    d = reglages.charger()
    _touches.update({a: d[a] for a in reglages.ACTIONS})


def raccourcis(phrase):
    """Remplace {stop}, {reprise} et {oups} par les touches choisies dans les réglages."""
    if not _touches:
        relire_raccourcis()
    return phrase.format(**_touches)


def case(titre, coche, action):
    c = QCheckBox(titre)
    c.setChecked(coche)
    c.toggled.connect(action)
    return c


def choix_parmi(options, courant, action):
    """Menu déroulant : options est une liste de (titre, valeur)."""
    c = QComboBox()
    for titre, v in options:
        c.addItem(titre, v)
    c.setCurrentIndex(max(0, c.findData(courant)))
    c.currentIndexChanged.connect(lambda _: action(c.currentData()))
    return c


def octets(n):
    return f"{nombre(n / 1e9, 1)} Go" if n >= 1e9 else f"{n / 1e6:.0f} Mo"


def qui(s):
    return "Garde" if s["garde"] else "Bot expert" if s["expert"] else NOM[s["auteur"]]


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
        self.taille_max = taille_max
        self.photo(image)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.debut, self.zone, self.fini = None, QRect(), fini
        self.connues = []  # [(nom, zone)] déjà enregistrées

    def photo(self, image):
        self.setPixmap(en_pixmap(image).scaled(self.taille_max, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        self.setFixedSize(self.pixmap().size())

    def effacer(self):
        self.zone = QRect()
        self.update()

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
        p = QPainter(self)
        for nom, (g, t, d, b) in self.connues:
            r = QRect(round(g * self.width()), round(t * self.height()),
                      round((d - g) * self.width()), round((b - t) * self.height()))
            p.setPen(QPen(QColor("#84b9f3"), 2))
            p.drawRect(r)
            place = p.fontMetrics().boundingRect(nom).adjusted(-5, -2, 5, 2)
            place.moveTopLeft(r.bottomLeft())
            if place.bottom() > self.height():
                place.moveBottomLeft(r.topLeft())
            place.moveRight(min(place.right(), self.width() - 1))
            p.fillRect(place, QColor("#0b0b0b"))
            p.setPen(QColor("#ffffff"))
            p.drawText(place, Qt.AlignmentFlag.AlignCenter, nom)
        if not self.zone.isEmpty():
            p.setPen(QPen(QColor("#0b0b0b"), 4))
            p.drawRect(self.zone)
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawRect(self.zone)


def lecture(zone, valeur):
    """« Ma vie : 76 % », « Munitions : 29 »."""
    if valeur is None:
        return f"{zone.nom} : ?"
    return f"{zone.nom} : {valeur * 100:.0f} %" if zone.type == "barre" else f"{zone.nom} : {nombre(valeur)}"


class DialogueInfos(QDialog):
    """On entoure une info à l'écran, puis on lui dit ce que c'est."""
    PROPOSITIONS = (("Ma vie", "vie"), ("Vie de l'adversaire", "ennemi"), ("Munitions", "info"), ("Énergie", "info"), ("Score", "score"), ("Argent", "score"))

    def __init__(self, parent, image, zones):
        super().__init__(parent)
        self.setWindowTitle("Les infos à l'écran")
        self.image, self.zones, self.nouvelle = image, list(zones), None
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Entoure une info à la souris, puis dis-moi ce que c'est", "soustitre"))
        v.addWidget(texte("Un nombre, une barre ou des cœurs. Au plus près, sans le reste, et la barre bien remplie.",
                          "doux", True))
        place = (parent.screen() if parent else QApplication.primaryScreen()).availableSize()
        self.choix = ChoixZone(image, QSize(int(place.width() * 0.75), int(place.height() * 0.55)), self.essayer)
        v.addWidget(self.choix)

        self.nom, self.role, self.type = QComboBox(), QComboBox(), QComboBox()
        self.nom.setEditable(True)
        self.nom.addItems([n for n, _ in self.PROPOSITIONS])
        self.nom.setCurrentIndex(-1)
        self.nom.lineEdit().setPlaceholderText("C'est quoi ?")
        self.nom.currentTextChanged.connect(self._nommer)
        for cle, titre in infos.ROLES.items():
            self.role.addItem(titre, cle)
        for titre, cle in (("Lecture automatique", None), ("C'est un nombre", "nombre"), ("C'est une barre", "barre")):
            self.type.addItem(titre, cle)
        self.type.currentIndexChanged.connect(lambda _: self.essayer())
        self.b_ajouter = bouton("Ajouter", self.ajouter)
        ligne = QHBoxLayout()
        for w, part in ((self.nom, 2), (self.role, 3), (self.type, 2)):
            w.setMinimumWidth(100)
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            ligne.addWidget(w, part)
        ligne.addWidget(self.b_ajouter)
        v.addLayout(ligne)
        self.etat = texte("", "etat", True)
        v.addWidget(self.etat)
        contenu = QWidget()
        contenu.setObjectName("page")
        self.liste = QVBoxLayout(contenu)
        self.liste.setContentsMargins(0, 0, 8, 0)
        self.liste.setSpacing(6)
        self.defile = QScrollArea()
        self.defile.setWidgetResizable(True)
        self.defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.defile.setWidget(contenu)
        v.addWidget(self.defile)
        ligne = QHBoxLayout()
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        self.ok = bouton("Enregistrer", self.enregistrer, "principal")
        ligne.addWidget(self.ok)
        v.addLayout(ligne)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)  # Entrée dans le nom ne doit pas fermer la fenêtre
        self._lister()
        self._nommer("")

    def _nommer(self, nom):
        role = dict(self.PROPOSITIONS).get(nom.strip())
        if role:
            self.role.setCurrentIndex(self.role.findData(role))
        elif self.role.currentData() == "vie":
            self.role.setCurrentIndex(self.role.findData("info"))
        self.b_ajouter.setEnabled(self.nouvelle is not None and bool(nom.strip()))

    def _dire(self, message, erreur=False):
        self.etat.setText(message)
        changer(self.etat, "erreur", erreur)

    def essayer(self):
        """Lit tout de suite la zone tracée, pour que le joueur vérifie."""
        self.nouvelle = None
        z = self.choix.zone
        if z.isEmpty() and self.choix.debut is None and not self.etat.text():
            return
        if z.width() < 6 or z.height() < 2:
            self._dire("Trop petit : clique, garde appuyé et tire un rectangle.", True)
        else:
            try:
                self.nouvelle = infos.reperer(self.image, self.choix.fractions(), type_=self.type.currentData())
                v = self.nouvelle.lire(self.image)
                self._dire(f"Je lis le nombre {nombre(v, 0 if v == int(v) else 1)}. C'est bien ça ?"
                           if self.nouvelle.type == "nombre" else f"Je vois une barre remplie à {v * 100:.0f} %. C'est bien ça ?")
            except ValueError as x:
                self._dire(str(x), True)
        self._nommer(self.nom.currentText())

    def ajouter(self):
        nom, role = self.nom.currentText().strip()[:30], self.role.currentData()
        # Une seule vie, et un seul usage par nom : la nouvelle zone remplace l'ancienne.
        gardees = [z for z in self.zones if z.nom != nom and not (role == "vie" and z.role == "vie")]
        if len(gardees) >= infos.MAXI:
            self._dire(f"{infos.MAXI} infos maximum : retires-en une d'abord.", True)
            return
        self.nouvelle.nom, self.nouvelle.role = nom, role
        self.zones = gardees + [self.nouvelle]
        self.nouvelle = None
        self.choix.effacer()
        self.nom.setCurrentIndex(-1)
        self.nom.clearEditText()
        self._dire(f"« {nom} » ajouté. Entoure une autre info, ou enregistre.")
        self._lister()

    def enregistrer(self):
        if self.nouvelle is not None:  # entourée mais pas encore ajoutée : ne pas l'oublier
            if not self.nom.currentText().strip():
                self._dire("Dis-moi ce que c'est avant d'enregistrer.", True)
                self.nom.setFocus()
                return
            self.ajouter()
            if self.nouvelle is not None:
                return
        self.accept()

    def retirer(self, zone):
        self.zones.remove(zone)
        self._lister()

    def _lister(self):
        while self.liste.count():
            w = self.liste.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for z in self.zones:
            case = QWidget()
            h = QHBoxLayout(case)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(texte(lecture(z, z.lire(self.image))))
            h.addWidget(texte(infos.ROLES[z.role].split(" : ")[-1].capitalize(), "doux"), 1)
            b = bouton("Retirer", lambda z=z: self.retirer(z))
            b.setAutoDefault(False)
            h.addWidget(b)
            self.liste.addWidget(case)
        self.defile.setFixedHeight(min(3, len(self.zones)) * 40)
        self.defile.setVisible(bool(self.zones))
        self.choix.connues = [(z.nom, z.zone) for z in self.zones]
        self.choix.update()


class DialogueGarde(QDialog):
    """On montre au garde les monstres à abattre, la zone à surveiller et la touche de l'arme."""
    MONSTRE, AMI, ZONE, SIGNE = range(4)

    def __init__(self, parent, image, reglage, photographier=None):
        super().__init__(parent)
        self.setWindowTitle("La garde")
        self.image, self.photographier = image, photographier
        self.zone, self.exemples = tuple(reglage.zone), list(reglage.exemples)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Montre-moi sur quoi tirer", "soustitre"))
        v.addWidget(texte("Entoure un monstre de près, puis ajoute-le. Montre-le sous plusieurs poses : je le "
                          "reconnaîtrai mieux. Je ne tire que sur ce que tu m'as montré.", "doux", True))
        place = (parent.screen() if parent else QApplication.primaryScreen()).availableSize()
        self.choix = ChoixZone(image, QSize(int(place.width() * 0.75), int(place.height() * 0.5)), lambda: None)
        v.addWidget(self.choix)
        self.quoi, self.nom, self.arme = QComboBox(), QComboBox(), QComboBox()
        self.quoi.addItems(["Un monstre à abattre", "Un ami à ne jamais toucher", "La zone à surveiller", "Le signe « tir bloqué »"])
        self.quoi.currentIndexChanged.connect(lambda k: self.nom.setEnabled(k in (self.MONSTRE, self.AMI)))
        self.nom.setEditable(True)
        self.nom.lineEdit().setPlaceholderText("Son nom")
        self.nom.addItems(sorted({e.nom for e in self.exemples if not e.bloque}))
        self.nom.setCurrentIndex(-1)
        self.arme.addItem("Arme déjà en main", "")
        for n in NOMS:
            if n not in CLICS:
                self.arme.addItem(f"Sortir l'arme : {etiquette(n)}", n)
        self.arme.setCurrentIndex(max(0, self.arme.findData(reglage.arme)))
        ligne = QHBoxLayout()
        for w in (self.quoi, self.nom, self.arme):
            w.setMinimumWidth(100)
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            ligne.addWidget(w, 1)
        ligne.addWidget(bouton("Ajouter", self.ajouter))
        v.addLayout(ligne)
        self.etat = texte("", "etat", True)
        v.addWidget(self.etat)
        contenu = QWidget()
        contenu.setObjectName("page")
        self.liste = QHBoxLayout(contenu)
        self.liste.setContentsMargins(0, 0, 0, 0)
        self.defile = QScrollArea()
        self.defile.setWidgetResizable(True)
        self.defile.setFixedHeight(128)
        self.defile.setWidget(contenu)
        v.addWidget(self.defile)
        ligne = QHBoxLayout()
        self.b_photo = bouton("Nouvelle photo dans 3 s", self._nouvelle_photo)
        self.b_photo.setVisible(photographier is not None)
        ligne.addWidget(self.b_photo)
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        self.ok = bouton("Enregistrer", self.accept, "principal")
        ligne.addWidget(self.ok)
        v.addLayout(ligne)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self._lister()

    def reglage(self):
        return garde.Reglage(self.zone, self.arme.currentData(), self.exemples)

    def _dire(self, message, erreur=False):
        self.etat.setText(message)
        changer(self.etat, "erreur", erreur)

    def _nouvelle_photo(self):
        self._dire("Je prends la photo dans 3 secondes : arrange-toi pour que le monstre soit visible.")

        def recue(image):
            if image is None:
                return self._dire("Je ne vois pas la fenêtre du jeu.", True)
            self.image = image
            self.choix.photo(image)
            self.choix.effacer()
            self._dire("Photo prise !")

        self.photographier(3000, recue)

    def ajouter(self):
        quoi, nom = self.quoi.currentIndex(), self.nom.currentText().strip()[:30]
        z = self.choix.zone
        if z.width() < 4 or z.height() < 4:
            return self._dire("Entoure d'abord quelque chose sur la photo.", True)
        if quoi == self.ZONE:
            self.zone = self.choix.fractions()
            message = "Zone enregistrée : je ne surveillerai qu'elle."
        else:
            if quoi != self.SIGNE and not nom:
                return self._dire("Donne-lui un nom.", True)
            if len(self.exemples) >= garde.MAXI:
                return self._dire(f"{garde.MAXI} images maximum : retires-en une d'abord.", True)
            bloque, ami = quoi == self.SIGNE, quoi == self.AMI
            try:
                self.exemples.append(garde.nouvel_exemple(self.image, self.choix.fractions(),
                                                          "Tir bloqué" if bloque else nom, bloque, ami))
            except ValueError as x:
                return self._dire(str(x), True)
            message = "Si je vois ce signe, je ne tire pas." if bloque else f"Je ne tirerai pas si « {nom} » est dans ma ligne de mire." if ami else f"« {nom} » ajouté."
        self.choix.effacer()
        self._dire(message)
        self._lister()

    def retirer(self, exemple):
        self.exemples = [e for e in self.exemples if e is not exemple]
        self._lister()

    def _lister(self):
        while self.liste.count():
            w = self.liste.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for e in self.exemples:
            case = QWidget()
            h = QVBoxLayout(case)
            h.setContentsMargins(0, 0, 8, 0)
            h.setSpacing(4)
            vue = QLabel()
            vue.setPixmap(en_pixmap(e.image).scaled(QSize(90, 48), Qt.AspectRatioMode.KeepAspectRatio,
                                                    Qt.TransformationMode.SmoothTransformation))
            h.addWidget(vue)
            h.addWidget(texte(f"{e.nom} (ami)" if e.ami else e.nom, "doux"))
            b = bouton("Retirer", lambda e=e: self.retirer(e))
            b.setAutoDefault(False)
            h.addWidget(b)
            self.liste.addWidget(case)
        self.liste.addStretch()
        self.defile.setVisible(bool(self.exemples))
        entier = self.zone == (0.0, 0.0, 1.0, 1.0)
        self.choix.connues = [] if entier else [("Zone surveillée", self.zone)]
        self.choix.update()
        self.ok.setEnabled(any(not e.bloque and not e.ami for e in self.exemples))


class DialogueStockage(QDialog):
    """Ce que le robot a lu dans les stockages de TC2, avec une recherche par nom d'objet."""

    def __init__(self, parent, jeu, lecteur, image, photographier):
        super().__init__(parent)
        self.setWindowTitle("Mes stockages")
        self.resize(640, 620)
        self.jeu, self.lecteur, self.photographier = jeu, lecteur, photographier
        self.noms = {o.cle: o for o in lecteur.cles}
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Mes stockages", "soustitre"))
        v.addWidget(texte("Ouvre un stockage dans le jeu, donne-lui un nom ici, puis fais-le-moi lire. "
                          "Je retiens ce que j'ai vu, mais je ne vois pas les changements tant que je ne le relis pas.",
                          "doux", True))
        ligne = QHBoxLayout()
        self.nom = QComboBox()
        self.nom.setEditable(True)
        self.nom.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        connus = sorted(stockage.souvenirs(jeu))
        self.nom.addItems(connus)
        k = 1
        while f"Stockage {k}" in connus:
            k += 1
        self.nom.setCurrentText(f"Stockage {k}")
        ligne.addWidget(self.nom, 1)
        ligne.addWidget(bouton("Lire dans 3 s", self.relire, "principal"))
        v.addLayout(ligne)
        self.etat = texte("", "etat", True)
        v.addWidget(self.etat)
        self.cherche = QLineEdit()
        self.cherche.setObjectName("cherche")
        self.cherche.setPlaceholderText("Je cherche… (par exemple : gras)")
        self.cherche.textChanged.connect(lambda _: self.lister())
        v.addWidget(self.cherche)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Objet", "Quantité", "Où"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.table, 1)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.lister()
        self.lire(image)

    def _dire(self, message, erreur=False):
        self.etat.setText(message)
        changer(self.etat, "erreur", erreur)

    def relire(self):
        self._dire("Je regarde dans 3 secondes : laisse le stockage ouvert et la souris à côté.")
        self.photographier(3000, self.lire)

    def lire(self, image):
        cases = self.lecteur.lire(image) if image is not None else []
        if not cases:
            return self._dire("Je ne vois pas de stockage ouvert à l'écran.", True)
        nom = self.nom.currentText().strip()[:40] or "Stockage"
        stockage.retenir(self.jeu, nom, stockage.resumer(cases))
        if self.nom.findText(nom) < 0:
            self.nom.addItem(nom)
        pleines = [c for c in cases if not c.vide]
        rates = sum(c.objet is None for c in pleines)
        self._dire(f"« {nom} » : {len(pleines)} cases remplies" + (f", dont {rates} que je n'ai pas reconnues." if rates else ", toutes reconnues."))
        self.lister()

    def lister(self):
        voulus = {o.cle for o in self.lecteur.catalogue.nommes(self.cherche.text())} if self.cherche.text().strip() else None
        lignes = sorted((self.noms[k].nom if k in self.noms else k, -q, ou)
                        for ou, contenu in stockage.souvenirs(self.jeu).items() for k, q in contenu.items()
                        if voulus is None or k in voulus)
        self.table.setRowCount(len(lignes))
        for y, (objet, q, ou) in enumerate(lignes):
            for x, t in enumerate((objet, f"{-q:g}".replace(".", ","), ou)):
                self.table.setItem(y, x, QTableWidgetItem(t))


class DialogueMission(QDialog):
    """« Va me chercher tant de tel objet. »"""

    def __init__(self, parent, catalogue, batiments=()):
        super().__init__(parent)
        self.setWindowTitle("Va chercher")
        self.resize(560, 460)
        self.catalogue = catalogue
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Va me chercher…", "soustitre"))
        v.addWidget(texte("Place ton personnage à côté d'un stockage, fenêtres du jeu fermées et arme rangée, dans un "
                          "endroit sans danger. Je prends des piles entières. " + raccourcis("{stop} m'arrête à tout moment."), "doux", True))
        self.cherche = QLineEdit()
        self.cherche.setObjectName("cherche")
        self.cherche.setPlaceholderText("Quel objet ? (par exemple : gras)")
        self.cherche.textChanged.connect(lambda _: self.lister())
        v.addWidget(self.cherche)
        self.liste = QListWidget()
        self.liste.currentRowChanged.connect(lambda k: self.ok.setEnabled(k >= 0))
        v.addWidget(self.liste, 1)
        ligne = QHBoxLayout()
        ligne.addWidget(texte("Combien ?", "doux"))
        self.combien = QSpinBox()
        self.combien.setRange(1, 9999)
        self.combien.setValue(12)
        ligne.addWidget(self.combien)
        self.ou = QComboBox()
        self.ou.addItem("Garde-le sur toi", None)
        for nom, francais in batiments:
            self.ou.addItem(f"Rapporte-le : {francais}", nom)
        ligne.addWidget(self.ou)
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        self.ok = bouton("Vas-y !", self.accept, "principal")
        ligne.addWidget(self.ok)
        v.addLayout(ligne)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.lister()

    def lister(self):
        self.liste.clear()
        t = self.cherche.text().strip()
        for o in self.catalogue.nommes(t) if t else sorted(self.catalogue.objets.values(), key=lambda o: o.nom.lower()):
            i = QListWidgetItem(o.nom)
            i.setData(Qt.ItemDataRole.UserRole, o)
            self.liste.addItem(i)
        self.liste.setCurrentRow(0 if t and self.liste.count() else -1)
        self.ok.setEnabled(self.liste.currentRow() >= 0)

    def choix(self):
        return self.liste.currentItem().data(Qt.ItemDataRole.UserRole), self.combien.value()

    def destination(self):
        return self.ou.currentData()


AUTRES_EXEMPLES = ["quand tu vois \"Game Over\", appuie sur Entrée", "arrête-toi après 20 minutes"]


class DialogueConsignes(QDialog):
    """Des consignes écrites, une par ligne, avec ce que le robot en a compris."""

    def __init__(self, parent, jeu, photographier=None):
        super().__init__(parent)
        self.photographier = photographier
        self.setWindowTitle("Mes consignes")
        self.resize(620, 600)
        self.jeu, self.zones, self.actions = jeu, infos.a_surveiller(jeu, (1920, 1080)), consignes.actions(jeu)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Mes consignes", "soustitre"))
        v.addWidget(texte("Une par ligne. Je les suis quand je joue tout seul, pas pendant la garde ni les missions. Je connais "
                          "beaucoup de tournures, pas tout le français : regarde en bas ce que j'ai compris.", "doux", True))
        if self.actions:
            v.addWidget(texte("Dans ce jeu, je sais : " + ", ".join(self.actions) + ".", "", True))
        else:
            v.addWidget(texte("Apprends-moi les actions de ton jeu en écrivant par exemple : attaquer = J", "", True))
        self.texte = QPlainTextEdit(consignes.charger(jeu))
        self.texte.setPlaceholderText(consignes.EXEMPLES_ACTIONS if self.actions else consignes.EXEMPLES)
        self.texte.textChanged.connect(self.verifier)
        v.addWidget(self.texte, 1)
        lignes = [l.strip() for l in f"{consignes.EXEMPLES_ACTIONS if self.actions else consignes.EXEMPLES}".splitlines() if l.strip()]
        self.exemples = choix_parmi([("Ajouter un exemple…", None)] + [(l, l) for l in lignes + AUTRES_EXEMPLES if l not in ("", None)],
                                    None, self.ajouter_exemple)
        v.addWidget(self.exemples)
        self.lu = texte("Je sais aussi lire le jeu : écris « quand tu vois \"Game Over\", appuie sur Entrée ». Si le menu des touches de "
                        "ton jeu est ouvert, je peux aussi y apprendre tes touches.", "doux", True)
        self.lu.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lu)
        self.compris = texte("", "doux", True)
        self.compris.setTextFormat(Qt.TextFormat.PlainText)
        zone = QScrollArea()        # beaucoup de consignes : la fenêtre ne doit pas dépasser l'écran
        zone.setWidgetResizable(True)
        zone.setWidget(self.compris)
        zone.viewport().setStyleSheet("background: #0b0b0b")
        self.compris.setAlignment(Qt.AlignmentFlag.AlignTop)
        v.addWidget(zone, 1)
        ligne = QHBoxLayout()
        self.b_lire = bouton("Lire l'écran du jeu", self.lire_ecran)
        self.b_lire.setVisible(photographier is not None)
        ligne.addWidget(self.b_lire)
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        ligne.addWidget(bouton("Enregistrer", self.accept, "principal"))
        v.addLayout(ligne)
        self.verifier()

    def ajouter_exemple(self, ligne):
        if ligne:
            self.texte.setPlainText("\n".join([self.texte.toPlainText().rstrip(), ligne]).lstrip("\n"))
            self.exemples.setCurrentIndex(0)

    def verifier(self):
        lues = consignes.lire(self.texte.toPlainText(), self.zones, self.actions)
        self.compris.setText("\n".join([f"✓ {r}" if isinstance(r, consignes.Regle) else f"✗ « {l[:50]} » : {r}" for l, r in lues]
                                       + [f"⚠ {x}" for x in consignes.contradictions(lues)])
                             or "Rien d'écrit pour l'instant. En gris, des exemples.")

    def lire_ecran(self):
        """Montre ce que le robot arrive à lire dans le jeu, et note les touches si le menu des commandes est ouvert."""
        self.b_lire.setEnabled(False)
        self.lu.setText("Je regarde le jeu…")
        self.photographier(500, self._lire_image)

    def _lire_image(self, image):
        self.b_lire.setEnabled(True)
        if image is None:
            return self.lu.setText("Je ne vois pas la fenêtre du jeu. Est-elle réduite ou fermée ?")
        try:
            lignes = ecrit.lire(image)
        except Exception as x:
            diagnostic.noter_erreur("lecture de l'écran")
            return self.lu.setText(f"Je n'ai pas réussi à lire : {x}")
        if not lignes:
            return self.lu.setText("Je ne lis aucun texte sur cet écran.")
        dit = "J'ai lu : " + ", ".join(f"« {x.texte} »" for x in lignes[:25]) + ("…" if len(lignes) > 25 else ".")
        menu = ecrit.touches_du_menu(lignes)
        if len(menu) >= 3:      # une ou deux paires peuvent être un hasard
            deja = {r.info for _, r in consignes.lire(self.texte.toPlainText(), self.zones, self.actions)
                    if isinstance(r, consignes.Regle) and r.genre == "definir"}
            neuves = [f"{a} = {etiquette(t)}" for a, t in menu if a not in deja]
            if neuves:
                self.texte.setPlainText("\n".join([self.texte.toPlainText().rstrip(), *neuves]).lstrip("\n"))
            dit = f"J'ai trouvé {len(menu)} touches dans ce menu. Vérifie-les, et corrige si j'ai mal lu une lettre."
        self.lu.setText(dit)

    def accept(self):
        consignes.sauver(self.jeu, self.texte.toPlainText())
        super().accept()


class DialogueBut(QDialog):
    """Le but du jeu, écrit par le joueur, et où en est le robot."""

    def __init__(self, parent, jeu):
        super().__init__(parent)
        self.setWindowTitle("Son but")
        self.resize(600, 560)
        self.jeu, self.b = jeu, but.charger(jeu)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Son but", "soustitre"))
        v.addWidget(texte("Dis-moi ce que je dois réussir. Pendant que je joue, l'IA regarde le jeu de temps en temps, lit les dialogues et me dit "
                          "par où continuer. Mes réflexes restent ceux que tu m'as appris.", "doux", True))
        if not ia.cle():
            v.addWidget(texte("⚠ Il me faut d'abord ta clé Gemini : mets-la dans Réglages, « Une IA pour l'aider ».", "etat", True))
        self.but = QPlainTextEdit(self.b.but)
        self.but.setPlaceholderText("Exemple : finis la première zone. Ou : trouve la clé de la crypte, puis bats le boss.")
        self.but.setFixedHeight(76)
        v.addWidget(self.but)
        v.addWidget(texte("Ses étapes, une par ligne. Laisse vide : l'IA les écrira au début de la partie.", "doux", True))
        self.etapes = QPlainTextEdit("\n".join(self.b.etapes))
        v.addWidget(self.etapes, 1)
        self.avance = texte(self._avance(), "", True)
        self.avance.setTextFormat(Qt.TextFormat.PlainText)
        self.avance.setVisible(bool(self.avance.text()))
        v.addWidget(self.avance)
        self.actif = QCheckBox("Suivre ce but quand je joue")
        self.actif.setChecked(self.b.actif)
        v.addWidget(self.actif)
        ligne = QHBoxLayout()
        self.b_zero = bouton("Reprendre du début", self.recommencer)
        self.b_zero.setEnabled(bool(self.b.faites or self.b.memo or self.b.atteint))
        ligne.addWidget(self.b_zero)
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        ligne.addWidget(bouton("Enregistrer", self.accept, "principal"))
        v.addLayout(ligne)

    def _avance(self):
        b, dits = self.b, []
        if b.atteint:
            dits.append("L'IA pense que ce but est atteint. Si c'est faux, « Reprendre du début ».")
        elif b.etapes:
            dits.append(f"J'en suis à l'étape {b.faites + 1} sur {len(b.etapes)}.")
        if b.memo:
            dits.append(f"Ce que l'IA a retenu : {b.memo}")
        return "\n".join(dits)

    def recommencer(self):
        self.b.faites, self.b.memo, self.b.atteint = 0, "", False
        but.sauver(self.jeu, self.b)
        self.avance.setText("C'est oublié, je repars de la première étape.")
        self.b_zero.setEnabled(False)

    def accept(self):
        b = but.changer(self.jeu, self.but.toPlainText(), self.etapes.toPlainText().splitlines())
        b.actif = self.actif.isChecked()
        but.sauver(self.jeu, b)
        super().accept()


class DialogueRaisons(QDialog):
    """Ce que le robot a compris des raisons du joueur, qui peut dire quand c'est faux."""

    def __init__(self, parent, jeu):
        super().__init__(parent)
        self.setWindowTitle("Ce que j'ai compris")
        self.setMinimumWidth(640)
        self.jeu = jeu
        self.raisons, self.habitudes = raisons.charger(jeu)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)
        v.addWidget(texte("Pourquoi tu fais ce que tu fais", "soustitre"))
        v.addWidget(texte("Je compare tes appuis avec ta vie, tes infos à l'écran et les coups reçus. Quand je joue, je m'en sers "
                          "pour ne pas presser une touche pour rien et ne pas oublier un geste utile. Si je me trompe, dis-le-moi.",
                          "doux", True))
        plan = carte.Carte.charger(jeu)
        if plan.voyage() >= carte.VOYAGE:
            v.addWidget(texte(f"Ma carte : {len(plan.vues)} endroits, et je sais par où tu es sorti de {len(plan.films)} d'entre eux. "
                              "Quand je traîne quelque part, je reprends ton chemin.", "doux", True))
        self.cases = []
        for r in self.raisons:
            ligne, b = QHBoxLayout(), bouton("", lambda _=False, k=len(self.cases): self.basculer(k))
            t = texte("", "", True)
            ligne.addWidget(t, 1)
            ligne.addWidget(b)
            v.addLayout(ligne)
            self.cases.append((r, t, b))
            self._montrer(r, t, b)
        if not self.raisons:
            v.addWidget(texte("Je n'ai trouvé aucune raison assez nette pour l'instant. Pour m'aider : entoure ta vie et tes "
                              "munitions avec « Montrer des infos à l'écran », joue 10 minutes, puis clique sur « Entraîne-toi »."
                              if raisons.existe(jeu) else "Je cherche tes raisons à la fin de chaque entraînement. Clique sur « Entraîne-toi ».",
                              "", True))
        ligne = QHBoxLayout()
        ligne.addStretch()
        ligne.addWidget(bouton("Fermer", self.accept, "principal"))
        v.addLayout(ligne)

    @staticmethod
    def _montrer(r, t, b):
        details = (" Tu ne le fais jamais autrement, donc moi non plus." if r.stricte else "") + \
                  (" Tu le fais presque à chaque fois, donc j'y penserai." if r.reflexe else "")
        t.setText(f"✗ {r} Tu m'as dit que c'est faux, je n'en tiens pas compte." if r.refusee else f"✓ {r}{details}")
        b.setText("En fait, c'est vrai" if r.refusee else "C'est faux")

    def basculer(self, k):
        r, t, b = self.cases[k]
        r.refusee = not r.refusee
        self._montrer(r, t, b)
        raisons.sauver(self.jeu, self.raisons, self.habitudes)


class ImageAPointer(QLabel):
    """Une capture du jeu : le joueur clique là où le robot doit cliquer."""

    def __init__(self, image, taille_max, fini):
        super().__init__()
        self.setPixmap(en_pixmap(image).scaled(taille_max, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.setFixedSize(self.pixmap().size())
        self.point, self.fini = None, fini
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, e):
        self.point = (min(max(e.position().x() / self.width(), 0), 0.999), min(max(e.position().y() / self.height(), 0), 0.999))
        self.update()
        self.fini()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.point:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            x, y = round(self.point[0] * self.width()), round(self.point[1] * self.height())
            for couleur, epaisseur in (("#000000", 6), ("#ffd23f", 3)):
                p.setPen(QPen(QColor(couleur), epaisseur))
                p.drawEllipse(QPoint(x, y), 13, 13)


class DialogueQuestions(QDialog):
    """Les questions du robot après une partie, une par une, puis les réponses déjà données."""

    def __init__(self, parent, jeu):
        super().__init__(parent)
        self.setWindowTitle("Les questions du robot")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumWidth(680)
        self.jeu, self.attente = jeu, questions.ouvertes(jeu)
        self.total, self.q, self.image, self.page = len(self.attente), None, None, None
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(20, 18, 20, 18)
        self.v.setSpacing(12)
        self.dit = texte("", "retour", True)
        self.v.addWidget(self.dit)
        self.dit.hide()
        self.suivante()

    def _dire(self, message, erreur=False):
        self.dit.setText(message)
        self.dit.setVisible(bool(message))
        changer(self.dit, "erreur", erreur)

    def _nouvelle_page(self):
        if self.page:
            self.v.removeWidget(self.page)
            self.page.hide()
            self.page.deleteLater()
        self.page, self.image = QWidget(), None
        self.v.addWidget(self.page)
        v = QVBoxLayout(self.page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        return v

    def suivante(self):
        if not self.attente:
            return self._bilan()
        self.q = q = self.attente.pop(0)
        v = self._nouvelle_page()
        v.addWidget(texte(f"Question {self.total - len(self.attente)} sur {self.total}", "doux"))
        v.addWidget(texte(q.texte, "etat", True))
        photo = questions.capture(self.jeu, q)
        if photo:
            self.image = ImageAPointer(photo, QSize(640, 360), self._pointe)
            v.addWidget(self.image, 0, Qt.AlignmentFlag.AlignHCenter)
        if q.genre == "raison":
            self._boutons(v, ("Oui, c'est ça", lambda: self._trancher(True), "principal"), ("Non, c'est faux", lambda: self._trancher(False), ""),
                          ("Je ne sais pas", lambda: self._classer(questions.IGNOREE), ""))
            return
        self.reponse = QLineEdit()
        self.reponse.setObjectName("cherche")
        self.reponse.setMaxLength(200)
        self.reponse.setPlaceholderText({"touche": "recharger", "coup": "recule, esquive, saute…"}.get(
            q.genre, "appuie sur E, va à droite en sautant, attends, clique sur \"Continuer\"…"))
        self.reponse.returnPressed.connect(self.repondre)
        if photo and q.endroit:
            v.addWidget(texte("Écris ce que je dois faire, ou clique sur l'image si je dois cliquer là.", "doux", True))
            t = self._lire(photo)
            if t:
                self.reponse.setText(f"appuie sur {etiquette(t)}")
        ligne = QHBoxLayout()
        ligne.addWidget(self.reponse, 1)
        b = bouton("Répondre", self.repondre, "principal")
        b.setAutoDefault(False)
        ligne.addWidget(b)
        v.addLayout(ligne)
        if q.endroit:
            self._boutons(v, ("Attends, ça passe", lambda: self._donner("attends"), ""), ("Rien de spécial", lambda: self._classer(questions.NORMAL), ""),
                          ("Je te montrerai", lambda: self._classer(questions.MONTRER), ""), ("Plus tard", self._plus_tard, ""))
        else:
            self._boutons(v, ("Ne me le demande plus", lambda: self._classer(questions.IGNOREE), ""), ("Plus tard", self._plus_tard, ""))
        self.reponse.setFocus()

    @staticmethod
    def _lire(photo):
        """Le jeu écrit souvent la réponse : « Appuie sur E pour parler »."""
        try:
            return ecrit.touche_demandee(ecrit.lire(photo))
        except Exception:       # la lecture n'est qu'un coup de pouce
            return None

    @staticmethod
    def _boutons(v, *choix):
        ligne = QHBoxLayout()
        for titre, action, nom in choix:
            b = bouton(titre, action, nom)
            b.setAutoDefault(False)     # Entrée valide la réponse écrite, pas un autre bouton
            ligne.addWidget(b)
        ligne.addStretch()
        v.addLayout(ligne)

    def _pointe(self):
        if self.q.endroit:
            self.reponse.setText("")
            self.reponse.setPlaceholderText("cliquer là où tu as mis le rond : valide avec « Répondre »")

    def repondre(self):
        self._donner(self.reponse.text())

    def _donner(self, dit):
        point = self.image.point if self.image and self.q.endroit and not dit.strip() else None
        zones = infos.charger(self.jeu)
        if not any(z.role == "vie" for z in zones):     # le jeu peut avoir une barre de vie que le robot connaît déjà
            zones = [*zones, infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1))]
        ok, message = questions.repondre(self.jeu, self.q, dit, point, zones)
        self._dire(message, not ok)
        if ok:
            self.suivante()

    def _trancher(self, vrai):
        self._dire(questions.trancher(self.jeu, self.q, vrai))
        self.suivante()

    def _classer(self, etat):
        questions.classer(self.jeu, self.q, etat)
        self._dire({questions.NORMAL: "D'accord, je continue normalement quand je le revois.",
                    questions.MONTRER: "Super ! Clique sur « Regarde-moi jouer », passe par là, puis « Entraîne-toi »."}.get(etat, "D'accord, je ne demande plus."))
        self.suivante()

    def _plus_tard(self):
        self._dire("")
        self.suivante()

    def _bilan(self):
        v = self._nouvelle_page()
        self.q = None
        donnees = [q for q in questions.charger(self.jeu) if q.etat != questions.OUVERTE]
        v.addWidget(texte("C'est tout, merci !" if self.total else "Tes réponses", "soustitre"))
        v.addWidget(texte("Je m'en sers dès la prochaine partie. Si une réponse ne va plus, fais-la-moi oublier." if donnees else
                          "Je n'ai pas de question pour l'instant.", "doux", True))
        liste = QWidget()
        g = QVBoxLayout(liste)
        g.setContentsMargins(0, 0, 8, 0)
        for q in reversed(donnees):
            ligne = QHBoxLayout()
            photo = questions.capture(self.jeu, q)
            if photo:
                petite = QLabel()
                petite.setPixmap(en_pixmap(photo).scaled(QSize(128, 72), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                ligne.addWidget(petite)
            quoi = {questions.NORMAL: "rien de spécial", questions.MONTRER: "tu me montreras", questions.IGNOREE: "tu ne sais pas"}.get(q.etat, q.faire)
            sujet = "Ici" if q.endroit else {"touche": etiquette(q.detail), "coup": "Quand on me touche"}.get(q.genre) or q.texte.replace(" C'est bien pour ça ?", "")
            ligne.addWidget(texte(f"{sujet} : {quoi}", "", True), 1)
            ligne.addWidget(bouton("Oublier", lambda q=q: self._oublier(q)))
            g.addLayout(ligne)
        g.addStretch()
        if donnees:
            defile = QScrollArea()
            defile.setWidgetResizable(True)
            defile.setWidget(liste)
            liste.setObjectName("page")
            defile.setMinimumHeight(min(90 * len(donnees) + 20, 320))
            v.addWidget(defile, 1)
        ligne = QHBoxLayout()
        ligne.addStretch()
        ligne.addWidget(bouton("Fermer", self.accept, "principal"))
        v.addLayout(ligne)

    def _oublier(self, q):
        questions.oublier(self.jeu, q)
        self._bilan()


class DialogueManette(QDialog):
    """Quelle touche du clavier fait la même chose que chaque bouton de la manette."""

    def __init__(self, parent, jeu):
        super().__init__(parent)
        self.setWindowTitle("Ma manette")
        self.resize(660, 620)
        self.jeu, self.pad, self.choix, self.noms = jeu, manette.Manette(), {}, {}
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Ma manette", "soustitre"))
        v.addWidget(texte("Moi, je joue au clavier. Dis-moi quelle touche du jeu fait la même chose que chaque bouton : quand tu me "
                          "montreras une partie à la manette, je noterai ces touches. Appuie sur un bouton pour le repérer. "
                          "Je ne lis pas le stick droit.", "doux", True))
        if experts.manette(jeu):
            v.addWidget(texte("Je connais les commandes d'origine de ce jeu : tout est déjà réglé, sauf si tu les as changées.", "", True))
        self.vue = texte("", "", True)
        v.addWidget(self.vue)
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        traduction, moitie = manette.charger(jeu), (len(manette.COMMANDES) + 1) // 2
        for k, (nom, (titre, _)) in enumerate(manette.COMMANDES.items()):
            c = QComboBox()
            c.addItem("Rien", None)
            for t in NOMS:
                c.addItem(etiquette(t), t)
            c.setCurrentIndex(max(0, c.findData(traduction[nom])))
            self.noms[nom], self.choix[nom] = texte(titre), c
            g.addWidget(self.noms[nom], k % moitie, 2 * (k // moitie))
            g.addWidget(c, k % moitie, 2 * (k // moitie) + 1)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        v.addLayout(g)
        v.addStretch()
        ligne = QHBoxLayout()
        ligne.addStretch()
        ligne.addWidget(bouton("Annuler", self.reject))
        ligne.addWidget(bouton("Enregistrer", self.accept, "principal"))
        v.addLayout(ligne)
        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self.regarder)
        self.minuteur.start(60)
        self.regarder()

    def regarder(self):
        tenues = self.pad.tenues()
        if self.pad.prise is None:
            self.vue.setText("Je ne vois aucune manette. Branche-la : Windows doit la reconnaître comme une manette Xbox.")
        elif tenues:
            self.vue.setText("Tu appuies sur : " + ", ".join(manette.COMMANDES[n][0] for n in manette.COMMANDES if n in tenues))
        else:
            self.vue.setText("Je vois ta manette. Appuie sur un bouton !")
        for nom, w in self.noms.items():
            f = w.font()
            f.setBold(nom in (tenues or ()))
            w.setFont(f)

    def accept(self):
        manette.sauver(self.jeu, {n: c.currentData() for n, c in self.choix.items()})
        super().accept()


class DialogueRecette(QDialog):
    """« Prépare telle recette dans tel bâtiment » : le robot rapporte tous les ingrédients."""

    def __init__(self, parent, catalogue, livre, batiments):
        super().__init__(parent)
        self.setWindowTitle("Préparer une recette")
        self.resize(620, 620)
        self.catalogue, self.livre, self.batiments, self.recette, self.variantes = catalogue, livre, batiments, None, []
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("Préparer une recette", "soustitre"))
        v.addWidget(texte("Je regarde ce qu'il y a déjà dans le bâtiment, je vais chercher ce qui manque et je rapporte tout. "
                          "Tu lances ensuite la fabrication toi-même. Place ton personnage à côté d'un stockage, fenêtres "
                          "du jeu fermées et arme rangée, dans un endroit sans danger. " + raccourcis("{stop} m'arrête."), "doux", True))
        self.cherche = QLineEdit()
        self.cherche.setObjectName("cherche")
        self.cherche.setPlaceholderText("Quelle recette ?")
        self.cherche.textChanged.connect(lambda _: self.lister())
        v.addWidget(self.cherche)
        self.liste = QListWidget()
        self.liste.currentRowChanged.connect(lambda _: self.montrer())
        v.addWidget(self.liste, 1)
        self.choix_variantes = QVBoxLayout()
        v.addLayout(self.choix_variantes)
        self.resume = texte("", "doux", True)
        v.addWidget(self.resume)
        ligne = QHBoxLayout()
        ligne.addWidget(texte("Combien de fois ?", "doux"))
        self.fois = QSpinBox()
        self.fois.setRange(1, 999)
        self.fois.valueChanged.connect(lambda _: self.resumer())
        ligne.addWidget(self.fois)
        self.ou = QComboBox()
        ligne.addWidget(self.ou, 1)
        ligne.addWidget(bouton("Annuler", self.reject))
        self.ok = bouton("Vas-y !", self.accept, "principal")
        ligne.addWidget(self.ok)
        v.addLayout(ligne)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.lister()

    def lister(self):
        self.liste.clear()
        t = self.cherche.text().strip()
        trouvees = self.livre.nommees(t)
        noms = [r.nom for r in trouvees]
        for r in trouvees:
            # Deux recettes du même nom : leurs variantes les distinguent.
            detail = ", ".join(e.options[0].nom for e in r.etapes if e.options[0].nom)
            i = QListWidgetItem(f"{r.nom} ({detail})" if detail and noms.count(r.nom) > 1 else r.nom)
            i.setData(Qt.ItemDataRole.UserRole, r)
            self.liste.addItem(i)
        self.liste.setCurrentRow(0 if t and self.liste.count() else -1)
        self.montrer()

    def montrer(self):
        i = self.liste.currentItem()
        self.recette = i.data(Qt.ItemDataRole.UserRole) if i else None
        while self.choix_variantes.count():
            ancien = self.choix_variantes.takeAt(0).widget()
            ancien.hide()
            ancien.deleteLater()
        self.variantes = []
        for e in self.recette.etapes if self.recette else []:
            c = QComboBox()
            for o in e.options:
                c.addItem(f"{e.nom} : {o.nom}" if o.nom else e.nom)
            c.currentIndexChanged.connect(lambda _: self.resumer())
            c.setVisible(len(e.options) > 1)
            self.variantes.append(c)
            self.choix_variantes.addWidget(c)
        self.ou.clear()
        # Les bâtiments faits pour cette recette d'abord.
        for nom, francais in sorted(self.batiments, key=lambda b: not (self.recette and self.livre.convient(self.recette, b[0]))):
            self.ou.addItem(francais, nom)
        self.resumer()

    def resumer(self):
        besoins, inconnus = self.besoins()
        t = ", ".join(f"{n} {o.nom}" for o, n in besoins)
        if inconnus:
            t += f". À apporter toi-même : {', '.join(inconnus)}"
        self.resume.setText(f"Il faut : {t}." if t else "")
        self.ok.setEnabled(bool(besoins) and self.ou.count() > 0)

    def besoins(self):
        """([(objet, quantité)], [ce que je ne sais pas reconnaître])"""
        if self.recette is None:
            return [], []
        voulu, autres = self.recette.besoins([c.currentIndex() for c in self.variantes], self.fois.value())
        connus = self.catalogue.objets
        return [(connus[c], n) for c, n in voulu.items() if c in connus], autres + [c for c in voulu if c not in connus]

    def destination(self):
        return self.ou.currentData()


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


NOUVEAUTES = ("Pendant qu'il joue, la ligne sous l'image dit maintenant si l'IA l'aide, ou pourquoi elle est éteinte.\n"
              "Une IA en ligne peut réfléchir à sa place : elle lit l'écran, découpe ton but en étapes et le débloque.\n"
              "Pour l'activer : Réglages, « Une IA pour l'aider », colle ta clé Gemini. Puis ici, « Son but ».\n"
              "Sans clé, rien ne change et rien ne part sur Internet.")
CARACTERES = {"pose": "Posé", "normal": "Normal", "fonceur": "Fonceur"}
IA_RYTHMES = {"eco": "Seulement s'il est coincé", "normal": "De temps en temps", "souvent": "Souvent"}


class PageJouer(QWidget):
    def __init__(self, moteur, systeme):
        super().__init__()
        self.setObjectName("page")
        self.moteur, self.systeme = moteur, systeme
        self.apercu_vu, self.nom_auto = None, ""
        self.lecteur_stock, self.vient_de_montrer = None, False
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(14)
        v.addWidget(texte("Jouer", "titre"))
        self.nouveautes = Carte(f"Quoi de neuf dans la version {maj.version()}")
        ligne = QHBoxLayout()
        ligne.addWidget(texte(NOUVEAUTES, "", True), 1)
        ligne.addWidget(bouton("Compris", self._nouveautes_lues))
        self.nouveautes.corps.addLayout(ligne)
        self.nouveautes.setVisible(maj.version() > reglages.charger()["vue"])
        v.addWidget(self.nouveautes)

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
        ligne = QHBoxLayout()
        self.info_zones = texte("", "doux", True)
        self.b_zones = bouton("Montrer des infos à l'écran", self.montrer_infos)
        ligne.addWidget(self.info_zones, 1)
        ligne.addWidget(self.b_zones)
        self.b_consignes = bouton("Mes consignes", self.ecrire_consignes)
        ligne.addWidget(self.b_consignes)
        self.b_raisons = bouton("Ce que j'ai compris", self.voir_raisons)
        ligne.addWidget(self.b_raisons)
        self.b_manette = bouton("Ma manette", self.regler_manette)
        ligne.addWidget(self.b_manette)
        self.b_garde = bouton("Régler la garde", self.regler_garde)
        ligne.addWidget(self.b_garde)
        self.b_stock = bouton("Lire un stockage (TC2)", self.lire_stockage)
        choix.corps.addLayout(ligne)
        self.b_mission = bouton("Va chercher (TC2)", self.va_chercher)
        self.b_recette = bouton("Préparer une recette (TC2)", self.preparer_recette)
        ligne = QHBoxLayout()
        self.b_but = bouton("Son but", self.donner_but)
        ligne.addWidget(self.b_but)
        self.dit_but = texte("", "doux", True)
        self.dit_but.setTextFormat(Qt.TextFormat.PlainText)
        ligne.addWidget(self.dit_but, 1)
        for b in (self.b_stock, self.b_mission, self.b_recette):
            ligne.addWidget(b)
        choix.corps.addLayout(ligne)
        v.addWidget(choix)

        milieu = QHBoxLayout()
        milieu.setSpacing(14)
        vue = Carte()
        self.ecran = Ecran()
        vue.corps.addWidget(self.ecran, 1)
        self.etat = texte("Choisis la fenêtre du jeu pour commencer.", "etat", True)
        vue.corps.addWidget(self.etat)
        self.suivi = texte("", "doux", True)
        self.suivi.setTextFormat(Qt.TextFormat.PlainText)
        self.suivi.hide()
        vue.corps.addWidget(self.suivi)
        self.barre = QProgressBar()
        self.barre.setRange(0, 1000)
        self.barre.setTextVisible(False)
        self.barre.hide()
        vue.corps.addWidget(self.barre)
        milieu.addWidget(vue, 3)

        etapes = QVBoxLayout()
        etapes.setSpacing(10)
        self.c_voir = Carte("1. Montre-lui", "Joue 10 minutes ou plus.")
        self.b_voir = bouton("Regarde-moi jouer", self.observer, "principal")
        self.c_apprendre = Carte("2. Il s'entraîne")
        self.a_etudier = texte("", "doux", True)
        self.c_apprendre.corps.addWidget(self.a_etudier)
        self.b_apprendre = bouton("Entraîne-toi", self.apprendre, "principal")
        self.b_echanger = bouton("Reprendre l'autre cerveau", self.echanger_cerveau)
        self.c_jouer = Carte("3. Il joue")
        self.aide_jouer = texte("", "doux", True)
        self.c_jouer.corps.addWidget(self.aide_jouer)
        self.joueur = QComboBox()
        self.joueur.currentIndexChanged.connect(lambda _: self.boutons())
        self.c_jouer.corps.addWidget(self.joueur)
        ligne = QHBoxLayout()
        self.caractere = choix_parmi([(t, k) for k, t in CARACTERES.items()], "normal", self.changer_caractere)
        self.caractere.setToolTip("Son caractère, pour ce jeu")
        self.duree = choix_parmi([("Sans limite" if not d else f"{d} min" if d < 60 else f"{d // 60} h", d) for d in reglages.DUREES],
                                 reglages.charger()["duree"], lambda d: reglages.changer(duree=d))
        self.duree.setToolTip("Combien de temps il joue avant de s'arrêter tout seul")
        for w in (self.caractere, self.duree):
            ligne.addWidget(w, 1)
        self.c_jouer.corps.addLayout(ligne)
        self.b_jouer = bouton("À toi de jouer !", self.jouer, "principal")
        self.b_questions = bouton("Ses questions", self.voir_questions)
        for c, b in ((self.c_voir, self.b_voir), (self.c_apprendre, self.b_apprendre),
                     (self.c_jouer, self.b_jouer)):
            c.corps.addWidget(b)
            etapes.addWidget(c)
        self.c_apprendre.corps.addWidget(self.b_echanger)
        self.c_jouer.corps.addWidget(self.b_questions)
        self.b_stop = bouton(raccourcis("Arrêter ({stop})"), moteur.arreter, "stop")
        self.ecrire_raccourcis()
        etapes.addStretch()
        colonne = QWidget()
        colonne.setLayout(etapes)
        colonne.setObjectName("page")
        defile = QScrollArea()      # sur un petit écran, mieux vaut défiler qu'écraser les boutons
        defile.setWidgetResizable(True)
        defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        defile.setWidget(colonne)
        defile.setFixedWidth(302)
        etapes.setContentsMargins(0, 0, 12, 0)
        droite = QVBoxLayout()
        droite.addWidget(defile, 1)
        droite.addWidget(self.b_stop)       # toujours visible, lui
        milieu.addLayout(droite)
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
        self._retrouver()

    def ecrire_raccourcis(self):
        self.b_stop.setText(raccourcis("Arrêter ({stop})"))
        self.aide_jouer.setText(raccourcis("{reprise} : corrige-le. {oups} : oups. {stop} : stop."))

    def _nouveautes_lues(self):
        reglages.changer(vue=maj.version())
        self.nouveautes.hide()

    def _retrouver(self):
        """Reprend le jeu et la fenêtre de la dernière fois."""
        d = reglages.charger()
        if d["jeu"] in sessions.lister_jeux():
            k = self.fenetres.findText(d["fenetre"]) if d["fenetre"] else -1
            if k > 0:
                self.fenetres.setCurrentIndex(k)
            self.jeu.setCurrentText(d["jeu"])

    def _retenir(self):
        reglages.changer(jeu=self.nom_jeu(), fenetre=self.fenetres.currentText() if self.fenetres.currentData() is not None else "")

    def changer_caractere(self, c):
        if self.nom_jeu():
            reglages.changer_jeu(self.nom_jeu(), caractere=c)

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
                if c.fidelite is not None:
                    t += f"\nFidélité à ton style : {c.fidelite * 100:.0f} %."
                if c.images_vues < vues:
                    t += "\nDu nouveau l'attend : entraîne-le !"
            part = en_pause(jeu)
            if part:
                t += f"\nEntraînement en pause à {part * 100:.0f} %."
        else:
            t = "Aucune partie à étudier pour l'instant."
        self.a_etudier.setText(t)
        self.b_echanger.setVisible(self.a_un_cerveau and Cerveau.chemin_autre(jeu).exists())
        self.caractere.blockSignals(True)
        self.caractere.setCurrentIndex(self.caractere.findData(reglages.du_jeu(jeu)["caractere"] if jeu else "normal"))
        self.caractere.blockSignals(False)
        demandes = questions.charger(jeu) if jeu else []
        n = sum(q.etat == questions.OUVERTE for q in demandes)
        self.b_questions.setVisible(bool(demandes))
        self.b_questions.setText(f"Répondre à ses questions ({n})" if n else "Mes réponses")
        zones = infos.charger(jeu) if jeu else []
        connue = bool(jeu) and experts.connait_la_vie(jeu)
        if zones:
            t = f"Je surveille : {', '.join(z.nom for z in zones)}."
            if not connue and not any(z.role == "vie" for z in zones):
                t += " Montre-moi aussi ta vie, pour que j'apprenne de tes coups reçus."
        elif connue:
            t = "Je connais déjà la barre de vie de ce jeu. Tu peux me montrer d'autres infos."
        else:
            t = "Montre-moi ta vie, tes munitions, ton score… Je les surveillerai et j'en tiendrai compte."
        self.info_zones.setText(t)
        b = but.charger(jeu) if jeu else but.But()
        if not b.but:
            t = "Donne-lui un but, et une IA lui dira par où aller."
        elif b.atteint:
            t = f"Atteint, d'après l'IA : {b.but}"
        else:
            t = b.but if b.actif and ia.cle() else f"{b.but} ({'en pause' if not b.actif else 'il me manque ta clé, dans Réglages'})"
        self.dit_but.setText(t if len(t) < 120 else t[:117] + "…")
        self.b_zones.setText("Modifier" if zones else "Montrer des infos à l'écran")
        choix = [("Robot qui apprend", "robot")] * self.a_un_cerveau
        choix += [("Bot expert", "expert")] * bool(jeu and experts.trouver(jeu))
        choix += [("Monter la garde", "garde")] * bool(jeu and garde.pret(jeu))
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
        self.b_zones.setEnabled(libre and fen and jeu)
        self.b_garde.setEnabled(libre and fen and jeu)
        self.b_consignes.setEnabled(libre and jeu)
        self.b_raisons.setEnabled(libre and jeu)
        self.b_but.setEnabled(libre and jeu)
        self.b_questions.setEnabled(libre and jeu)
        self.b_manette.setEnabled(libre and jeu)
        self.b_stock.setEnabled(libre and fen and jeu)
        self.b_mission.setEnabled(libre and fen and jeu)
        self.b_recette.setEnabled(libre and fen and jeu)
        self.b_apprendre.setEnabled(libre and self.a_des_parties)
        self.b_echanger.setEnabled(libre)
        self.b_jouer.setEnabled(libre and fen and self.joueur.currentData() is not None)
        self.b_stop.setEnabled(not libre)
        for w in (self.fenetres, self.jeu, self.b_actualiser, self.joueur, self.duree):
            w.setEnabled(libre)
        self.caractere.setEnabled(libre and jeu and self.joueur.currentData() == "robot")

    # --- actions ---
    def montrer_infos(self):
        self._photographier(500, self._choisir_infos)  # le temps que le jeu passe devant

    def ecrire_consignes(self):
        DialogueConsignes(self.window(), self.nom_jeu(), self._photographier).exec()

    def echanger_cerveau(self):
        jeu = self.nom_jeu()
        autre = Cerveau.charger(jeu, autre=True)
        f = "" if autre.fidelite is None else f" (fidélité {autre.fidelite * 100:.0f} %)"
        if QMessageBox.question(self, "Changer de cerveau", f"Remettre l'autre cerveau{f} aux commandes ? "
                                "Celui d'aujourd'hui reste de côté, tu pourras le reprendre.") == QMessageBox.StandardButton.Yes:
            Cerveau.echanger(jeu)
            self.rafraichir()

    def donner_but(self):
        DialogueBut(self.window(), self.nom_jeu()).exec()
        self.rafraichir()

    def voir_raisons(self):
        DialogueRaisons(self.window(), self.nom_jeu()).exec()

    def voir_questions(self):
        d = DialogueQuestions(self.window(), self.nom_jeu())
        d.finished.connect(lambda _: self.rafraichir())
        d.open()        # sans bloquer : le joueur est peut-être encore dans le jeu
        return d

    def regler_manette(self):
        DialogueManette(self.window(), self.nom_jeu()).exec()

    def regler_garde(self):
        self._photographier(500, self._choisir_garde)

    def _preparer_tc2(self):
        """Charge les images du jeu. Renvoie False si le joueur n'a pas indiqué où il est installé."""
        if self.lecteur_stock is not None:
            return True
        dossier = objets.trouver_jeu()
        if dossier is None:
            choix = QFileDialog.getExistingDirectory(self, "Où est installé Territory Control 2 ?")
            if not choix:
                return False
            if not objets.est_le_jeu(choix):
                QMessageBox.warning(self, "Pas le bon dossier", "Je n'y trouve pas le jeu. Dans Steam : clic droit sur "
                                    "le jeu, Gérer, Parcourir les fichiers locaux.")
                return False
            objets.retenir_jeu(choix)
            dossier = Path(choix)
        self.lecteur_stock = stockage.Lecteur(objets.Catalogue(dossier))
        self.reperage = missions.Reperage(dossier)
        self.livre = recettes.Livre(dossier)
        # Seuls les bâtiments que je sais reconnaître à l'écran peuvent servir de destination.
        self.batiments = sorted({(s[0], self.livre.traduire(s[0])) for s in self.reperage.sprites}, key=lambda b: b[1].lower())
        return True

    def va_chercher(self):
        if not self._preparer_tc2():
            return
        d = DialogueMission(self.window(), self.lecteur_stock.catalogue, self.batiments)
        if d.exec():
            self._partir([d.choix()], d.destination())

    def preparer_recette(self):
        if not self._preparer_tc2():
            return
        d = DialogueRecette(self.window(), self.lecteur_stock.catalogue, self.livre, self.batiments)
        if d.exec():
            self._partir(d.besoins()[0], d.destination())

    def _partir(self, besoins, destination):
        self.reperage.zoom = None  # la caméra a pu bouger depuis la dernière fois
        self.moteur.chercher(self.fenetres.currentData(), self.nom_jeu(), missions.Mission(
            self.reperage, self.lecteur_stock, besoins, missions.touches_marche(self.nom_jeu()), destination,
            self.livre.traduire(destination) if destination else None))
        self.boutons()

    def lire_stockage(self):
        if not self._preparer_tc2():
            return
        self._photographier(500, lambda image: DialogueStockage(self.window(), self.nom_jeu(), self.lecteur_stock, image,
                                                                self._photographier).exec())

    def _photographier(self, delai, suite):
        """Met le jeu au premier plan, attend, puis donne la capture à `suite` (None si impossible)."""
        fen = self.fenetres.currentData()
        self.systeme.activer(fen)

        def prendre():
            zone = self.systeme.zone(fen) if self.systeme.existe(fen) else None
            image = Capteur().capturer(zone) if zone else None
            (QApplication.activeModalWidget() or self.window()).activateWindow()
            suite(image)

        QTimer.singleShot(delai, prendre)

    def _choisir_garde(self, image):
        if image is None:
            return self._pas_de_fenetre()
        d = DialogueGarde(self.window(), image, garde.charger(self.nom_jeu()), self._photographier)
        if d.exec() == QDialog.DialogCode.Accepted:
            garde.sauver(self.nom_jeu(), d.reglage())
            self.rafraichir()
            self.joueur.setCurrentIndex(self.joueur.findData("garde"))

    def _pas_de_fenetre(self):
        self.moteur.etat.message = "Je ne vois pas la fenêtre du jeu. Est-elle réduite ou fermée ?"

    def _choisir_infos(self, image):
        if image is None:
            return self._pas_de_fenetre()
        d = DialogueInfos(self.window(), image, infos.charger(self.nom_jeu()))
        if d.exec() == QDialog.DialogCode.Accepted:
            infos.sauver(self.nom_jeu(), d.zones)
            self.rafraichir()

    def observer(self):
        self._retenir()
        self.vient_de_montrer = True
        self.moteur.observer(self.fenetres.currentData(), self.nom_jeu())
        self.boutons()

    def apprendre(self):
        self.moteur.apprendre(self.nom_jeu())
        self.boutons()

    def jouer(self):
        self._retenir()
        m = self.moteur
        {"expert": m.jouer_expert, "garde": m.garder, "robot": m.jouer}[self.joueur.currentData()](self.fenetres.currentData(), self.nom_jeu())
        self.boutons()

    # --- affichage en direct ---
    def tic(self):
        e = self.moteur.etat
        if e.mode == "repos":
            message = e.message or "Choisis la fenêtre du jeu pour commencer."
        elif e.message:
            message = e.message
        elif e.mode == "apprentissage":
            reste = ("Je démarre, laisse-moi quelques secondes." if e.reste is None else
                     "Bientôt fini !" if e.reste < 60 else f"Encore {e.reste / 60:.0f} min environ.")
            message = f"Entraînement en cours : {e.progres * 100:.0f} %. {reste}"
        elif e.en_pause:
            message = "En pause : clique dans la fenêtre du jeu pour reprendre."
        elif e.mode == "observation":
            message = raccourcis("Je te regarde jouer… {oups} si tu te loupes, {stop} quand tu as fini.")
        elif e.main_humaine:
            message = raccourcis("Tu as la main, je prends des notes. {oups} si tu te loupes, {reprise} pour me la rendre.")
        else:
            message = f"Je joue ! {e.pense}" if e.pense else raccourcis("Je joue ! {reprise} pour me corriger, {stop} pour m'arrêter.")
        if e.alerte and not e.en_pause:
            message = f"⚠ {e.alerte}"
        if e.oups and e.mode in ("observation", "jeu"):
            message += f" Ratés oubliés : {e.oups:.0f} s."
        self.etat.setText(message)
        changer(self.etat, "erreur", e.erreur or bool(e.alerte))
        b = e.but if e.mode == "jeu" and not e.message else None
        muette = e.ia if e.mode == "jeu" and not e.message and b is None else ""
        self.suivi.setVisible(b is not None or bool(muette))
        if muette:
            self.suivi.setText(muette)
        if b is not None:
            etape = f"Étape {min(b.faites + 1, len(b.etapes))} sur {len(b.etapes)} : {b.etape}" if b.etapes else f"But : {b.but}"
            self.suivi.setText("But atteint, d'après l'IA !" if b.atteint else f"{etape}   ·   IA : {e.ia}")
        for c, m in ((self.c_voir, "observation"), (self.c_apprendre, "apprentissage"), (self.c_jouer, "jeu")):
            changer(c, "courante", e.mode == m)
        self.barre.setVisible(e.mode == "apprentissage")
        self.barre.setValue(int(e.progres * 1000))
        if e.apercu is not None and e.apercu is not self.apercu_vu:
            self.apercu_vu = e.apercu
            self.ecran.montrer(e.apercu)
        if e.mode in ("observation", "jeu"):
            if e.infos:
                self.info_zones.setText("   ".join(lecture(z, v) for z, v in e.infos))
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


class DialogueRevoir(QDialog):
    """Revoit une partie comme le robot l'a vue, et permet d'y marquer des ratés après coup."""

    def __init__(self, parent, session):
        super().__init__(parent)
        self.setWindowTitle("Revoir la partie")
        self.session, d = session, sessions.charger_donnees(session["dossier"])
        self.images, self.noms = d["images"], d["noms"].tolist()
        self.tenues, self.humain, self.rates, self.avant = d["touches"] > 0, d["humain"], d["rates"].copy(), d["rates"].copy()
        self.ips, self.i, self.debut_rate, self.pas = session["ips"], 0, None, 1
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(texte("C'est ce que voit le robot : une petite image grise. Triangle rouge : un coup reçu. Zone jaune : un raté, "
                          "qu'il ne copiera pas.", "doux", True))
        self.vue = QLabel()
        self.vue.setFixedSize(504, 504)
        v.addWidget(self.vue, 0, Qt.AlignmentFlag.AlignHCenter)
        self.dit = texte("", "etat")
        v.addWidget(self.dit)
        self.frise = Frise(self.aller)
        v.addWidget(self.frise)
        ligne = QHBoxLayout()
        self.b_lire = bouton("Lire", self.lire, "principal")
        self.vitesse = choix_parmi([("Ralenti", 0.5), ("Vitesse x1", 1), ("Vitesse x2", 2), ("Vitesse x4", 4)], 1, lambda _: self._regler_vitesse())
        self.b_film = bouton("Garder un film", self.garder_film)
        self.b_film.setToolTip("Enregistre en GIF les 10 secondes autour de ce moment")
        self.b_coup = bouton("Coup suivant", self.coup_suivant)
        self.b_rate = bouton("Début du raté", self.marquer)
        self.b_effacer = bouton("Effacer ce raté", self.effacer)
        self.b_perdu = bouton("Où il était perdu", self.perdu_suivant)
        for b in (self.b_lire, self.vitesse, self.b_coup, self.b_perdu, self.b_rate, self.b_effacer, self.b_film):
            ligne.addWidget(b)
        ligne.addStretch()
        ligne.addWidget(bouton("Fermer", self.accept))
        v.addLayout(ligne)
        v.addWidget(texte("Au clavier : Espace pour lire ou mettre en pause, flèches pour avancer image par image, Maj + flèches pour sauter "
                          "5 secondes, C pour le coup suivant, R pour marquer un raté.", "doux", True))
        for b in self.findChildren(QPushButton) + [self.vitesse]:
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)        # sinon Espace appuierait sur un bouton
        self.coups = [c["image"] for c in session["coups"] or []]
        self.b_coup.setVisible(bool(self.coups))
        # Recalculé à chaque fois : un endroit montré depuis n'est plus un endroit inconnu.
        memoire = None if self.humain.all() else souvenirs.Souvenirs.du_jeu(Path(session["dossier"]).parent.parent.name)
        perdus = memoire.moments_perdus(self.images, self.ips) & ~self.humain if memoire else np.zeros(len(self.images), bool)
        self.perdus = [a for a, _ in Frise.plages(perdus)]
        self.est_perdu = perdus
        self.b_perdu.setVisible(bool(self.perdus))
        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self._avancer)
        self.aller(0)

    def aller(self, i):
        self.i = i
        self.vue.setPixmap(QPixmap.fromImage(QImage(self.images[i].tobytes(), 84, 84, 84, QImage.Format.Format_Grayscale8)).scaled(
            504, 504, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        tenues = " + ".join(etiquette(n) for n, t in zip(self.noms, self.tenues[i]) if t) or "rien"
        self.dit.setText(f"{format_duree(i / self.ips)}, {'toi' if self.humain[i] else 'le robot'} : {tenues}")
        if self.est_perdu[i]:
            self.dit.setText(self.dit.text() + " (perdu : tu ne lui as jamais montré cet endroit)")
        rates = self.rates.copy()
        if self.debut_rate is not None:
            a, b = sorted((self.debut_rate, i))
            rates[a:b + 1] = True
        self.frise.montrer(len(self.images), i, self.coups, rates)
        self.b_effacer.setEnabled(bool(self.rates[i]) and self.debut_rate is None)
        # Seules les parties où le joueur tenait les touches servent d'exemple.
        self.b_rate.setEnabled(bool(self.humain.any()))

    def _regler_vitesse(self):
        self.pas = 2 if self.vitesse.currentData() == 4 else 1      # au-delà de 30 images par seconde, on en saute
        self.minuteur.setInterval(max(1, round(1000 * self.pas / self.ips / self.vitesse.currentData())))

    def keyPressEvent(self, e):
        saut = round(5 * self.ips) if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        dernier = len(self.images) - 1
        actions = {Qt.Key.Key_Space: self.lire, Qt.Key.Key_Left: lambda: self.aller(max(0, self.i - saut)),
                   Qt.Key.Key_Right: lambda: self.aller(min(dernier, self.i + saut)), Qt.Key.Key_Home: lambda: self.aller(0),
                   Qt.Key.Key_End: lambda: self.aller(dernier), Qt.Key.Key_C: lambda: self.coups and self.coup_suivant(),
                   Qt.Key.Key_R: lambda: self.b_rate.isEnabled() and self.marquer()}
        if e.key() in actions:
            actions[e.key()]()
        else:
            super().keyPressEvent(e)

    def garder_film(self, chemin=None):
        if self.minuteur.isActive():
            self.lire()
        chemin = chemin or QFileDialog.getSaveFileName(self, "Garder un film", str(Path.home() / "robot.gif"), "Film GIF (*.gif)")[0]
        if not chemin:
            return
        try:
            s = partage.film(self.images, self.tenues, self.noms, self.ips, self.i - 5 * self.ips, self.i + 5 * self.ips, chemin)
            self.dit.setText(f"Film de {format_duree(s)} enregistré : {Path(chemin).name}")
        except (OSError, ValueError) as x:
            self.dit.setText(f"Je n'ai pas pu enregistrer le film : {x}")

    def lire(self):
        if self.minuteur.isActive():
            self.minuteur.stop()
        else:
            if self.i >= len(self.images) - 1:
                self.aller(0)
            self._regler_vitesse()
            self.minuteur.start()
        self.b_lire.setText("Pause" if self.minuteur.isActive() else "Lire")

    def _avancer(self):
        if self.i >= len(self.images) - 1:
            self.lire()
        else:
            self.aller(min(self.i + self.pas, len(self.images) - 1))

    def coup_suivant(self):
        """Se place une seconde et demie avant le prochain coup, pour voir comment il arrive."""
        recul = round(1.5 * self.ips)
        self.aller(max(0, next((c for c in self.coups if c - recul > self.i), self.coups[0]) - recul))

    def perdu_suivant(self):
        self.aller(next((p for p in self.perdus if p > self.i), self.perdus[0]))

    def marquer(self):
        if self.debut_rate is None:
            self.debut_rate = self.i
        else:
            a, b = sorted((self.debut_rate, self.i))
            self.rates[a:b + 1] = True
            self.debut_rate = None
        self.b_rate.setText("Début du raté" if self.debut_rate is None else "Fin du raté")
        self.aller(self.i)

    def effacer(self):
        a, b = next((a, b) for a, b in Frise.plages(self.rates) if a <= self.i < b)
        self.rates[a:b] = False
        self.aller(self.i)

    def done(self, code):
        self.minuteur.stop()
        if (self.rates != self.avant).any():
            sessions.marquer_rates(self.session["dossier"], self.rates)
        super().done(code)


class VueProgression(QWidget):
    """Tout le jeu d'un coup d'œil : quoi montrer au robot, sa progression, ce qu'il sait faire de chaque touche."""

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 24, 0)
        v.setSpacing(14)
        self.entete = texte("", "soustitre")
        v.addWidget(self.entete)
        ligne = QHBoxLayout()
        ligne.setSpacing(14)
        self.t = {k: Tuile(n) for k, n in (("montre", "Temps montré"), ("robot", "Temps joué par le robot"),
                                          ("fidelite", "Fidélité à ton style"), ("retard", "Ton temps de réaction"))}
        for t in self.t.values():
            ligne.addWidget(t, 1)
        v.addLayout(ligne)

        c = Carte("Quoi me montrer ensuite")
        self.conseils = texte("", "", True)
        c.corps.addWidget(self.conseils)
        v.addWidget(c)

        self.c_courbes = Carte("D'une partie à l'autre", "Un point par partie d'au moins 10 secondes")
        self.g_courbes = QGridLayout()
        self.g_courbes.setSpacing(14)
        self.g_courbes.setColumnStretch(0, 1)
        self.g_courbes.setColumnStretch(1, 1)
        self.c_courbes.corps.addLayout(self.g_courbes)
        v.addWidget(self.c_courbes)

        self.c_records = Carte("Records")
        self.records = texte("", "", True)
        self.c_records.corps.addWidget(self.records)
        v.addWidget(self.c_records)

        self.c_touches = Carte("Ce qu'il sait faire de chaque touche", "Vérifié sur des passages de tes parties qu'il n'a pas étudiés")
        self.touches = self._table(["Touche", "Reproduite comme toi", "Appuis montrés", "Bilan"])
        self.c_touches.corps.addWidget(self.touches)
        v.addWidget(self.c_touches)

        self.c_journal = Carte("Ses entraînements")
        self.journal = self._table(["Date", "Durée", "Jeu étudié", "Fidélité", "Cerveau gardé"])
        self.c_journal.corps.addWidget(self.journal)
        v.addWidget(self.c_journal)
        v.addStretch()

    @staticmethod
    def _table(titres):
        t = QTableWidget(0, len(titres))
        t.setHorizontalHeaderLabels(titres)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.verticalHeader().hide()
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        return t

    @staticmethod
    def _remplir(table, lignes):
        table.setRowCount(len(lignes))
        for i, l in enumerate(lignes):
            for j, x in enumerate(l):
                table.setItem(i, j, QTableWidgetItem(x))
        table.setFixedHeight(36 + 30 * len(lignes))

    def montrer(self, jeu, liste):
        cerveau = Cerveau.charger(jeu)
        self.entete.setText(f"Progression sur {jeu}")
        montre = sum(s["images_humaines"] / s["ips"] for s in liste)
        self.t["montre"].valeur.setText(format_duree(montre))
        self.t["robot"].valeur.setText(format_duree(sum(s["duree"] for s in liste if s["auteur"] == "robot" and not s["expert"] and not s["garde"])))
        f = cerveau.fidelite if cerveau else None
        self.t["fidelite"].valeur.setText("–" if f is None else f"{f * 100:.0f} %")
        r = cerveau.retard if cerveau else None
        self.t["retard"].setVisible(bool(r))
        self.t["retard"].valeur.setText(f"{nombre((r or 0) / IPS, 2)} s")
        vie = experts.connait_la_vie(jeu) or any(z.role == "vie" for z in infos.charger(jeu))
        notes = cerveau.notes if cerveau else {}
        self.conseils.setText("\n".join(f"{k}. {c}" for k, c in enumerate(
            progression.conseils(liste, notes, cerveau.images_vues if cerveau else None, vie), 1)))
        while self.g_courbes.count():
            w = self.g_courbes.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        courbes = progression.courbes(liste)
        self.c_courbes.setVisible(bool(courbes))
        for k, (nom, series) in enumerate(courbes.items()):
            case = QWidget()
            c = QVBoxLayout(case)
            c.setContentsMargins(0, 0, 0, 0)
            c.addWidget(texte(nom))
            g = Evolution()
            g.montrer(series, "par minute")
            c.addWidget(g)
            self.g_courbes.addWidget(case, k // 2, k % 2)
        records = progression.records(liste)
        self.c_records.setVisible(bool(records))
        self.records.setText("\n".join(records))
        self.c_touches.setVisible(bool(notes))
        self._remplir(self.touches, [
            [etiquette(n), "–" if note is None else f"{note * 100:.0f} %", str(appuis), progression.verdict(note, appuis)]
            for n, (note, appuis) in sorted(notes.items(), key=lambda x: -(x[1][0] if x[1][0] is not None else -1))])
        journal = progression.lire(jeu)[::-1][:10]
        self.c_journal.setVisible(bool(journal))
        self._remplir(self.journal, [
            [f"{datetime.fromisoformat(e['date']):%d/%m/%Y à %H:%M}", format_duree(e["duree"]), format_duree(e["images"] / IPS),
             "–" if e["fidelite"] is None else f"{e['fidelite'] * 100:.0f} %", "Le nouveau" if e["garde"] else "L'ancien, meilleur"]
            for e in journal])


FILTRES = {
    "Toutes les parties": lambda s: True,
    "Mes parties": lambda s: s["auteur"] == "humain",
    "Parties du robot": lambda s: s["auteur"] == "robot",
    "Avec des coups reçus": lambda s: bool(s["coups"]),
    "Avec une note": lambda s: bool(s["note"]),
    "Exemples parfaits": lambda s: s["valeur"] == "modele",
}
VALEURS = [("Partie normale", "normale"), ("Exemple parfait : compte double", "modele"), ("À ignorer : ne l'apprends pas", "ignoree")]
SIGNES = {"normale": "", "modele": "★ ", "ignoree": "✗ "}
VIDE = "Aucune session pour l'instant.\nVa dans « Jouer » et montre-lui de quoi tu es capable !"


class PageAnalyses(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.toutes, self.completes, self.courante = [], [], None
        h = QHBoxLayout(self)
        h.setContentsMargins(24, 20, 0, 20)
        h.setSpacing(14)

        gauche = QVBoxLayout()
        gauche.setSpacing(12)
        gauche.addWidget(texte("Analyses", "titre"))
        self.jeux = QComboBox()
        self.jeux.currentTextChanged.connect(lambda _: self._charger_liste())
        gauche.addWidget(self.jeux)
        self.b_progression = bouton("Voir sa progression", self.voir_progression, "principal")
        gauche.addWidget(self.b_progression)
        self.filtre = choix_parmi([(t, t) for t in FILTRES], "Toutes les parties", lambda _: self._charger_liste())
        gauche.addWidget(self.filtre)
        self.liste = QListWidget()
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.liste.currentRowChanged.connect(self._montrer)
        self.liste.itemClicked.connect(lambda i: self._montrer(self.liste.row(i)))
        gauche.addWidget(self.liste, 1)
        self.b_revoir = bouton("Revoir cette partie", self.revoir)
        gauche.addWidget(self.b_revoir)
        self.b_suppr = bouton("Supprimer cette session", self.supprimer)
        gauche.addWidget(self.b_suppr)
        col = QWidget()
        col.setLayout(gauche)
        gauche.setContentsMargins(0, 0, 0, 0)
        col.setFixedWidth(230)
        h.addWidget(col)

        contenu = self.contenu = QWidget()
        contenu.setObjectName("page")
        v = QVBoxLayout(contenu)
        v.setContentsMargins(0, 0, 24, 0)
        v.setSpacing(14)
        self.entete = texte("", "soustitre")
        v.addWidget(self.entete)
        tuiles = QHBoxLayout()
        tuiles.setSpacing(14)
        ligne = QHBoxLayout()
        self.note = QLineEdit()
        self.note.setObjectName("cherche")
        self.note.setPlaceholderText("Ta note sur cette partie : boss du niveau 2, mal dormi…")
        self.note.setMaxLength(200)
        self.note.editingFinished.connect(self.noter)
        self.valeur = choix_parmi(VALEURS, "normale", lambda x: self.modifier(valeur=x))
        self.b_image = bouton("Garder l'image", self.garder_image)
        self.b_image.setToolTip("Enregistre toute cette page en image")
        v.addWidget(self.note)
        ligne.addWidget(self.valeur)
        ligne.addWidget(self.b_image)
        ligne.addStretch()
        v.addLayout(ligne)
        self.t = {k: Tuile(n) for k, n in (("duree", "Temps joué"), ("donnes", "Coups donnés"), ("coups", "Coups reçus"), ("appuis", "Appuis par minute"),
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

        self.c_combat = Carte("Les attaques", "Combien de fois chaque touche a porté, d'après la vie de l'adversaire")
        self.t_combat = VueProgression._table(["Touche", "Appuis", "Coups portés", "Réussite"])
        self.c_combat.corps.addWidget(self.t_combat)
        v.addWidget(self.c_combat)

        self.c_infos = Carte("Tes infos à l'écran", "Ce que j'ai lu au fil de la partie")
        self.g_infos = QGridLayout()
        self.g_infos.setSpacing(14)
        self.g_infos.setColumnStretch(0, 1)
        self.g_infos.setColumnStretch(1, 1)
        self.c_infos.corps.addLayout(self.g_infos)
        v.addWidget(self.c_infos)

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
        self.c_certitude = Carte("Ses hésitations", "Certitude du robot au fil de la partie, en %. Un creux : il ne savait pas quoi faire")
        self.g_certitude = Chronologie("% de certitude")
        self.c_certitude.corps.addWidget(self.g_certitude)
        v.addWidget(self.c_certitude)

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
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Touche", "Appuis", "Enfoncée (% du temps)", "Durée d'un appui"])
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
        self.vide = texte(VIDE, "doux")
        self.vide.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pile = QStackedWidget()
        self.pile.addWidget(self.vide)
        self.pile.addWidget(defile)
        self.progression = VueProgression()
        defile = QScrollArea()
        defile.setWidgetResizable(True)
        defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        defile.setWidget(self.progression)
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
        self.completes = sessions.lister(self.jeux.currentText())[::-1] if self.jeux.currentText() else []
        self.toutes = [s for s in self.completes if FILTRES[self.filtre.currentData()](s)]
        self.vide.setText(VIDE if not self.completes else "Aucune partie ne correspond à ce filtre.")
        self.liste.blockSignals(True)
        self.liste.clear()
        for s in self.toutes:
            quand = datetime.fromisoformat(s["date"])
            i = QListWidgetItem(f"{SIGNES[s['valeur']]}{qui(s)}, {format_duree(s['duree'])}\n{quand:%d/%m/%Y à %H:%M}")
            i.setSizeHint(QSize(0, 54))
            i.setToolTip(s["note"])
            self.liste.addItem(i)
        self.liste.blockSignals(False)
        self.b_suppr.setEnabled(bool(self.toutes))
        self.b_revoir.setEnabled(bool(self.toutes))
        self.b_progression.setEnabled(bool(self.completes))
        self.pile.setCurrentIndex(1 if self.toutes else 0)
        if self.toutes:
            self.liste.setCurrentRow(0)
            self._montrer(0)

    def voir_progression(self):
        self.progression.montrer(self.jeux.currentText(), self.completes)
        self.pile.setCurrentIndex(2)
        self.liste.clearSelection()
        self.b_revoir.setEnabled(False)
        self.b_suppr.setEnabled(False)      # aucune session n'est affichée

    def _montrer(self, rang):
        if not 0 <= rang < len(self.toutes):
            return
        self.pile.setCurrentIndex(1)
        self.b_suppr.setEnabled(True)
        s = self.courante = self.toutes[rang]
        self.b_revoir.setEnabled(not s["allegee"])
        self.b_revoir.setText("Images enlevées pour la place" if s["allegee"] else "Revoir cette partie")
        self.note.setText(s["note"])
        self.valeur.blockSignals(True)
        self.valeur.setCurrentIndex(self.valeur.findData(s["valeur"]))
        self.valeur.blockSignals(False)
        self.valeur.setVisible(s["images_montrees"] > 0)      # une partie du robot sans correction n'apprend rien
        c = s["combat"]
        self.t["donnes"].setVisible(bool(c))
        self.t["actif"].setVisible(not c)       # six tuiles ne tiennent pas en largeur
        self.t["donnes"].valeur.setText(str(c["donnes"]) if c else "–")
        lignes = [t for t in c["touches"] if t["touche"] or t["appuis"] >= 5] if c else []
        self.c_combat.setVisible(bool(lignes))
        VueProgression._remplir(self.t_combat, [[etiquette(t["nom"]), str(t["appuis"]), str(t["touche"]),
                                                 f"{round(100 * min(1, t['touche'] / t['appuis']))} %"] for t in lignes])
        auteur = s["auteur"]
        autre = "robot" if auteur == "humain" else "humain"
        autres = [a for a in self.completes if a["auteur"] == autre and not a["expert"]]
        quand = datetime.fromisoformat(s["date"])
        self.entete.setText(f"{'Ta partie' if auteur == 'humain' else 'Garde' if s['garde'] else 'Partie du bot expert' if s['expert'] else 'Partie du robot'} du {quand:%d/%m/%Y à %H:%M}")
        self.t["duree"].valeur.setText(format_duree(s["duree"]))
        self.t["appuis"].valeur.setText(nombre(s["appuis_minute"]))
        self.t["coups"].setVisible(s["coups"] is not None)
        self.t["coups"].valeur.setText(str(len(s["coups"] or [])))
        self.c_coups.setVisible(bool(s["coups"]))
        self.g_coups.montrer(s["coups"] or [], s["dossier"])
        self._montrer_infos(s)
        self.t["actif"].valeur.setText(f"{nombre(s['temps_actif'])} %")
        self.t["dernier"].setVisible(s["certitude"] is not None)
        self.t["dernier"].valeur.setText(f"{nombre(s['certitude'] or 0)} %")
        self.remarques.setText("\n".join(analyses.remarques(s, autres)))
        self.g_appuis.montrer(s["chrono_appuis"], s["tranche_s"], auteur)
        self.g_mouvement.montrer(s["chrono_mouvement"], s["tranche_s"], auteur)
        self.c_certitude.setVisible(bool(s["chrono_certitude"]))
        self.g_certitude.montrer(s["chrono_certitude"] or [], s["tranche_s"], auteur)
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
            for j, x in enumerate((etiquette(t["nom"]), str(t["appuis"]), nombre(t["tenue"], 1),
                                    "–" if t["duree"] is None else f"{nombre(t['duree'], 2)} s")):
                self.table.setItem(i, j, QTableWidgetItem(x))
        self.table.setFixedHeight(36 + 30 * len(s["touches"]))

    def _montrer_infos(self, s):
        while self.g_infos.count():
            w = self.g_infos.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.c_infos.setVisible(bool(s["infos"]))
        for k, i in enumerate(s["infos"]):
            unite = " %" if i["type"] == "barre" else ""
            case = QWidget()
            v = QVBoxLayout(case)
            v.setContentsMargins(0, 0, 0, 0)
            t = f"{i['nom']} : de {nombre(i['debut'])}{unite} à {nombre(i['fin'])}{unite}"
            if i["lisible"] < 80:
                t += f" (lu {i['lisible']} % du temps)"
            v.addWidget(texte(t, "", True))
            g = Chronologie("%" if unite else i["nom"].lower())
            g.montrer(i["chrono"], s["tranche_s"], s["auteur"])
            v.addWidget(g)
            self.g_infos.addWidget(case, k // 2, k % 2)

    def _basculer_table(self):
        montrer = self.table.isHidden()
        self.table.setVisible(montrer)
        self.b_table.setText("Masquer le tableau" if montrer else "Voir le tableau des touches")

    def noter(self):
        if self.courante and self.note.text().strip() != self.courante["note"]:
            self.modifier(note=self.note.text().strip())

    def modifier(self, **champs):
        if not self.courante:
            return
        try:
            sessions.modifier(self.courante["dossier"], **champs)
        except OSError as x:
            QMessageBox.warning(self, "Partie", f"Je n'ai pas pu l'enregistrer : {x}")
        self._recharger()

    def _recharger(self):
        """Relit la liste en restant sur la même partie."""
        dossier = self.courante["dossier"]
        self._charger_liste()
        rang = next((k for k, s in enumerate(self.toutes) if s["dossier"] == dossier), None)
        if rang is not None:
            self.liste.setCurrentRow(rang)

    def garder_image(self, chemin=None):
        chemin = chemin or QFileDialog.getSaveFileName(self, "Garder l'image", str(Path.home() / "analyse.png"), "Image (*.png)")[0]
        if chemin and not self.contenu.grab().save(chemin):
            QMessageBox.warning(self, "Image", "Je n'ai pas pu enregistrer l'image ici. Choisis un autre dossier.")

    def revoir(self):
        DialogueRevoir(self.window(), self.courante).exec()
        self._recharger()

    def supprimer(self):
        if self.courante and QMessageBox.question(
                self, "Supprimer", "Supprimer définitivement cette session ?") == QMessageBox.StandardButton.Yes:
            sessions.supprimer(self.courante["dossier"])
            self.ouvrir()


class PageReglages(QWidget):
    def __init__(self, fenetre):
        super().__init__()
        self.setObjectName("page")
        self.fenetre, self.fil, self.resultats = fenetre, None, None
        tout = QVBoxLayout(self)
        tout.setContentsMargins(24, 20, 0, 20)
        tout.setSpacing(14)
        tout.addWidget(texte("Réglages", "titre"))
        contenu = QWidget()
        contenu.setObjectName("page")
        v = QVBoxLayout(contenu)
        v.setContentsMargins(0, 0, 24, 0)
        v.setSpacing(14)
        d = reglages.charger()

        c = Carte("Pendant le jeu", "Choisis des touches dont ton jeu ne se sert pas")
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        self.touches = {}
        for k, (a, titre) in enumerate(reglages.ACTIONS.items()):
            self.touches[a] = choix_parmi([(t, t) for t in reglages.RACCOURCIS], d[a], lambda _: self._changer_touches())
            g.addWidget(texte(titre, "doux"), 0, k)
            g.addWidget(self.touches[a], 1, k)
        c.corps.addLayout(g)
        self.dit_touches = texte("", "retour", True)
        self.dit_touches.hide()
        c.corps.addWidget(self.dit_touches)
        self.sons = case("Petits sons quand il commence, te rend la main ou s'arrête", d["sons"], lambda x: reglages.changer(sons=x))
        c.corps.addWidget(self.sons)
        v.addWidget(c)

        c = Carte("Entraînement")
        self.auto = case("S'entraîner tout seul dès que j'ai fini de lui montrer une partie", d["auto"], lambda x: reglages.changer(auto=x))
        self.doux = case("En douceur : un seul cœur du processeur, plus long, mais le PC reste utilisable", d["doux"], lambda x: reglages.changer(doux=x))
        c.corps.addWidget(self.auto)
        c.corps.addWidget(self.doux)
        v.addWidget(c)

        c = Carte("Une IA pour l'aider", "Pour qu'il suive un but, pas seulement tes gestes. Il te faut une clé Gemini, gratuite sur "
                                         "aistudio.google.com, et avoir 18 ans. Des images de la fenêtre du jeu partent chez Google, rien d'autre de ton écran")
        ligne = QHBoxLayout()
        self.cle = QLineEdit()
        self.cle.setObjectName("cherche")
        self.cle.setEchoMode(QLineEdit.EchoMode.Password)
        self.cle.returnPressed.connect(self.garder_cle)
        ligne.addWidget(self.cle, 1)
        self.b_cle = bouton("Essayer et garder", self.garder_cle, "principal")
        self.b_sans_cle = bouton("Oublier ma clé", self.oublier_cle)
        ligne.addWidget(self.b_cle)
        ligne.addWidget(self.b_sans_cle)
        c.corps.addLayout(ligne)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.addWidget(texte("Quand elle regarde le jeu", "doux"), 0, 0)
        g.addWidget(texte("Questions au plus par partie", "doux"), 0, 1)
        g.addWidget(choix_parmi([(t, k) for k, t in IA_RYTHMES.items()], d["ia_rythme"], lambda x: reglages.changer(ia_rythme=x)), 1, 0)
        g.addWidget(choix_parmi([(str(n), n) for n in reglages.IA_MAXIS], d["ia_maxi"], lambda x: reglages.changer(ia_maxi=x)), 1, 1)
        c.corps.addLayout(g)
        self.dit_ia = texte("", "retour", True)
        c.corps.addWidget(self.dit_ia)
        self.essai_ia = None
        self._ecrire_ia()
        v.addWidget(c)

        c = Carte("Mes jeux", "Faire de la place enlève les images des vieilles parties du robot. Leurs analyses restent, et tes parties ne sont "
                              "jamais touchées")
        self.table = VueProgression._table(["Jeu", "Place prise", "Récupérable"])
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self._boutons)
        c.corps.addWidget(self.table)
        ligne = QHBoxLayout()
        self.b_alleger = bouton("Faire de la place", self.alleger)
        self.b_exporter = bouton("Sauvegarder ce jeu", self.exporter)
        self.b_copier = bouton("Copier ses réglages vers…", self.copier)
        self.b_importer = bouton("Remettre une sauvegarde", self.importer)
        for b in (self.b_alleger, self.b_exporter, self.b_copier, self.b_importer):
            ligne.addWidget(b)
        ligne.addStretch()
        c.corps.addLayout(ligne)
        self.dit_jeux = texte("", "retour", True)
        self.dit_jeux.hide()
        c.corps.addWidget(self.dit_jeux)
        v.addWidget(c)

        c = Carte("Un problème ?", "Je vérifie que je vois ton jeu, que je sais lire, que ton PC suit… Le rapport reste chez toi tant que tu ne "
                                   "l'envoies pas")
        ligne = QHBoxLayout()
        self.b_verifier = bouton("Tout vérifier", self.verifier, "principal")
        self.b_rapport = bouton("Copier le rapport", self.copier_rapport)
        self.b_rapport.setEnabled(False)
        ligne.addWidget(self.b_verifier)
        ligne.addWidget(self.b_rapport)
        ligne.addStretch()
        c.corps.addLayout(ligne)
        self.bilan = texte("", "", True)
        self.bilan.hide()
        c.corps.addWidget(self.bilan)
        v.addWidget(c)
        v.addStretch()
        defile = QScrollArea()
        defile.setWidgetResizable(True)
        defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        defile.setWidget(contenu)
        tout.addWidget(defile, 1)
        self.attente = QTimer(self, interval=100, timeout=self._bilan_pret)

    @staticmethod
    def _dire(etiquette_, t, erreur=False):
        etiquette_.setText(t)
        etiquette_.setVisible(bool(t))
        changer(etiquette_, "erreur", erreur)

    def _ecrire_ia(self):
        n = ia.utilisees()
        a = bool(ia.cle())
        self.cle.setPlaceholderText("Ta clé est gardée. Colles-en une autre pour la changer." if a else "Colle ta clé ici")
        self.b_sans_cle.setEnabled(a)
        self._dire(self.dit_ia, f"Ta clé est prête. Questions posées aujourd'hui : {sum(n.values())}." if a else "")

    def garder_cle(self):
        """Essaie la clé auprès de Google, sans bloquer la fenêtre, et ne la garde que si elle marche."""
        cle = "".join(self.cle.text().split())
        if not cle or self.essai_ia:
            return
        self.b_cle.setEnabled(False)
        self._dire(self.dit_ia, "J'essaie ta clé…")
        self.essai_ia = {}

        def essayer():
            try:
                ia.demander("Réponds juste : ok", cle_=cle)
                self.essai_ia["dit"] = ""
            except ia.Panne as x:
                self.essai_ia["dit"], self.essai_ia["genre"] = str(x), x.genre

        threading.Thread(target=essayer, daemon=True).start()
        self.attente_ia = QTimer(self, interval=100, timeout=lambda: self._cle_essayee(cle))
        self.attente_ia.start()

    def _cle_essayee(self, cle):
        if "dit" not in self.essai_ia:
            return
        self.attente_ia.stop()
        r, self.essai_ia = self.essai_ia, None
        self.b_cle.setEnabled(True)
        if r["dit"] and r["genre"] not in ("minute", "jour"):      # quota atteint : la clé, elle, est bonne
            return self._dire(self.dit_ia, f"{r['dit']} Je ne l'ai pas gardée.", True)
        try:
            ia.changer_cle(cle)
        except (OSError, ValueError) as x:
            return self._dire(self.dit_ia, str(x), True)
        self.cle.clear()
        self._ecrire_ia()

    def oublier_cle(self):
        ia.changer_cle("")
        self._ecrire_ia()

    def _changer_touches(self):
        try:
            reglages.changer(**{a: c.currentData() for a, c in self.touches.items()})
        except ValueError as x:
            return self._dire(self.dit_touches, f"{x} Je garde les anciennes.", True)
        relire_raccourcis()
        self.fenetre.jouer.ecrire_raccourcis()
        self._dire(self.dit_touches, "C'est noté, elles marcheront dès la prochaine partie.")

    def ouvrir(self):
        if not self.essai_ia:
            self._ecrire_ia()
        garde_ = self._jeu()
        self.jeux = archives.place()
        VueProgression._remplir(self.table, [[j, octets(p), octets(l) if l else "–"] for j, p, l in self.jeux])
        self.table.setVisible(bool(self.jeux))
        k = next((k for k, x in enumerate(self.jeux) if x[0] == (garde_ or self.fenetre.jouer.nom_jeu())), 0)
        if self.jeux:
            self.table.selectRow(k)
        self._boutons()

    def _jeu(self):
        k = self.table.currentRow()
        return self.table.item(k, 0).text() if k >= 0 and self.table.item(k, 0) else ""

    def _boutons(self):
        libre, jeu = not self.fenetre.moteur.occupe, self._jeu()
        a_liberer = next((l for j, _, l in getattr(self, "jeux", []) if j == jeu), 0)
        self.b_alleger.setEnabled(libre and a_liberer > 0)
        self.b_exporter.setEnabled(libre and bool(jeu))
        self.b_copier.setEnabled(libre and bool(jeu) and bool(archives.reglages_copiables(jeu)))
        self.b_importer.setEnabled(libre)

    def _travailler(self, action):
        """Lance une opération sur les fichiers et dit comment ça s'est passé."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            dit, erreur = action(), False
        except (OSError, ValueError) as x:
            dit, erreur = f"Ça n'a pas marché : {x}", True
        finally:
            QApplication.restoreOverrideCursor()
        self.ouvrir()
        self._dire(self.dit_jeux, dit, erreur)
        self.fenetre.jouer.actualiser()

    def alleger(self):
        jeu = self._jeu()
        if QMessageBox.question(self, "Faire de la place", f"Enlever les images des vieilles parties du robot sur {jeu} ? Leurs analyses restent, "
                                "mais tu ne pourras plus les revoir.") == QMessageBox.StandardButton.Yes:
            self._travailler(lambda: f"{octets(archives.alleger(jeu))} de libérés.")

    def exporter(self, chemin=None):
        jeu = self._jeu()
        chemin = chemin or QFileDialog.getSaveFileName(self, "Sauvegarder", str(Path.home() / f"{jeu}.zip"), "Sauvegarde (*.zip)")[0]
        if chemin:
            self._travailler(lambda: f"{jeu} est sauvegardé : {octets(archives.exporter(jeu, chemin))}. Mets ce fichier sur une clé USB, par exemple.")

    def importer(self, chemin=None):
        chemin = chemin or QFileDialog.getOpenFileName(self, "Remettre une sauvegarde", str(Path.home()), "Sauvegarde (*.zip)")[0]
        if chemin:
            self._travailler(lambda: f"C'est remis, sous le nom « {archives.importer(chemin)} ».")

    def copier(self, vers=None):
        jeu = self._jeu()
        autres = [j for j in sessions.lister_jeux() if j != jeu]
        if vers is None:
            vers, ok = QInputDialog.getItem(self, "Copier les réglages", f"Copier {', '.join(archives.reglages_copiables(jeu)).lower()} de {jeu} vers "
                                            "ce jeu. Ses propres réglages seront remplacés.", autres, 0, True)
            if not ok or not vers.strip():
                return
        self._travailler(lambda: f"Copié vers {vers} : {', '.join(archives.copier_reglages(jeu, vers)).lower() or 'rien'}.")

    def verifier(self):
        jouer = self.fenetre.jouer
        fen, jeu, systeme = jouer.fenetres.currentData(), jouer.nom_jeu(), type(jouer.systeme)
        self.resultats = None

        def faire():
            try:
                self.resultats = diagnostic.verifier(systeme, Capteur, fen, jeu)
            except Exception as x:
                diagnostic.noter_erreur("vérification")
                self.resultats = [(diagnostic.MAUVAIS, f"La vérification a échoué : {x}")]
        self.b_verifier.setEnabled(False)
        self._dire(self.bilan, "Je vérifie…")
        self.fil = threading.Thread(target=faire, daemon=True)
        self.fil.start()
        self.attente.start()

    def _bilan_pret(self):
        if self.resultats is None:
            return
        self.attente.stop()
        self.b_verifier.setEnabled(True)
        self.b_rapport.setEnabled(True)
        signes = {diagnostic.BON: "✓", diagnostic.MOYEN: "⚠", diagnostic.MAUVAIS: "✗"}
        self.bilan.setText("\n".join(f"{signes[e]} {t}" for e, t in self.resultats))

    def copier_rapport(self):
        QApplication.clipboard().setText(diagnostic.rapport(self.resultats))
        self.b_rapport.setText("Copié !")
        QTimer.singleShot(1500, lambda: self.b_rapport.setText("Copier le rapport"))


class Fenetre(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RBT-TAS")
        self.resize(1180, 780)
        self.moteur = Moteur()
        self.fini_vu = 0
        relire_raccourcis()
        retrouvees = secours.recuperer()
        self.jouer, self.analyses = PageJouer(self.moteur, creer_systeme()), PageAnalyses()
        self.pages = QStackedWidget()
        self.pages.addWidget(self.jouer)
        self.pages.addWidget(self.analyses)
        self.reglages = PageReglages(self)
        self.pages.addWidget(self.reglages)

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
                    bouton("Analyses", lambda: self.aller(1), "nav"),
                    bouton("Réglages", lambda: self.aller(2), "nav")]
        for n in self.nav:
            n.setCheckable(True)
            b.addWidget(n)
        b.addStretch()
        v = maj.version()
        note = texte("Jeux solo uniquement : en ligne, c'est le ban." + (f"\n\nVersion {v}" if v else ""), "doux", True)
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
        if retrouvees:
            self.moteur.etat.message = "J'ai retrouvé " + ", ".join(f"{format_duree(s)} de {j}" for j, s in retrouvees) + ", coupé par un plantage."
        self.minuteur = QTimer(self, interval=100, timeout=self.tic)
        self.minuteur.start()

    def aller(self, i):
        self.pages.setCurrentIndex(i)
        for k, n in enumerate(self.nav):
            n.setChecked(k == i)
        if i == 0:
            self.jouer.rafraichir()     # une clé a pu être ajoutée dans les réglages
        elif i == 1:
            self.analyses.ouvrir(self.jouer.nom_jeu())
        elif i == 2:
            self.reglages.ouvrir()

    def tic(self):
        self.jouer.tic()
        e = self.moteur.etat
        if e.fini != self.fini_vu and not self.moteur.occupe:
            self.fini_vu = e.fini
            self.jouer.rafraichir()
            if e.derniere_session:  # une partie vient de finir : place aux analyses
                self.aller(1)
                if (self.jouer.vient_de_montrer and reglages.charger()["auto"] and self.jouer.b_apprendre.isEnabled()):
                    self.jouer.apprendre()
            self.jouer.vient_de_montrer = False
            if e.questions:
                self.jouer.voir_questions()
                QApplication.alert(self)    # l'appli clignote dans la barre des tâches

    def closeEvent(self, ev):
        self.moteur.arreter(attendre=True)  # relâche les touches et sauve la session
        ev.accept()


def lancer():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    def grave(genre, x, trace):      # une erreur dans l'interface ne doit pas passer inaperçue
        try:
            raise x.with_traceback(trace)
        except genre:
            diagnostic.noter_erreur("interface")
        sys.__excepthook__(genre, x, trace)
    sys.excepthook = grave
    f = Fenetre()
    f.show()
    if os.environ.get("RBT_ESSAI"):  # examen automatique : on vérifie juste que tout s'ouvre
        QTimer.singleShot(1500, app.quit)
    return app.exec()
