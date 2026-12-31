"""OpenCV, chargé seulement quand on s'en sert : l'appli s'ouvre plus vite."""


class _Paresseux:
    def __getattr__(self, nom):
        import cv2 as vrai
        v = getattr(vrai, nom)
        setattr(self, nom, v)
        return v


cv2 = _Paresseux()
