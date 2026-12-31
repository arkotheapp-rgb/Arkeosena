"""Sonde chaque site de tools/sources_a_sonder.csv pour trouver un flux d'actualités.

Pour chaque site : lit la page, cherche un flux RSS/Atom déclaré, puis essaie les adresses
habituelles (WordPress, Drupal, Joomla, Hypothèses). Un flux n'est retenu que s'il contient
des articles. Résultat : tools/rapport_sondage.csv (une ligne par site).

Usage : python tools/sonder.py
"""
from __future__ import annotations

import csv
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

ICI = Path(__file__).resolve().parent
UA = "ArkeosenaBot/0.1 (veille d'actualites archeologiques officielles)"
ESSAIS = ["feed/", "/feed/", "/rss.xml", "/actualites/feed/", "/actualites/rss.xml",
          "/index.php?format=feed&type=rss", "/spip.php?page=backend", "/rss", "/fr/rss.xml"]


def lire(s: requests.Session, url: str):
    try:
        r = s.get(url, headers={"User-Agent": UA}, timeout=20)
        return r.status_code, r.headers.get("content-type", ""), r.content, r.url
    except Exception as exc:
        return None, "", str(exc).encode()[:200], url


def tester_flux(s, url):
    code, ctype, contenu, final = lire(s, url)
    if code != 200:
        return None
    f = feedparser.parse(contenu)
    if not f.entries or not (f.version or "xml" in ctype or "rss" in ctype):
        return None
    dates = []
    for e in f.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t:
            dates.append(datetime(*t[:6], tzinfo=timezone.utc))
    return {"flux": final, "articles": len(f.entries),
            "dernier": max(dates).date().isoformat() if dates else "",
            "titres": " | ".join(e.get("title", "")[:70] for e in f.entries[:3])}


def sonder(ligne: dict) -> dict:
    s = requests.Session()
    url = ligne["url"]
    res = dict(ligne, statut="", http="", cms="", flux="", articles="", dernier="", titres="", note="")
    candidats = [ligne["rss_connu"]] if ligne.get("rss_connu") else []
    code, ctype, contenu, final = lire(s, url)
    res["http"] = code or "erreur"
    if code == 200 and "html" in ctype:
        soup = BeautifulSoup(contenu, "html.parser")
        gen = soup.find("meta", attrs={"name": "generator"})
        html = contenu.decode("utf-8", "ignore")
        res["cms"] = (gen.get("content", "")[:40] if gen else "") or \
            ("WordPress" if "wp-content" in html else "Drupal" if "drupal" in html.lower() else "")
        for l in soup.find_all("link", attrs={"type": re.compile("rss|atom", re.I)}):
            if l.get("href"):
                candidats.append(urljoin(final, l["href"]))
        if "facebook.com" in html and not candidats:
            res["note"] = "lien Facebook présent"
    base = f"{urlparse(final).scheme}://{urlparse(final).netloc}"
    page = final if final.endswith("/") else final + "/"
    for e in ESSAIS:
        candidats.append(base + e if e.startswith("/") else page + e)
    vus = set()
    for c in candidats:
        if c in vus:
            continue
        vus.add(c)
        t = tester_flux(s, c)
        if t and "comments" not in t["flux"]:
            res.update(t)
            res["statut"] = "flux trouvé"
            return res
    res["statut"] = "site injoignable" if code != 200 else "pas de flux"
    return res


def main():
    lignes = list(csv.DictReader(open(ICI / "sources_a_sonder.csv", encoding="utf-8")))
    with ThreadPoolExecutor(12) as pool:
        resultats = list(pool.map(sonder, lignes))
    champs = list(resultats[0].keys())
    with open(ICI / "rapport_sondage.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, champs)
        w.writeheader()
        w.writerows(resultats)
    from collections import Counter
    print(Counter(r["statut"] for r in resultats), file=sys.stderr)


if __name__ == "__main__":
    main()
