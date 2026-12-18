"""Crea 'Istruzioni AreaPlan.pdf' (una pagina A4) da risorse/istruzioni.html.

    python -m strumenti.istruzioni risorse

Il PDF si rigenera su Linux e si salva in risorse/: GitHub Actions lo copia accanto
all'eseguibile (in modalità offscreen su Windows i caratteri escono più grandi).
"""
import os
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent.parent


def crea(uscita: Path) -> tuple[Path, int, float]:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF
    from PySide6.QtGui import QGuiApplication, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
    app = QGuiApplication.instance() or QGuiApplication([])
    uscita.mkdir(parents=True, exist_ok=True)
    pdf = uscita / 'Istruzioni AreaPlan.pdf'
    w = QPdfWriter(str(pdf))
    w.setTitle('AreaPlan - istruzioni')
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                QMarginsF(15, 12, 15, 12), QPageLayout.Millimeter))
    w.setResolution(300)
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setHtml((QUI / 'risorse' / 'istruzioni.html').read_text(encoding='utf-8'))
    # impaginazione a 96 punti per pollice (come sullo schermo), poi ingrandita alla risoluzione
    # del PDF; se il testo non sta in una pagina (i caratteri cambiano fra Windows e Linux)
    # si rimpicciolisce un poco alla volta.
    r = w.pageLayout().paintRectPixels(w.resolution())
    for zoom in (1.0, 0.96, 0.92, 0.88, 0.84, 0.8, 0.76):
        f = w.resolution() / 96 * zoom
        doc.setPageSize(QSizeF(r.width() / f, r.height() / f))
        if doc.pageCount() == 1:
            break
    pagine = doc.pageCount()
    p = QPainter(w)
    p.scale(f, f)
    alto = doc.pageSize().height()
    for i in range(pagine):
        if i:
            w.newPage()
            p.translate(0, -alto)
        doc.drawContents(p, QRectF(0, i * alto, doc.pageSize().width(), alto))
    p.end()
    del app
    return pdf, pagine, zoom


if __name__ == '__main__':
    pdf, n, zoom = crea(Path(sys.argv[1] if len(sys.argv) > 1 else 'dist'))
    print(f'{pdf.name}: {n} pagina/e (testo al {zoom:.0%})')
    sys.exit(0 if n == 1 else 1)
