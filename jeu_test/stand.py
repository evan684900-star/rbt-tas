"""Petit stand de tir d'essai : clique sur les ratons, épargne les poules. L'arme se sort avec la touche 2."""
import random
import sys

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget

L, H = 640, 480


class Stand(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Stand de tir")
        self.setFixedSize(L, H)
        self.setMouseTracking(True)
        self.betes, self.t, self.arme = [], 0, "--libre" in sys.argv
        self.ratons = self.fuites = self.poules = self.vide = 0
        self.decor = [(random.randrange(L), random.randrange(H), random.randrange(20, 70), random.randrange(12)) for _ in range(60)]
        self.minuteur = QTimer(self, interval=16, timeout=self.avancer)
        self.minuteur.start()

    def dire(self):
        print(f"ratons={self.ratons} fuites={self.fuites} poules={self.poules} vide={self.vide}", flush=True)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_2:
            self.arme = True

    def mousePressEvent(self, e):
        if not self.arme:
            return
        p = e.position()
        for b in self.betes:
            if abs(p.x() - b["x"]) < 24 and abs(p.y() - b["y"]) < 18:
                self.betes.remove(b)
                if b["raton"]:
                    self.ratons += 1
                else:
                    self.poules += 1
                break
        else:
            self.vide += 1
        self.dire()

    def avancer(self):
        self.t += 1
        if self.t % 90 == 1:
            sens = random.choice((-1, 1))
            self.betes.append({"x": -20 if sens > 0 else L + 20, "y": random.uniform(80, H - 60), "sens": sens,
                               "raton": random.random() < 0.6})
        for b in list(self.betes):
            b["x"] += b["sens"] * 1.6
            if not -30 < b["x"] < L + 30:
                self.betes.remove(b)
                if b["raton"]:
                    self.fuites += 1
                    self.dire()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#4c5b3c"))
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, t, c in self.decor:
            p.setBrush(QColor(60 + c * 3, 74 + c * 3, 44 + c * 2))
            p.drawEllipse(QRectF(x, y, t, t / 2))
        for b in self.betes:
            p.save()
            p.translate(b["x"], b["y"])
            p.scale(b["sens"], 1)
            patte = 3 if self.t // 8 % 2 else -3
            if b["raton"]:
                p.setBrush(QColor("#3a3a40"))
                p.drawRect(QRectF(-12 + patte, 8, 5, 9))
                p.drawRect(QRectF(6 - patte, 8, 5, 9))
                p.setBrush(QColor("#8b8b93"))
                p.drawEllipse(QRectF(-18, -9, 32, 20))
                for k in range(3):
                    p.setBrush(QColor("#2b2b30" if k % 2 else "#a9a9b2"))
                    p.drawRect(QRectF(-29 + k * 5, -8, 5, 7))
                p.setBrush(QColor("#d5d5dc"))
                p.drawEllipse(QRectF(8, -15, 18, 16))
                p.setBrush(QColor("#1c1c20"))
                p.drawRect(QRectF(13, -10, 12, 4))
            else:
                p.setBrush(QColor("#d9a520"))
                p.drawRect(QRectF(-3 + patte, 8, 3, 9))
                p.drawRect(QRectF(3 - patte, 8, 3, 9))
                p.setBrush(QColor("#f4efe2"))
                p.drawEllipse(QRectF(-15, -8, 28, 18))
                p.drawEllipse(QRectF(7, -17, 12, 14))
                p.setBrush(QColor("#d3322b"))
                p.drawRect(QRectF(10, -21, 7, 5))
                p.setBrush(QColor("#d9a520"))
                p.drawPolygon(QPolygonF([QPointF(18, -12), QPointF(25, -9), QPointF(18, -7)]))
            p.restore()
        p.setPen(QColor("#ffffff"))
        p.setFont(QFont("Segoe UI", 12))
        p.drawText(14, 26, f"Ratons : {self.ratons}   Fuites : {self.fuites}   Poules : {self.poules}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    jeu = Stand()
    jeu.show()
    sys.exit(app.exec())
