import pdfplumber, pypdfium2 as pdfium, numpy as np, cv2, math, json, sys
DPI=200
def scala(page):
    """punti PDF per metro: distanza fra le due tacche oblique della quota '10 metri' (testo + linee vettoriali del PDF)"""
    txt=''.join(c['text'] for c in page.chars)
    if '10 metri' not in txt: return None
    ob=[l for l in page.lines if abs(l['x1']-l['x0'])>2 and abs(l['bottom']-l['top'])>2 and abs(l['x1']-l['x0'])<12]
    best=None
    for i,a in enumerate(ob):
        for b in ob[i+1:]:
            ca=((a['x0']+a['x1'])/2,(a['top']+a['bottom'])/2); cb=((b['x0']+b['x1'])/2,(b['top']+b['bottom'])/2)
            if min(abs(ca[0]-cb[0]),abs(ca[1]-cb[1]))<1: best=math.dist(ca,cb)
    return best/10 if best else None
def scansione(path,i):
    """solo la scansione, senza timbri/linee aggiunte dal catasto, riportata alle coordinate pagina a 200 dpi"""
    import pypdfium2.raw as r
    pg=pdfium.PdfDocument(path)[i]; W,H=pg.get_size()
    im=next(o for o in pg.get_objects() if o.type==r.FPDF_PAGEOBJ_IMAGE)
    a=np.array(im.get_bitmap().to_pil().convert('L')); x0,y0,x1,y1=im.get_pos() if hasattr(im,'get_pos') else im.get_bounds()
    k=DPI/72; out=np.full((round(H*k),round(W*k)),255,np.uint8)
    a=cv2.resize(a,(round((x1-x0)*k),round((y1-y0)*k)),interpolation=cv2.INTER_NEAREST) if abs(a.shape[1]-(x1-x0)*k)>1.5 else a
    ox,oy=round(x0*k),round((H-y1)*k); sx,sy=max(0,-ox),max(0,-oy); ox,oy=max(0,ox),max(0,oy)
    h=min(out.shape[0]-oy,a.shape[0]-sy); w=min(out.shape[1]-ox,a.shape[1]-sx); out[oy:oy+h,ox:ox+w]=a[sy:sy+h,sx:sx+w]
    return out
def vani(ink,ppm,min_m2=1.0,min_largh=.55):
    ink=(ink<128).astype(np.uint8)
    n,l,st,_=cv2.connectedComponentsWithStats(ink,connectivity=8); testo=np.zeros_like(ink)
    for i in range(1,n):
        x,y,w,h,a=st[i]
        if max(w,h)<=46 and min(w,h)>=3: testo[l==i]=1   # lettere, numeri, pilastri isolati
    muri=ink&(1-testo); n,l,st,c=cv2.connectedComponentsWithStats(1-muri,connectivity=4); H,W=ink.shape; R=[]
    for i in range(1,n):
        x,y,w,h,a=st[i]
        if x==0 or y==0 or x+w>=W or y+h>=H or a/ppm**2<min_m2: continue
        m=np.pad((l[y:y+h,x:x+w]==i).astype(np.uint8),1); d=cv2.distanceTransform(m,cv2.DIST_L2,5)
        if 2*d.max()/ppm<min_largh: continue              # intercapedine di un muro
        cs,hi=cv2.findContours(m,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_NONE)
        for c_,q in zip(cs,hi[0]):
            if q[3]>=0 and cv2.contourArea(c_)/ppm**2<3: cv2.drawContours(m,[c_],-1,1,-1) # riempi pilastri
        full=np.zeros((H,W),np.uint8); full[y:y+h,x:x+w]=m[1:-1,1:-1]; R.append(full)
    return R,muri
