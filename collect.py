"""Collecteur : lit les sources officielles et prépare des fiches « à valider ».

Usage :
    python collect.py                       # collecte réelle (réseau)
    python collect.py --fixtures tests/fixtures   # lit <id>.xml / <id>.html en local
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import feedparser
import requests
import yaml
from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "articles.json"
UA = "ActuArcheoBot/0.1 (collecte d'actualites officielles)"

MOTS_ARCHEO = [
    "archéolog", "archeolog", "fouille", "vestige", "nécropole", "necropole",
    "sépulture", "sepulture", "préhistoire", "prehistoire", "néolithique",
    "paléolithique", "âge du bronze", "âge du fer", "gallo-romain", "antique",
    "antiquité", "médiéval", "mérovingien", "carolingien", "oppidum", "épave",
    "archaeolog", "excavation", "ancient", "neolithic", "palaeolithic",
    "paleolithic", "bronze age", "iron age", "roman", "burial", "ancient dna",
]

# Titres jamais retenus, quelle que soit la source (vie interne des organismes).
EXCLURE_TITRES = re.compile(
    r"recrute|recrutement|offre d.emploi|offre de stage|fiche de poste|soutenance|^formations?\b|"
    r"fermeture|v(?:œ|oe)ux|appel à candidatures|appel d.offres|marché public", re.I)

# Pour les flux généraux (mairies, départements) : il faut un mot sans ambiguïté.
MOTS_STRICTS = ["archéolog", "archeolog", "fouille", "paléolithique", "néolithique", "nécropole"]

PERIODES = [
    ("Préhistoire", ["préhistoir", "paléolithique", "néolithique", "mésolithique",
                     "neolithic", "paleolithic", "palaeolithic", "neandert", "néandert"]),
    ("Protohistoire", ["âge du bronze", "âge du fer", "gaulois", "celte", "bronze age", "iron age"]),
    ("Antiquité", ["antiquité", "antique", "gallo-romain", "romain", "grec", "égypt",
                   "roman", "greek", "egypt"]),
    ("Moyen Âge", ["moyen âge", "médiéval", "mérovingien", "carolingien", "medieval", "viking"]),
    ("Époque moderne et contemporaine", ["xviie", "xviiie", "moderne", "contemporain",
                                         "grande guerre", "1914"]),
]

PAYS_EUROPE = [
    "allemagne", "espagne", "italie", "royaume-uni", "angleterre", "écosse", "irlande",
    "belgique", "suisse", "étrusque", "rome", "pompéi", "portugal", "grèce", "pays-bas", "danemark", "suède",
    "norvège", "pologne", "autriche", "croatie", "roumanie", "bulgarie", "europe",
    "germany", "spain", "italy", "britain", "england", "scotland", "ireland",
    "greece", "denmark", "sweden", "norway", "poland", "european",
]
PAYS_MONDE = [
    "arabie", "égypte", "egypte", "soudan", "irak", "iran", "syrie", "jordanie", "liban",
    "turquie", "israël", "afrique", "maroc", "tunisie", "algérie", "libye", "éthiopie",
    "kenya", "chine", "japon", "inde ", "l'inde", "mongolie", "sibérie", "indonésie", "australie",
    "pérou", "mexique", "maya", "amazonie", "amérique", "egypt", "africa",
    "china", "india", "peru", "mexico", "america", "arabia", "asia", "asie",
]
MOTS_FRANCE = ["france", "français", "inrap", "drac", "bretagne", "normandie",
               "occitanie", "provence", "alsace", "île-de-france", "paris", "lyon"]


def texte_propre(s: str | None, limite: int = 400) -> str:
    if not s:
        return ""
    s = BeautifulSoup(s, "html.parser").get_text(" ")
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    if len(s) > limite:
        s = s[:limite].rsplit(" ", 1)[0] + "…"
    return s


def texte_long(s: str | None, limite: int = 3000) -> str:
    """Texte de l'article en paragraphes (pour la relecture), sans balises."""
    if not s:
        return ""
    soup = BeautifulSoup(s, "html.parser")
    for br in soup.find_all(["br", "p", "div", "li", "h2", "h3", "h4"]):
        br.insert_after("\n\n")
    t = html.unescape(soup.get_text())
    paras = [re.sub(r"\s+", " ", p).strip() for p in t.split("\n\n")]
    t = "\n\n".join(p for p in paras if p)
    if len(t) > limite:
        t = t[:limite].rsplit(" ", 1)[0] + " […]"
    return t


def premiere_image(s: str | None) -> str:
    if not s:
        return ""
    img = BeautifulSoup(s, "html.parser").find("img")
    return img.get("src", "") if img else ""


def contient(t: str, mots: list[str]) -> bool:
    """Vrai si un des mots apparaît en début de mot (« inde » ne trouve pas « indépendant »… sauf en préfixe)."""
    return any(re.search(r"(?<![\w])" + re.escape(m), t) for m in mots)


def est_archeo(texte: str) -> bool:
    t = texte.lower()
    return contient(t, MOTS_ARCHEO)


def detecter_periode(texte: str) -> str:
    t = texte.lower()
    for nom, mots in PERIODES:
        if contient(t, mots):
            return nom
    return ""


def detecter_zone(texte: str, defaut: str) -> str:
    t = texte.lower().replace("seine-nord europe", "")  # nom d'un canal français
    if contient(t, PAYS_MONDE) and not contient(t, MOTS_FRANCE):
        return "Monde"
    if defaut == "France" and not contient(t, MOTS_FRANCE):
        # Une source française peut parler d'un chantier à l'étranger.
        if contient(t, PAYS_EUROPE):
            return "Europe"
    if defaut == "Monde" and contient(t, PAYS_EUROPE):
        return "Europe"
    if defaut != "France" and contient(t, MOTS_FRANCE[:2]):
        return "France"
    return defaut


def recent(date: str, jours: int) -> bool:
    """Une fiche sans date est gardée ; sinon elle doit dater de moins de `jours` jours."""
    if not date:
        return True
    try:
        d = datetime.fromisoformat(date.replace("Z", "+00:00"))
    except ValueError:
        return True
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d >= datetime.now(timezone.utc) - timedelta(days=jours)


def identifiant(lien: str) -> str:
    return hashlib.sha1(lien.strip().encode()).hexdigest()[:12]


def lire(source: dict, fixtures: Path | None) -> bytes:
    if fixtures:
        ext = "xml" if source["type"] == "rss" else "html"
        return (fixtures / f"{source['id']}.{ext}").read_bytes()
    # Une session garde les cookies : certains hébergeurs en posent un avant de servir la page.
    r = requests.Session().get(source["url"], headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    return r.content


def lien_propre(lien: str) -> str:
    """Certains flux (Drupal mal réglé) mettent une balise <a href="…"> dans le lien : on en extrait l'adresse."""
    from urllib.parse import unquote
    brut = unquote(lien or "")
    m = re.search(r'href="([^"]+)"', brut)
    return m.group(1) if m else (lien or "")


def sans_emoji(t: str) -> str:
    """Retire emojis et mots-dièse, fréquents dans les publications Facebook."""
    t = re.sub(r"#\w+", " ", t)
    t = "".join(c for c in t if unicodedata.category(c) not in ("So", "Sk", "Cf", "Cs", "Co", "Cn")
                and c not in "\ufe0f\u20e3")
    return re.sub(r"\s+", " ", t).strip()


def adapter_facebook(source: dict, it: dict) -> dict | None:
    """Met au propre une publication Facebook ; None si elle n'a pas de texte (vidéo ou photo seule)."""
    titre = re.sub(r"^(?:\[[^\]]*\]\s*)+", "", sans_emoji(it["titre"])).strip()
    if len(re.findall(r"\w", titre)) < 15:
        return None
    # Si la publication renvoie vers une page du site de l'organisme, la rédaction lira cette page.
    officiel = ""
    if source.get("site"):
        m = re.search(r"https?://(?:www\.)?" + re.escape(source["site"]) + r"/[^\s<>\"…]{3,}", it["contenu"])
        officiel = m.group(0).rstrip(".,;:!?)") if m else ""
    return {**it, "titre": titre, "chapo": sans_emoji(it["chapo"]),
            "lien": it["lien"].replace("://m.facebook.com/", "://www.facebook.com/"),
            "image": "",  # les adresses d'images de Facebook expirent, et ses photos sont protégées
            "lien_officiel": officiel}


def depuis_rss(source: dict, contenu: bytes) -> list[dict]:
    flux = feedparser.parse(contenu)
    sortie = []
    for e in flux.entries:
        date = ""
        for cle in ("published_parsed", "updated_parsed"):
            if e.get(cle):
                date = datetime(*e[cle][:6], tzinfo=timezone.utc).isoformat()
                break
        image = ""
        for m in e.get("media_content", []) + e.get("media_thumbnail", []):
            if m.get("url"):
                image = m["url"]
                break
        for enc in e.get("enclosures", []):
            if not image and enc.get("type", "").startswith("image"):
                image = enc.get("href", "")
        corps = (e.get("content") or [{}])[0].get("value") or e.get("summary") or e.get("description")
        sortie.append({
            "titre": texte_propre(e.get("title"), 200),
            "chapo": texte_propre(e.get("summary") or e.get("description")),
            "lien": lien_propre(e.get("link", "")),
            "date": date,
            "image": image or premiere_image(corps),
            "contenu": texte_long(corps),
        })
    if source.get("facebook"):
        sortie = [f for f in (adapter_facebook(source, it) for it in sortie) if f]
    return sortie


MOIS = {m: i for i, m in enumerate(["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
                                     "août", "septembre", "octobre", "novembre", "décembre"], 1)}


def date_texte(s: str) -> str:
    """« Publié le 1 décembre 2026 » ou « 2026-12-01 » -> date ISO, sinon chaîne vide."""
    s = s.strip()
    m = re.search(r"(\d{1,2})(?:er)?\s+([a-zéû]+)\s+(\d{4})", s.lower())
    if m and m.group(2) in MOIS:
        return f"{m.group(3)}-{MOIS[m.group(2)]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"\d{4}-\d{2}-\d{2}", s)
    return m.group(0) if m else ""


def depuis_html(source: dict, contenu: bytes) -> list[dict]:
    sel = source.get("selecteurs", {})
    soup = BeautifulSoup(contenu, "html.parser")
    sortie = []
    for bloc in soup.select(sel.get("article", "article")):
        titre = bloc.select_one(sel.get("titre", "h2, h3"))
        lien = bloc.select_one(sel.get("lien", "a"))
        if not titre or not lien or not lien.get("href"):
            continue
        date_el = bloc.select_one(sel.get("date", "time"))
        date = date_texte(date_el.get("datetime") or date_el.get_text(" ")) if date_el else ""
        if source.get("exiger_date") and not date:
            continue  # carte sans date : page de fond, pas une actualité
        img = bloc.select_one("img")
        resume = bloc.select_one(sel.get("resume", "p"))
        sortie.append({
            "titre": texte_propre(titre.get_text(), 200),
            "chapo": texte_propre(resume.get_text() if resume else ""),
            "lien": urljoin(source["url"], lien["href"]),
            "date": date,
            "image": urljoin(source["url"], img["src"]) if img and img.get("src") else "",
            "contenu": texte_propre(resume.get_text() if resume else "", 3000),
        })
    return sortie


def charger() -> list[dict]:
    if DATA.exists():
        return json.loads(DATA.read_text(encoding="utf-8"))
    return []


def enregistrer(articles: list[dict]) -> None:
    DATA.parent.mkdir(parents=True, exist_ok=True)
    articles.sort(key=lambda a: a.get("date") or "", reverse=True)
    DATA.write_text(json.dumps(articles, ensure_ascii=False, indent=2), encoding="utf-8")


REGLES = BASE / "data" / "regles.json"


def charger_regles() -> dict:
    """Règles tirées de vos rejets : sources ignorées et mots à écarter."""
    if REGLES.exists():
        return json.loads(REGLES.read_text(encoding="utf-8"))
    return {"sources_ignorees": [], "mots_exclus": {"*": []}}


def exclu_par_regles(regles: dict, source_id: str, titre: str) -> bool:
    t = titre.lower()
    mots = regles.get("mots_exclus", {})
    return any(m.lower() in t for m in mots.get("*", []) + mots.get(source_id, []))


def collecter(fixtures: Path | None = None, depuis_jours: int = 90, essai: Path | None = None) -> list[dict]:
    sources = yaml.safe_load((BASE / "sources.yaml").read_text(encoding="utf-8"))["sources"]
    articles = charger()
    connus = {a["id"] for a in articles} | {identifiant(a["lien"]) for a in articles}
    # L'adresse d'une publication Facebook peut changer d'une lecture à l'autre : on la reconnaît à sa date exacte.
    facebook_vues = {(a["source_id"], a.get("date")) for a in articles if "facebook.com/" in a["lien"]}
    nouveaux = []
    regles = charger_regles()
    actives = {s["id"] for s in sources if s.get("actif", True)
               and s["id"] not in regles.get("sources_ignorees", [])}
    bilan: dict[str, int] = {}
    deja_suivies = {a["source_id"] for a in articles}
    for s in sources:
        if s["id"] not in actives:
            continue
        premiere_fois = s["id"] not in deja_suivies
        try:
            brut = lire(s, fixtures)
            items = depuis_rss(s, brut) if s["type"] == "rss" else depuis_html(s, brut)
        except Exception as exc:  # une source en panne ne bloque pas les autres
            print(f"[{s['id']}] échec : {exc}", file=sys.stderr)
            continue
        for it in items:
            if not it["lien"] or not it["titre"]:
                continue
            texte = f"{it['titre']} {it['chapo']}"
            if exclu_par_regles(regles, s["id"], it["titre"]):
                continue
            if EXCLURE_TITRES.search(it["titre"]) or (s.get("exclure") and re.search(s["exclure"], it["titre"], re.I)):
                continue  # offres d'emploi, pages administratives…
            if s.get("filtre") == "strict" and not contient(texte.lower(), MOTS_STRICTS):
                continue
            if s.get("filtre") is True and not est_archeo(texte):
                continue
            aid = identifiant(it["lien"])
            if aid in connus or (it.get("lien_officiel") and identifiant(it["lien_officiel"]) in connus):
                continue  # déjà vu, sur Facebook ou sur le site de l'organisme
            if s.get("facebook") and it["date"]:
                if (s["id"], it["date"]) in facebook_vues:
                    continue
                facebook_vues.add((s["id"], it["date"]))
            connus.add(aid)
            fiche = {
                "id": aid,
                "source_id": s["id"],
                "source": s["nom"],
                **it,
                "zone": detecter_zone(texte, s.get("zone", "France")),
                "periode": detecter_periode(texte),
                # Crédit à afficher si la source autorise la reprise de ses photos (sources.yaml).
                "credit_image": s.get("images_autorisees", ""),
                # Un article sans date vu lors de la toute première lecture d'une source
                # est sans doute ancien : on ne le propose pas.
                "statut": "a_valider" if recent(it["date"], depuis_jours)
                and not (premiere_fois and not it["date"]) else "ancien",
                "collecte_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            nouveaux.append(fiche)
        print(f"[{s['id']}] {len(items)} lus")
        bilan[s["id"]] = len(items)
    # Une fiche jugée trop ancienne lors d'une collecte précédente redevient proposable
    # si la fenêtre a été élargie.
    repechees = [a for a in articles if a["statut"] == "ancien" and a["source_id"] in actives and recent(a.get("date", ""), depuis_jours)]
    for a in repechees:
        a["statut"] = "a_valider"
    a_valider = [f for f in nouveaux if f["statut"] == "a_valider"] + repechees
    if essai:  # simulation : rien n'est enregistré ni ouvert, on écrit seulement un rapport
        import csv
        with open(essai, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["source", "date", "zone", "periode", "titre", "lien"])
            for a in sorted(a_valider, key=lambda a: (a["source_id"], a.get("date") or "")):
                w.writerow([a["source"], (a.get("date") or "")[:10], a["zone"], a["periode"], a["titre"], a["lien"]])
        print(f"Essai : {len(a_valider)} fiche(s) seraient proposées -> {essai}")
        return a_valider
    import issues  # validation par issues GitHub, active seulement dans GitHub Actions
    issues.ouvrir(a_valider)
    articles.extend(nouveaux)
    enregistrer(articles)
    print(f"{len(a_valider)} fiche(s) à valider, dont {len(repechees)} repêchée(s)")
    return a_valider


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fixtures", type=Path, help="dossier de fichiers locaux à lire au lieu du réseau")
    p.add_argument("--depuis-jours", type=int, default=90,
                   help="âge maximal d'une actualité pour être proposée à la validation")
    p.add_argument("--essai", type=Path, help="simulation : écrit les fiches proposées dans ce CSV, sans rien publier")
    args = p.parse_args()
    collecter(args.fixtures, args.depuis_jours, args.essai)
