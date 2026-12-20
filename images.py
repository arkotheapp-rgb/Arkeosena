"""Propose des photos sous licence libre (Wikimedia Commons) pour illustrer un article.

Arkeosena ne reprend pas les photos des sources, protégées par le droit d'auteur, sauf accord
déclaré dans sources.yaml. Il cherche à la place des photos du site archéologique sous
Creative Commons ou dans le domaine public, que la personne qui valide choisit ou refuse.
"""
from __future__ import annotations

import html
import re
import sys

import requests

DETAIL = False
# Cartes, plans, blasons et logos : ce ne sont pas des photos du site.
PAS_PHOTO = re.compile(r"^File:\d{5}-|\b(carte|map|plan|blason|logo|coat of arms|locator|localisation)\b|\.(png|svg)$", re.I)
API = "https://commons.wikimedia.org/w/api.php"
UA = "ArkeosenaBot/0.1 (https://github.com/arkotheapp-rgb/Arkeosena)"
# Licences qui permettent la reprise avec crédit, y compris sur un site public.
LICENCES_OK = re.compile(r"^(CC BY(-SA)? [0-9.]+( [A-Za-z-]+)?|CC0|Public domain|PD.*|Domaine public|"
                         r"Licence Ouverte.*|Attribution.*)$", re.I)
LICENCES_NON = re.compile(r"\bNC\b|\bND\b|non commercial|no derivatives|fair use", re.I)


def sans_html(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def chercher(terme: str, nombre: int = 4, session: requests.Session | None = None) -> list[dict]:
    if not terme.strip():
        return []
    s = session or requests.Session()
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
              "gsrsearch": f"{terme} filetype:bitmap", "gsrlimit": 12, "prop": "imageinfo",
              "iiprop": "url|extmetadata|size", "iiurlwidth": 800}
    try:
        r = s.get(API, params=params, headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
        pages = (r.json().get("query") or {}).get("pages") or {}
    except (requests.RequestException, ValueError) as exc:
        print(f"Recherche d'images échouée pour « {terme} » : {exc}", file=sys.stderr)
        return []
    resultats = []
    for p in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        licence = sans_html((meta.get("LicenseShortName") or {}).get("value", ""))
        if DETAIL:
            print("  vu :", p.get("title"), "|", licence, "|", info.get("width"), file=sys.stderr)
        if not licence or LICENCES_NON.search(licence) or not LICENCES_OK.match(licence):
            continue
        if info.get("width", 0) < 500 or PAS_PHOTO.search(p.get("title", "")):
            continue
        auteur = sans_html((meta.get("Artist") or {}).get("value", "")) or "Auteur inconnu"
        resultats.append({
            "url": info.get("thumburl") or info.get("url"),
            "page": info.get("descriptionurl", ""),
            "titre": p.get("title", "").removeprefix("File:").rsplit(".", 1)[0],
            "description": sans_html((meta.get("ImageDescription") or {}).get("value", ""))[:200],
            "auteur": auteur[:120],
            "licence": licence,
            "licence_url": (meta.get("LicenseUrl") or {}).get("value", ""),
        })
        if len(resultats) >= nombre:
            break
    return resultats


def proposer(redaction: dict) -> list[dict]:
    """Photos candidates : d'abord le site précis, puis la commune."""
    vus, propositions = set(), []
    lieu = (redaction.get("lieu") or "").split(",")[0].strip()
    for terme in [redaction.get("recherche_image", ""), lieu]:
        for img in chercher(terme):
            if img["url"] not in vus:
                vus.add(img["url"])
                propositions.append(img)
        if len(propositions) >= 4:
            break
    return propositions[:6]


if __name__ == "__main__":
    DETAIL = True
    for i in proposer({"recherche_image": " ".join(sys.argv[1:])}):
        print(i["licence"], "|", i["auteur"], "|", i["url"])
