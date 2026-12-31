"""Essai temporaire : copie de quelques pages publiques pour régler la lecture."""
import base64,gzip,json,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import veille
U=["https://www.bs.ch/medienmitteilungen","https://www.nw.ch/fsarchaeologienews","https://www.ow.ch/aktuellesinformationen","https://www.sz.ch/kanton/medien-und-datenschutz/medienmitteilungen.html/8756-8757-8803-10391","https://www.archaeologie.bl.ch/aktuell/fundstellen/","https://archaeologie.sh.ch","https://www4.ti.ch/dt/dstm/sst/ubc/temi/archeologia/archeologia/scavi/ultime-scoperte","https://www.efada.gr/Νέα/rss/417","https://efaathculture.gr/feed/","https://theheartofancientathens.gr/feed"]
def un(u):
    try: return u,base64.b64encode(gzip.compress(veille.Lecteur().lire(u))).decode()
    except Exception as e: return u,"ECHEC "+str(e)[:200]
with ThreadPoolExecutor(10) as p: Path(__file__).with_name("rapport_sondage.csv").write_text(json.dumps(dict(p.map(un,U))),encoding="utf-8")
