"""Compatibilità con il motore originale (usato da test/confronto.py e dai test).

    scala(page)            -> punti PDF per metro (pagina pdfplumber)
    scansione(path, i)     -> scansione a 200 dpi
    vani(ink, ppm)         -> (lista di maschere a pagina intera, info)
"""
import json, math, sys  # noqa: F401  (importati dal confronto con "from motore.motore import *")
import numpy as np
import cv2
import pdfplumber  # noqa: F401

from .pdf import DPI, scansione  # noqa: F401
from . import vani as _V


def scala(page):
    """punti PDF per metro: distanza fra le due tacche oblique della quota '10 metri'"""
    txt = ''.join(c['text'] for c in page.chars)
    if 'metri' not in txt:
        return None
    ob = [l for l in page.lines
          if 2 < abs(l['x1'] - l['x0']) < 12 and 2 < abs(l['bottom'] - l['top']) < 12]
    best = None
    for i, a in enumerate(ob):
        for b in ob[i + 1:]:
            ca = ((a['x0'] + a['x1']) / 2, (a['top'] + a['bottom']) / 2)
            cb = ((b['x0'] + b['x1']) / 2, (b['top'] + b['bottom']) / 2)
            if min(abs(ca[0] - cb[0]), abs(ca[1] - cb[1])) < 1 and math.dist(ca, cb) > 5:
                best = math.dist(ca, cb)
    return best / 10 if best else None


def vani(img, ppm):
    v, info = _V.trova_vani(img, ppm)
    H, W = img.shape
    R = []
    for x in v:
        full = np.zeros((H, W), np.uint8)
        h, w = x.maschera.shape
        full[x.y:x.y + h, x.x:x.x + w] = x.maschera
        R.append(full)
    return R, info
