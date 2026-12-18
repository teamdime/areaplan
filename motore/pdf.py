"""Lettura dei PDF: pagine, immagini, scansione e scala.

Coordinate "pagina": punti PDF (1/72 di pollice) con origine in alto a sinistra
e y verso il basso, come le vede l'utente. Tutto il programma lavora in queste
coordinate; solo l'esportazione PDF le riconverte nello spazio del PDF.

pdfium non è thread-safe: ogni accesso passa da PDFIUM_LOCK.
"""
from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass, asdict

import numpy as np
import cv2
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

DPI = 200
K = DPI / 72.0          # pixel di analisi per punto PDF
PDFIUM_LOCK = threading.RLock()

SCALE_COMUNI = (50, 100, 200, 250, 500, 1000, 2000)


class ErrorePDF(Exception):
    """Errore di lettura con un messaggio comprensibile per l'utente."""


def apri(path):
    try:
        return pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as e:
        msg = str(e).lower()
        if 'password' in msg:
            raise ErrorePDF('Il PDF è protetto da password') from e
        raise ErrorePDF('Il file non è un PDF leggibile') from e
    except FileNotFoundError as e:
        raise ErrorePDF('Il file non esiste più') from e


def numero_pagine(path) -> int:
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            return len(doc)
        finally:
            doc.close()


def dimensioni_pagina(path, i):
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            return tuple(doc[i].get_size())
        finally:
            doc.close()


def immagine_pagina(path, i, dpi=DPI, annotazioni=False):
    """Pagina completa (scansione + testi e linee del catasto) come PIL.Image RGB."""
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            pg = doc[i]
            img = pg.render(scale=dpi / 72.0, draw_annots=annotazioni,
                            may_draw_forms=annotazioni).to_pil().convert('RGB')
            pg.close()
            return img
        finally:
            doc.close()


def _scansione_da_immagini(pg, W, H, bx0=0.0, by1=None):
    """Compone le immagini della pagina nello spazio PDF non ruotato (W x H, angolo
    in alto a sinistra = bx0, by1)."""
    by1 = H if by1 is None else by1
    out = None
    for o in pg.get_objects(max_depth=3):
        if o.type != pdfium_raw.FPDF_PAGEOBJ_IMAGE:
            continue
        try:
            a = np.array(o.get_bitmap(render=False).to_pil().convert('L'))
        except Exception:
            continue
        x0, y0, x1, y1 = o.get_pos() if hasattr(o, "get_pos") else o.get_bounds()
        w, h = round((x1 - x0) * K), round((y1 - y0) * K)
        if w < 50 or h < 50:          # loghi, timbri piccoli
            continue
        if out is None:
            out = np.full((round(H * K), round(W * K)), 255, np.uint8)
        if abs(a.shape[1] - w) > 1.5 or abs(a.shape[0] - h) > 1.5:
            interp = cv2.INTER_AREA if a.shape[1] > w else cv2.INTER_NEAREST
            a = cv2.resize(a, (w, h), interpolation=interp)
        ox, oy = round((x0 - bx0) * K), round((by1 - y1) * K)
        sx, sy = max(0, -ox), max(0, -oy)
        ox, oy = max(0, ox), max(0, oy)
        hh = min(out.shape[0] - oy, a.shape[0] - sy)
        ww = min(out.shape[1] - ox, a.shape[1] - sx)
        if hh <= 0 or ww <= 0:
            continue
        out[oy:oy + hh, ox:ox + ww] = np.minimum(out[oy:oy + hh, ox:ox + ww], a[sy:sy + hh, sx:sx + ww])
    return out


def scansione(path, i):
    """Solo il disegno scansionato (senza timbri e linee aggiunte dal catasto),
    in scala di grigi a 200 dpi nelle coordinate pagina.
    Se il PDF non contiene immagini (disegno vettoriale) usa la pagina intera."""
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            pg = doc[i]
            W, H = pg.get_size()
            rot = pg.get_rotation() % 360
            if rot in (90, 270):
                W, H = H, W                       # dimensioni non ruotate
            try:
                bx0, _, _, by1 = pg.get_cropbox()
            except Exception:
                bx0, by1 = 0.0, H
            out = _scansione_da_immagini(pg, W, H, bx0, by1)
            if out is None:
                out = np.array(pg.render(scale=K, grayscale=True).to_pil().convert('L'))
            elif rot:
                out = np.ascontiguousarray(np.rot90(out, {90: -1, 180: 2, 270: 1}[rot]))
            pg.close()
            return out
        finally:
            doc.close()


# ---------------------------------------------------------------- scala
@dataclass
class Scala:
    """Due punti (in punti PDF, coordinate pagina) distanti `metri` nella realtà."""
    x1: float
    y1: float
    x2: float
    y2: float
    metri: float = 10.0
    fonte: str = 'pdf'          # 'pdf' = letta dalla quota, 'manuale' = impostata a mano

    @property
    def pt_per_m(self) -> float:
        d = math.dist((self.x1, self.y1), (self.x2, self.y2))
        return d / self.metri if self.metri > 0 else 0.0

    @property
    def rapporto(self) -> float:
        """Denominatore della scala (es. 500 per 1:500)."""
        p = self.pt_per_m
        return 72 / 0.0254 / p if p > 0 else 0.0

    def valida(self) -> bool:
        return self.pt_per_m > 0.05

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d) if d else None


def scala_comune(rapporto: float, tolleranza=0.02):
    for s in SCALE_COMUNI:
        if abs(rapporto / s - 1) <= tolleranza:
            return s
    return None


_RE_METRI = re.compile(r'(\d+(?:[.,]\d+)?)\s*metri', re.I)


def leggi_scala(path, i):
    """Legge la quota "10 metri" del catasto: testo e tacche oblique sono vettoriali.
    Restituisce (Scala | None, motivo se non trovata)."""
    import pdfplumber
    try:
        with PDFIUM_LOCK:
            pdf = pdfplumber.open(str(path))
    except Exception as e:     # pragma: no cover - già verificato da pdfium
        raise ErrorePDF('Il file non è un PDF leggibile') from e
    try:
        p = pdf.pages[i]
        parole = p.extract_words(keep_blank_chars=True, use_text_flow=True)
        etichette = []
        for w in parole:
            m = _RE_METRI.search(w['text'])
            if m:
                etichette.append((float(m.group(1).replace(',', '.')),
                                  ((w['x0'] + w['x1']) / 2, (w['top'] + w['bottom']) / 2)))
        if not etichette:
            testo = ''.join(c['text'] for c in p.chars)
            m = _RE_METRI.search(testo) or _RE_METRI.search(testo[::-1])   # pagine ruotate
            if not m:
                return None, 'Quota "10 metri" non trovata nel PDF'
            etichette.append((float(m.group(1).replace(',', '.')), None))
        tacche = [l for l in p.lines
                  if 2 < abs(l['x1'] - l['x0']) < 12 and 2 < abs(l['bottom'] - l['top']) < 12]
        centri = [((l['x0'] + l['x1']) / 2, (l['top'] + l['bottom']) / 2) for l in tacche]
        coppie = []
        for a in range(len(centri)):
            for b in range(a + 1, len(centri)):
                ca, cb = centri[a], centri[b]
                if min(abs(ca[0] - cb[0]), abs(ca[1] - cb[1])) < 1 and math.dist(ca, cb) > 5:
                    coppie.append((ca, cb))
        if not coppie:
            return None, 'Tacche della quota "10 metri" non trovate'
        metri, pos = etichette[0]
        if pos is not None:
            coppie.sort(key=lambda c: math.dist(((c[0][0] + c[1][0]) / 2, (c[0][1] + c[1][1]) / 2), pos))
        ca, cb = coppie[0]
        if ca[1] > cb[1] or (ca[1] == cb[1] and ca[0] > cb[0]):
            ca, cb = cb, ca
        return Scala(ca[0], ca[1], cb[0], cb[1], metri, 'pdf'), ''
    finally:
        pdf.close()
