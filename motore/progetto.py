"""Modello dei dati e salvataggio automatico.

Un progetto corrisponde a una cartella di PDF. Il lavoro viene salvato fuori dalla
cartella (nella cartella dati dell'utente), così i PDF originali e la loro cartella
non vengono mai toccati.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .pdf import Scala
from .elabora import Proposta, PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE  # noqa: F401
from . import geometria as G

VERSIONE = 1

COLORI_INIZIALI = [
    ('#FFAD5B', 'Arancio'),
    ('#FF0000', 'Rosso'),
    ('#7B7BC0', 'Lilla'),
    ('#32CD32', 'Verde'),
    ('#7FFFD4', 'Acquamarina'),
    ('#FFC0CB', 'Rosa'),
    ('#FFD700', 'Oro'),
    ('#A52A00', 'Marrone'),
]


def nuovo_id():
    """Identificativo nello stesso formato delle annotazioni del PDF misurato
    (es. 1a638654-debf-439b-bb1c42fa986c3823)."""
    h = uuid.uuid4().hex
    return f'{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:32]}'


def cartella_dati() -> Path:
    if sys.platform == 'win32':
        base = Path(os.environ.get('APPDATA', Path.home() / 'AppData' / 'Roaming'))
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local' / 'share'))
    d = Path(os.environ.get('AREAPLAN_DATI', base / 'AreaPlan'))
    d.mkdir(parents=True, exist_ok=True)
    return d


def scrivi_atomico(percorso: Path, testo: str):
    percorso = Path(percorso)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=percorso.parent, prefix='.salva-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(testo)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, percorso)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ------------------------------------------------------------------ colori
@dataclass
class Colore:
    id: str
    nome: str
    hex: str


def colori_iniziali():
    return [Colore(f'c{i + 1}', nome, hx) for i, (hx, nome) in enumerate(COLORI_INIZIALI)]


class Impostazioni:
    """Impostazioni dell'utente: elenco colori e ultima cartella aperta."""

    def __init__(self, percorso=None):
        self.percorso = Path(percorso) if percorso else cartella_dati() / 'impostazioni.json'
        self.colori = colori_iniziali()
        self.ultima_cartella = ''
        self.export = {}
        if self.percorso.exists():
            try:
                d = json.loads(self.percorso.read_text(encoding='utf-8'))
                if d.get('colori'):
                    self.colori = [Colore(**c) for c in d['colori']]
                self.ultima_cartella = d.get('ultima_cartella', '')
                self.export = d.get('export', {})
            except (ValueError, TypeError, KeyError):
                pass   # file rovinato: si riparte dai valori iniziali

    def colore(self, cid):
        for c in self.colori:
            if c.id == cid:
                return c
        return None

    def nuovo_colore(self, nome, hx):
        usati = {c.id for c in self.colori}
        i = len(self.colori) + 1
        while f'c{i}' in usati:
            i += 1
        c = Colore(f'c{i}', nome, hx)
        self.colori.append(c)
        return c

    def salva(self):
        d = {'colori': [asdict(c) for c in self.colori], 'ultima_cartella': self.ultima_cartella,
             'export': self.export}
        scrivi_atomico(self.percorso, json.dumps(d, ensure_ascii=False, indent=1))


# ------------------------------------------------------------------ zone
@dataclass
class Zona:
    colore: str                 # id del colore
    punti: list                 # anello in punti PDF (coordinate pagina)
    id: str = field(default_factory=nuovo_id)
    origine: str = 'vano'       # vano | mano | unione | divisione

    def area_m2(self, pt_per_m):
        return G.area_m2(self.punti, pt_per_m)

    def to_dict(self):
        return {'id': self.id, 'colore': self.colore, 'origine': self.origine,
                'punti': [[round(x, 3), round(y, 3)] for x, y in self.punti]}

    @classmethod
    def from_dict(cls, d):
        return cls(d['colore'], [tuple(p) for p in d['punti']], d.get('id') or nuovo_id(),
                   d.get('origine', 'vano'))


@dataclass
class Planimetria:
    file: str                   # nome relativo alla cartella del progetto
    pagina: int                 # 0 = prima pagina
    pagine_totali: int = 1
    stato: str = ''             # '' = non ancora elaborata
    motivi: list = field(default_factory=list)
    scala: Scala | None = None
    proposte: list = field(default_factory=list)
    zone: list = field(default_factory=list)
    larghezza: float = 0.0
    altezza: float = 0.0
    impronta: str = ''
    storia: list = field(default_factory=list, repr=False)     # annulla
    futuro: list = field(default_factory=list, repr=False)     # ripeti

    @property
    def chiave(self):
        return f'{self.file}#{self.pagina}'

    @property
    def nome(self):
        if self.pagine_totali > 1:
            return f'{self.file} – pag. {self.pagina + 1} di {self.pagine_totali}'
        return self.file

    @property
    def elaborata(self):
        return bool(self.stato)

    @property
    def pt_per_m(self):
        return self.scala.pt_per_m if self.scala and self.scala.valida() else 0.0

    def descrizione_stato(self):
        if not self.stato:
            return 'Da elaborare'
        if self.motivi and self.stato in (DA_CONTROLLARE, ERRORE):
            return f'{self.stato}: ' + '; '.join(self.motivi)
        return self.stato

    def totali(self):
        """{id colore: m²} per questa planimetria."""
        t = {}
        p = self.pt_per_m
        for z in self.zone:
            t[z.colore] = t.get(z.colore, 0.0) + (z.area_m2(p) if p else 0.0)
        return t

    # ---------------------------------------------- annulla / ripeti
    def _istantanea(self):
        return {'zone': [z.to_dict() for z in self.zone],
                'scala': self.scala.to_dict() if self.scala else None}

    def _ripristina(self, s):
        self.zone = [Zona.from_dict(z) for z in s['zone']]
        self.scala = Scala.from_dict(s['scala'])

    def memorizza(self):
        """Da chiamare PRIMA di ogni modifica."""
        self.storia.append(self._istantanea())
        del self.storia[:-100]
        self.futuro.clear()

    def annulla(self):
        if not self.storia:
            return False
        self.futuro.append(self._istantanea())
        self._ripristina(self.storia.pop())
        return True

    def ripeti(self):
        if not self.futuro:
            return False
        self.storia.append(self._istantanea())
        self._ripristina(self.futuro.pop())
        return True

    # ---------------------------------------------- salvataggio
    def to_dict(self):
        return {'file': self.file, 'pagina': self.pagina, 'pagine_totali': self.pagine_totali,
                'stato': self.stato, 'motivi': self.motivi,
                'scala': self.scala.to_dict() if self.scala else None,
                'proposte': [p.to_dict() for p in self.proposte],
                'zone': [z.to_dict() for z in self.zone],
                'larghezza': self.larghezza, 'altezza': self.altezza, 'impronta': self.impronta}

    @classmethod
    def from_dict(cls, d):
        return cls(d['file'], d['pagina'], d.get('pagine_totali', 1), d.get('stato', ''),
                   list(d.get('motivi', [])), Scala.from_dict(d.get('scala')),
                   [Proposta.from_dict(p) for p in d.get('proposte', [])],
                   [Zona.from_dict(z) for z in d.get('zone', [])],
                   d.get('larghezza', 0.0), d.get('altezza', 0.0), d.get('impronta', ''))


def impronta_file(percorso: Path) -> str:
    st = percorso.stat()
    return f'{st.st_size}-{int(st.st_mtime)}'


class Progetto:
    def __init__(self, cartella, percorso_salvataggio=None):
        self.cartella = Path(cartella).resolve()
        self.planimetrie: list[Planimetria] = []
        self.ultima = ''          # chiave dell'ultima planimetria vista
        self.percorso = Path(percorso_salvataggio) if percorso_salvataggio else self.percorso_predefinito(self.cartella)

    @staticmethod
    def percorso_predefinito(cartella):
        h = hashlib.sha1(str(Path(cartella).resolve()).lower().encode('utf-8')).hexdigest()[:16]
        return cartella_dati() / 'progetti' / f'{h}.json'

    @classmethod
    def apri(cls, cartella, percorso_salvataggio=None):
        p = cls(cartella, percorso_salvataggio)
        if p.percorso.exists():
            try:
                d = json.loads(p.percorso.read_text(encoding='utf-8'))
                p.planimetrie = [Planimetria.from_dict(x) for x in d.get('planimetrie', [])]
                p.ultima = d.get('ultima', '')
            except (ValueError, KeyError, TypeError):
                # salvataggio rovinato: lo si conserva a parte e si riparte
                p.percorso.replace(p.percorso.with_suffix('.rovinato.json'))
        return p

    def percorso_pdf(self, pl: Planimetria) -> Path:
        return self.cartella / pl.file

    def trova(self, chiave):
        for pl in self.planimetrie:
            if pl.chiave == chiave:
                return pl
        return None

    def aggiorna_elenco(self, pagine_per_file: dict):
        """pagine_per_file: {nome file: numero pagine}. Aggiunge le pagine nuove,
        mantiene il lavoro già fatto, segnala i file cambiati."""
        nuove = []
        for f, n in sorted(pagine_per_file.items(), key=lambda x: x[0].lower()):
            imp = ''
            try:
                imp = impronta_file(self.cartella / f)
            except OSError:
                pass
            for i in range(n):
                pl = self.trova(f'{f}#{i}')
                if pl is None:
                    pl = Planimetria(f, i, n, impronta=imp)
                else:
                    pl.pagine_totali = n
                    if pl.elaborata and pl.impronta and imp and pl.impronta != imp:
                        if pl.stato != ERRORE:
                            pl.stato = DA_CONTROLLARE
                        msg = 'Il file PDF è cambiato dopo l\'elaborazione'
                        if msg not in pl.motivi:
                            pl.motivi.append(msg)
                        pl.impronta = imp
                nuove.append(pl)
        # le pagine di file spariti restano in fondo (il lavoro non si perde)
        presenti = {p.chiave for p in nuove}
        self.planimetrie = nuove + [p for p in self.planimetrie if p.chiave not in presenti and p.zone]
        return self.planimetrie

    def applica_risultato(self, pl: Planimetria, r):
        pl.stato, pl.motivi = r.stato, list(r.motivi)
        pl.scala, pl.proposte = r.scala, list(r.proposte)
        pl.larghezza, pl.altezza = r.larghezza, r.altezza
        try:
            pl.impronta = impronta_file(self.percorso_pdf(pl))
        except OSError:
            pass

    def segna_errore(self, pl: Planimetria, messaggio):
        pl.stato, pl.motivi = ERRORE, [messaggio]

    def conteggio(self):
        c = {}
        for pl in self.planimetrie:
            c[pl.stato or 'Da elaborare'] = c.get(pl.stato or 'Da elaborare', 0) + 1
        return c

    def to_dict(self):
        return {'versione': VERSIONE, 'cartella': str(self.cartella), 'ultima': self.ultima,
                'planimetrie': [p.to_dict() for p in self.planimetrie]}

    def salva(self):
        scrivi_atomico(self.percorso, json.dumps(self.to_dict(), ensure_ascii=False))

    def copia(self):
        return copy.deepcopy(self)
