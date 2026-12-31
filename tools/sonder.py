import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import sources,veille,collect
from datetime import date
t=[s for s in sources.toutes() if s["origine"]=="ajout"]
sources.toutes=lambda:t
det={}
o=veille.lire_source
def l(s,*a):
    r=o(s,*a);det[s["id"]]=r;return r
veille.lire_source=l
r=veille.collecter(collect.charger_regles(),set(),[],True)
out=[]
for s in t:
    x=det.get(s["id"])
    if not x: continue
    e=x["etat"];out.append(f"## {s['nom']} | {e.get('nb')} contenus, {sum(bool(i.get('date')) for _,_,i in x['examines'])} datés {e.get('erreur','')}")
    for g,ra,i in x["examines"]:
        if ra!="hors archéologie": out.append(f"  * [{g or '-'}:{ra}] {i.get('date')} {i['titre'][:110]} | {i['lien'][:110]}")
    for g,ra,i in x["examines"][:3]: out.append(f"   . {i.get('date')} {i['titre'][:80]}")
Path(__file__).with_name("rapport_sondage.csv").write_text("\n".join(out),encoding="utf-8")
# essai
