"""Petit jeu d'essai tout en texte : il écrit un message au hasard et attend la bonne réaction."""
import random
import sys
import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QApplication, QWidget

L, H = 800, 600
# (message, réaction attendue) : une touche, « toute » pour n'importe laquelle, « clic » sur le message, None pour ne rien faire
MESSAGES = [("Appuie sur une touche", "toute"), ("Appuie sur E pour parler", Qt.Key.Key_E), ("Appuyez sur F", Qt.Key.Key_F),
            ("Press K to jump", Qt.Key.Key_K), ("Continuer", "clic"), ("GAME OVER", Qt.Key.Key_Return), ("Zone dangereuse", Qt.Key.Key_Q),
            ("Bienvenue au village", None), ("N'appuie pas sur F", None), ("Partie sauvegardée", None), ("Quitter", None)]
PATIENCE = 10.0


class Messages(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Messages")
        self.setFixedSize(L, H)
        self.bons = self.faux = self.rates = 0
        self.delais, self.reste, self.avant = [], [], None
        self.suivant()
        self.minuteur = QTimer(self, interval=30, timeout=self.avancer)
        self.minuteur.start()

    def suivant(self):
        if not self.reste:
            self.reste = random.sample(MESSAGES, len(MESSAGES))
        self.texte, self.attendu = self.reste.pop()
        self.debut, self.vide = time.monotonic(), time.monotonic() + 0.5
        self.taille = random.randint(15, 34)
        self.fond, self.encre = random.choice([("#14161c", "#e8e8ee"), ("#2c4a2e", "#f4e9b0"), ("#d9d2c0", "#30241a"), ("#3a2140", "#ffffff")])
        self.cadre = QRectF(random.randint(20, 260), random.randint(20, H - 90), 500, 60)
        self.decor = [(random.randrange(L), random.randrange(H), random.randrange(20, 90)) for _ in range(14)]

    def noter(self, juste):
        self.bons += juste
        self.faux += not juste
        if juste and self.attendu is not None:
            self.delais.append(time.monotonic() - self.debut - 0.5)
        if not juste:
            print("ERREUR", repr(self.texte), self.recu, flush=True)
        self.dire()
        self.suivant()

    def dire(self):
        d = sorted(self.delais)
        print(f"bons={self.bons} faux={self.faux} rates={self.rates} delai={d[len(d) // 2] if d else 0:.2f}", flush=True)

    def keyPressEvent(self, e):
        if not e.isAutoRepeat() and time.monotonic() > self.vide + 0.25:     # une touche partie juste avant le changement ne compte pas
            self.recu = e.text()
            self.noter(self.attendu == "toute" or e.key() == self.attendu)

    def mousePressEvent(self, e):
        if time.monotonic() > self.vide + 0.25:
            self.recu = "clic"
            self.noter(self.attendu == "clic" and self.cadre.contains(e.position()))

    def avancer(self):
        if time.monotonic() - self.debut > (PATIENCE if self.attendu is not None else 5.0):
            if self.attendu is None:
                self.bons += 1
            else:
                self.rates += 1
                print("RATÉ", repr(self.texte), self.taille, self.fond, flush=True)
            self.dire()
            self.suivant()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.fond))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(128, 128, 128, 40))
        for k, (x, y, t) in enumerate(self.decor):      # un décor qui bouge
            p.drawEllipse(QRectF((x + (time.monotonic() * 30 * (1 + k % 3))) % L, y, t, t))
        if time.monotonic() > self.vide:
            f = QFont("Sans Serif")
            f.setPixelSize(self.taille)
            p.setFont(f)
            p.setPen(QColor(self.encre))
            p.drawText(self.cadre, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.texte)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    f = Messages()
    f.show()
    app.exec()
