"""Geometria delle zone: un anello = lista di punti (x, y) in punti PDF.

Una zona è sempre un solo anello chiuso (come le annotazioni Polygon del PDF).
Se una zona ha un buco (es. un vano interno di altro colore) il buco è collegato
al bordo da un taglio di larghezza zero ("buco a serratura"): l'area è corretta
e il PDF resta un normale poligono.
"""
from __future__ import annotations

import math

import numpy as np
import cv2
import shapely
from shapely.geometry import Polygon, MultiPolygon, LineString, Point, GeometryCollection
from shapely.ops import nearest_points, split, polylabel, unary_union

MITRE = 2  # shapely join_style mitre


# ------------------------------------------------------------------ base
def area_anello(anello) -> float:
    """Area in punti² (formula di Gauss, gestisce anelli a serratura)."""
    if len(anello) < 3:
        return 0.0
    a = np.asarray(anello, float)
    x, y = a[:, 0], a[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


def area_m2(anello, pt_per_m: float) -> float:
    if not pt_per_m:
        return 0.0
    g = a_geometria(anello)
    return g.area / pt_per_m ** 2


def a_geometria(anello):
    """Anello -> geometria shapely valida (poligono con buchi o multipoligono)."""
    if len(anello) < 3:
        return Polygon()
    p = Polygon(anello)
    if not p.is_valid:
        p = shapely.make_valid(p)
        if isinstance(p, GeometryCollection):
            p = unary_union([g for g in p.geoms if g.area > 0])
    return p


def _parti(g):
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if isinstance(g, (MultiPolygon, GeometryCollection)):
        out = []
        for x in g.geoms:
            out += _parti(x)
        return out
    return []


def _inserisci(coords, pt):
    """Inserisce pt sull'anello aperto coords nel lato più vicino; ne restituisce l'indice."""
    best, bi = None, 0
    n = len(coords)
    for i in range(n):
        a, b = coords[i], coords[(i + 1) % n]
        d = LineString([a, b]).distance(Point(pt)) if a != b else math.dist(a, pt)
        if best is None or d < best:
            best, bi = d, i
    if math.dist(coords[bi], pt) < 1e-9:
        return coords, bi
    if math.dist(coords[(bi + 1) % n], pt) < 1e-9:
        return coords, (bi + 1) % n
    coords = coords[:bi + 1] + [pt] + coords[bi + 1:]
    return coords, bi + 1


def a_anelli(g, semplifica=0.0):
    """Geometria shapely -> lista di anelli (uno per parte), buchi a serratura."""
    out = []
    for p in _parti(g):
        if p.area <= 0:
            continue
        p = shapely.geometry.polygon.orient(p, 1.0)
        if semplifica:
            p = p.simplify(semplifica, preserve_topology=True)
        ext = [tuple(c) for c in p.exterior.coords[:-1]]
        for h in sorted(p.interiors, key=lambda r: -Polygon(r).area):
            hole = [tuple(c) for c in h.coords[:-1]]
            pe, ph = nearest_points(Polygon(ext).exterior, LineString(hole + hole[:1]))
            ext, ie = _inserisci(ext, (pe.x, pe.y))
            hole, ih = _inserisci(hole, (ph.x, ph.y))
            giro = hole[ih:] + hole[:ih] + [hole[ih]]
            ext = ext[:ie + 1] + giro + ext[ie:]
        out.append([(float(x), float(y)) for x, y in ext])
    return out


def punto_etichetta(anello):
    g = a_geometria(anello)
    parti = _parti(g)
    if not parti:
        a = np.asarray(anello, float)
        return tuple(a.mean(0)) if len(a) else (0.0, 0.0)
    p = max(parti, key=lambda q: q.area)
    try:
        c = polylabel(p, tolerance=max(0.5, math.sqrt(p.area) / 50))
    except Exception:
        c = p.representative_point()
    # il baricentro è più naturale, se è ben dentro la zona
    b = p.centroid
    if p.contains(b) and p.exterior.distance(b) >= 0.6 * p.exterior.distance(c):
        return (b.x, b.y)
    return (c.x, c.y)


def contiene(anello, x, y) -> bool:
    return a_geometria(anello).covers(Point(x, y))


def distanza(anello, x, y) -> float:
    return a_geometria(anello).boundary.distance(Point(x, y))


# ------------------------------------------------------- da maschera
def maschera_a_anelli(maschera, ox, oy, k, semplifica_px=0.7):
    """Maschera binaria (pixel a k px/punto, origine ox,oy in pixel) -> anelli in punti.
    Il contorno segue il bordo esterno dei pixel, così l'area coincide col conteggio pixel."""
    m = np.pad(maschera.astype(np.uint8), 1)
    cs, hi = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hi is None:
        return []
    hi = hi[0]
    polys = []
    for i, c in enumerate(cs):
        if hi[i][3] >= 0 or len(c) < 3:
            continue
        ext = c[:, 0, :].astype(float)
        holes = []
        j = hi[i][2]
        while j >= 0:
            if len(cs[j]) >= 3:
                holes.append(cs[j][:, 0, :].astype(float))
            j = hi[j][0]
        p = Polygon(ext, holes) if len(ext) >= 3 else None
        if p is None:
            continue
        p = p.buffer(0) if not p.is_valid else p
        # i contorni passano dai centri dei pixel (pixel i -> centro i+0.5 dopo la
        # traslazione sotto): allarga di mezzo pixel
        p = p.buffer(0.5, join_style=MITRE, mitre_limit=2)
        polys.append(p)
    g = unary_union(polys) if polys else Polygon()
    g = shapely.affinity.affine_transform(g, [1 / k, 0, 0, 1 / k, (ox - 0.5) / k, (oy - 0.5) / k])
    return a_anelli(g, semplifica=semplifica_px / k)


def anello_a_maschera(anello, shape, k):
    m = np.zeros(shape, np.uint8)
    if len(anello) >= 3:
        pts = np.round(np.asarray(anello) * k).astype(np.int32)
        cv2.fillPoly(m, [pts], 1)
    return m


# --------------------------------------------------------- operazioni
def unisci(anelli, pt_per_m, larghezza_m=0.55):
    """Unisce zone vicine comprendendo i muri interni (chiusura morfologica vettoriale:
    allarga di metà muro, unisce, restringe). Restituisce gli anelli risultanti:
    uno solo se le zone erano tutte vicine."""
    d = larghezza_m * pt_per_m / 2
    gs = [a_geometria(a) for a in anelli if len(a) >= 3]
    if not gs:
        return []
    u = unary_union([g.buffer(d, join_style=MITRE, mitre_limit=3) for g in gs])
    u = u.buffer(-d, join_style=MITRE, mitre_limit=3)
    u = unary_union([u] + gs)        # non perdere mai superficie delle zone originali
    return a_anelli(u, semplifica=0.15)


def unisci_tutto(anelli, pt_per_m, larghezze=(0.55, 0.8, 1.1)):
    """Prova larghezze di muro crescenti finché le zone diventano una sola."""
    ris = []
    for w in larghezze:
        ris = unisci(anelli, pt_per_m, w)
        if len(ris) <= 1:
            return ris, w
    return ris, larghezze[-1]


def dividi(anello, linea):
    """Divide la zona lungo una spezzata (lista di punti). Restituisce gli anelli."""
    if len(linea) < 2:
        return [anello]
    g = a_geometria(anello)
    pts = [tuple(p) for p in linea]
    # prolunga gli estremi perché la linea attraversi del tutto il bordo
    minx, miny, maxx, maxy = g.bounds
    ext = math.hypot(maxx - minx, maxy - miny) * 0.02 + 1

    def prolunga(a, b):
        dx, dy = a[0] - b[0], a[1] - b[1]
        n = math.hypot(dx, dy) or 1
        return (a[0] + dx / n * ext, a[1] + dy / n * ext)
    pts[0] = prolunga(pts[0], pts[1])
    pts[-1] = prolunga(pts[-1], pts[-2])
    parti = []
    for p in _parti(g):
        try:
            r = split(p, LineString(pts))
            parti += _parti(r)
        except Exception:
            parti.append(p)
    if len(parti) <= 1:
        return [anello]
    out = []
    for p in parti:
        out += a_anelli(p)
    return out


def sottrai(anello, altri):
    g = a_geometria(anello)
    for a in altri:
        g = g.difference(a_geometria(a))
    return a_anelli(g)


def area_sovrapposta(anelli) -> float:
    """Area (punti²) coperta da più di una zona: con zone che si sovrappongono la stessa
    superficie verrebbe contata due volte nei totali."""
    gs = [a_geometria(a) for a in anelli if len(a) >= 3]
    gs = [g for g in gs if not g.is_empty]
    if len(gs) < 2:
        return 0.0
    tot = 0.0
    a, b = shapely.STRtree(gs).query(gs, predicate='intersects')
    for i, j in zip(a, b):
        if i < j:
            tot += gs[i].intersection(gs[j]).area
    return tot


def area_coperta(anello, altri) -> float:
    """Area (punti²) di `anello` già coperta dagli anelli `altri`."""
    altri = [a for a in altri if len(a) >= 3]
    if not altri or len(anello) < 3:
        return 0.0
    return a_geometria(anello).intersection(unary_union([a_geometria(a) for a in altri])).area


def togli_coperto(anello, altri, area_minima=0.0, spessore_minimo=0.0):
    """Parti di `anello` non coperte dagli anelli `altri`. Si scartano i frammenti più piccoli
    di area_minima (punti²) e le strisce più sottili di spessore_minimo (punti): sono i resti
    dei bordi quasi coincidenti, non superfici vere."""
    g = a_geometria(anello)
    if altri:
        g = g.difference(unary_union([a_geometria(a) for a in altri]))
    out = []
    for a in a_anelli(g):
        ga = a_geometria(a)
        if ga.area < area_minima:
            continue
        if spessore_minimo > 0 and ga.buffer(-spessore_minimo / 2, join_style='mitre').is_empty:
            continue
        out.append(a)
    return out


def sovrapposizione(a, b) -> float:
    """Frazione di a coperta da b."""
    ga, gb = a_geometria(a), a_geometria(b)
    return ga.intersection(gb).area / ga.area if ga.area else 0.0


def iou(a, b) -> float:
    ga, gb = a_geometria(a), a_geometria(b)
    u = ga.union(gb).area
    return ga.intersection(gb).area / u if u else 0.0
