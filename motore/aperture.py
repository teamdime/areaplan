"""Separazione delle stanze collegate da porte aperte (varchi senza linea).

Le porte sono passaggi più stretti delle stanze che collegano. Si misura, per ogni punto
libero, la distanza dal muro più vicino: al centro di una stanza è grande, nel varco di una
porta è piccola (metà della larghezza della porta). Ogni stanza ha quindi un "picco" e due
stanze collegate da una porta sono separate da una "sella" bassa.

Si cercano i picchi scendendo di livello in livello: sopra la metà della porta più larga
(APERTURA_MAX_M / 2) tutto ciò che è collegato resta insieme (aperture larghe = stesso
ambiente); sotto, ogni zona che si stacca diventa una stanza a sé. Infine lo spazio libero
viene diviso lungo le selle (spartiacque), cioè di traverso alle porte.

Non si prolungano linee: croci, tacche e numeri non producono chiusure. Funziona con muri
pieni, a doppia linea o con le "T" delle porte, perché guarda solo lo spazio libero.
"""
from __future__ import annotations

import cv2
import numpy as np

APERTURA_MAX_M = 1.35     # varco più largo che separa due stanze (porte normali)
RAGGIO_MIN_M = 0.22       # stanze più strette di 2 × questo non vengono staccate
PASSO_M = 0.05            # passo fra i livelli
MARGINE_PICCO_M = 0.06    # il picco deve superare la sella almeno di tanto...
MARGINE_PICCO_REL = 0.20  # ... e di questa frazione del picco (rientranze e porte larghe quanto
                          # il corridoio non sono strettoie)
AREA_MIN_M2 = 0.6         # sotto questa superficie (stimata) un picco non fa stanza


def dividi_strettoie(libero, ppm):
    """libero: maschera uint8 (1 = spazio libero). Restituisce la maschera delle linee
    (3 px) che separano le stanze unite da varchi stretti: vanno aggiunte ai muri."""
    dist = cv2.distanceTransform(libero, cv2.DIST_L2, 5)
    r_porta = APERTURA_MAX_M / 2 * ppm
    r_min = max(1.5, RAGGIO_MIN_M * ppm)
    passo = max(0.5, PASSO_M * ppm)
    stato = _Allagamento(dist, ppm)

    # nucleo di ogni ambiente: lo spazio più largo di qualsiasi porta
    n, C = cv2.connectedComponents((dist > r_porta).astype(np.uint8), connectivity=4)
    stato.L = C.astype(np.int32)
    picchi = np.zeros(n, np.float32)
    np.maximum.at(picchi, C.ravel(), dist.ravel())
    stato.picco = {k: float(picchi[k]) for k in range(1, n)}
    stato.prossimo = n
    livello = r_porta - passo
    while True:
        ultimo = livello < r_min
        stato.sali((libero > 0) if ultimo else (dist > livello), max(livello, 0.0), nuovi=not ultimo)
        if ultimo:
            break
        livello -= passo
    L = stato.L
    if len(set(np.unique(L).tolist()) - {0}) <= 1:
        return np.zeros(libero.shape, np.uint8)
    # confine: pixel libero accanto (in croce) a un pixel libero di un'altra stanza
    confini = np.zeros(libero.shape, np.uint8)
    o = (L[:, :-1] > 0) & (L[:, 1:] > 0) & (L[:, :-1] != L[:, 1:])
    v = (L[:-1, :] > 0) & (L[1:, :] > 0) & (L[:-1, :] != L[1:, :])
    confini[:, :-1] |= o.astype(np.uint8)
    confini[:-1, :] |= v.astype(np.uint8)
    croce = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    return cv2.dilate(confini, croce) & libero


class _Allagamento:
    """Allagamento a livelli dello spazio libero, dal centro delle stanze verso i muri."""

    def __init__(self, dist, ppm):
        self.dist = dist
        self.ppm = ppm
        self.area_min = AREA_MIN_M2 * ppm * ppm
        self.L = None
        self.picco = {}
        self.prossimo = 1

    def margine(self, picco):
        return max(MARGINE_PICCO_M * self.ppm, MARGINE_PICCO_REL * picco)

    def sali(self, sopra, livello, nuovi=True):
        """I pixel appena scoperti vanno alla stanza vicina. Un pezzo isolato diventa una
        stanza nuova; due stanze che si toccano a un livello vicino al picco della più bassa
        non sono separate da una vera strettoia e diventano una sola."""
        L = self.L
        scoperti = (sopra & (L == 0)).astype(np.uint8)
        if not scoperti.any():
            return
        n, C, st, _ = cv2.connectedComponentsWithStats(scoperti, connectivity=4)
        picco_c = np.zeros(n, np.float32)
        np.maximum.at(picco_c, C.ravel(), self.dist.ravel())
        croce = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        H, W = L.shape
        for c in range(1, n):
            x, y, w, h, _ = st[c]
            y0, y1, x0, x1 = max(0, y - 1), min(H, y + h + 1), max(0, x - 1), min(W, x + w + 1)
            sel = C[y0:y1, x0:x1] == c
            zona = L[y0:y1, x0:x1]
            bordo = cv2.dilate(sel.astype(np.uint8), croce) > 0
            vicine = [int(v) for v in np.unique(zona[bordo & ~sel]) if v > 0]
            if not vicine:
                if nuovi and picco_c[c] > livello and (w + 2 * livello) * (h + 2 * livello) >= self.area_min:
                    zona[sel] = self.prossimo
                    self.picco[self.prossimo] = float(picco_c[c])
                    self.prossimo += 1
                continue
            if len(vicine) > 1:
                # altezza del passaggio da ogni stanza vicina dentro questo pezzo
                dz = self.dist[y0:y1, x0:x1]
                contatto = {}
                for k in vicine:
                    tocca = cv2.dilate((zona == k).astype(np.uint8), croce) > 0
                    contatto[k] = max(livello, float(dz[tocca & sel].max(initial=0.0)))
                vicine = self._unisci_basse(vicine, contatto)
                zona = L[y0:y1, x0:x1]
            if len(vicine) == 1:
                zona[sel] = vicine[0]
                continue
            # tocca più stanze: ogni pixel va alla stanza più vicina
            sorgente = np.isin(zona, vicine, invert=True).astype(np.uint8)
            _, idx = cv2.distanceTransformWithLabels(sorgente, cv2.DIST_L2, 5,
                                                     labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(sorgente == 0)
            valori = np.zeros(len(ys) + 1, np.int32)
            valori[1:] = zona[ys, xs]
            zona[sel] = valori[idx[sel]]

    def _unisci_basse(self, vicine, contatto):
        """Stanze che si incontrano poco sotto il loro picco: un'unica stanza.
        contatto[k]: distanza dai muri nel punto più largo in cui la stanza k entra nel pezzo
        appena scoperto. Due stanze comunicano attraverso il più stretto dei due passaggi."""
        vicine = sorted(vicine, key=lambda k: -self.picco.get(k, 0))
        tenute = [vicine[0]]
        for k in vicine[1:]:
            p = self.picco.get(k, 0)
            dentro = next((j for j in tenute
                           if p - min(contatto[k], contatto[j]) < self.margine(p)), None)
            if dentro is None:
                tenute.append(k)
                continue
            # la più bassa confluisce nella più alta
            self.L[self.L == k] = dentro
            self.picco[dentro] = max(self.picco[dentro], self.picco.pop(k, 0))
            contatto[dentro] = max(contatto[dentro], contatto[k])
        return tenute
