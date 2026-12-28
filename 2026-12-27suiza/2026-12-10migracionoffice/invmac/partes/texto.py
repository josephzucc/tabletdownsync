# -*- coding: utf-8 -*-
"""
TEXTO DE ANCHO FIJO
===================
Pequeno maquetador para escribir el informe en texto plano sin pasar de un ancho (121 por defecto): titulos,
parrafos, listas y tablas con bordes. Si una celda no cabe, se parte en varias lineas.
"""
import textwrap


class Texto:
    def __init__(self, ancho=121):
        self.ancho = ancho
        self.L = []

    def _env(self, txt, ini="", resto=None):
        resto = ini if resto is None else resto
        return textwrap.wrap(str(txt), width=self.ancho, initial_indent=ini, subsequent_indent=resto,
                             break_long_words=True, break_on_hyphens=False) or [ini.rstrip()]

    def titulo(self, t):
        self.L += ["=" * self.ancho] + self._env(t.upper()) + ["=" * self.ancho, ""]

    def h1(self, t):
        self.L += ["", "=" * self.ancho] + self._env(t) + ["=" * self.ancho]

    def h2(self, t):
        self.L += ["", t, "-" * min(len(t), self.ancho)]

    def p(self, t):
        self.L += self._env(t) + [""]

    def linea(self, t=""):
        self.L += self._env(t) if t else [""]

    def ul(self, items, sangria="  - "):
        for it in items:
            self.L += self._env(it, sangria, " " * len(sangria))
        self.L.append("")

    def tabla(self, cab, filas, pesos):
        n = len(cab)
        util = self.ancho - (3 * n + 1)
        w = [max(4, int(util * x)) for x in pesos]
        w[-1] += util - sum(w)
        sep = "+" + "+".join("-" * (x + 2) for x in w) + "+"

        def fila(celdas):
            cols = [textwrap.wrap(str(c), width=w[i], break_long_words=True) or [""] for i, c in enumerate(celdas)]
            alto = max(len(c) for c in cols)
            return ["| " + " | ".join((cols[i][k] if k < len(cols[i]) else "").ljust(w[i]) for i in range(n)) + " |"
                    for k in range(alto)]
        self.L += [sep] + fila(cab) + [sep.replace("-", "=")]
        for f in filas:
            self.L += fila(f) + [sep]
        self.L.append("")

    def texto(self):
        s = "\n".join(self.L).rstrip() + "\n"
        for n, l in enumerate(s.split("\n"), 1):
            assert len(l) <= self.ancho, (n, len(l), l[:60])
        return s
