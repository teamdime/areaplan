"""Elaborazione completa di una pagina: scala + vani + stato."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import pdf as P
from . import vani as V
from . import geometria as G

PRONTA = 'Pronta'
DA_CONTROLLARE = 'Da controllare'
CONFERMATA = 'Confermata'
ERRORE = 'Errore'
STATI = (PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE)

PPM_PROVVISORIO = 15.748  # 1:500, usato solo per trovare i vani se manca la scala


@dataclass
class Proposta:
    punti: list            # anello in punti PDF
    tipo: str = 'vano'      # vano | scala | piccolo | cortile

    def to_dict(self):
        return {'punti': [[round(x, 3), round(y, 3)] for x, y in self.punti], 'tipo': self.tipo}

    @classmethod
    def from_dict(cls, d):
        return cls([tuple(p) for p in d['punti']], d.get('tipo', 'vano'))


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


def proposte_da_scansione(img, ppm):
    vani, info = V.trova_vani(img, ppm)
    out = []
    for v in vani:
        for anello in G.maschera_a_anelli(v.maschera, v.x, v.y, P.K):
            out.append(Proposta(anello, v.tipo))
    return out, info


def analizza_pagina(path, i, scala_nota=None):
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
    img = P.scansione(path, i)
    proposte, info = proposte_da_scansione(img, ppm)
    stanze = [p for p in proposte if p.tipo in ('vano', 'scala')]
    if not stanze:
        motivi.append('Nessun vano trovato: traccia le zone a mano')
    stato = DA_CONTROLLARE if motivi else PRONTA
    return Risultato(W, H, scala, proposte, stato, motivi, impronta, contenuto)
