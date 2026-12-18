# Confronta il motore con le zone tracciate a mano (campioni/16a-10-2142-4_MISURATA.pdf).
# Uso: python test/confronto.py
# Per ogni zona del papà: si prendono i vani proposti che stanno per più del 60% dentro la zona,
# si uniscono comprendendo i muri interni (come fa il pulsante "Unisci") e si confronta l'area.
import sys
import json
from pathlib import Path

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
from motore import elabora as E, geometria as G  # noqa: E402

P = RAD / 'campioni'
TOLLERANZA = 0.05


def confronta(stampa=True):
    gt = json.load(open(RAD / 'test' / 'zone_papa.json'))
    righe = []
    for f in ['51-287-10.pdf', '16a-10-2142-4.pdf']:
        from motore import pdf as Pdf
        for i in range(Pdf.numero_pagine(P / f)):
            r = E.analizza_pagina(P / f, i)
            s = r.scala.pt_per_m
            if stampa:
                print('==', f, 'pag', i + 1, 'scala 1:%.1f' % r.scala.rapporto, 'px/m %.3f' % (s * 200 / 72))
                print(len(r.proposte), 'aree trovate', r.stato, '; '.join(r.motivi))
            if f[:2] != '16' or i != 0:
                continue
            H = r.altezza
            tot = [0, 0]
            for g in gt:
                zona = [(x, H - y) for x, y in g['pts']]      # da coordinate PDF a coordinate pagina
                sel = [p.punti for p in r.proposte if G.sovrapposizione(p.punti, zona) > .6]
                if not sel:
                    righe.append((g, 0.0, 0.0, 0))
                    if stampa:
                        print(g['txt'], 'nessun vano')
                    continue
                u = G.unisci(sel, s, 0.55)
                A = sum(G.area_m2(a, s) for a in u)
                iou = max(G.iou(a, zona) for a in u)
                tot[0] += g['area']
                tot[1] += A
                righe.append((g, A, iou, len(sel)))
                if stampa:
                    print(f"  {g['col']} papa {g['area']:8.2f}  auto {A:8.2f}  {100*(A/g['area']-1):+5.1f}%  "
                          f"sovrapposizione {iou:.2f}  vani {len(sel)}")
            if stampa:
                print('totale', [round(t, 2) for t in tot])
    ok = sum(1 for g, A, iou, n in righe if abs(A / g['area'] - 1) <= TOLLERANZA)
    if stampa:
        print(f'zone entro il {TOLLERANZA:.0%}: {ok} su {len(righe)}')
    return righe, ok


if __name__ == '__main__':
    confronta()
