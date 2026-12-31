"""Sonde une liste de sources étrangères : accès, flux RSS, fraîcheur, vocabulaire archéologique.

Entrée : CSV avec les colonnes pays, famille, nom, langue, url. Sortie : la même liste avec les mesures.
Usage : python tools/sonder_monde.py tools/monde/sources.csv tools/monde/rapport.csv
"""
from __future__ import annotations

import csv
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sonder import ESSAIS, lire, tester_flux  # noqa: E402

ARCHEO = re.compile(
    r"archaeolog|archeolog|archéolog|archäolog|arqueol[oó]g|arkeolog|excavat|fouille|ausgrabung|scav[oi]\b|"
    r"excavaci|escava|ekskavasi|antiquit|آثار|أثري|تنقيب|遺跡|発掘|考古|埋蔵文化財", re.I)
NEWS = re.compile(
    r"news|actualit|noticia|notizie|comunicat|aktuell|presse|press|media|berita|أخبار|اخبار|お知らせ|報道|ニュース|新着",
    re.I)


def sonder(l: dict) -> dict:
    s = requests.Session()
    r = dict(l, http="", url_finale="", flux="", articles_flux="", dernier="", mots_archeo="", pages_actualites="",
             titres="", erreur="")
    code, ctype, contenu, final = lire(s, l["url"])
    r.update(http=code or "injoignable", url_finale=final if code else "")
    if not code:
        r["erreur"] = contenu.decode("utf-8", "ignore")[:120]
        return r
    if code != 200:
        return r
    candidats = []
    if "html" in ctype:
        soup = BeautifulSoup(contenu, "html.parser")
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
    base = "{0.scheme}://{0.netloc}".format(urlparse(final))
    candidats += [base + e if e.startswith("/") else final.split("?")[0].rstrip("/") + "/" + e for e in ESSAIS]
    for c in dict.fromkeys(candidats):
        t = None if "comments" in c else tester_flux(s, c)
        if t:
            r.update(flux=t["flux"], articles_flux=t["articles"], dernier=t["dernier"], titres=t["titres"])
            break
    return r


def main():
    entree, sortie = sys.argv[1:3]
    with open(entree, encoding="utf-8") as f:
        lignes = list(csv.DictReader(f))
    with ThreadPoolExecutor(24) as pool:
        res = list(pool.map(sonder, lignes))
    with open(sortie, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(res[0]))
        w.writeheader()
        w.writerows(res)
    print(f"{len(res)} sources : {sum(x['http'] == 200 for x in res)} accessibles, "
          f"{sum(bool(x['flux']) for x in res)} avec flux")


if __name__ == "__main__":
    main()
