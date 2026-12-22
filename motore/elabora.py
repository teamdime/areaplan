"""Elaborazione completa di una pagina: scala + vani + stato."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import pdf as P
from . import vani as V
from . import geometria as G
from . import contorni as K
from . import ocr as O

import cv2
import numpy as np
import shapely
import shapely.affinity

PRONTA = 'Pronta'
DA_CONTROLLARE = 'Da controllare'
CONFERMATA = 'Confermata'
ERRORE = 'Errore'
STATI = (PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE)

VERSIONE_MOTORE = 3        # cambia quando cambiano i contorni: le proposte salvate si rifanno
PPM_PROVVISORIO = 15.748  # 1:500, usato solo per trovare i vani se manca la scala


@dataclass
class Proposta:
    punti: list            # anello in punti PDF
    tipo: str = 'vano'      # vano | scala | piccolo | cortile
    nome: str = ''          # destinazione letta sulla planimetria (Camera, Bagno, …)

    def to_dict(self):
        d = {'punti': [[round(x, 3), round(y, 3)] for x, y in self.punti], 'tipo': self.tipo}
        if self.nome:
            d['nome'] = self.nome
        return d

    @classmethod
    def from_dict(cls, d):
        return cls([tuple(p) for p in d['punti']], d.get('tipo', 'vano'), str(d.get('nome', '')))


@dataclass
class Risultato:
    larghezza: float
    altezza: float
    scala: P.Scala | None
    proposte: list = field(default_factory=list)
    stato: str = PRONTA
    motivi: list = field(default_factory=list)
    impronta: str = ''     # del file al momento dell'analisi (vedi pdf.impronta_file)
    hash: str = ''         # del contenuto (vedi pdf.hash_file)
    etichette: list = field(default_factory=list)   # destinazioni scritte (ocr.Etichetta)
    scritte: list = field(default_factory=list)     # riquadri delle parole, in pixel (senza il testo)


def limiti_in_pixel(limiti):
    """Linee di confine tracciate a mano (punti pagina) -> pixel di analisi."""
    return [[(x * P.K, y * P.K) for x, y in linea] for linea in (limiti or []) if len(linea) >= 2]


def proposte_da_scansione(img, ppm, limiti=(), scritte=()):
    vani, info = V.trova_vani(img, ppm, limiti_in_pixel(limiti), scritte=scritte)
    direzioni = K.direzioni_principali([v.maschera for v in vani], ppm)
    out = []
    for v in vani:
        for anello in contorno_vano(v.maschera, v.x, v.y, ppm, direzioni, info.get('sottile')):
            out.append(Proposta(anello, v.tipo))
    return out, info


def contorno_vano(maschera, x, y, ppm, direzioni=(), sottile=None):
    """Maschera di un vano (in x, y pixel) -> anelli in punti pagina, a lati dritti."""
    g = K.poligono(maschera, ppm, direzioni, sottile or K.TRATTO_SOTTILE_PX)
    if g.is_empty:
        return G.maschera_a_anelli(maschera, x, y, P.K)
    return G.a_anelli(shapely.affinity.affine_transform(g, [1 / P.K, 0, 0, 1 / P.K, x / P.K, y / P.K]))


VANO_TROPPO_GRANDE = 0.35     # frazione del foglio oltre la quale lo spazio è l'esterno


def muri_pagina(img, ppm, limiti=(), scritte=()):
    """Maschera dei muri per il clic sulle stanze (porte chiuse e limiti compresi)."""
    return V.muri_e_confini(img, ppm, limiti_in_pixel(limiti), scritte=scritte)


def vano_da_punto(muri, ppm, x, y):
    """Lo spazio chiuso che contiene il punto (x, y in punti pagina).
    Restituisce (anelli in punti pagina, messaggio di errore o '')."""
    H, W = muri.shape
    px, py = int(x * P.K), int(y * P.K)
    if not (0 <= px < W and 0 <= py < H):
        return [], 'Il punto è fuori dal disegno.'
    libero = (1 - muri).astype(np.uint8)
    if not libero[py, px]:
        # clic su una linea: si prende il punto libero più vicino
        r = 6
        y0, y1, x0, x1 = max(0, py - r), min(H, py + r + 1), max(0, px - r), min(W, px + r + 1)
        ys, xs = np.nonzero(libero[y0:y1, x0:x1])
        if not len(xs):
            return [], 'Hai cliccato su un muro: clicca dentro la stanza.'
        k = int(np.argmin((xs + x0 - px) ** 2 + (ys + y0 - py) ** 2))
        px, py = int(xs[k] + x0), int(ys[k] + y0)
    # riempimento dal punto (come il «Vano da punto» del programma precedente)
    m = np.zeros((H + 2, W + 2), np.uint8)
    _, _, _, (bx, by, bw, bh) = cv2.floodFill(libero.copy(), m, (px, py), 2, flags=4 | (1 << 8))
    if bx <= 0 or by <= 0 or bx + bw >= W or by + bh >= H:
        return [], ('Lo spazio non è chiuso: arriva fino al bordo del foglio. '
                    'Chiudi l\'apertura con «Limite» e clicca di nuovo.')
    regione = m[by + 1:by + bh + 1, bx + 1:bx + bw + 1]
    if regione.sum() > VANO_TROPPO_GRANDE * W * H:
        return [], ('Lo spazio è troppo grande: sembra l\'esterno dell\'edificio. '
                    'Chiudi l\'apertura con «Limite» e clicca di nuovo.')
    if regione.sum() < 0.05 * ppm * ppm:
        return [], 'Lo spazio è troppo piccolo per essere una stanza.'
    sottile = K.spessore_sottile(muri)
    _, lab, st, _ = cv2.connectedComponentsWithStats(libero[by:by + bh, bx:bx + bw], connectivity=4)
    lab = V.unisci_occhielli(lab, st, sottile)
    regione = (lab == lab[py - by, px - bx]).astype(np.uint8)
    regione = V._riempi_buchi_piccoli(regione, V.RIEMPI_PILASTRI_M2 * ppm ** 2)
    return contorno_vano(regione, bx, by, ppm, K.direzioni_principali([libero[by:by + bh, bx:bx + bw]], ppm),
                         sottile), ''


def analizza_pagina(path, i, scala_nota=None, limiti=(), leggi_scritte=True):
    """Analizza la pagina i del PDF. Solleva ErrorePDF per errori di lettura."""
    try:
        impronta, contenuto = P.impronta_file(path), P.hash_file(path)
    except OSError as e:
        raise P.ErrorePDF('Il file non si può leggere (spostato, cancellato o aperto da un altro programma)') from e
    W, H = P.dimensioni_pagina(path, i)
    motivi = []
    scala = scala_nota
    if scala is None:
        scala, motivo = P.leggi_scala(path, i)
        if scala is None:
            motivi.append(motivo + ': impostala con due clic')
    if scala is not None:
        r = scala.rapporto
        if P.scala_comune(r) is None:
            motivi.append('Scala insolita (1:%d): controlla i due punti' % round(r))
    ppm = scala.pt_per_m * P.K if scala is not None else PPM_PROVVISORIO
    img, vettoriale = P.scansione_e_tipo(path, i)
    etichette, scritte = (O.etichette_pagina(path, i, img, vettoriale) if leggi_scritte else ([], []))
    proposte, info = proposte_da_scansione(img, ppm, limiti, scritte)
    for p in proposte:
        p.nome = O.nome_per_anelli(p.punti, etichette)
    stanze = [p for p in proposte if p.tipo in ('vano', 'scala')]
    if not stanze:
        motivi.append('Nessun vano trovato: traccia le zone a mano')
    stato = DA_CONTROLLARE if motivi else PRONTA
    return Risultato(W, H, scala, proposte, stato, motivi, impronta, contenuto, etichette,
                     [tuple(int(round(v)) for v in q) for q in scritte])
