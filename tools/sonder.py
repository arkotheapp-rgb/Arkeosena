"""Essai temporaire : pages d'actualités des ministères."""
import json,re,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import requests
from bs4 import BeautifulSoup
import veille,collect
C=json.load(open(Path(__file__).with_name("candidats.json"),encoding="utf-8"))
MOTS=re.compile(r"news|actu|aktu|press|notic|novin|novos|vijest|vest|nyhet|nyhed|naujien|jaunum|uudis|lajm|xeber|xəbər|comunic|haber|новин|новост|вест|ახალი|სიახლ|νέα|ανακοιν|δελτ|rss|feed|atom|hirek|frett|media",re.I)
def un(x):
    pays,urls,maisons=x;out=[]
    l=veille.Lecteur()
    for u in urls:
        try:
            its,flux=veille._items({"url":u,"usage":"actualites","id":"x","nom":"x"},l)
            out.append(f"## {pays} | {u}\n   {len(its)} contenus, {sum(bool(i['date']) for i in its)} datés, flux={flux}\n"+"\n".join(f"   - {i['date']} | {i['titre'][:90]} | {i['lien'][:140]}" for i in its[:4]))
        except Exception as e: out.append(f"## {pays} | {u}\n   ECHEC {type(e).__name__} {veille.message(e)} {str(e)[:120]}")
    for u in maisons:
        try:
            r=l.session.get(u,timeout=25);s=BeautifulSoup(r.content,"html.parser");v={}
            for a in s.find_all(["a","link"],href=True):
                h=urljoin(r.url,a["href"]);t=a.get_text(" ",strip=True)[:50]
                if (MOTS.search(h) or MOTS.search(t)) and not re.search(r"\.(css|js|png|svg|ico|woff2?)",h) and len(h)<200: v.setdefault(h,t)
            out.append(f"@@ {pays} | {u} -> {r.status_code} {r.url} {len(r.content)}o\n"+"\n".join(f"   . {t} | {h}" for h,t in list(v.items())[:30]))
        except Exception as e: out.append(f"@@ {pays} | {u} ECHEC {type(e).__name__} {str(e)[:150]}")
    return "\n".join(out)
with ThreadPoolExecutor(16) as p: Path(__file__).with_name("rapport_sondage.csv").write_text("\n".join(p.map(un,C)),encoding="utf-8")
