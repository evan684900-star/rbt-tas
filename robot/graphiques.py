"""Graphiques dessinés à la main avec Qt (survol inclus)."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .analyses import format_duree, nombre
from .touches import etiquette

SURFACE, GRILLE_, BASE = QColor("#191919"), QColor("#303030"), QColor("#474747")
ENCRE, ENCRE2 = QColor("#efefef"), QColor("#9c9c9c")
# La couleur suit le joueur, partout dans l'appli.
COULEUR = {"humain": QColor("#338ced"), "robot": QColor("#e76624")}
NOM = {"humain": "Toi", "robot": "Robot"}


def _police(px, gras=False):
    f = QFont()
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.DemiBold if gras else QFont.Weight.Normal)
    return f


def _pas_rond(maxi, n=3):
    brut = max(maxi, 1e-6) / n
    p = 10 ** math.floor(math.log10(brut))
    return next(m * p for m in (1, 2, 5, 10) if m * p >= brut)


class _Graphique(QWidget):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.survol = None

    def leaveEvent(self, _):
        self.survol = None
        self.update()

    def _peintre(self):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setFont(_police(12))
        return p


class Chronologie(_Graphique):
    """Courbe d'une seule mesure au fil de la session."""
    GAUCHE, BAS, HAUT, DROITE = 44, 22, 10, 14

    def __init__(self, unite, decimales=0):
        super().__init__()
        self.unite, self.decimales = unite, decimales
        self.valeurs, self.tranche, self.couleur = [], 1, COULEUR["humain"]
        self.setMinimumHeight(130)

    def montrer(self, valeurs, tranche, auteur):
        self.valeurs, self.tranche, self.couleur = valeurs, tranche, COULEUR[auteur]
        self.survol = None
        self.update()

    def _zone(self):
        return QRectF(self.GAUCHE, self.HAUT, self.width() - self.GAUCHE - self.DROITE,
                      self.height() - self.HAUT - self.BAS)

    def _x(self, i):
        z, n = self._zone(), len(self.valeurs)
        return z.left() + (z.width() * i / (n - 1) if n > 1 else z.width() / 2)

    def mouseMoveEvent(self, e):
        n = len(self.valeurs)
        if not n:
            return
        z = self._zone()
        i = round((e.position().x() - z.left()) / z.width() * (n - 1)) if n > 1 else 0
        self.survol = min(max(i, 0), n - 1)
        t = self.survol * self.tranche
        QToolTip.showText(e.globalPosition().toPoint(),
                          f"{format_duree(t)} à {format_duree(t + self.tranche)}\n"
                          f"{nombre(self.valeurs[self.survol], self.decimales)} {self.unite}", self)
        self.update()

    def paintEvent(self, _):
        p, z = self._peintre(), self._zone()
        if not self.valeurs:
            return
        pas = _pas_rond(max(self.valeurs))
        haut = max(pas, math.ceil(max(self.valeurs) / pas) * pas)

        def y(v):
            return z.bottom() - v / haut * z.height()

        for k in range(round(haut / pas) + 1):
            v = k * pas
            p.setPen(QPen(BASE if k == 0 else GRILLE_, 1))
            p.drawLine(QPointF(z.left(), y(v)), QPointF(z.right(), y(v)))
            p.setPen(ENCRE2)
            p.drawText(QRectF(0, y(v) - 9, self.GAUCHE - 8, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       nombre(v, 0 if pas >= 1 else 1 if pas >= 0.1 else 2))
        total = len(self.valeurs) * self.tranche
        for part, cote in ((0, Qt.AlignmentFlag.AlignLeft), (0.5, Qt.AlignmentFlag.AlignHCenter),
                           (1, Qt.AlignmentFlag.AlignRight)):
            cx = z.left() + part * z.width()
            gauche = {0: cx, 0.5: cx - 50, 1: cx - 100}[part]
            p.drawText(QRectF(gauche, z.bottom() + 4, 100, 18), cote, format_duree(total * part))

        points = [QPointF(self._x(i), y(v)) for i, v in enumerate(self.valeurs)]
        ligne = QPainterPath(points[0])
        for q in points[1:]:
            ligne.lineTo(q)
        aire = QPainterPath(ligne)
        aire.lineTo(points[-1].x(), z.bottom())
        aire.lineTo(points[0].x(), z.bottom())
        fond = QColor(self.couleur)
        fond.setAlphaF(0.10)
        p.fillPath(aire, fond)
        p.setPen(QPen(self.couleur, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(ligne)
        if self.survol is not None or len(points) == 1:
            q = points[self.survol or 0]
            if self.survol is not None:
                p.setPen(QPen(ENCRE2, 1))
                p.drawLine(QPointF(q.x(), z.top()), QPointF(q.x(), z.bottom()))
            p.setPen(QPen(SURFACE, 2))
            p.setBrush(self.couleur)
            p.drawEllipse(q, 5, 5)


class Frise(_Graphique):
    """La partie en une bande : cliquer pour s'y rendre. En haut les coups reçus, dessous les ratés."""

    def __init__(self, aller):
        super().__init__()
        self.aller, self.n, self.i = aller, 1, 0
        self.coups, self.rates = [], []
        self.setFixedHeight(46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @staticmethod
    def plages(masque):
        """[(début, fin)] des suites de True."""
        r, debut = [], None
        for i, v in enumerate([*masque, False]):
            if v and debut is None:
                debut = i
            elif not v and debut is not None:
                r.append((debut, i))
                debut = None
        return r

    def montrer(self, n, i, coups, rates):
        self.n, self.i, self.coups, self.rates = max(n, 1), i, coups, self.plages(rates)
        self.update()

    def deplacer(self, i):
        self.i = i
        self.update()

    def _pointer(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.aller(min(max(int(e.position().x() / max(self.width(), 1) * self.n), 0), self.n - 1))

    mousePressEvent = mouseMoveEvent = _pointer

    def paintEvent(self, _):
        p, l = self._peintre(), self.width() / self.n
        p.fillRect(QRectF(0, 14, self.width(), 24), QColor("#262626"))
        for a, b in self.rates:
            p.fillRect(QRectF(a * l, 14, max(2.0, (b - a) * l), 24), QColor("#6b5a1e"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#dc3c3d"))
        for i in self.coups:
            x = (i + 0.5) * l
            p.drawPolygon([QPointF(x - 5, 2), QPointF(x + 5, 2), QPointF(x, 12)])
        p.fillRect(QRectF((self.i + 0.5) * l - 1, 12, 2, 28), ENCRE)


class Evolution(_Graphique):
    """Une mesure, partie après partie : un point par partie, une couleur par joueur."""
    GAUCHE, BAS, HAUT, DROITE, MAXI = 44, 22, 32, 14, 30

    def __init__(self):
        super().__init__()
        self.series, self.unite = {}, ""
        self.setMinimumHeight(170)

    def montrer(self, series, unite):
        """series : {auteur: [(date, valeur)]}. Seules les 30 dernières parties de chacun sont montrées."""
        self.series, self.unite = {a: s[-self.MAXI:] for a, s in series.items() if s}, unite
        self.survol = None
        self.update()

    def _points(self):
        dates = sorted({d for s in self.series.values() for d, _ in s})
        z = QRectF(self.GAUCHE, self.HAUT, self.width() - self.GAUCHE - self.DROITE, self.height() - self.HAUT - self.BAS)
        maxi = max((v for s in self.series.values() for _, v in s), default=0)
        pas = _pas_rond(max(maxi, 0.01))
        haut = max(pas, math.ceil(maxi / pas) * pas)
        x = {d: z.left() + (z.width() * i / (len(dates) - 1) if len(dates) > 1 else z.width() / 2) for i, d in enumerate(dates)}
        return z, pas, haut, {a: [QPointF(x[d], z.bottom() - max(v, 0) / haut * z.height()) for d, v in s]
                              for a, s in self.series.items()}

    def mouseMoveEvent(self, e):
        points = self._points()[3]
        pres = [((q - e.position()).manhattanLength(), a, i) for a, s in points.items() for i, q in enumerate(s)]
        self.survol = min(pres)[1:] if pres and min(pres)[0] < 40 else None
        if self.survol:
            a, i = self.survol
            d, v = self.series[a][i]
            QToolTip.showText(e.globalPosition().toPoint(), f"{NOM[a]}, le {d[8:10]}/{d[5:7]} à {d[11:16]}\n{nombre(v, 1)} {self.unite}", self)
        self.update()

    def paintEvent(self, _):
        p = self._peintre()
        if not self.series:
            return
        z, pas, haut, points = self._points()
        for k in range(round(haut / pas) + 1):
            y = z.bottom() - k * pas / haut * z.height()
            p.setPen(QPen(BASE if k == 0 else GRILLE_, 1))
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
            p.setPen(ENCRE2)
            p.drawText(QRectF(0, y - 9, self.GAUCHE - 8, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       nombre(k * pas, 0 if pas >= 1 else 1 if pas >= 0.1 else 2))
        p.drawText(QRectF(z.left(), z.bottom() + 4, 160, 18), Qt.AlignmentFlag.AlignLeft, "Plus anciennes")
        p.drawText(QRectF(z.right() - 160, z.bottom() + 4, 160, 18), Qt.AlignmentFlag.AlignRight, "Plus récentes")
        x = 0
        for a, s in points.items():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(COULEUR[a])
            p.drawEllipse(QPointF(x + 5, 10), 5, 5)
            p.setPen(ENCRE2)
            p.drawText(QPointF(x + 16, 15), NOM[a])
            x += 80
            ligne = QPainterPath(s[0])
            for q in s[1:]:
                ligne.lineTo(q)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(COULEUR[a], 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(ligne)
            for i, q in enumerate(s):
                p.setPen(QPen(SURFACE, 2))
                p.setBrush(COULEUR[a])
                r = 7 if self.survol == (a, i) else 5
                p.drawEllipse(q, r, r)


class BarresTouches(_Graphique):
    """Temps de maintien de chaque touche, une barre par joueur."""
    LIGNE_1, LIGNE_2, EPAISSEUR, LEGENDE = 30, 42, 14, 26

    def __init__(self):
        super().__init__()
        self.series, self.noms = [], []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def montrer(self, series):
        """series : liste de (auteur, {touche: % du temps})."""
        self.series = series
        noms = {n for _, s in series for n in s}
        self.noms = sorted(noms, key=lambda n: -max(s.get(n, 0) for _, s in series))[:8]
        self.pas = self.LIGNE_2 if len(series) > 1 else self.LIGNE_1
        self.debut = self.LEGENDE if len(series) > 1 else 0
        self.setFixedHeight(self.debut + self.pas * max(len(self.noms), 1) + 4)
        self.survol = None
        self.update()

    def mouseMoveEvent(self, e):
        i = int((e.position().y() - self.debut) // self.pas) if self.noms else -1
        self.survol = i if 0 <= i < len(self.noms) else None
        if self.survol is not None:
            nom = self.noms[i]
            QToolTip.showText(e.globalPosition().toPoint(), etiquette(nom) + "".join(
                f"\n{NOM[a]} : enfoncée {nombre(s.get(nom, 0), 1)} % du temps" for a, s in self.series), self)
        self.update()

    def paintEvent(self, _):
        p = self._peintre()
        if not self.noms:
            p.setPen(ENCRE2)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "Aucune touche pressée.")
            return
        if len(self.series) > 1:
            x = 0
            for a, _ in self.series:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(COULEUR[a])
                p.drawRoundedRect(QRectF(x, 5, 10, 10), 3, 3)
                p.setPen(ENCRE2)
                p.drawText(QPointF(x + 16, 15), NOM[a])
                x += 80
        gauche, droite = 84, 56
        maxi = max(max(s.get(n, 0) for n in self.noms) for _, s in self.series) or 1
        for i, nom in enumerate(self.noms):
            y0 = self.debut + i * self.pas
            if i == self.survol:
                p.fillRect(QRectF(0, y0, self.width(), self.pas), QColor("#222222"))
            p.setPen(ENCRE)
            p.drawText(QRectF(0, y0, gauche - 10, self.pas),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, etiquette(nom))
            bloc = len(self.series) * self.EPAISSEUR + (len(self.series) - 1) * 2
            for k, (a, s) in enumerate(self.series):
                v = s.get(nom, 0)
                y = y0 + (self.pas - bloc) / 2 + k * (self.EPAISSEUR + 2)
                l = v / maxi * (self.width() - gauche - droite)
                if l > 0:
                    r = min(4.0, l)
                    c = QPainterPath()
                    c.moveTo(gauche, y)
                    c.lineTo(gauche + l - r, y)
                    c.quadTo(gauche + l, y, gauche + l, y + r)
                    c.lineTo(gauche + l, y + self.EPAISSEUR - r)
                    c.quadTo(gauche + l, y + self.EPAISSEUR, gauche + l - r, y + self.EPAISSEUR)
                    c.lineTo(gauche, y + self.EPAISSEUR)
                    c.closeSubpath()
                    p.fillPath(c, COULEUR[a])
                p.setPen(ENCRE2)
                p.drawText(QRectF(gauche + l + 6, y - 2, droite, self.EPAISSEUR + 4),
                           Qt.AlignmentFlag.AlignVCenter, f"{nombre(v, 1 if v < 10 else 0)} %")
            p.setPen(QPen(BASE, 1))
            p.drawLine(QPointF(gauche, y0), QPointF(gauche, y0 + self.pas))


class CarteActivite(_Graphique):
    """Les endroits de l'écran où ça bouge, par-dessus une capture du jeu."""

    def __init__(self):
        super().__init__()
        self.fond, self.voile, self.carte = None, None, []
        self.setMinimumHeight(220)

    def montrer(self, carte, chemin_ecran):
        self.fond, self.carte = QPixmap(chemin_ecran), carte
        n = len(carte)
        img = QImage(n, n, QImage.Format.Format_ARGB32)
        for y, ligne in enumerate(carte):
            for x, v in enumerate(ligne):
                img.setPixelColor(x, y, QColor(0x84, 0xB9, 0xF3, int(235 * v ** 0.6)))
        self.voile = QPixmap.fromImage(img)
        self.survol = None
        self.update()

    def _zone(self):
        w, h = (self.fond.width(), self.fond.height()) if self.fond and not self.fond.isNull() else (16, 9)
        e = min(self.width() / w, (self.height() - 28) / h)
        return QRectF((self.width() - w * e) / 2, 0, w * e, h * e)

    def mouseMoveEvent(self, e):
        z, q, n = self._zone(), e.position(), len(self.carte)
        if n and z.contains(q):
            x = min(int((q.x() - z.left()) / z.width() * n), n - 1)
            y = min(int((q.y() - z.top()) / z.height() * n), n - 1)
            QToolTip.showText(e.globalPosition().toPoint(),
                              f"{nombre(self.carte[y][x] * 100)} % de l'activité maximale", self)

    def paintEvent(self, _):
        p = self._peintre()
        if not self.voile:
            return
        z = self._zone()
        contour = QPainterPath()
        contour.addRoundedRect(z, 8, 8)
        p.save()
        p.setClipPath(contour)
        p.fillRect(z, QColor("#0b0b0b"))
        if not self.fond.isNull():
            p.setOpacity(0.35)
            p.drawPixmap(z, self.fond, QRectF(self.fond.rect()))
            p.setOpacity(1)
        p.drawPixmap(z, self.voile, QRectF(self.voile.rect()))
        p.restore()
        y = z.bottom() + 12
        p.setPen(ENCRE2)
        p.drawText(QRectF(z.left(), y - 2, 60, 16), Qt.AlignmentFlag.AlignVCenter, "Calme")
        for i in range(60):
            c = QColor(0x84, 0xB9, 0xF3, int(235 * ((i + 1) / 60) ** 0.6))
            p.fillRect(QRectF(z.left() + 48 + i * 2, y + 1, 2, 10), c)
        p.drawText(QRectF(z.left() + 176, y - 2, 80, 16), Qt.AlignmentFlag.AlignVCenter, "Agité")
