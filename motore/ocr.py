"""Lettura delle destinazioni dei vani (Camera, Bagno, W.C., …).

Due fonti, entrambe locali e senza servizi esterni:
- le scritte vere del PDF (disegni CAD vettoriali): si leggono esatte, senza OCR;
- l'OCR con Tesseract sulla scansione (planimetrie catastali a 1 bit), come faceva il
  programma precedente. Tesseract è incluso nell'eseguibile per Windows; se manca,
  il programma funziona lo stesso, senza destinazioni.

Si tengono solo le parole che sono destinazioni conosciute (dizionario qui sotto): le altre
scritte della pagina (nomi, indirizzi, intestazione) non vengono salvate da nessuna parte.
"""
from __future__ import annotations

import csv
import difflib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import pdf as P

# nome mostrato: varianti scritte sulle planimetrie (minuscole, senza accenti né punti)
DESTINAZIONI = {
    'Camera': ['camera', 'letto', 'cam', 'camera da letto', 'cameretta', 'stanza'],
    'Soggiorno': ['soggiorno', 'sogg', 'salone', 'salotto', 'living'],
    'Sala': ['sala'],
    'Pranzo': ['pranzo', 'sala pranzo', 'tinello'],
    'Cucina': ['cucina', 'cuc', 'cucinino', 'angolo cottura', 'ang cottura'],
    'Bagno': ['bagno', 'bagni', 'servizio', 'servizi', 'serv'],
    'Antibagno': ['antibagno', 'anti bagno', 'anti wc', 'antiwc'],
    'W.C.': ['wc', 'w c', 'water'],
    'Disimpegno': ['disimpegno', 'dis', 'disimp', 'disp', 'passaggio'],
    'Corridoio': ['corridoio', 'corr'],
    'Ingresso': ['ingresso', 'ingr', 'ing', 'atrio', 'hall'],
    'Androne': ['androne'],
    'Ripostiglio': ['ripostiglio', 'rip', 'ripost', 'sgombero'],
    'Guardaroba': ['guardaroba', 'cabina armadio'],
    'Lavanderia': ['lavanderia', 'lav', 'lavatoio', 'stenditoio'],
    'Studio': ['studio'],
    'Ufficio': ['ufficio', 'uff', 'uffici', 'direzione', 'segreteria'],
    'Archivio': ['archivio'],
    'Negozio': ['negozio', 'vendita', 'sala vendita', 'esposizione', 'locale commerciale'],
    'Magazzino': ['magazzino', 'mag'],
    'Deposito': ['deposito', 'dep', 'retro', 'retrobottega'],
    'Laboratorio': ['laboratorio', 'lab', 'officina'],
    'Spogliatoio': ['spogliatoio', 'spogl'],
    'Doccia': ['doccia', 'docce'],
    'Cabina': ['cabina', 'cabine'],
    'Cantina': ['cantina', 'cant', 'cantinola'],
    'Garage': ['garage', 'box', 'autorimessa', 'posto auto', 'rimessa'],
    'Soffitta': ['soffitta', 'sottotetto', 'mansarda'],
    'Vano scala': ['vano scala', 'pianerottolo', 'scala interna'],
    'Vano tecnico': ['vano tecnico', 'locale tecnico', 'centrale termica', 'ct', 'c t',
                     'caldaia', 'cabina elettrica', 'contatori', 'intercapedine'],
    'Balcone': ['balcone', 'balc', 'ballatoio'],
    'Terrazzo': ['terrazzo', 'terrazza', 'terr', 'lastrico', 'lastrico solare'],
    'Veranda': ['veranda', 'loggia'],
    'Portico': ['portico', 'porticato', 'tettoia'],
    'Cortile': ['cortile', 'corte', 'area scoperta', 'chiostrina', 'cavedio'],
    'Giardino': ['giardino'],
    'Bar': ['bar'],
    'Ristorante': ['ristorante', 'self service'],
    'Reception': ['reception'],
    'Dispensa': ['dispensa'],
    'Infermeria': ['infermeria'],
    'Ascensore': ['ascensore', 'vano ascensore'],
    'Piscina': ['piscina'],
    'Solarium': ['solarium'],
}
ALL_APERTO = {'Balcone', 'Terrazzo', 'Veranda', 'Portico', 'Cortile', 'Giardino', 'Piscina', 'Solarium'}

CONF_MINIMA = 55          # affidabilità minima di una parola letta con l'OCR (0-100)
INGRANDIMENTO = 2         # la scansione a 200 dpi si legge meglio ingrandita (scritte di 2 mm)
SIMILITUDINE = 0.82       # parole lunghe lette con un errore restano riconosciute


@dataclass
class Etichetta:
    nome: str            # destinazione (uno dei nomi di DESTINAZIONI)
    x: float             # centro, in punti pagina
    y: float

    def to_dict(self):
        return {'nome': self.nome, 'x': round(self.x, 2), 'y': round(self.y, 2)}

    @classmethod
    def from_dict(cls, d):
        return cls(str(d['nome']), float(d['x']), float(d['y']))


# ------------------------------------------------------------------ riconoscimento
def normalizza(t: str) -> str:
    t = unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode().lower()
    t = re.sub(r'[^a-z0-9]+', ' ', t)
    return ' '.join(t.split())


CARTELLINO = '#scheda'       # etichetta «SCHEDA "A"»: il suo riquadro non è una stanza

_VARIANTI = {}
for _nome, _var in DESTINAZIONI.items():
    for _v in _var:
        _VARIANTI[normalizza(_v)] = _nome
_LUNGHE = [v for v in _VARIANTI if len(v) >= 5]


def destinazione(testo: str) -> str | None:
    """La destinazione scritta in `testo`, o None. Abbreviazioni: solo esatte;
    parole lunghe: anche con una lettera letta male."""
    t = normalizza(testo)
    if not t or t.isdigit():
        return None
    if t in _VARIANTI:
        return _VARIANTI[t]
    senza_numeri = ' '.join(w for w in t.split() if not w.isdigit())     # «camera 2», «bagno 1»
    if senza_numeri in _VARIANTI:
        return _VARIANTI[senza_numeri]
    if len(senza_numeri) >= 5:
        simili = difflib.get_close_matches(senza_numeri, _LUNGHE, n=1, cutoff=SIMILITUDINE)
        if simili:
            return _VARIANTI[simili[0]]
    return None


@dataclass
class _Parola:
    testo: str
    x0: float
    y0: float
    x1: float
    y1: float
    riga: tuple = ()
    conf: float = 100.0


def _etichette_da_parole(parole) -> list:
    """Prima le frasi di due parole sulla stessa riga («vano scala»), poi le parole singole."""
    out, usate = [], set()
    righe = {}
    for k, p in enumerate(parole):
        if p.riga:
            righe.setdefault(p.riga, []).append(k)
    for ks in righe.values():
        ks.sort(key=lambda k: parole[k].x0)
        for a, b in zip(ks, ks[1:]):
            if a in usate or b in usate:
                continue
            pa, pb = parole[a], parole[b]
            frase = normalizza(pa.testo + ' ' + pb.testo)
            if ' ' in frase and frase in _VARIANTI and _VARIANTI[frase] != _VARIANTI.get(normalizza(pa.testo)):
                out.append(Etichetta(_VARIANTI[frase], (pa.x0 + pb.x1) / 2, (min(pa.y0, pb.y0) + max(pa.y1, pb.y1)) / 2))
                usate.update((a, b))
    for k, p in enumerate(parole):
        if k in usate:
            continue
        nome = CARTELLINO if normalizza(p.testo) == 'scheda' else destinazione(p.testo)
        if nome:
            out.append(Etichetta(nome, (p.x0 + p.x1) / 2, (p.y0 + p.y1) / 2))
    return out


# ------------------------------------------------------------------ scritte vere del PDF
def parole_pdf(path, i) -> list:
    """Parole scritte nel PDF (non disegnate): coordinate pagina."""
    out = []
    with P.PDFIUM_LOCK:
        doc = P.apri(path)
        try:
            pg = doc[i]
            box = tuple(float(v) for v in pg.get_cropbox())
            rot = pg.get_rotation() % 360
            tp = pg.get_textpage()
            try:
                for k in range(tp.count_rects()):
                    l, b, r, t = tp.get_rect(k)
                    testo = tp.get_text_bounded(l, b, r, t).strip()
                    if not testo:
                        continue
                    xa, ya = P.utente_a_pagina(l, b, box, rot)
                    xb, yb = P.utente_a_pagina(r, t, box, rot)
                    x0, x1 = sorted((xa, xb))
                    y0, y1 = sorted((ya, yb))
                    # un rettangolo può contenere più parole: si tengono intere sulla stessa riga
                    out.append(_Parola(testo, x0, y0, x1, y1, ('pdf', k)))
            finally:
                tp.close()
            pg.close()
        finally:
            doc.close()
    # parole singole dello stesso rettangolo, per poter riconoscere «Camera 2» e «W.C.»
    divise = []
    for p in out:
        pezzi = p.testo.split()
        if len(pezzi) <= 1:
            divise.append(p)
            continue
        divise.append(p)
        passo = (p.x1 - p.x0) / max(1, len(p.testo))
        pos = 0
        for pz in pezzi:
            j = p.testo.index(pz, pos)
            divise.append(_Parola(pz, p.x0 + j * passo, p.y0, p.x0 + (j + len(pz)) * passo, p.y1, ()))
            pos = j + len(pz)
    return divise


# ------------------------------------------------------------------ Tesseract
def _cartella_base():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))


def trova_tesseract():
    """(eseguibile, cartella tessdata o None). None se Tesseract non c'è."""
    inclusa = _cartella_base() / 'tesseract'
    candidati = [(inclusa / 'tesseract.exe', inclusa / 'tessdata'),
                 (inclusa / 'tesseract', inclusa / 'tessdata')]
    env = os.environ.get('AREAPLAN_TESSERACT')
    if env:
        candidati.insert(0, (Path(env), None))
    w = shutil.which('tesseract')
    if w:
        candidati.append((Path(w), None))
    for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'),
                 os.environ.get('LOCALAPPDATA') and str(Path(os.environ['LOCALAPPDATA']) / 'Programs')):
        if base:
            candidati.append((Path(base) / 'Tesseract-OCR' / 'tesseract.exe', None))
    for exe, dati in candidati:
        if exe.is_file():
            return str(exe), (str(dati) if dati is not None and (dati / 'ita.traineddata').is_file() else None)
    return None


_DISPONIBILE = {}


def disponibile() -> bool:
    if 'ok' not in _DISPONIBILE:
        t = trova_tesseract()
        ok = False
        if t:
            try:
                r = _esegui(t, ['--list-langs'], timeout=20)
                ok = 'ita' in r.stdout.split()
            except (OSError, subprocess.SubprocessError):
                ok = False
        _DISPONIBILE['ok'] = ok
    return _DISPONIBILE['ok']


def _esegui(t, argomenti, timeout=120):
    exe, dati = t
    cmd = [exe] + argomenti
    if dati:
        cmd += ['--tessdata-dir', dati]
    # un solo thread: più letture insieme non si rubano il processore a vicenda
    opz = {'env': dict(os.environ, OMP_THREAD_LIMIT='1')}
    if os.name == 'nt':
        opz['creationflags'] = 0x08000000          # CREATE_NO_WINDOW: niente finestre nere
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                          timeout=timeout, **opz)


def _ocr(img, t, psm='11') -> list:
    """Parole lette da Tesseract in un'immagine: (testo, conf, x, y, w, h, riga)."""
    with tempfile.TemporaryDirectory(prefix='areaplan_ocr_') as td:
        f = Path(td) / 'p.png'
        cv2.imwrite(str(f), img)
        r = _esegui(t, [str(f), 'stdout', '-l', 'ita', '--psm', psm, '-c', 'tessedit_create_tsv=1'])
    out = []
    for row in csv.DictReader(io.StringIO(r.stdout), delimiter='\t', quoting=csv.QUOTE_NONE):
        testo = (row.get('text') or '').strip()
        try:
            conf = float(row.get('conf', '-1'))
            x, y, w, h = (int(row[k]) for k in ('left', 'top', 'width', 'height'))
            riga = (row['block_num'], row['par_num'], row['line_num'])
        except (KeyError, TypeError, ValueError):
            continue
        if testo and conf >= CONF_MINIMA:
            out.append((testo, conf, x, y, w, h, riga))
    return out


def parole_ocr(img) -> list:
    """Parole della scansione (coordinate pagina), anche scritte in verticale."""
    t = trova_tesseract()
    if t is None or not disponibile():
        return []
    H, W = img.shape[:2]
    g = INGRANDIMENTO
    grande = cv2.resize(img, (W * g, H * g), interpolation=cv2.INTER_CUBIC) if g > 1 else img
    out = []
    # 0 = orizzontale; le scritte verticali si leggono ruotando la pagina
    for giro in (0, 1, 3):
        im = np.ascontiguousarray(np.rot90(grande, giro)) if giro else grande
        for testo, conf, x, y, w, h, riga in _ocr(im, t):
            x, y, w, h = x / g, y / g, w / g, h / g
            # dalle coordinate dell'immagine ruotata a quelle della pagina
            if giro == 0:
                x0, y0, x1, y1 = x, y, x + w, y + h
            elif giro == 1:          # rot90 antiorario: (xr, yr) = (y, W - 1 - x)
                x0, x1 = W - (y + h), W - y
                y0, y1 = x, x + w
            else:                    # rot90 orario: (xr, yr) = (H - 1 - y, x)
                x0, x1 = y, y + h
                y0, y1 = H - (x + w), H - x
            out.append(_Parola(testo, x0 / P.K, y0 / P.K, x1 / P.K, y1 / P.K, (giro,) + riga, conf))
    return out


SOLO_LINEE = set("ILTHEFiltj1|/\\-_=+[](){}<>.,:;'\"!’‘“”—°*~^#")


def parola_sicura(p) -> bool:
    """Vero se il riquadro contiene davvero una scritta, e quindi si può togliere dai muri.
    L'OCR legge come lettere anche gradini, finestre e spigoli («HI», «I|», «E»): si accettano
    solo le parole con almeno tre lettere non fatte di sole linee e con la forma di una parola."""
    lettere = [c for c in p.testo if c.isalnum()]
    if len(lettere) < 3 or p.conf < 70:
        return False
    if sum(c not in SOLO_LINEE for c in lettere) < 2:
        return False
    w, h = p.x1 - p.x0, p.y1 - p.y0
    if p.riga and p.riga[0] in (1, 3):      # scritta in verticale
        w, h = h, w
    if h <= 0:
        return False
    return 0.35 <= w / (len(p.testo) * h) <= 1.3


# ------------------------------------------------------------------ uso
def etichette_pagina(path, i, img=None, vettoriale=False):
    """Destinazioni scritte sulla pagina: dal testo del PDF e, per le scansioni, dall'OCR.
    Restituisce (etichette, riquadri delle parole lette con l'OCR in pixel di analisi)."""
    parole = []
    try:
        parole = parole_pdf(path, i)
    except Exception:          # pragma: no cover - PDF senza testo leggibile
        parole = []
    riquadri = []
    if img is not None and not vettoriale:
        try:
            ocr = parole_ocr(img)
        except (OSError, subprocess.SubprocessError):
            ocr = []
        parole += ocr
        riquadri = [(p.x0 * P.K, p.y0 * P.K, p.x1 * P.K, p.y1 * P.K) for p in ocr if parola_sicura(p)]
    return _senza_doppioni(_etichette_da_parole(parole)), riquadri


def cartellini(img, riquadri) -> list:
    """Fra i riquadri (x0, y0, x1, y1 in pixel) quelli che contengono la scritta «SCHEDA …»:
    restituisce un'Etichetta CARTELLINO per ognuno."""
    t = trova_tesseract()
    if t is None or not disponibile():
        return []
    out = []
    for x0, y0, x1, y1 in riquadri:
        # si legge solo l'interno, senza le linee del riquadro, molto ingrandito
        z = img[y0 + 3:y1 - 3, x0 + 3:x1 - 3]
        if min(z.shape) < 10:
            continue
        z = cv2.copyMakeBorder(cv2.resize(z, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC),
                               40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
        giri = (1, 3, 0) if z.shape[0] > z.shape[1] else (0, 1, 3)
        for giro in giri:
            parole = _ocr(np.ascontiguousarray(np.rot90(z, giro)), t, psm='6')
            if any(difflib.SequenceMatcher(None, 'scheda', normalizza(p[0])).ratio() >= 0.8 for p in parole):
                out.append(Etichetta(CARTELLINO, (x0 + x1) / 2 / P.K, (y0 + y1) / 2 / P.K))
                break
    return out


def _senza_doppioni(etichette, distanza=6.0):
    out = []
    for e in etichette:
        if not any(o.nome == e.nome and abs(o.x - e.x) < distanza and abs(o.y - e.y) < distanza for o in out):
            out.append(e)
    return out


def nome_per_anelli(anelli, etichette) -> str:
    """Le destinazioni scritte dentro la zona (anello esterno), senza ripetizioni."""
    from . import geometria as G
    if not anelli or not etichette:
        return ''
    esterno = anelli[0] if isinstance(anelli[0][0], (tuple, list)) else anelli
    nomi = []
    for e in sorted(etichette, key=lambda e: (e.y, e.x)):
        if e.nome != CARTELLINO and G.contiene(esterno, e.x, e.y) and e.nome not in nomi:
            nomi.append(e.nome)
    return ' + '.join(nomi)
