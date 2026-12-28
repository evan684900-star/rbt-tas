"""Petit jeu d'essai : attrape les balles avec les flèches gauche et droite."""
import random
import sys

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QApplication, QWidget

L, H, PANIER, RAYON = 480, 480, 90, 16


class Attrape(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Attrape la balle")
        self.setFixedSize(L, H)
        self.x, self.pris, self.rates, self.touches = L / 2, 0, 0, set()
        self.nouvelle()
        self.minuteur = QTimer(self, interval=16, timeout=self.avancer)
        self.minuteur.start()

    def nouvelle(self):
        self.bx, self.by = random.uniform(RAYON, L - RAYON), -RAYON

    def keyPressEvent(self, e):
        if not e.isAutoRepeat():
            self.touches.add(e.key())

    def keyReleaseEvent(self, e):
        if not e.isAutoRepeat():
            self.touches.discard(e.key())

    def focusOutEvent(self, e):
        self.touches.clear()

    def avancer(self):
        sens = (Qt.Key.Key_Right in self.touches) - (Qt.Key.Key_Left in self.touches)
        self.x = min(max(self.x + sens * 6, PANIER / 2), L - PANIER / 2)
        self.by += 4.5
        if self.by >= H - 40:
            if abs(self.bx - self.x) < PANIER / 2 + RAYON / 2:
                self.pris += 1
            else:
                self.rates += 1
            print(f"pris={self.pris} rates={self.rates}", flush=True)
            self.nouvelle()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#14213d"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#fca311"))
        p.drawEllipse(QRectF(self.bx - RAYON, self.by - RAYON, 2 * RAYON, 2 * RAYON))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(self.x - PANIER / 2, H - 34, PANIER, 16), 6, 6)
        p.setPen(QColor("#8d99ae"))
        p.setFont(QFont("Segoe UI", 12))
        p.drawText(14, 26, f"Attrapées : {self.pris}   Ratées : {self.rates}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    jeu = Attrape()
    jeu.show()
    sys.exit(app.exec())
