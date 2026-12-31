"""Essai temporaire : services archéologiques suisses et grecs."""
import json,re,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
import veille
C=json.load(open(Path(__file__).with_name("candidats.json"),encoding="utf-8"))
M=re.compile(r"news|actu|aktu|press|medien|mitteil|comunic|communi|archeo|archäo|archaeo|fund|rss|feed|atom|facebook\.com|instagram\.com|αρχαιοτ|δελτ",re.I)
def un(x):
    nom,urls=x;out=[];l=veille.Lecteur()
    for u in urls:
        try:
            c=l.lire(u)
            try: its,flux=veille._items({"url":u,"usage":"actualites","id":"x","nom":"x"},l)
            except Exception as e: its,flux=[],str(e)[:80]
            out.append(f"## {nom} | {u} | {len(c)}o {len(its)} contenus, {sum(bool(i['date']) for i in its)} datés, flux={flux}")
            out+=[f"   - {i['date']} | {i['titre'][:90]} | {i['lien'][:150]}" for i in its[:130 if "schweiz.ch" in u or "feed" in u else 8]]
            v={}
            for a in BeautifulSoup(c,"html.parser").find_all(["a","link"],href=True):
                h=urljoin(u,a["href"]);t=a.get_text(" ",strip=True)[:50]
                if (M.search(h) or M.search(t)) and not re.search(r"\.(css|js|png|svg|ico|woff2?|pdf)",h) and len(h)<220: v.setdefault(h,t)
            out+=[f"   . {t} | {h}" for h,t in list(v.items())[:45]]
        except Exception as e: out.append(f"## {nom} | {u} ECHEC {type(e).__name__} {veille.message(e)} {str(e)[:120]}")
    return "\n".join(out)
if __name__=="__main__":
    with ThreadPoolExecutor(16) as p: Path(__file__).with_name("rapport_sondage.csv").write_text("\n".join(p.map(un,C.items())),encoding="utf-8")
