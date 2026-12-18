# Confronta il motore con le zone tracciate a mano (campioni/16a-10-2142-4_MISURATA.pdf). Uso: python test/confronto.py
import sys; from pathlib import Path
RAD=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(RAD))
from motore.motore import *
P=str(RAD/'campioni')+'/'
gt=json.load(open(RAD/'test'/'zone_papa.json'))
for f in['51-287-10.pdf','16a-10-2142-4.pdf']:
    pdf=pdfplumber.open(P+f)
    for i,p in enumerate(pdf.pages):
        s=scala(p); ppm=s*DPI/72; print('==',f,'pag',i+1,'scala 1:%.1f'%(72/.0254/s),'px/m %.3f'%ppm)
        im=scansione(P+f,i); R,mu=vani(im,ppm); ar=[r.sum()/ppm**2 for r in R]; print(len(R),'aree trovate')
        if f[:2]=='16' and i==0:
            H=float(p.height); k=DPI/72; tot=[0,0]
            for g in gt:
                m=np.zeros(im.shape,np.uint8); cv2.fillPoly(m,[np.array([(round(x*k),round((H-y)*k)) for x,y in g['pts']])],1)
                sel=[r for r in R if (r&m).sum()>.6*r.sum()]
                if not sel: print(g['txt'],'nessun vano'); continue
                u=np.clip(sum(x.astype(int) for x in sel),0,1).astype(np.uint8); q=int(.55*ppm)|1
                cl=cv2.morphologyEx(np.pad(u,40),cv2.MORPH_CLOSE,np.ones((q,q),np.uint8))[40:-40,40:-40]
                A=cl.sum()/ppm**2; iou=(cl&m).sum()/(cl|m).sum(); tot[0]+=g['area'];tot[1]+=A
                print(f"  {g['col']} papa {g['area']:8.2f}  auto {A:8.2f}  {100*(A/g['area']-1):+5.1f}%  sovrapposizione {iou:.2f}  vani {len(sel)}")
            print('totale',tot)
