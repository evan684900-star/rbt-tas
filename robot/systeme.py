"""Accès au système : fenêtres, lecture des touches, envoi des touches.

Windows est la cible. La version X11 (Linux) sert surtout aux tests automatiques.
Les deux classes offrent les mêmes méthodes.
"""
import os
import sys

from . import reglages
from .touches import CLICS, FLECHES, TOUCHES


def _raccourcis():
    r = reglages.charger()
    return {a: r[a] for a in reglages.ACTIONS}


class SystemeWindows:
    def __init__(self):
        import ctypes
        from ctypes import wintypes as w

        self.c, self.w = ctypes, w
        self.raccourcis = {a: 0x6F + int(t[1:]) for a, t in _raccourcis().items()}      # F1 : 0x70
        self.u = u = ctypes.WinDLL("user32", use_last_error=True)
        self.dwm = ctypes.WinDLL("dwmapi")
        try:  # coordonnées en vrais pixels, même avec un écran zoomé à 125 %
            u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            u.SetProcessDPIAware()

        class Souris(ctypes.Structure):
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD),
                        ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]

        class Clavier(ctypes.Structure):
            _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                        ("time", w.DWORD), ("extra", ctypes.c_size_t)]

        class Union(ctypes.Union):
            _fields_ = [("souris", Souris), ("clavier", Clavier)]

        class Entree(ctypes.Structure):
            _fields_ = [("type", w.DWORD), ("u", Union)]

        self.Entree = Entree
        self.PROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        for nom, args, res in [
            ("EnumWindows", [self.PROC, w.LPARAM], w.BOOL),
            ("IsWindow", [w.HWND], w.BOOL),
            ("IsWindowVisible", [w.HWND], w.BOOL),
            ("IsIconic", [w.HWND], w.BOOL),
            ("GetWindowTextLengthW", [w.HWND], ctypes.c_int),
            ("GetWindowTextW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            ("GetWindowThreadProcessId", [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
            ("GetClientRect", [w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
            ("ClientToScreen", [w.HWND, ctypes.POINTER(w.POINT)], w.BOOL),
            ("GetForegroundWindow", [], w.HWND),
            ("SetForegroundWindow", [w.HWND], w.BOOL),
            ("ShowWindow", [w.HWND, ctypes.c_int], w.BOOL),
            ("GetCursorPos", [ctypes.POINTER(w.POINT)], w.BOOL),
            ("GetSystemMetrics", [ctypes.c_int], ctypes.c_int),
            ("GetAsyncKeyState", [ctypes.c_int], ctypes.c_short),
            ("MapVirtualKeyW", [w.UINT, w.UINT], w.UINT),
            ("SendInput", [w.UINT, ctypes.POINTER(Entree), ctypes.c_int], w.UINT),
        ]:
            f = getattr(u, nom)
            f.argtypes, f.restype = args, res
        self.dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]

    def lister_fenetres(self):
        c, w, u = self.c, self.w, self.u
        trouvees = []

        def visiter(h, _):
            if not u.IsWindowVisible(h):
                return True
            pid = w.DWORD()
            u.GetWindowThreadProcessId(h, c.byref(pid))
            if pid.value == os.getpid():
                return True
            cachee = w.DWORD(0)  # applis du Store en veille : « visibles » mais masquées
            self.dwm.DwmGetWindowAttribute(h, 14, c.byref(cachee), 4)
            n = u.GetWindowTextLengthW(h)
            if cachee.value or not n:
                return True
            texte = c.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, texte, n + 1)
            if texte.value != "Program Manager":
                trouvees.append((h, texte.value))
            return True

        u.EnumWindows(self.PROC(visiter), 0)
        return sorted(trouvees, key=lambda f: f[1].lower())

    def existe(self, h):
        return bool(self.u.IsWindow(h))

    def zone(self, h):
        """Intérieur de la fenêtre (x, y, largeur, hauteur), ou None si réduite."""
        if self.u.IsIconic(h):
            return None
        r, p = self.w.RECT(), self.w.POINT(0, 0)
        if not self.u.GetClientRect(h, self.c.byref(r)):
            return None
        self.u.ClientToScreen(h, self.c.byref(p))
        return (p.x, p.y, r.right, r.bottom) if r.right > 0 and r.bottom > 0 else None

    def est_active(self, h):
        return self.u.GetForegroundWindow() == h

    def activer(self, h):
        if self.u.IsIconic(h):
            self.u.ShowWindow(h, 9)
        self.u.SetForegroundWindow(h)

    def curseur(self):
        p = self.w.POINT()
        self.u.GetCursorPos(self.c.byref(p))
        return p.x, p.y

    def bouger(self, x, y):
        """Place le curseur en (x, y), en pixels de l'écran, comme le ferait une vraie souris."""
        g, h, l, b = (self.u.GetSystemMetrics(k) for k in (76, 77, 78, 79))  # tous les écrans réunis
        e = self.Entree()
        e.type = 0
        e.u.souris.dx = ((int(x) - g) * 65536 + 32768) // max(l, 1)
        e.u.souris.dy = ((int(y) - h) * 65536 + 32768) // max(b, 1)
        e.u.souris.flags = 0x1 | 0x8000 | 0x4000
        self.u.SendInput(1, self.c.byref(e), self.c.sizeof(e))

    def _baissee(self, vk):
        # Bit 15 : enfoncée maintenant. Bit 0 : tapée depuis la dernière lecture
        # (rattrape les appuis trop brefs pour tomber sur une de nos lectures).
        return bool(self.u.GetAsyncKeyState(vk) & 0x8001)

    def touches_enfoncees(self, noms):
        n = {n for n in noms if self._baissee(TOUCHES[n][0])}
        return n - {"TAB"} if "TAB" in n and self._baissee(0x12) else n  # Alt+Tab ne fait pas partie du jeu

    def arret_demande(self):
        return self._baissee(self.raccourcis["stop"])

    def reprise_enfoncee(self):
        return self._baissee(self.raccourcis["reprise"])

    def oups_enfoncee(self):
        return self._baissee(self.raccourcis["oups"])

    def envoyer(self, nom, bas):
        e = self.Entree()
        if nom in CLICS:
            e.type = 0
            gauche = nom == "CLIC_G"
            e.u.souris.flags = (0x2 if bas else 0x4) if gauche else (0x8 if bas else 0x10)
        else:
            # Codes physiques (scan codes) : beaucoup de jeux ignorent les autres.
            vk = TOUCHES[nom][0]
            e.type = 1
            e.u.clavier.vk = vk
            e.u.clavier.scan = self.u.MapVirtualKeyW(vk, 0)
            e.u.clavier.flags = 0x8 | (0 if bas else 0x2) | (0x1 if nom in FLECHES else 0)
        self.u.SendInput(1, self.c.byref(e), self.c.sizeof(e))


class SystemeX11:
    def __init__(self):
        from Xlib import X, XK, display
        from Xlib.ext import xtest

        self.X, self.xtest = X, xtest
        self.d = display.Display()
        self.racine = self.d.screen().root
        self.codes = {n: self.d.keysym_to_keycode(XK.string_to_keysym(t[1]))
                      for n, t in TOUCHES.items() if t[1]}
        self.code_f = {a: self.d.keysym_to_keycode(XK.string_to_keysym(t)) for a, t in _raccourcis().items()}

    def _prop(self, fen, nom):
        p = fen.get_full_property(self.d.intern_atom(nom), self.X.AnyPropertyType)
        return p.value if p is not None else []

    def _ids(self):
        return list(self._prop(self.racine, "_NET_CLIENT_LIST"))

    def lister_fenetres(self):
        trouvees = []
        for i in self._ids():
            f = self.d.create_resource_object("window", i)
            pid, titre = self._prop(f, "_NET_WM_PID"), self._prop(f, "_NET_WM_NAME")
            if titre and not (len(pid) and pid[0] == os.getpid()):
                trouvees.append((i, bytes(titre).decode("utf8", "replace")))
        return sorted(trouvees, key=lambda f: f[1].lower())

    def existe(self, i):
        return i in self._ids()

    def zone(self, i):
        if not self.existe(i):
            return None
        f = self.d.create_resource_object("window", i)
        g, p = f.get_geometry(), self.racine.translate_coords(f, 0, 0)
        return p.x, p.y, g.width, g.height

    def est_active(self, i):
        a = self._prop(self.racine, "_NET_ACTIVE_WINDOW")
        return bool(len(a)) and a[0] == i

    def activer(self, i):
        from Xlib.protocol import event
        f = self.d.create_resource_object("window", i)
        ev = event.ClientMessage(window=f, client_type=self.d.intern_atom("_NET_ACTIVE_WINDOW"),
                                 data=(32, [2, 0, 0, 0, 0]))
        self.racine.send_event(ev, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        self.d.flush()

    def curseur(self):
        p = self.racine.query_pointer()
        return p.root_x, p.root_y

    def bouger(self, x, y):
        self.xtest.fake_input(self.d, self.X.MotionNotify, x=int(x), y=int(y))
        self.d.flush()

    def touches_enfoncees(self, noms):
        carte = self.d.query_keymap()
        masque = self.racine.query_pointer().mask
        clics = {"CLIC_G": self.X.Button1Mask, "CLIC_D": self.X.Button3Mask}
        return {n for n in noms if (masque & clics[n] if n in clics
                                    else carte[self.codes[n] // 8] >> self.codes[n] % 8 & 1)}

    def _f(self, nom):
        c = self.code_f[nom]
        return bool(self.d.query_keymap()[c // 8] >> c % 8 & 1)

    def arret_demande(self):
        return self._f("stop")

    def reprise_enfoncee(self):
        return self._f("reprise")

    def oups_enfoncee(self):
        return self._f("oups")

    def envoyer(self, nom, bas):
        X = self.X
        if nom in CLICS:
            self.xtest.fake_input(self.d, X.ButtonPress if bas else X.ButtonRelease,
                                  1 if nom == "CLIC_G" else 3)
        else:
            self.xtest.fake_input(self.d, X.KeyPress if bas else X.KeyRelease, self.codes[nom])
        self.d.flush()


def creer_systeme():
    """À appeler une fois par fil d'exécution (la connexion X11 ne se partage pas)."""
    return SystemeWindows() if sys.platform == "win32" else SystemeX11()
