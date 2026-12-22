"""Lettura dei PDF: pagine, immagini, scansione e scala.

Coordinate "pagina": punti PDF (1/72 di pollice) con origine in alto a sinistra
e y verso il basso, come le vede l'utente. Tutto il programma lavora in queste
coordinate; solo l'esportazione PDF le riconverte nello spazio del PDF.

pdfium non è thread-safe: ogni accesso passa da PDFIUM_LOCK.
"""
from __future__ import annotations

import hashlib
import math
import re
import threading
from dataclasses import dataclass, asdict
from pathlib import Path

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


# ---------------------------------------------------------------- identità dei file
def impronta_file(percorso) -> str:
    """Controllo veloce: dimensione e ora di modifica ("123456-1700000000")."""
    st = Path(percorso).stat()
    return f'{st.st_size}-{int(st.st_mtime)}'


def hash_file(percorso) -> str:
    """Impronta del contenuto: uguale solo se il file è proprio lo stesso."""
    h = hashlib.sha256()
    with open(percorso, 'rb') as f:
        for blocco in iter(lambda: f.read(1 << 20), b''):
            h.update(blocco)
    return h.hexdigest()[:32]


def dimensione_da_impronta(impronta: str):
    try:
        return int(str(impronta).split('-')[0])
    except (ValueError, IndexError):
        return None


def impronte_compatibili(vecchia: str, nuova: str) -> bool:
    """Per i salvataggi senza impronta del contenuto: stesso file se ha la stessa
    dimensione e l'ora di modifica cambia solo per arrotondamento (chiavette FAT: 2 s)
    o di ore intere (ora legale sulle chiavette FAT)."""
    try:
        d1, t1 = (int(x) for x in vecchia.split('-'))
        d2, t2 = (int(x) for x in nuova.split('-'))
    except (ValueError, AttributeError):
        return False
    if d1 != d2:
        return False
    delta = abs(t2 - t1)
    return min(abs(delta - k * 3600) for k in range(0, 15)) <= 2


def info_pdf(path):
    """(numero di pagine, programma che l'ha creato) con una sola apertura."""
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            try:
                creatore = (doc.get_metadata_value('Creator') or '').strip()
            except Exception:
                creatore = ''
            return len(doc), creatore
        finally:
            doc.close()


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


VETTORIALE_MIN_INCHIOSTRO = 0.004   # sotto questa frazione di inchiostro le immagini non sono il disegno
SOGLIA_VETTORIALE = 215             # grigio sotto il quale una linea vettoriale è inchiostro
SOGLIA_SFUMATA = 250                # nel disegno sfumato: ogni pixel toccato da una linea


def disegno_vettoriale(pg):
    """Pagina vettoriale (CAD). Le linee sottilissime con la sfumatura diventano grigio
    chiaro; senza sfumatura restano nere ma, se oblique, si spezzano (nessun centro di
    pixel cade dentro la linea). Si uniscono i due disegni: nero senza sfumatura oppure
    appena toccato con la sfumatura. Così ogni linea è continua, anche ruotata."""
    # le scritte (testo vero del PDF) non sono muri: si tolgono prima di disegnare
    testi = [o for o in pg.get_objects(max_depth=1) if o.type == pdfium_raw.FPDF_PAGEOBJ_TEXT]
    for o in testi:
        pg.remove_obj(o)
    opz = dict(scale=K, grayscale=True, draw_annots=False, may_draw_forms=False)
    netto = np.array(pg.render(no_smoothpath=True, no_smoothtext=True, no_smoothimage=True,
                               **opz).to_pil().convert('L'))
    sfumato = np.array(pg.render(**opz).to_pil().convert('L'))
    inchiostro = (netto < SOGLIA_VETTORIALE) | (sfumato < SOGLIA_SFUMATA)
    return np.where(inchiostro, 0, 255).astype(np.uint8)


def scansione(path, i):
    """Solo il disegno scansionato (senza timbri e linee aggiunte dal catasto),
    in scala di grigi a 200 dpi nelle coordinate pagina.
    Se il PDF non contiene immagini (disegno vettoriale) usa la pagina intera."""
    return scansione_e_tipo(path, i)[0]


def scansione_e_tipo(path, i):
    """(immagine come scansione(), True se il disegno è vettoriale)."""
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
            if out is not None and (out < 200).sum() < VETTORIALE_MIN_INCHIOSTRO * out.size:
                out = None              # immagini quasi vuote (loghi, timbri): disegno vettoriale
            vettoriale = out is None
            if vettoriale:
                out = disegno_vettoriale(pg)
            elif rot:
                out = np.ascontiguousarray(np.rot90(out, {90: -1, 180: 2, 270: 1}[rot]))
            pg.close()
            return out, vettoriale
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


_RE_ACQUISIZIONE = re.compile(r'acquisizione\s*:\s*(A\d)', re.I)
_RE_STAMPA = re.compile(r'stampa\s+richiesto\s*:\s*(A\d)', re.I)


def riduzione_foglio(path, i) -> float:
    """Di quanto il catasto ha rimpicciolito il foglio per stamparlo: 1.5 per un A3 stampato in
    A4, 1 se non è ridotto. Le superfici non cambiano (la quota «10 metri» è ridotta anche lei):
    serve per riconoscere la scala scritta sul disegno e le misure sulla carta."""
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            pg = doc[i]
            tp = pg.get_textpage()
            try:
                testo = tp.get_text_range()
            finally:
                tp.close()
            a, b = _RE_ACQUISIZIONE.search(testo), _RE_STAMPA.search(testo)
            if not (a and b) or a.group(1).upper() == b.group(1).upper():
                return 1.0
            # la scansione è a 200 dpi: stampata più piccola risulta più fitta
            fitta = 0.0
            for o in pg.get_objects(max_depth=3):
                if o.type == pdfium_raw.FPDF_PAGEOBJ_IMAGE:
                    l, bs, r, t = o.get_bounds() if hasattr(o, 'get_bounds') else o.get_pos()
                    px = o.get_px_size() if hasattr(o, 'get_px_size') else o.get_size()
                    lungo = max(r - l, t - bs)
                    if lungo > 200:
                        fitta = max(fitta, max(px) / lungo * 72)
        except Exception:
            return 1.0
        finally:
            doc.close()
    k = fitta / DPI
    return round(k, 3) if 1.1 <= k <= 3.2 else 1.0


_RE_METRI = re.compile(r'(\d+(?:[.,]\d+)?)\s*metri', re.I)


def utente_a_pagina(X, Y, cropbox, rotazione):
    """Da coordinate dello spazio utente del PDF (origine in basso a sinistra) a coordinate
    pagina come le mostra pdfium (origine in alto a sinistra del CropBox, pagina ruotata).
    È l'inversa di esporta.Trasformazione."""
    cx0, cx1 = sorted((cropbox[0], cropbox[2]))
    cy0, cy1 = sorted((cropbox[1], cropbox[3]))
    r = rotazione % 360
    if r == 90:
        return Y - cy0, X - cx0
    if r == 180:
        return cx1 - X, Y - cy0
    if r == 270:
        return cy1 - Y, cx1 - X
    return X - cx0, cy1 - Y


def _plumber_a_utente(p, x, top):
    """Da coordinate pdfplumber (x, top) allo spazio utente del PDF.
    pdfplumber parte dalle coordinate di pdfminer (ruotate rispetto al MediaBox) e le
    ribalta: qui si rifanno gli stessi passi al contrario, così CropBox e rotazione
    vengono poi gestiti come per il resto del programma."""
    dev_x = x - p.mediabox[0]
    dev_y = p.height - (top - p.mediabox[1])
    x0, y0, x1, y1 = [float(v) for v in p.page_obj.mediabox]
    r = p.page_obj.rotate % 360
    if r == 90:
        return x1 - dev_y, dev_x + y0
    if r == 180:
        return x1 - dev_x, y1 - dev_y
    if r == 270:
        return dev_y + x0, y1 - dev_x
    return dev_x + x0, dev_y + y0


def _riquadro_pagina(path, i):
    """CropBox (spazio utente) e rotazione della pagina, letti da pdfium."""
    with PDFIUM_LOCK:
        doc = apri(path)
        try:
            pg = doc[i]
            box = tuple(float(v) for v in pg.get_cropbox())
            rot = pg.get_rotation() % 360
            pg.close()
            return box, rot
        finally:
            doc.close()


def leggi_scala(path, i):
    """Legge la quota "10 metri" del catasto: testo e tacche oblique sono vettoriali.
    Restituisce (Scala | None, motivo se non trovata)."""
    import pdfplumber
    cropbox, rotazione = _riquadro_pagina(path, i)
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
        def forma(l):          # dimensioni e verso della tacca (le due tacche sono uguali e parallele)
            return (abs(l['x1'] - l['x0']), abs(l['bottom'] - l['top']),
                    (l['x1'] - l['x0']) * (l['bottom'] - l['top']) >= 0)
        centri = [((l['x0'] + l['x1']) / 2, (l['top'] + l['bottom']) / 2) for l in tacche]
        metri, pos = etichette[0]
        coppie = []
        for a in range(len(centri)):
            for b in range(a + 1, len(centri)):
                ca, cb = centri[a], centri[b]
                d = math.dist(ca, cb)
                if min(abs(ca[0] - cb[0]), abs(ca[1] - cb[1])) < 1 and d > 5:
                    fa, fb = forma(tacche[a]), forma(tacche[b])
                    gemelle = (abs(fa[0] - fb[0]) < 0.6 and abs(fa[1] - fb[1]) < 0.6
                               and fa[2] == fb[2])
                    # rapporto di scala che la coppia darebbe: le quote vere danno una scala comune
                    rapporto = metri * 1000.0 / (d * 25.4 / 72.0)
                    vicina = 0.0 if pos is None else math.dist(((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2), pos)
                    coppie.append(((not gemelle, scala_comune(rapporto) is None, vicina), ca, cb))
        if not coppie:
            return None, 'Tacche della quota "10 metri" non trovate'
        coppie = [(c[1], c[2]) for c in sorted(coppie, key=lambda c: c[0])]
        ca, cb = coppie[0]
        # nelle coordinate pagina di pdfium (conta il CropBox, non il MediaBox)
        ca = utente_a_pagina(*_plumber_a_utente(p, *ca), cropbox, rotazione)
        cb = utente_a_pagina(*_plumber_a_utente(p, *cb), cropbox, rotazione)
        if ca[1] > cb[1] or (ca[1] == cb[1] and ca[0] > cb[0]):
            ca, cb = cb, ca
        return Scala(ca[0], ca[1], cb[0], cb[1], metri, 'pdf'), ''
    finally:
        pdf.close()
