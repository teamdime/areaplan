"""Fogli A3 stampati ridotti in A4 ed etichette «SCHEDA …» sul disegno."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))

from motore import elabora as E, geometria as G, ocr as O, pdf as P, progetto as PR  # noqa: E402
from strumenti import sintetico as S  # noqa: E402


def test_foglio_ridotto(tmp_path):
    intero, ridotto = tmp_path / 'intero.pdf', tmp_path / 'ridotto.pdf'
    S.scrivi_pdf(intero)
    S.scrivi_pdf(ridotto, riduzione=1.5)
    assert P.riduzione_foglio(str(intero), 0) == 1
    assert P.riduzione_foglio(str(ridotto), 0) == pytest.approx(1.5, abs=0.01)
    # la quota è ridotta insieme al disegno: le superfici non cambiano
    a, b = E.analizza_pagina(str(intero), 0), E.analizza_pagina(str(ridotto), 0)
    assert a.scala.pt_per_m == pytest.approx(b.scala.pt_per_m, rel=1e-6)
    aree = [sorted(G.area_m2(p.punti, r.scala.pt_per_m) for p in r.proposte)[-1] for r in (a, b)]
    assert aree[0] == pytest.approx(aree[1], rel=0.03)


@pytest.mark.parametrize('riduzione,avviso', [(1.5, False), (1.0, True)])
def test_scala_del_disegno_su_foglio_ridotto(riduzione, avviso):
    """1:200 su un A3 stampato in A4 misura 1:300 sulla carta: non è una scala insolita."""
    lungo = 10 / 300 * 1000 * 72 / 25.4
    pl = PR.Planimetria('a.pdf', 0, 1)
    pl.scala = P.Scala(100, 100, 100, 100 + lungo, 10.0)
    pl.riduzione, pl.stato = riduzione, PR.PRONTA
    pl.ricalcola_stato()
    assert round(pl.scala_disegno) == round(300 / riduzione)
    assert any('insolita' in m for m in pl.motivi) == avviso
    assert PR.Planimetria.from_dict(pl.to_dict()).riduzione == riduzione


def _cartellino(testo):
    img = np.full((700, 900), 255, np.uint8)
    cv2.rectangle(img, (300, 200), (500, 300), 0, 2)
    cv2.putText(img, testo, (322, 242), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 3)
    cv2.putText(img, '"A"', (370, 286), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 3)
    p = E.Proposta([(x / P.K, y / P.K) for x, y in ((302, 202), (498, 202), (498, 298), (302, 298))], 'vano')
    return img, p


@pytest.mark.skipif(not O.disponibile(), reason='Tesseract non installato')
@pytest.mark.parametrize('testo,tolto', [('SCHEDA', True), ('BAGNO', False)])
def test_etichetta_scheda_non_e_una_stanza(testo, tolto):
    img, p = _cartellino(testo)
    riquadri = E._riquadri_cartellino([p], [], img, 1.0)
    assert riquadri
    resto = E.senza_cartellini([p], O.cartellini(img, riquadri))
    assert (resto == []) == tolto


def test_etichetta_scheda_non_da_il_nome_alla_stanza():
    _, p = _cartellino('SCHEDA')
    e = [O.Etichetta(O.CARTELLINO, 400 / P.K, 250 / P.K)]
    assert not O.nome_per_anelli(p.punti, e)
    grande = E.Proposta([(0, 0), (300, 0), (300, 250), (0, 250)], 'vano')
    assert E.senza_cartellini([grande, p], e) == [grande]
