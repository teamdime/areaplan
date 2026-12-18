"""Elementi disegnati a mano: schede delle miniature, righe delle planimetrie e dei colori.

I colori sono quelli di stile.py, scritti in modo esplicito: l'aspetto non dipende
dal tema di Windows.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QSize, QPointF, QEvent
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont, QFontMetrics, QPainterPath
from PySide6.QtWidgets import QStyledItemDelegate, QStyle, QFrame

from . import stile as S

R_NOME = Qt.UserRole + 1
R_STATO = Qt.UserRole + 2
R_DETTAGLIO = Qt.UserRole + 3
R_MINIATURA = Qt.UserRole + 4
R_ETICHETTA = Qt.UserRole + 5
R_HEX = Qt.UserRole + 6
R_M2 = Qt.UserRole + 7
R_ATTIVO = Qt.UserRole + 8


def _rett(p, r, sfondo, bordo=None, raggio=12, spessore=1):
    p.setBrush(QBrush(QColor(sfondo)) if sfondo else Qt.NoBrush)
    p.setPen(QPen(QColor(bordo), spessore) if bordo else Qt.NoPen)
    m = spessore / 2
    p.drawRoundedRect(QRectF(r).adjusted(m, m, -m, -m), raggio, raggio)


def _testo(p, r, testo, px=15, peso=400, colore=S.TESTO, allinea=Qt.AlignLeft | Qt.AlignVCenter):
    f = S.font_base(px)
    f.setWeight(QFont.Weight(peso))
    p.setFont(f)
    p.setPen(QColor(colore))
    t = QFontMetrics(f).elidedText(testo or '', Qt.ElideRight, int(r.width()))
    p.drawText(r, allinea, t)


def _stato(p, x, y, stato, testo, px=13):
    col = QColor(S.COLORI_STATO.get(stato or 'Da elaborare', S.TESTO_2))
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawEllipse(QPointF(x + 4, y + 9), 4, 4)
    _testo(p, QRectF(x + 14, y, 400, 18), testo, px, 600, col.name())


def _spunta(p, r, attiva):
    if attiva:
        _rett(p, r, S.BLU, None, 5)
        p.setPen(QPen(QColor('white'), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        w = r.width()
        path = QPainterPath(QPointF(r.x() + w * .24, r.y() + w * .52))
        path.lineTo(r.x() + w * .43, r.y() + w * .70)
        path.lineTo(r.x() + w * .77, r.y() + w * .32)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    else:
        _rett(p, r, S.CARTA, '#8A94A3', 5, 2)


def _spuntata(idx):
    v = idx.data(Qt.CheckStateRole)
    try:
        return Qt.CheckState(v) == Qt.Checked
    except (TypeError, ValueError):
        return v == Qt.Checked


class DelegatoScheda(QStyledItemDelegate):
    """Scheda della pagina di scelta: miniatura, casella, nome e stato."""
    LARGO, ALTO_IMG, ALTO_TESTO = 210, 236, 66

    def sizeHint(self, opt, idx):
        return QSize(self.LARGO, self.ALTO_IMG + self.ALTO_TESTO)

    def editorEvent(self, ev, model, opt, idx):
        # La spunta la cambia il clic su tutta la scheda (PaginaScelta._clic). Senza questo
        # Qt la cambierebbe anche da sé nel punto dove metterebbe la sua casella standard,
        # e i due cambi si annullerebbero.
        if ev.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            return False
        return super().editorEvent(ev, model, opt, idx)

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(6, 6, -6, -6)
        scelta = _spuntata(idx)
        sopra = bool(opt.state & QStyle.State_MouseOver)
        bordo = S.BLU if scelta else ('#BCC4CF' if sopra else S.BORDO)
        _rett(p, r, S.CARTA, bordo, 14, 2)
        img = QRectF(r.x() + 2, r.y() + 2, r.width() - 4, self.ALTO_IMG - 16)
        clip = QPainterPath()
        clip.addRoundedRect(img, 12, 12)
        p.save()
        p.setClipPath(clip)
        p.fillRect(img, QColor('#FAFBFC'))
        pm = idx.data(R_MINIATURA)
        if pm is not None and not pm.isNull():
            dim = pm.deviceIndependentSize() if hasattr(pm, 'deviceIndependentSize') else pm.size()
            k = min((img.width() - 28) / max(1, dim.width()), (img.height() - 24) / max(1, dim.height()))
            w, h = dim.width() * k, dim.height() * k
            dest = QRectF(img.center().x() - w / 2, img.center().y() - h / 2, w, h)
            p.drawPixmap(dest, pm, QRectF(pm.rect()))
            p.setPen(QPen(QColor(S.BORDO), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(dest)
        else:
            _testo(p, img, 'Anteprima…', 14, 400, S.SPENTO, Qt.AlignCenter)
        p.restore()
        p.setPen(QPen(QColor(S.LINEA), 1))
        p.drawLine(QPointF(r.x() + 2, img.bottom()), QPointF(r.right() - 2, img.bottom()))
        _spunta(p, QRectF(r.x() + 12, r.y() + 12, 22, 22), scelta)
        etich = idx.data(R_ETICHETTA)
        if etich:
            f = S.font_base(12)
            f.setWeight(QFont.Weight(600))
            w = QFontMetrics(f).horizontalAdvance(etich) + 16
            b = QRectF(r.right() - 12 - w, r.y() + 12, w, 22)
            _rett(p, b, S.TESTO, None, 6)
            _testo(p, b, etich, 12, 600, '#FFFFFF', Qt.AlignCenter)
        y = img.bottom() + 10
        _testo(p, QRectF(r.x() + 14, y, r.width() - 28, 22), idx.data(R_NOME), 15, 600)
        _stato(p, r.x() + 14, y + 26, idx.data(R_STATO), idx.data(R_DETTAGLIO))
        p.restore()


class DelegatoPlanimetria(QStyledItemDelegate):
    """Riga dell'elenco a sinistra nella revisione: nome e stato colorato."""

    def sizeHint(self, opt, idx):
        return QSize(220, 60)

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(4, 2, -4, -2)
        if opt.state & QStyle.State_Selected:
            _rett(p, r, S.BLU_CHIARO, None, 10)
        elif opt.state & QStyle.State_MouseOver:
            _rett(p, r, '#F3F5F8', None, 10)
        # piccolo foglio con pianta
        f = QRectF(r.x() + 8, r.y() + 8, 32, 40)
        _rett(p, f, S.CARTA, '#DDE1E7', 5)
        p.setPen(QPen(QColor(S.TESTO_2), 1.4))
        p.setBrush(QColor('#F1F3F6'))
        p.drawRect(QRectF(f.x() + 6, f.y() + 13, 20, 20))
        p.drawLine(QPointF(f.x() + 16, f.y() + 13), QPointF(f.x() + 16, f.y() + 24))
        p.drawLine(QPointF(f.x() + 16, f.y() + 24), QPointF(f.x() + 26, f.y() + 24))
        p.fillRect(QRectF(f.x() + 6, f.y() + 6, 20, 4), QColor(S.BORDO))
        x = f.right() + 12
        _testo(p, QRectF(x, r.y() + 9, r.right() - x - 8, 20), idx.data(R_NOME), 15, 600)
        _stato(p, x, r.y() + 32, idx.data(R_STATO), idx.data(R_DETTAGLIO))
        p.restore()


class DelegatoColore(QStyledItemDelegate):
    """Riga di un colore: campione, nome, m² e numero di zone; il colore scelto è evidenziato."""

    def sizeHint(self, opt, idx):
        return QSize(260, 50)

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(opt.rect).adjusted(2, 2, -2, -2)
        attivo = bool(idx.data(R_ATTIVO))
        if attivo:
            _rett(p, r, S.BLU_CHIARO, S.BLU, 10, 2)
        elif opt.state & QStyle.State_MouseOver:
            _rett(p, r, '#F3F5F8', None, 10)
        c = QRectF(r.x() + 12, r.center().y() - 11, 22, 22)
        _rett(p, c, idx.data(R_HEX) or '#888888', None, 6)
        p.setPen(QPen(QColor(0, 0, 0, 38), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(c.adjusted(.5, .5, -.5, -.5), 6, 6)
        m2 = idx.data(R_M2) or ''
        dett = idx.data(R_DETTAGLIO) or ''
        dx = r.right() - 12
        wtesto = 130
        if m2:
            _testo(p, QRectF(dx - wtesto, r.y() + (6 if dett else 0), wtesto, 22 if dett else r.height()),
                   m2, 15, 600, S.TESTO, Qt.AlignRight | Qt.AlignVCenter)
            if dett:
                _testo(p, QRectF(dx - wtesto, r.y() + 27, wtesto, 16), dett, 12, 400, S.TESTO_2,
                       Qt.AlignRight | Qt.AlignVCenter)
        else:
            _testo(p, QRectF(dx - 30, r.y(), 30, r.height()), '—', 15, 400, S.SPENTO, Qt.AlignRight | Qt.AlignVCenter)
            wtesto = 30
        x = c.right() + 12
        _testo(p, QRectF(x, r.y(), dx - wtesto - x - 8, r.height()), idx.data(R_NOME), 15, 700 if attivo else 500)
        p.restore()


def scheda(nome_oggetto='scheda'):
    f = QFrame()
    f.setObjectName(nome_oggetto)
    return f


def separatore():
    s = QFrame()
    s.setObjectName('separatore')
    return s
