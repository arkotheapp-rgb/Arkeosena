"""Sonde une liste de sources étrangères : accès, flux RSS, fraîcheur, vocabulaire archéologique.

Entrée : CSV avec les colonnes pays, famille, nom, langue, url. Sortie : la même liste avec les mesures.
Usage : python tools/sonder_monde.py tools/monde/sources.csv tools/monde/rapport.csv
"""
from __future__ import annotations

import csv
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from time import monotonic
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sonder import ESSAIS, lire, tester_flux  # noqa: E402

ARCHEO = re.compile(
    r"archaeolog|archeolog|archéolog|archäolog|arqueol[oó]g|arkeolog|excavat|fouille|ausgrabung|scav[oi]\b|"
    r"excavaci|escava|xacement|yacimient|jaciment|ekskavasi|antiquit|آثار|أثري|تنقيب|遺跡|発掘|考古|埋蔵文化財", re.I)
NEWS = re.compile(
    r"news|actualit|noticia|notizie|comunicat|aktuell|presse|press|media|berita|أخبار|اخبار|お知らせ|報道|ニュース|新着",
    re.I)


MOIS = {m: i for i, l in enumerate((
    "january janvier gennaio enero janeiro januar gener xaneiro",
    "february février febbraio febrero fevereiro februar febrer febreiro",
    "march mars marzo março märz març", "april avril aprile abril", "may mai maggio mayo maio maig",
    "june juin giugno junio junho juni juny xuño", "july juillet luglio julio julho juli juliol xullo",
    "august août agosto agost", "september septembre settembre septiembre setembro setembre",
    "october octobre ottobre octubre outubro oktober", "november novembre noviembre novembro",
    "december décembre dicembre diciembre dezembro dezember desembre decembro"), 1)
    for m in l.split()}
DATE = re.compile(r"\b(20\d\d)[-/](\d\d)[-/](\d\d)|\b(\d{1,2})[./-](\d{1,2})[./-](20\d\d)\b|"
                  r"\b(\d{1,2})[.º°]?\s+(?:de\s+|d['’]\s*)?([a-zà-ÿ]{3,10})\.?,?\s+(?:de\s+|del\s+)?(20\d\d)\b", re.I)


def variantes(url: str) -> list[str]:
    """Autres adresses plausibles d'un même site : sans ou avec « www. », ancien domaine de la culture italienne."""
    sans = re.sub(r"^(https?://)www\.", r"\1", url)
    avec = re.sub(r"^(https?://)", r"\1www.", sans)
    autres = [sans, avec, sans.replace(".beniculturali.it", ".cultura.gov.it"), sans.replace("https://", "http://")]
    return [u for u in dict.fromkeys(autres) if u != url]


def date_recente(soup) -> str:
    """Date passée la plus récente affichée sur la page (ISO), ou vide."""
    texte = soup.get_text(" ") + " " + " ".join(t["datetime"] for t in soup.find_all("time", datetime=True))
    trouvees = []
    for m in DATE.finditer(texte):
        a, mo, j, j2, mo2, a2, j3, nom, a3 = m.groups()
        mois = mo or mo2 or MOIS.get((nom or "").lower())
        try:
            trouvees.append(date(int(a or a2 or a3), int(mois or 0), int(j or j2 or j3)))
        except ValueError:
            pass
    passees = [d for d in trouvees if d <= date.today()]
    return max(passees).isoformat() if passees else ""


DUREE_MAX = 90  # secondes par site : un site très lent ne doit pas bloquer tout le sondage


def sonder(l: dict) -> dict:
    debut = monotonic()
    s = requests.Session()
    r = dict(l, http="", url_finale="", flux="", articles_flux="", dernier="", mots_archeo="", pages_actualites="",
             titres="", date_page="", titre_page="", erreur="")
    code, ctype, contenu, final = lire(s, l["url"])
    if not code:  # beaucoup de sites publics ont perdu leur « www. » ou changé de domaine
        for autre in variantes(l["url"]):
            essai = lire(s, autre)
            if essai[0] == 200:
                code, ctype, contenu, final = essai
                break
    r.update(http=code or "injoignable", url_finale=final if code else "")
    if not code:
        r["erreur"] = contenu.decode("utf-8", "ignore")[:200]
        return r
    if code != 200:
        return r
    candidats = []
    if "html" in ctype:
        soup = BeautifulSoup(contenu, "html.parser")
        r["titre_page"] = soup.title.get_text(" ", strip=True)[:120] if soup.title else ""
        r["mots_archeo"] = len(ARCHEO.findall(soup.get_text(" ")))
        candidats = [urljoin(final, x["href"]) for x in soup.find_all("link", type=re.compile("rss|atom", re.I))
                     if x.get("href")]
        vus = []
        for a in soup.find_all("a", href=True):
            if NEWS.search(a.get_text(" ") + " " + a["href"]):
                u = urljoin(final, a["href"])
                if urlparse(u).scheme in ("http", "https") and u not in vus:
                    vus.append(u)
        r["pages_actualites"] = " ".join(vus[:4])
        dates = [date_recente(soup)]
        for u in vus[:3]:
            c2, t2, x2, _ = lire(s, u)
            if c2 == 200 and "html" in t2:
                dates.append(date_recente(BeautifulSoup(x2, "html.parser")))
        r["date_page"] = max(dates)
    base = "{0.scheme}://{0.netloc}".format(urlparse(final))
    candidats += [base + e if e.startswith("/") else final.split("?")[0].rstrip("/") + "/" + e
                  for e in ESSAIS + ["/es/rss.xml", "/ca/rss.xml", "/gl/rss.xml", "/es/feed/", "/ca/feed/"]]
    for c in dict.fromkeys(candidats):
        if monotonic() - debut > DUREE_MAX:
            r["erreur"] = "site lent, recherche du flux interrompue"
            break
        t = None if "comments" in c else tester_flux(s, c)
        if t:
            r.update(flux=t["flux"], articles_flux=t["articles"], dernier=t["dernier"], titres=t["titres"])
            break
    return r


def main():
    entree, sortie = sys.argv[1:3]
    with open(entree, encoding="utf-8") as f:
        lignes = list(csv.DictReader(f))
    with ThreadPoolExecutor(48) as pool:
        res = list(pool.map(sonder, lignes))
    with open(sortie, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(res[0]))
        w.writeheader()
        w.writerows(res)
    print(f"{len(res)} sources : {sum(x['http'] == 200 for x in res)} accessibles, "
          f"{sum(bool(x['flux']) for x in res)} avec flux")


if __name__ == "__main__":
    main()
