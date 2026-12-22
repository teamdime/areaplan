"""Porte disegnate con l'anta: una lineetta isolata che attraversa il varco nel muro.

    muro ━━━━   |   ━━━━ muro

La lineetta non è un muro e non è il trattino di una linea tratteggiata (due file di porte una di
fronte all'altra hanno le ante allineate): dice che lì c'è una porta. Si toglie e il varco si
chiude fra i due pezzi di muro, nella direzione del muro e per tutto il suo spessore."""
from __future__ import annotations

import cv2
import numpy as np

ANTA_MIN_M, ANTA_MAX_M = 0.22, 1.3
VARCO_MIN_M, VARCO_MAX_M = 0.45, 1.7
MURO_MAX_M = 0.65             # spessore massimo della testa di un muro
SPALLETTA_MIN_M = 0.13        # il muro accanto alla porta prosegue almeno di tanto
SBIECO_MAX = 28               # gradi fra l'anta e la perpendicolare al muro
SPESSORE_MAX_PX = 5.0
RIPRESA_M = 0.2               # vuoto piccolissimo dentro la stessa linea
GRADINI_M = 0.45              # lineette affiancate più vicine di così: gradini, infissi
STORTO_MAX = 12               # gradi fra la chiusura e i muri dell'edificio
MURO_MIN_M = 0.8              # il muro ai lati della porta, tutto intero, è lungo almeno così
TRATTO_M = 0.6                # vicino alla testata il muro è davvero tratteggiato
TESTATA_STACCATA_M = 0.25     # vuoto fra un muro tratteggiato e la sua testata
MURO_ACCANTO_M = 0.25         # una porta non corre accanto a un muro parallelo
TESTA_MAX = 0.75              # l'anta sporge dal muro: la testa è più stretta della lineetta


def _lineette(ink, ppm):
    """Componenti isolate, sottili e dritte: [(etichetta, x, y, direzione, lunghezza, spessore)]."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    dim = np.hypot(st[:, 2], st[:, 3])
    out = []
    for i in np.nonzero((dim >= max(5, ANTA_MIN_M * ppm)) & (dim <= ANTA_MAX_M * ppm + 2))[0]:
        x, y, w, h, a = st[i]
        if i == 0 or a > SPESSORE_MAX_PX * dim[i]:
            continue
        ys, xs = np.nonzero(lab[y:y + h, x:x + w] == i)
        xs, ys = xs + x + 0.5, ys + y + 0.5
        px, py = xs.mean(), ys.mean()
        t = 0.5 * np.arctan2(2 * ((xs - px) * (ys - py)).mean(), xs.var() - ys.var())
        dx, dy = np.cos(t), np.sin(t)
        u, v = (xs - px) * dx + (ys - py) * dy, (ys - py) * dx - (xs - px) * dy
        lun, spe = np.ptp(u) + 1, np.ptp(v) + 1
        if spe <= max(SPESSORE_MAX_PX, 0.06 * ppm) and lun >= 3 * spe:
            out.append((i, px, py, t, lun, spe))
    return _senza_gradini(_senza_tratteggi(_fuori_fila(out, ink, ppm)), ppm), lab


def _fuori_fila(lineette, ink, ppm):
    """Via le lineette che continuano da tutte e due le parti, dopo un vuoto non più lungo di
    loro, con un'altra linea sulla stessa retta: sono pezzi di una linea tratteggiata o a tratto
    e punto. Oltre un'anta c'è una cabina o un corridoio, non la sua continuazione. Se la linea
    riprende subito, basta una parte: è l'ultimo pezzo di un muro disegnato a tratti."""
    M, out = _Muri(ink), []
    for q in lineette:
        _, x, y, t, lun, spe = q
        segue = 0
        for v in (1, -1):
            dx, dy = v * np.cos(t), v * np.sin(t)
            k = np.arange(lun / 2 + 2, 1.5 * lun + 2, 0.5)
            tocca = M.valori(M.ink, x + dx * k, y + dy * k)
            if tocca.any():
                d = k[tocca.argmax()] + 0.5
                hx, hy = x + dx * d, y + dy * d
                largo = M.corsa(hx, hy, -dy, dx, 3 * spe, False) + M.corsa(hx, hy, dy, -dx, 3 * spe, False)
                if M.corsa(hx, hy, dx, dy, lun) >= max(4, 0.15 * ppm) and largo <= 2.5 * spe + 1:
                    segue += 2 if d - lun / 2 <= RIPRESA_M * ppm else 1
        if segue < 2:
            out.append(q)
    return out


def _senza_gradini(lineette, ppm):
    """Via le lineette affiancate e vicine: gradini, infissi. Due porte non stanno così strette."""
    if len(lineette) < 2:
        return lineette
    T, out = np.array(lineette)[:, 1:5], []
    for q in lineette:
        _, x, y, t, lun, _ = q
        ex, ey = T[:, 0] - x, T[:, 1] - y
        u, v = np.abs(ex * np.cos(t) + ey * np.sin(t)), np.abs(ey * np.cos(t) - ex * np.sin(t))
        accanto = (v > 1.5) & (v <= GRADINI_M * ppm) & (u < (lun + T[:, 3]) / 4) & (np.abs(np.sin(T[:, 2] - t)) < 0.2)
        if not accanto.any():
            out.append(q)
    return out


def _senza_tratteggi(lineette):
    """Via i trattini di una linea tratteggiata: almeno tre in fila sulla stessa retta, a meno di
    una lunghezza l'uno dall'altro. Due sole sono le ante di due porte una di fronte all'altra."""
    if len(lineette) < 3:
        return lineette
    T = np.array(lineette)[:, 1:5]
    vicine = []
    for _, x, y, t, lun, _ in lineette:
        ex, ey = T[:, 0] - x, T[:, 1] - y
        u, v = np.abs(ex * np.cos(t) + ey * np.sin(t)), np.abs(ey * np.cos(t) - ex * np.sin(t))
        vuoto = u - (lun + T[:, 3]) / 2
        storto = np.abs(np.sin(T[:, 2] - t))
        ok = (v <= 2) & (storto < 0.2) & (vuoto > -1) & (vuoto <= np.maximum(lun, T[:, 3])) & (u > 0.5)
        vicine.append(set(np.nonzero(ok)[0].tolist()))
    out = []
    for k, q in enumerate(lineette):
        fila = {k} | vicine[k]
        for w in vicine[k]:
            fila |= vicine[w]
        if len(fila) < 3:
            out.append(q)
    return out


class _Muri:
    def __init__(self, ink):
        self.ink = ink
        self.grasso = cv2.dilate(ink, np.ones((3, 3), np.uint8))   # linee oblique a gradini
        self.H, self.W = ink.shape

    def valori(self, m, xs, ys):
        ix, iy = np.floor(xs).astype(int), np.floor(ys).astype(int)
        ok = (ix >= 0) & (iy >= 0) & (ix < self.W) & (iy < self.H)
        return ok & (m[np.clip(iy, 0, self.H - 1), np.clip(ix, 0, self.W - 1)] > 0)

    def corsa(self, x, y, dx, dy, massimo, grasso=True):
        """Per quanti pixel l'inchiostro prosegue dal punto nella direzione data."""
        t = np.arange(0, massimo + 1.0)
        v = self.valori(self.grasso if grasso else self.ink, x + dx * t, y + dy * t)
        return int(np.argmin(v)) if not v.all() else len(t)


def _testa(M, hx, hy, dx, dy, ppm, lun):
    """Il muro colpito in (hx, hy) andando verso (dx, dy): (prosecuzione, da, a), con «da» e «a»
    lo spessore della testa di traverso. Prosecuzione 0: un muro di traverso, contro cui la porta
    si appoggia. None: non è un muro (una lettera, un'altra lineetta)."""
    smax = MURO_MAX_M * ppm
    su = M.corsa(hx, hy, -dy, dx, smax + 2, False)
    giu = M.corsa(hx, hy, dy, -dx, smax + 2, False)
    spessore = su + giu - 1
    if spessore > smax:
        return 0.0, 0.0, 0.0
    if spessore > max(3, TESTA_MAX * lun):
        return None
    # per tutto lo spessore si cerca quanto il muro prosegue (anche a due linee)
    lungo = max(M.corsa(hx - dy * s, hy + dx * s, dx, dy, 0.6 * ppm) for s in range(1 - giu, su))
    if lungo - 1 < max(3.0, SPALLETTA_MIN_M * ppm):
        return None
    # la chiusura copre tutta la testata, anche se lì il disegno ha un pixel mancante
    su2, giu2 = (max(1, M.corsa(hx, hy, v * -dy, v * dx, smax + 3) - 1) for v in (1, -1))
    if su2 + giu2 - 1 <= max(3, TESTA_MAX * lun):
        su, giu = max(su, su2), max(giu, giu2)
    return float(lungo), 1.0 - giu, su - 1.0


def _facce(p, q):
    """Facce del muro che manca: quelle della testa più stretta (un muro di traverso non ne ha)."""
    return min([f for ok, f in ((p[0], (p[1], p[2])), (q[0], (-q[2], -q[1]))) if ok], key=lambda f: f[1] - f[0])


def _accanto_a_un_muro(M, punti, dx, dy, p, q, ppm, anta, spe):
    """Vero se la chiusura correrebbe di fianco a un muro che c'è già: lì non manca niente."""
    (ax, ay), (bx, by) = punti
    f0, f1 = _facce(p, q)
    k = np.linspace(0.2, 0.8, 13)
    largo = np.hypot(bx - ax, by - ay)
    k = k[np.abs(k * largo - anta) > spe / 2 + 1.5]        # l'anta non conta
    if not len(k):
        return False
    x, y = ax + (bx - ax) * k, ay + (by - ay) * k
    s = np.arange(f0, f1 + 0.1, 1.0)[None]
    if M.valori(M.ink, x[:, None] - dy * s, y[:, None] + dx * s).mean() > 0.2:
        return True
    for da, v in ((max(f1, 0) + 1.5, 1), (max(-f0, 0) + 1.5, -1)):
        s = np.arange(da, da + MURO_ACCANTO_M * ppm, 1.0)[None]
        if M.valori(M.ink, x[:, None] - v * dy * s, y[:, None] + v * dx * s).any(1).mean() > 0.6:
            return True
    return False


def _varco(M, px, py, t, lun, spe, ppm, direzioni=()):
    """Il varco attraversato dall'anta: i quattro angoli del pezzo di muro che manca, o None."""
    # l'anta può essere disegnata di sbieco: conta la direzione dei muri dell'edificio
    lim = np.radians(SBIECO_MAX)
    scarti = np.array([(d - t) % np.pi - np.pi / 2 for d in direzioni])
    vicini = scarti[np.abs(scarti) <= lim]
    e = np.concatenate([np.arange(-lim, lim + 0.01, np.radians(4)), vicini])
    s = np.arange(-0.48 * lun, 0.48 * lun + 0.1, 1.0)
    E, Q = (v.ravel() for v in np.meshgrid(e, s, indexing='ij'))
    dx, dy = np.cos(t + np.pi / 2 + E), np.sin(t + np.pi / 2 + E)
    ax, ay = px + np.cos(t) * Q, py + np.sin(t) * Q
    k = np.arange(spe / 2 + 1, VARCO_MAX_M * ppm, 0.5)
    storto = np.degrees(np.abs(E[:, None] - vicini).min(1) if len(vicini) else np.abs(E))
    # un'ala obliqua può non essere fra le direzioni dell'edificio: lì vale la squadra con l'anta,
    # ma solo se il muro prosegue da tutte e due le parti
    obliquo = (storto > STORTO_MAX) | (len(direzioni) > 0 and not len(vicini))
    squadra = np.degrees(np.abs(E)) <= STORTO_MAX
    dist = []
    for v in (1, -1):
        tocca = M.valori(M.ink, ax[:, None] + v * dx[:, None] * k, ay[:, None] + v * dy[:, None] * k)
        dist.append(np.where(tocca.any(1), k[tocca.argmax(1)], np.inf))
    largo = dist[0] + dist[1]
    with np.errstate(invalid='ignore'):
        ok = (squadra | ~obliquo) & (largo >= VARCO_MIN_M * ppm) & (largo <= VARCO_MAX_M * ppm) & (np.minimum(*dist) >= 0.12 * largo)
    migliore = None
    for j in np.nonzero(ok)[0]:
        punti = [(ax[j] + v * dx[j] * d[j], ay[j] + v * dy[j] * d[j]) for v, d in zip((1, -1), dist)]
        p = _testa(M, *punti[0], dx[j], dy[j], ppm, lun)
        q = _testa(M, *punti[1], -dx[j], -dy[j], ppm, lun) if p else None
        if p is None or q is None or not (p[0] or q[0]):
            continue
        if obliquo[j] and not (p[0] and q[0]):
            continue
        if _accanto_a_un_muro(M, punti, dx[j], dy[j], p, q, ppm, dist[0][j], spe):
            continue
        # il muro vero prosegue da tutte e due le parti, in linea; a parità, il varco di squadra
        tetto = 0.25 * ppm
        voto = ((min(p[0], q[0]) > 0) * 0.5 * ppm + min(p[0], tetto) + min(q[0], tetto) - 0.5 * largo[j]
                    - 0.02 * ppm * storto[j] - 0.3 * abs(Q[j]))
        if migliore is None or voto > migliore[0]:
            migliore = voto, punti, (dx[j], dy[j]), p, q
    if migliore is None:
        return None
    _, (a, b), (ux, uy), p, q = migliore
    f0, f1 = _facce(p, q)
    return [(x - uy * f + v * ux, y + ux * f + v * uy) for (x, y), f, v in
            ((a, f0, 0.5), (a, f1, 0.5), (b, f1, -0.5), (b, f0, -0.5))]


def _senza_parole(ink, scritte):
    """Inchiostro senza le parole lette con l'OCR: una «I» non è un'anta, e un'anta che tocca una
    lettera torna a essere una lineetta. Una lineetta letta da sola come «I» invece resta."""
    out = ink.copy()
    for x0, y0, x1, y1 in scritte:
        z = (slice(max(0, int(y0)), int(np.ceil(y1)) + 1), slice(max(0, int(x0)), int(np.ceil(x1)) + 1))
        if max(x1 - x0, y1 - y0) >= 1.6 * min(x1 - x0, y1 - y0) and cv2.connectedComponents(ink[z], connectivity=8)[0] > 2:
            out[z] = 0
    return out


def _largo(m, r):
    b = 2 * int(np.ceil(r)) + 1
    return cv2.dilate(m, np.ones((b, b), np.uint8))


def porte_con_anta(ink, ppm, scritte=(), direzioni=(), unisci=None):
    """(ante, chiusure, quante): pixel delle ante da togliere e pezzi di muro che chiudono le porte.
    unisci: funzione che dà le linee aggiunte ai muri tratteggiati (senza le ante in mezzo)."""
    ante, chiusure = np.zeros_like(ink), np.zeros_like(ink)
    pulito = _senza_parole(ink, scritte) if len(scritte) else ink
    lineette, lab = _lineette(pulito, ppm)
    if not lineette:
        return ante, chiusure, 0
    possibili = np.isin(lab, [q[0] for q in lineette])
    fermi = (ink & ~possibili).astype(np.uint8)
    uniti = unisci(fermi) if unisci is not None else np.zeros_like(fermi)
    fermi |= uniti
    # lettere, numeri e simboli isolati non sono muri: la porta si appoggia a pezzi grandi
    k, S, st, _ = cv2.connectedComponentsWithStats(fermi, connectivity=8)
    grandi = np.hypot(st[:, 2], st[:, 3]) >= MURO_MIN_M * ppm
    grandi[0] = False
    # la testata di un muro tratteggiato può essere staccata di poco dall'ultimo trattino; vicino
    # a un muro pieno invece un pezzetto isolato è una scritta
    muro = grandi[S].astype(np.uint8)
    attorno = _largo(muro, TESTATA_STACCATA_M * ppm) & _largo(uniti & muro, TRATTO_M * ppm)
    grandi[np.unique(S[(attorno > 0) & (S > 0)])] = True
    M, n = _Muri((ink & possibili) | grandi[S].astype(np.uint8)), 0
    for i, px, py, t, lun, spe in lineette:
        v = _varco(M, px, py, t, lun, spe, ppm, direzioni)
        if v is None:
            continue
        n += 1
        ante[lab == i] = 1
        cv2.fillPoly(chiusure, [np.floor(v).astype(np.int32)], 1, lineType=cv2.LINE_4)
    return ante, chiusure, n
