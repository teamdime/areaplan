"""Vista della planimetria: immagine, proposte dei vani, zone colorate, scala.

Unità della scena = punti PDF (coordinate pagina). L'immagine è resa a 200 dpi
e ridotta nella scena.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import (QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF, QPixmap,
                           QImage, QFont)
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QGraphicsPathItem,
                               QGraphicsEllipseItem, QGraphicsLineItem, QGraphicsSimpleTextItem,
                               QGraphicsItem, QGraphicsRectItem, QApplication)

from motore import geometria as G
from .testi import formato_m2

Z_IMMAGINE, Z_PROPOSTE, Z_ZONE, Z_ETICHETTE, Z_SCALA, Z_MANIGLIE, Z_TRACCIA = 0, 10, 20, 30, 40, 50, 60


def poligono(punti):
    return QPolygonF([QPointF(x, y) for x, y in punti])


def pil_a_pixmap(img):
    img = img.convert('RGB')
    data = img.tobytes('raw', 'RGB')
    q = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(q.copy())


class Maniglia(QGraphicsEllipseItem):
    """Punto trascinabile (vertice di una zona o punto della scala).
    Dimensione costante sullo schermo."""

    def __init__(self, x, y, raggio_px, colore, al_movimento, al_rilascio, forma='cerchio'):
        r = raggio_px
        super().__init__(-r, -r, 2 * r, 2 * r)
        self.setPos(x, y)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.SizeAllCursor)
        self.setBrush(QBrush(colore))
        self.setPen(QPen(QColor('white'), 1.5))
        self.setZValue(Z_MANIGLIE)
        self.al_movimento, self.al_rilascio = al_movimento, al_rilascio
        self._trascinata = False

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged and self.al_movimento:
            self._trascinata = True
            self.al_movimento(self, self.pos())
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._trascinata and self.al_rilascio:
            self.al_rilascio(self)
        self._trascinata = False


class Vista(QGraphicsView):
    """Segnali verso il pannello di revisione (che modifica i dati)."""
    clic_scena = Signal(QPointF, object)          # punto, modificatori
    doppio_clic_scena = Signal(QPointF)
    clic_destro_scena = Signal(QPointF)
    vertice_spostato = Signal(int, QPointF)       # indice vertice della zona selezionata
    vertice_rilasciato = Signal()
    scala_spostata = Signal(int, QPointF)         # 0 o 1
    scala_rilasciata = Signal()
    movimento = Signal(QPointF)
    tasto = Signal(int)
    rettangolo_scena = Signal(QRectF, object)     # riquadro di selezione, modificatori

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scena = QGraphicsScene(self)
        self.setScene(self.scena)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setMouseTracking(True)
        self.setBackgroundBrush(QBrush(QColor('#e9e9e9')))
        self.setFocusPolicy(Qt.StrongFocus)
        self._pan = None
        self._premuto = None          # clic sinistro in attesa: (posizione, modificatori)
        self._cursore = None          # cursore da rimettere dopo lo spostamento del foglio
        self.immagine = None
        self.item_proposte = []
        self.item_zone = {}
        self.item_etichette = []
        self.item_scala = []
        self.maniglie_vertici = []
        self.item_traccia = []
        self.item_limiti = []
        self.evidenziata = None
        self.modo_rettangolo = False  # trascinare disegna un riquadro di selezione (non sposta)
        self._rett = None             # (punto iniziale nella scena, oggetto disegnato)

    # ------------------------------------------------------------ immagine
    def imposta_immagine(self, pixmap, larghezza_pt, altezza_pt):
        self.scena.clear()
        self.item_proposte, self.item_zone, self.item_etichette = [], {}, []
        self.item_scala, self.maniglie_vertici, self.item_traccia = [], [], []
        self.item_limiti, self._rett = [], None
        self.evidenziata = None
        self.immagine = QGraphicsPixmapItem(pixmap)
        self.immagine.setTransformationMode(Qt.SmoothTransformation)
        if pixmap.width():
            self.immagine.setScale(larghezza_pt / pixmap.width())
        self.immagine.setZValue(Z_IMMAGINE)
        self.scena.addItem(self.immagine)
        m = 40
        self.scena.setSceneRect(QRectF(-m, -m, larghezza_pt + 2 * m, altezza_pt + 2 * m))

    def vuota(self, messaggio=''):
        self.scena.clear()
        self.item_proposte, self.item_zone, self.item_etichette = [], {}, []
        self.item_scala, self.maniglie_vertici, self.item_traccia = [], [], []
        self.item_limiti, self._rett = [], None
        self.evidenziata = None
        self.immagine = None
        if messaggio:
            t = self.scena.addSimpleText(messaggio, QFont('Segoe UI', 14))
            t.setBrush(QBrush(QColor('#555')))
            self.scena.setSceneRect(t.boundingRect().adjusted(-50, -50, 50, 50))

    def adatta(self):
        if self.immagine is not None:
            self.fitInView(self.immagine.sceneBoundingRect(), Qt.KeepAspectRatio)

    def zoom_a(self, rett: QRectF):
        self.fitInView(rett, Qt.KeepAspectRatio)

    def scala_vista(self):
        return self.transform().m11()

    # ------------------------------------------------------------ disegno
    def disegna_proposte(self, proposte, nascoste, selezionate=()):
        self.evidenzia(None)
        for it in self.item_proposte:
            self.scena.removeItem(it)
        self.item_proposte = []
        for i, p in enumerate(proposte):
            if i in nascoste:
                continue
            path = QPainterPath()
            path.addPolygon(poligono(p.punti))
            path.closeSubpath()
            it = QGraphicsPathItem(path)
            if p.tipo == 'cortile':
                pen = QPen(QColor(90, 140, 200, 150), 0, Qt.DotLine)
                brush = QBrush(QColor(90, 140, 200, 18))
            elif p.tipo == 'scala':
                pen = QPen(QColor(220, 60, 60, 200), 0, Qt.DashLine)
                brush = QBrush(QColor(220, 60, 60, 25))
            else:
                pen = QPen(QColor(40, 120, 40, 190), 0, Qt.DashLine)
                brush = QBrush(QColor(60, 170, 60, 40))
            if i in selezionate:
                pen = QPen(QColor('#0050ff'), 0, Qt.DashLine)
                brush = QBrush(QColor(0, 80, 255, 60))
            pen.setCosmetic(True)
            pen.setWidthF(2.4 if i in selezionate else 1.6)
            it.setPen(pen)
            it.setBrush(brush)
            it.setData(1, brush)
            it.setZValue(Z_PROPOSTE)
            it.setData(0, ('proposta', i))
            self.scena.addItem(it)
            self.item_proposte.append(it)

    def evidenzia(self, item):
        """Evidenzia la stanza proposta sotto il mouse."""
        if self.evidenziata is item:
            return
        try:
            if self.evidenziata is not None and self.evidenziata.scene() is self.scena:
                self.evidenziata.setBrush(self.evidenziata.data(1))
        except RuntimeError:        # elemento già tolto dalla scena e cancellato
            pass
        self.evidenziata = None
        if item is not None and item.scene() is self.scena:
            c = QColor(item.pen().color())
            c.setAlpha(90)
            item.setBrush(QBrush(c))
            self.evidenziata = item

    def disegna_zone(self, zone, colori, pt_per_m, selezionate):
        for it in list(self.item_zone.values()) + self.item_etichette:
            self.scena.removeItem(it)
        self.item_zone, self.item_etichette = {}, []
        for z in zone:
            c = colori(z.colore)
            path = QPainterPath()
            path.addPolygon(poligono(z.punti))
            path.closeSubpath()
            path.setFillRule(Qt.OddEvenFill)
            it = QGraphicsPathItem(path)
            fill = QColor(c)
            fill.setAlpha(95)
            sel = z.id in selezionate
            pen = QPen(QColor(c).darker(150) if not sel else QColor('#0050ff'), 2.4 if sel else 1.4)
            pen.setCosmetic(True)
            if sel:
                pen.setStyle(Qt.DashLine)
            it.setPen(pen)
            it.setBrush(QBrush(fill))
            it.setZValue(Z_ZONE + (1 if sel else 0))
            it.setData(0, ('zona', z.id))
            self.scena.addItem(it)
            self.item_zone[z.id] = it
            # etichetta con i m²
            if pt_per_m:
                x, y = G.punto_etichetta(z.punti)
                nome = getattr(z, 'nome', '')
                t = QGraphicsSimpleTextItem((nome + '\n' if nome else '') + formato_m2(z.area_m2(pt_per_m)))
                f = QFont('Segoe UI', 9)
                f.setBold(True)
                t.setFont(f)
                t.setBrush(QBrush(QColor('#202020')))
                t.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
                br = t.boundingRect()
                gb = G.a_geometria(z.punti).bounds
                sfondo = QGraphicsRectItem(br.adjusted(-3, -1, 3, 1))
                sfondo.setBrush(QBrush(QColor(255, 255, 255, 215)))
                sfondo.setPen(QPen(QColor(c).darker(130), 1))
                sfondo.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
                for q in (sfondo, t):
                    q.setPos(x, y)
                    q.setTransform(q.transform().translate(-br.width() / 2, -br.height() / 2))
                    q.setZValue(Z_ETICHETTE)
                    q.setAcceptedMouseButtons(Qt.NoButton)
                    q.setData(2, (gb[2] - gb[0], gb[3] - gb[1], br.width(), sel))
                    self.scena.addItem(q)
                    self.item_etichette.append(q)
        self.aggiorna_etichette()

    def aggiorna_etichette(self):
        """Nasconde le etichette delle zone troppo piccole sullo schermo (riappaiono con lo zoom)."""
        s = self.scala_vista()
        for q in self.item_etichette:
            d = q.data(2)
            if d:
                lw, lh, tw, sel = d
                q.setVisible(sel or (lw * s >= tw * 0.8 and lh * s >= 12))

    def disegna_scala(self, scala, modificabile=True, riduzione=1.0):
        for it in self.item_scala:
            self.scena.removeItem(it)
        self.item_scala = []
        if scala is None:
            return
        rosso = QColor('#e0002a')
        pen = QPen(rosso, 2)
        pen.setCosmetic(True)
        linea = QGraphicsLineItem(scala.x1, scala.y1, scala.x2, scala.y2)
        linea.setPen(pen)
        linea.setZValue(Z_SCALA)
        linea.setAcceptedMouseButtons(Qt.NoButton)
        self.scena.addItem(linea)
        self.item_scala.append(linea)
        testo = QGraphicsSimpleTextItem(f'{scala.metri:g} m  (1:{round(scala.rapporto / riduzione)})')
        f = QFont('Segoe UI', 9)
        f.setBold(True)
        testo.setFont(f)
        testo.setBrush(QBrush(rosso))
        testo.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        testo.setPos((scala.x1 + scala.x2) / 2, (scala.y1 + scala.y2) / 2)
        testo.setZValue(Z_SCALA)
        testo.setAcceptedMouseButtons(Qt.NoButton)
        self.scena.addItem(testo)
        self.item_scala.append(testo)
        for k, (x, y) in enumerate(((scala.x1, scala.y1), (scala.x2, scala.y2))):
            m = Maniglia(x, y, 7, rosso,
                         lambda it, pos, k=k: self._sposta_scala(k, pos),
                         lambda it: self.scala_rilasciata.emit())
            m.setToolTip('Punto della scala: trascinalo sulla tacca')
            if not modificabile:
                m.setFlag(QGraphicsItem.ItemIsMovable, False)
                m.setCursor(Qt.ArrowCursor)
                m.setToolTip('Planimetria confermata: per spostare la scala premi «Riapri»')
            m.setData(0, ('scala', k))
            m.setZValue(Z_SCALA + 5)
            self.scena.addItem(m)
            self.item_scala.append(m)

    def _sposta_scala(self, k, pos):
        linea = self.item_scala[0]
        l = linea.line()
        if k == 0:
            linea.setLine(pos.x(), pos.y(), l.x2(), l.y2())
        else:
            linea.setLine(l.x1(), l.y1(), pos.x(), pos.y())
        self.scala_spostata.emit(k, pos)

    def disegna_vertici(self, zona):
        for it in self.maniglie_vertici:
            self.scena.removeItem(it)
        self.maniglie_vertici = []
        if zona is None:
            return
        for i, (x, y) in enumerate(zona.punti):
            m = Maniglia(x, y, 5, QColor('#0050ff'),
                         lambda it, pos, i=i: self.vertice_spostato.emit(i, pos),
                         lambda it: self.vertice_rilasciato.emit())
            m.setData(0, ('vertice', i))
            m.setToolTip('Trascina per spostare · tasto destro per togliere')
            self.scena.addItem(m)
            self.maniglie_vertici.append(m)

    def aggiorna_forma_zona(self, zona):
        it = self.item_zone.get(zona.id)
        if it is not None:
            path = QPainterPath()
            path.addPolygon(poligono(zona.punti))
            path.closeSubpath()
            path.setFillRule(Qt.OddEvenFill)
            it.setPath(path)

    def disegna_traccia(self, punti, chiusa=False, colore=QColor('#0050ff'), cursore=None):
        for it in self.item_traccia:
            self.scena.removeItem(it)
        self.item_traccia = []
        if not punti:
            return
        pts = list(punti) + ([cursore] if cursore is not None else [])
        path = QPainterPath(QPointF(*pts[0]))
        for p in pts[1:]:
            path.lineTo(QPointF(*p))
        if chiusa:
            path.closeSubpath()
        it = QGraphicsPathItem(path)
        pen = QPen(colore, 2, Qt.DashLine)
        pen.setCosmetic(True)
        it.setPen(pen)
        it.setZValue(Z_TRACCIA)
        it.setAcceptedMouseButtons(Qt.NoButton)
        self.scena.addItem(it)
        self.item_traccia.append(it)
        for x, y in punti:
            d = QGraphicsEllipseItem(-4, -4, 8, 8)
            d.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            d.setPos(x, y)
            d.setBrush(QBrush(colore))
            d.setPen(QPen(QColor('white'), 1))
            d.setZValue(Z_TRACCIA)
            d.setAcceptedMouseButtons(Qt.NoButton)
            self.scena.addItem(d)
            self.item_traccia.append(d)

    def disegna_limiti(self, limiti):
        """Linee di confine tracciate a mano: fanno da muro per il clic sulle stanze."""
        for it in self.item_limiti:
            self.scena.removeItem(it)
        self.item_limiti = []
        for i, linea in enumerate(limiti or []):
            if len(linea) < 2:
                continue
            path = QPainterPath(QPointF(*linea[0]))
            for p in linea[1:]:
                path.lineTo(QPointF(*p))
            it = QGraphicsPathItem(path)
            pen = QPen(QColor('#7a1fa2'), 2.6, Qt.DashDotLine)
            pen.setCosmetic(True)
            it.setPen(pen)
            it.setZValue(Z_ETICHETTE - 1)
            it.setData(0, ('limite', i))
            it.setAcceptedMouseButtons(Qt.NoButton)
            self.scena.addItem(it)
            self.item_limiti.append(it)

    # ------------------------------------------------------------ ricerca
    def oggetto_in(self, pos_vista):
        for it in self.items(pos_vista):
            d = it.data(0)
            if d:
                return d, it
        return None, None

    def raggio_scena(self, px):
        s = self.scala_vista()
        return px / s if s else px

    # ------------------------------------------------------------ eventi
    def wheelEvent(self, e):
        f = 1.0015 ** e.angleDelta().y()
        s = self.scala_vista() * f
        if 0.05 < s < 60:
            self.scale(f, f)
            self.aggiorna_etichette()

    def fitInView(self, *a, **k):
        super().fitInView(*a, **k)
        self.aggiorna_etichette()

    def _inizia_spostamento(self, pos):
        self._pan = pos
        self._premuto = None
        if self._cursore is None:
            self._cursore = self.cursor()
        self.setCursor(Qt.ClosedHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and e.modifiers() & Qt.AltModifier):
            self._inizia_spostamento(e.position())
            return
        d, it = self.oggetto_in(e.position().toPoint())
        if d and d[0] in ('vertice', 'scala'):
            if e.button() == Qt.RightButton and d[0] == 'vertice':
                self.clic_destro_scena.emit(self.mapToScene(e.position().toPoint()))
                return
            super().mousePressEvent(e)
            return
        if e.button() == Qt.LeftButton:
            # il clic vale al rilascio: se intanto il mouse si sposta, si sposta il foglio
            self._premuto = (e.position(), e.modifiers())
        elif e.button() == Qt.RightButton:
            self.clic_destro_scena.emit(self.mapToScene(e.position().toPoint()))

    def mouseDoubleClickEvent(self, e):
        self._premuto = None
        if e.button() == Qt.LeftButton:
            self.doppio_clic_scena.emit(self.mapToScene(e.position().toPoint()))

    def mouseMoveEvent(self, e):
        if self._rett is not None:
            inizio, it = self._rett
            it.setRect(QRectF(inizio, self.mapToScene(e.position().toPoint())).normalized())
            return
        if self._premuto is not None and e.buttons() & Qt.LeftButton:
            if (e.position() - self._premuto[0]).manhattanLength() >= QApplication.startDragDistance():
                if self.modo_rettangolo:
                    inizio = self.mapToScene(self._premuto[0].toPoint())
                    it = QGraphicsRectItem(QRectF(inizio, inizio))
                    pen = QPen(QColor('#0050ff'), 1.5, Qt.DashLine)
                    pen.setCosmetic(True)
                    it.setPen(pen)
                    it.setBrush(QBrush(QColor(0, 80, 255, 30)))
                    it.setZValue(Z_TRACCIA)
                    self.scena.addItem(it)
                    self._rett = (inizio, it)
                    return
                self._inizia_spostamento(self._premuto[0])
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(round(d.x())))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(round(d.y())))
            return
        super().mouseMoveEvent(e)
        sotto = None
        if e.buttons() == Qt.NoButton:
            for it in self.items(e.position().toPoint()):
                d = it.data(0)
                if d and d[0] == 'zona':
                    break
                if d and d[0] == 'proposta':
                    sotto = it
                    break
        self.evidenzia(sotto)
        self.movimento.emit(self.mapToScene(e.position().toPoint()))

    def mouseReleaseEvent(self, e):
        if self._rett is not None:
            _, it = self._rett
            r = it.rect()
            self.scena.removeItem(it)
            self._rett = None
            mod = self._premuto[1] if self._premuto else e.modifiers()
            self._premuto = None
            self.rettangolo_scena.emit(r, mod)
            return
        if self._pan is not None:
            self._pan = None
            self._premuto = None
            if self._cursore is not None:
                self.setCursor(self._cursore)
                self._cursore = None
            return
        if self._premuto is not None and e.button() == Qt.LeftButton:
            pos, mod = self._premuto
            self._premuto = None
            self.clic_scena.emit(self.mapToScene(pos.toPoint()), mod)
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        self.tasto.emit(e.key())
        if e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            e.ignore()
            return
        super().keyPressEvent(e)
