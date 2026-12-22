"""Modello dei dati e salvataggio automatico.

Un progetto corrisponde a una cartella di PDF. Il lavoro viene salvato fuori dalla
cartella (nella cartella dati dell'utente), così i PDF originali e la loro cartella
non vengono mai toccati.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .pdf import (Scala, scala_comune, impronta_file, hash_file, impronte_compatibili,  # noqa: F401
                  dimensione_da_impronta)
from .elabora import Proposta, VERSIONE_MOTORE, PRONTA, DA_CONTROLLARE, CONFERMATA, ERRORE  # noqa: F401
from . import geometria as G
from . import ocr as O

VERSIONE = 1
CARTELLA_MISURE = 'Misure AreaPlan'          # cartella di esportazione proposta, dentro quella dei PDF
MSG_FILE_CAMBIATO = 'Il file PDF è cambiato dopo l\'elaborazione'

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


def scrivi_atomico(percorso: Path, testo: str, copia: Path | None = None):
    """Scrive tutto o niente: prima un file temporaneo, poi lo scambio. Con `copia` la
    versione precedente resta come copia di sicurezza."""
    percorso = Path(percorso)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=percorso.parent, prefix='.salva-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(testo)
            f.flush()
            os.fsync(f.fileno())
        if copia is not None and percorso.exists():
            try:
                os.replace(percorso, copia)
            except OSError:
                pass          # la copia di sicurezza non deve impedire il salvataggio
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
    nome: str = ''              # destinazione (letta sulla planimetria o scritta a mano)

    def area_m2(self, pt_per_m):
        return G.area_m2(self.punti, pt_per_m)

    def to_dict(self):
        d = {'id': self.id, 'colore': self.colore, 'origine': self.origine,
             'punti': [[round(x, 3), round(y, 3)] for x, y in self.punti]}
        if self.nome:
            d['nome'] = self.nome
        return d

    @classmethod
    def from_dict(cls, d):
        return cls(d['colore'], [tuple(p) for p in d['punti']], d.get('id') or nuovo_id(),
                   d.get('origine', 'vano'), str(d.get('nome', '')))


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
    impronta: str = ''          # dimensione e ora di modifica del PDF
    hash: str = ''              # impronta del contenuto del PDF
    etichette: list = field(default_factory=list)   # destinazioni scritte (ocr.Etichetta)
    limiti: list = field(default_factory=list)      # linee di confine tracciate a mano
    scritte: list = field(default_factory=list)     # riquadri delle parole (coordinate, mai il testo)
    tolte: list = field(default_factory=list)       # contorni delle stanze proposte tolte dal disegno
    riduzione: float = 1.0      # il foglio è stato stampato rimpicciolito (1.5 = A3 in A4)
    motore: int = 0             # versione del motore che ha trovato le proposte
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

    @property
    def scala_disegno(self):
        """Denominatore della scala scritta sulla planimetria (200 per 1:200), anche quando il
        foglio è stato stampato rimpicciolito."""
        return self.scala.rapporto / self.riduzione if self.pt_per_m else 0.0

    def descrizione_stato(self):
        if not self.stato:
            return 'Da elaborare'
        if self.motivi and self.stato in (DA_CONTROLLARE, ERRORE):
            return f'{self.stato}: ' + '; '.join(self.motivi)
        return self.stato

    def ricalcola_motivi_scala(self):
        """Aggiorna i motivi che riguardano la scala (dopo una correzione o una rielaborazione)."""
        if self.scala is None or not self.scala.valida():
            if not any(_motivo_di_scala(m) for m in self.motivi):
                self.motivi.append('Scala mancante: impostala con due clic')
            return
        self.motivi = [m for m in self.motivi if not _motivo_di_scala(m)]
        if scala_comune(self.scala_disegno) is None:
            self.motivi.append('Scala insolita (1:%d): controlla i due punti' % round(self.scala_disegno))

    def ricalcola_stato(self):
        """Dopo una modifica della scala: motivi e stato (Pronta / Da controllare)."""
        if self.stato not in (PRONTA, DA_CONTROLLARE):
            return
        self.ricalcola_motivi_scala()
        self.stato = DA_CONTROLLARE if self.motivi else PRONTA

    def area_sovrapposta_m2(self):
        """Superficie coperta da più zone (contata più volte nei totali)."""
        p = self.pt_per_m
        if not p or len(self.zone) < 2:
            return 0.0
        return G.area_sovrapposta([z.punti for z in self.zone]) / p ** 2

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
                'scala': self.scala.to_dict() if self.scala else None,
                'limiti': [list(l) for l in self.limiti],
                'tolte': [list(a) for a in self.tolte]}

    def _ripristina(self, s):
        self.zone = [Zona.from_dict(z) for z in s['zone']]
        self.scala = Scala.from_dict(s['scala'])
        self.limiti = [[tuple(p) for p in l] for l in s.get('limiti', [])]
        self.tolte = [[tuple(p) for p in a] for a in s.get('tolte', [])]

    def proposte_tolte(self):
        """Indici delle stanze proposte che l'utente ha tolto dal disegno. Si riconoscono dal
        contorno, non dal numero: restano tolte anche se la planimetria si rielabora."""
        tolte = [G.a_geometria(a) for a in self.tolte]
        out = set()
        for i, p in enumerate(self.proposte if tolte else []):
            g = G.a_geometria(p.punti)
            for t in tolte:
                # stessa stanza = in comune più di metà della superficie complessiva
                if g.area and 0.5 < t.area / g.area < 2 and g.intersects(t):
                    comune = g.intersection(t).area
                    if comune > 0.5 * (g.area + t.area - comune):
                        out.add(i)
                        break
        return out

    def nome_per(self, punti):
        """Destinazioni scritte dentro un contorno (per le zone tracciate o unite)."""
        return O.nome_per_anelli(punti, self.etichette)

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
                'larghezza': self.larghezza, 'altezza': self.altezza, 'impronta': self.impronta,
                'hash': self.hash, 'etichette': [e.to_dict() for e in self.etichette],
                'limiti': [[[round(x, 3), round(y, 3)] for x, y in l] for l in self.limiti],
                'scritte': [list(q) for q in self.scritte],
                'tolte': [[[round(x, 3), round(y, 3)] for x, y in a] for a in self.tolte], 'riduzione': self.riduzione,
                'motore': self.motore}

    @classmethod
    def from_dict(cls, d):
        return cls(d['file'], d['pagina'], d.get('pagine_totali', 1), d.get('stato', ''),
                   list(d.get('motivi', [])), Scala.from_dict(d.get('scala')),
                   [Proposta.from_dict(p) for p in d.get('proposte', [])],
                   [Zona.from_dict(z) for z in d.get('zone', [])],
                   d.get('larghezza', 0.0), d.get('altezza', 0.0), d.get('impronta', ''), d.get('hash', ''),
                   [O.Etichetta.from_dict(e) for e in d.get('etichette', [])],
                   [[tuple(p) for p in l] for l in d.get('limiti', [])],
                   [tuple(q) for q in d.get('scritte', [])],
                   [[tuple(p) for p in a] for a in d.get('tolte', [])], float(d.get('riduzione', 1.0)), int(d.get('motore', 0)))


def _motivo_di_scala(m):
    m = m.lower()
    return 'scala' in m or 'quota' in m or 'tacche' in m


def stessa_scala(a, b, tolleranza=1e-3):
    if a is None or b is None or not a.valida() or not b.valida():
        return False
    return abs(a.pt_per_m / b.pt_per_m - 1) <= tolleranza


def _salvataggi(escludi=None):
    """I salvataggi delle cartelle (non le copie di sicurezza né quelli rovinati)."""
    d = cartella_dati() / 'progetti'
    if not d.is_dir():
        return []
    out = []
    for f in sorted(d.glob('*.json')):
        if f.name.endswith(('.bak.json', '.rovinato.json')):
            continue
        if escludi is not None and f.name == Path(escludi).name:
            continue
        out.append(f)
    return out


def zone_per_colore_altrove(escludi=None):
    """{id colore: [(nome della cartella, numero di zone)]} nel lavoro salvato delle altre
    cartelle: un colore usato altrove non va tolto dall'elenco."""
    out = {}
    for f in _salvataggi(escludi):
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
            conta = {}
            for pl in d.get('planimetrie', []):
                for z in pl.get('zone', []):
                    conta[z.get('colore')] = conta.get(z.get('colore'), 0) + 1
        except (OSError, ValueError, AttributeError, TypeError):
            continue
        nome = Path(str(d.get('cartella') or f.stem)).name or str(d.get('cartella'))
        for cid, n in conta.items():
            out.setdefault(cid, []).append((nome, n))
    return out


def _contenuto_o_vuoto(percorso: Path) -> str:
    try:
        return hash_file(percorso)
    except OSError:
        return ''


class Progetto:
    def __init__(self, cartella, percorso_salvataggio=None):
        self.cartella = Path(cartella).resolve()
        self.planimetrie: list[Planimetria] = []
        self.ultima = ''          # chiave dell'ultima planimetria vista
        self.cartella_export = ''   # relativa alla cartella dei PDF, se è al suo interno
        self.avviso = ''            # messaggio per l'utente dopo l'apertura (salvataggio rovinato)
        self.nuovo = True           # nessun salvataggio trovato per questa cartella
        self.percorso = Path(percorso_salvataggio) if percorso_salvataggio else self.percorso_predefinito(self.cartella)

    @property
    def percorso_copia(self):
        return self.percorso.with_suffix('.bak.json')

    @staticmethod
    def percorso_predefinito(cartella):
        h = hashlib.sha1(str(Path(cartella).resolve()).lower().encode('utf-8')).hexdigest()[:16]
        return cartella_dati() / 'progetti' / f'{h}.json'

    @classmethod
    def apri(cls, cartella, percorso_salvataggio=None):
        """Riprende il lavoro salvato. Se il salvataggio è rovinato usa la copia di sicurezza;
        i file illeggibili si conservano a parte (*.rovinato.json) e p.avviso lo spiega."""
        p = cls(cartella, percorso_salvataggio)
        letto, rovinati = False, []
        for sorgente in (p.percorso, p.percorso_copia):
            if not sorgente.exists():
                continue
            p.nuovo = False
            try:
                p._carica(json.loads(sorgente.read_text(encoding='utf-8')))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                rovinati.append(sorgente)
                continue
            letto = True
            break
        conservati = []
        for f in rovinati:
            dest = f.with_name(f.name[:-len('.json')] + '.rovinato.json')
            try:
                f.replace(dest)
                conservati.append(dest)
            except OSError:
                conservati.append(f)
        if rovinati and letto:
            p.avviso = ('Il salvataggio di questa cartella era rovinato: è stata ripresa la copia di '
                        'sicurezza. Potrebbero mancare le ultime modifiche.')
        elif rovinati:
            p.avviso = ('Il salvataggio di questa cartella era rovinato e non si può leggere: si riparte '
                        'da capo. Il file rovinato è conservato in:\n' + '\n'.join(str(f) for f in conservati))
        return p

    def _carica(self, d):
        planimetrie = [Planimetria.from_dict(x) for x in d.get('planimetrie', [])]
        self.planimetrie = planimetrie
        self.ultima = d.get('ultima', '')
        self.cartella_export = d.get('cartella_export', '') or ''

    # ---------------------------------------------- lavoro fatto in un'altra cartella
    @classmethod
    def cerca_lavoro_spostato(cls, cartella, nomi_file):
        """Se questa cartella non ha un salvataggio, cerca il lavoro fatto sugli stessi PDF
        quando erano altrove (cartella spostata o rinominata, chiavetta con un'altra lettera).
        Restituisce {'percorso', 'cartella', 'esiste', 'planimetrie', 'zone'} oppure None."""
        cartella = Path(cartella).resolve()
        nomi = set(nomi_file)
        cache = {}

        def uguale(nome, salvata):
            f = cartella / nome
            if nome not in cache:
                try:
                    cache[nome] = [f.stat().st_size, None]
                except OSError:
                    cache[nome] = None
            c = cache[nome]
            if c is None:
                return False
            if salvata.get('hash'):
                if c[1] is None:
                    try:
                        c[1] = hash_file(f)
                    except OSError:
                        return False
                return c[1] == salvata['hash']
            return dimensione_da_impronta(salvata.get('impronta', '')) == c[0]

        migliore = None
        for f in _salvataggi(escludi=cls.percorso_predefinito(cartella)):
            try:
                d = json.loads(f.read_text(encoding='utf-8'))
                pls = [x for x in d.get('planimetrie', []) if x.get('stato')]
                per_file = {}
                for x in pls:
                    per_file.setdefault(x['file'], x)
            except (OSError, ValueError, AttributeError, TypeError, KeyError):
                continue
            if not pls:
                continue
            trovati = [n for n, x in per_file.items() if n in nomi and uguale(n, x)]
            if not trovati or len(trovati) * 2 < len(per_file):
                continue
            info = {'percorso': f, 'cartella': str(d.get('cartella', '')), 'planimetrie': len(pls),
                    'zone': sum(len(x.get('zone', [])) for x in pls)}
            chiave = (len(trovati), info['zone'], f.stat().st_mtime)
            if migliore is None or chiave > migliore[0]:
                migliore = (chiave, info)
        if migliore is None:
            return None
        info = migliore[1]
        vecchia = Path(info['cartella']) if info['cartella'] else None
        try:
            info['esiste'] = bool(vecchia) and vecchia.is_dir() and vecchia.resolve() != cartella
        except OSError:
            info['esiste'] = False
        return info

    def riprendi_lavoro(self, info):
        """Copia qui il lavoro trovato con cerca_lavoro_spostato (il vecchio salvataggio resta)."""
        d = json.loads(Path(info['percorso']).read_text(encoding='utf-8'))
        self._carica(d)
        ce = self.cartella_export
        vecchia = d.get('cartella', '')
        if ce and vecchia and Path(ce).is_absolute():
            try:            # la cartella delle misure era dentro quella dei PDF: si sposta con lei
                self.cartella_export = str(Path(ce).relative_to(vecchia))
            except ValueError:
                pass
        self.nuovo = False

    # ---------------------------------------------- cartella di esportazione
    def cartella_esportazione(self) -> Path:
        c = (self.cartella_export or '').strip()
        if not c:
            return self.cartella / CARTELLA_MISURE
        p = Path(c)
        return p if p.is_absolute() else self.cartella / p

    def imposta_cartella_esportazione(self, percorso):
        p = Path(percorso)
        if not p.is_absolute():
            p = self.cartella / p
        try:
            self.cartella_export = str(p.resolve().relative_to(self.cartella))
        except (ValueError, OSError):
            self.cartella_export = str(p)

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
            percorso = self.cartella / f
            imp = ''
            try:
                imp = impronta_file(percorso)
            except OSError:
                pass
            contenuto = None            # impronta del contenuto: calcolata solo se serve
            for i in range(n):
                pl = self.trova(f'{f}#{i}')
                if pl is None:
                    pl = Planimetria(f, i, n, impronta=imp)
                else:
                    pl.pagine_totali = n
                    if pl.elaborata and imp and pl.impronta != imp:
                        if contenuto is None:
                            contenuto = _contenuto_o_vuoto(percorso)
                        if pl.hash and contenuto:
                            stesso = contenuto == pl.hash
                        elif pl.impronta:
                            # salvataggi vecchi: dimensione uguale e ora di modifica spostata solo
                            # da arrotondamenti o dall'ora legale (chiavette FAT)
                            stesso = impronte_compatibili(pl.impronta, imp)
                        else:
                            stesso = True
                        if not stesso:
                            if pl.stato != ERRORE:
                                pl.stato = DA_CONTROLLARE
                            if MSG_FILE_CAMBIATO not in pl.motivi:
                                pl.motivi.append(MSG_FILE_CAMBIATO)
                        pl.impronta = imp
                        if contenuto:
                            pl.hash = contenuto
                    elif pl.elaborata and imp and not pl.hash:
                        # lavoro salvato dalla versione 1.0 e file non cambiato: si aggiunge
                        # l'impronta del contenuto, che fa ritrovare il lavoro se la cartella
                        # viene spostata o rinominata
                        if contenuto is None:
                            contenuto = _contenuto_o_vuoto(percorso)
                        pl.hash = contenuto
                nuove.append(pl)
        # le pagine di file spariti restano in fondo (il lavoro non si perde)
        presenti = {p.chiave for p in nuove}
        self.planimetrie = nuove + [p for p in self.planimetrie if p.chiave not in presenti and p.zone]
        return self.planimetrie

    def applica_risultato(self, pl: Planimetria, r):
        """Risultato dell'analisi. Se la planimetria ha già zone (rielaborazione): la scala
        sistemata a mano resta, e una planimetria confermata resta confermata se la scala
        non è cambiata."""
        aveva_zone = bool(pl.zone)
        vecchia = pl.scala
        era_confermata = pl.stato == CONFERMATA
        file_cambiato = MSG_FILE_CAMBIATO in pl.motivi
        pl.stato, pl.motivi = r.stato, list(r.motivi)
        pl.scala, pl.proposte = r.scala, list(r.proposte)
        pl.etichette = list(getattr(r, 'etichette', []) or [])
        pl.scritte = list(getattr(r, 'scritte', []) or [])
        pl.motore = VERSIONE_MOTORE
        pl.riduzione = getattr(r, 'riduzione', 1.0)
        pl.larghezza, pl.altezza = r.larghezza, r.altezza
        pl.impronta = getattr(r, 'impronta', '') or pl.impronta
        pl.hash = getattr(r, 'hash', '') or pl.hash
        if not getattr(r, 'impronta', ''):
            try:
                pl.impronta = impronta_file(self.percorso_pdf(pl))
            except OSError:
                pass
        if not aveva_zone:
            return
        if vecchia is not None and vecchia.valida() and (
                vecchia.fonte == 'manuale' or pl.scala is None or not pl.scala.valida()):
            pl.scala = vecchia
        pl.ricalcola_motivi_scala()
        if file_cambiato:
            pl.motivi.append('Il PDF è cambiato: controlla che le zone siano ancora giuste')
        elif era_confermata:
            if stessa_scala(vecchia, pl.scala):
                pl.stato, pl.motivi = CONFERMATA, []
                return
            pl.motivi.append('Dopo la rielaborazione la scala è diversa: controlla le superfici')
        pl.stato = DA_CONTROLLARE if pl.motivi else PRONTA

    def segna_errore(self, pl: Planimetria, messaggio):
        pl.stato, pl.motivi = ERRORE, [messaggio]

    def conteggio(self):
        c = {}
        for pl in self.planimetrie:
            c[pl.stato or 'Da elaborare'] = c.get(pl.stato or 'Da elaborare', 0) + 1
        return c

    def to_dict(self):
        return {'versione': VERSIONE, 'cartella': str(self.cartella), 'ultima': self.ultima,
                'cartella_export': self.cartella_export,
                'planimetrie': [p.to_dict() for p in self.planimetrie]}

    def salva(self):
        scrivi_atomico(self.percorso, json.dumps(self.to_dict(), ensure_ascii=False), copia=self.percorso_copia)
        self.nuovo = False

