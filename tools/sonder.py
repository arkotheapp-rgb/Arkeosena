import sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import veille,pages
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor
T=[("https://www.bmwkms.gv.at/themen/aktuell.html?categories=Kunst-und-Kultur","themen/aktuell/"),("https://www.mk.gov.cz/novinky-a-media-cs-4","novinky-a-media-cs-4/"),("https://kultura.gov.mk/mk-MK/odnosi-so-javnost/novosti","novosti/"),("https://regierung.li/medienportal-page/16182/medienmitteilungen","medienportal-medium"),("https://mc.government.bg/вид-новина/новини/","новини/"),("https://www.regeringen.se/sveriges-regering/kulturdepartementet/","pressmeddelanden/2026"),("https://cultura.gov.it/comunicato/29247",None),("https://portugal.gov.pt/pt/gc25/area-de-governo/cultura-juventude-e-desporto/noticias","noticias/"),("https://www.bak.admin.ch/fr/actualites-liste",None)]
def f(x):
    u,m=x
    try:
        c=veille.Lecteur().lire(u)
    except Exception as e: return f"### {u} {e}"
    b=BeautifulSoup(c,"html.parser");k=pages._corps(BeautifulSoup(c,"html.parser"))
    if not m: return f"### {u} {len(c)}\n"+str({k2:v for k2,v in pages.detail(c).items() if k2!='texte'})+"\n"+re.sub(r"\s+"," ",k.get_text(" "))[:900]+"\nMETA "+" ".join(str(z)[:150] for z in b.find_all("meta")[:25])
    n=lambda t:sum(m in (a.get("href") or "") for a in t.find_all("a"))
    o=f"### {u} brut={n(b)} corps={n(k)}\n"
    a=next((a for a in b.find_all("a",href=True) if m in a["href"] and not a["href"].rstrip("/").endswith(m.rstrip("/"))),None)
    if a:
        o+="ANCETRES "+" < ".join(f"{p.name}.{'.'.join(p.get('class') or [])}#{p.get('id') or ''}" for p in a.parents if p.name)[:900]+"\n"
        p=a
        for _ in range(4): p=p.parent if p.parent else p
        o+=re.sub(r"\s+"," ",str(p))[:1800]
    return o
with ThreadPoolExecutor(9) as p: Path(__file__).with_name("rapport_sondage.csv").write_text("\n".join(p.map(f,T)),encoding="utf-8")
