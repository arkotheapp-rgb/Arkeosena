"""Lecture des pages « actualités », « expositions » et « agenda » qui n'ont pas de flux RSS.

Chaque musée a son propre site : plutôt qu'un réglage par site, `extraire()` cherche les « cartes » de la page,
c'est-à-dire les plus grands blocs qui ne mènent qu'à une seule adresse, et en tire titre, texte, image et dates.
`dates_exposition()` lit les périodes en français (« du 2 octobre 2026 au 6 juin 2027 », « jusqu'au 4/01/2027 »).
"""
from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import unquote, urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

CARTES_MAX = 60  # au-delà, la page est un plan du site ou des archives
TEXTE_CARTE_MAX = 2500

_MOIS = [("janvier", "janv", "jan"), ("février", "fevrier", "févr", "fevr", "fév", "fev"), ("mars",), ("avril", "avr"),
         ("mai",), ("juin",), ("juillet", "juil"), ("août", "aout"), ("septembre", "sept", "sep"),
         ("octobre", "oct"), ("novembre", "nov"), ("décembre", "decembre", "déc", "dec")]
MOIS = {nom: i for i, noms in enumerate(_MOIS, 1) for nom in noms}
_M = "(?:" + "|".join(sorted(MOIS, key=len, reverse=True)) + r")\b\.?"
_JOUR = r"(?:(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|lun|mar|mer|jeu|ven|sam|dim)\b\.?,?\s+)?"
_DATE = rf"{_JOUR}(\d{{1,2}})(?:\s?er)?(?:\s+({_M}))?(?:\s+(\d{{4}}))?"
_CHIFFRES = r"(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b"
RE_DATE = re.compile(rf"(?<!\d)(\d{{1,2}})(?:\s?er)?\s+({_M})\s+(\d{{4}})")
RE_CHIFFRES = re.compile(r"(?<![\d/.])" + _CHIFFRES)
RE_DU_AU = re.compile(rf"\b(?:du\s+)?(?<!\d){_DATE}\s*(?:jusqu.?au|au|–|—|-|>|→)\s*{_DATE}", re.I)
RE_DU_AU_CHIFFRES = re.compile(rf"(?<![\d/.]){_CHIFFRES}\s*(?:jusqu.?au|au|–|—|-|>|→)\s*{_CHIFFRES}", re.I)
RE_JUSQUAU = re.compile(rf"jusqu.?(?:au|à)\s*(?:{_CHIFFRES}|{_DATE})", re.I)
RE_DES = re.compile(rf"(?:à partir du|à compter du|dès le|depuis le)\s*(?:{_CHIFFRES}|{_DATE})", re.I)


def _jour(j, m, a) -> date | None:
    try:
        m = MOIS.get(m.lower().rstrip("."), 0) if isinstance(m, str) and not m.isdigit() else int(m)
        a = int(a)
        return date(a + 2000 if a < 100 else a, m, int(j))
    except (ValueError, TypeError, AttributeError):
        return None


def _une_date(g: tuple, annee: int | None = None) -> date | None:
    """Date tirée des groupes (jj, mm, aa, jour, mois, année) de RE_JUSQUAU et RE_DES."""
    return _jour(*g[:3]) if g[0] else _jour(g[3], g[4], g[5] or annee) if g[4] else None


def dates_exposition(texte: str) -> tuple[str, str]:
    """Début et fin de la première période annoncée, au format AAAA-MM-JJ ; vides si la page ne les donne pas."""
    t = re.sub(r"\s+", " ", texte or "")
    m = RE_DU_AU_CHIFFRES.search(t)
    if m:
        debut, fin = _jour(*m.groups()[:3]), _jour(*m.groups()[3:])
        if debut and fin and debut <= fin:
            return debut.isoformat(), fin.isoformat()
    for m in RE_DU_AU.finditer(t):
        j1, m1, a1, j2, m2, a2 = m.groups()
        if not m2 or not a2:
            continue  # « 10 - 18 », horaires, siècles… : sans mois ni année, ce n'est pas une période sûre
        fin = _jour(j2, m2, a2)
        debut = _jour(j1, m1 or m2, a1 or a2)
        if debut and fin and debut > fin and not a1:  # « du 2 octobre au 6 juin 2027 »
            debut = _jour(j1, m1 or m2, int(a2) - 1)
        if debut and fin and debut <= fin:
            return debut.isoformat(), fin.isoformat()
    debut = fin = None
    m = RE_JUSQUAU.search(t)
    if m:
        fin = _une_date(m.groups())
    m = RE_DES.search(t)
    if m:
        debut = _une_date(m.groups())
    if debut and fin and debut > fin:
        debut = None
    return debut.isoformat() if debut else "", fin.isoformat() if fin else ""


# Mois des autres langues européennes, reconnus à leurs premières lettres : les ministères étrangers datent dans la leur.
_MOIS_ETRANGERS = {m: i for i, noms in enumerate((
    "jan gen ene ian sty led oca styc ιαν янв ян јан січ", "feb fév fev lut úno şub φεβ фев лют", "mar mär már břez brez μαρ мар бер",
    "apr abr ápr kwi dub nis απρ апр кві", "may mai maj mei mag máj maí maio kvě μαΐ μαϊ май мај мая трав",
    "jun giu iun jún czer červn haz ιουν июн юни јун черв", "jul lug iul júl lipc červenc tem ιουλ июл юли јул лип",
    "aug ago ágú sier srpn ağu αυγ авг серп", "sep set szept wrze září zář eyl σεπ сеп вер", "oct okt out ott paź říj eki οκτ окт жов",
    "nov lis listop kas noe nóv νοε νοέ ноя ное нов лист", "dec dez dic dés des gru pros ara δεκ дек груд"), 1) for m in noms.split()}
_AVANT = r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\.?\s+(?:de\s+|d['’])?([^\W\d_]{3,12})\.?,?\s+(?:de\s+|del\s+)?(20\d\d)\b"  # 23. Dezember 2026
_APRES = r"\b([^\W\d_]{3,12})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,\s+(20\d\d)\b"  # December 23, 2026
_HONGROIS = r"\b(20\d\d)\.\s+([^\W\d_]{3,12})\.?\s+(\d{1,2})\b"  # 2026. december 23.


def _mois_etranger(mot: str) -> int:
    return next((_MOIS_ETRANGERS[mot[:n]] for n in range(len(mot), 1, -1) if mot[:n] in _MOIS_ETRANGERS), 0)


def date_etrangere(t: str) -> str:
    """Première date écrite en toutes lettres dans une autre langue que le français."""
    for motif, (j, m, a) in ((_AVANT, (1, 2, 3)), (_APRES, (2, 1, 3)), (_HONGROIS, (3, 2, 1))):
        for x in re.finditer(motif, t):
            d = _jour(x.group(j), str(_mois_etranger(x.group(m))), x.group(a))
            if d:
                return d.isoformat()
    return ""


def date_adresse(lien: str) -> str:
    """Date de parution portée par l'adresse : « /2026/12/28/ » ou « /2026-12-18-titre »."""
    m = re.search(r"/(20\d\d)([/-])(\d\d)\2(\d\d)(?=[/-])", urlparse(lien).path)
    d = m and _jour(m.group(4), m.group(3), m.group(1))
    return d.isoformat() if d else ""


def date_seule(texte: str) -> str:
    """Première date complète du texte."""
    t = re.sub(r"\s+", " ", texte or "").lower()
    for motif in (RE_DATE, RE_CHIFFRES):
        m = motif.search(t)
        d = m and _jour(*m.groups())
        if d:
            return d.isoformat()
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)", t)
    d = m and _jour(m.group(3), m.group(2), m.group(1))
    return d.isoformat() if d else date_etrangere(t)


# Parties d'une page communes à tout le site.
_HABILLAGE = re.compile(r"(?:^|[-_ ])(?:nav|navbar|navigation|menu|submenu|megamenu|footer|breadcrumbs?|ariane|cookies?|rgpd|"
                        r"share|sharing|partage|social|reseaux|pagination|pager|sidebar|newsletter|skip|langues?|lang)(?:$|[-_ ])", re.I)
_LIEN_IGNORE = re.compile(r"\.(?:pdf|jpe?g|png|gif|webp|svg|zip|docx?|xlsx?|ics|mp[34])$|/(?:wp-login|wp-admin|feed|author|tag|tags|"
                          r"panier|cart|login|connexion|contact|contacts|mentions-legales|plan-du-site|billetterie|newsletter)(?:/|$|\.)|"
                          r"/page/\d+/?$|/20\d\d/?$", re.I)
_GENERIQUE = re.compile(
    r"^(?:lire|voir|open link|read more|mehr erfahren|weiterlesen|leggi|leer más|ler mais|lees meer|læs mere|läs mer|více|czytaj|agenda\b|guide des|accès\b|en cours$|à venir$|les expositions$|derniers articles|expositions? itinérantes$|pour aller plus loin|en savoir|plus d.info|plus de|découvrir|decouvrir|consulter|cliquez|réserver|reserver|accéder|télécharger|"
    r"toutes? (?:les|nos|l.)|tous (?:les|nos)|retour|suivant|précédent|page \d|accueil|contact|agenda$|actualités?$|"
    r"expositions?$|(?:les |nos )?expositions? (?:temporaires?|en cours|à venir|passées?|permanentes?|actuelles?)s?$|"
    r"événements?$|horaires|tarifs|infos? pratiques|billetterie|boutique|newsletter|archives?\b|mentions|plan d|filtrer|trier|rechercher|entrée libre|recevoir)", re.I)


def _propre(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip(" \u200b–—|»›>·•\n\t")


def _site(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def cle_lien(lien: str) -> str:
    """Une même page peut être liée avec ou sans « www. », « http » ou barre finale."""
    u = urlparse(urldefrag(lien.strip())[0])
    return u.netloc.lower().removeprefix("www.") + unquote(u.path).rstrip("/") + ("?" + u.query if u.query else "")


def _titre(carte: Tag, ancres: list[Tag]) -> str:
    candidats = carte.find_all(re.compile(r"^h[1-6]$")) + carte.find_all(class_=re.compile(r"titre|title|nadpis", re.I))
    candidats += sorted(ancres, key=lambda a: -len(a.get_text(" ")))
    for c in candidats:
        t = _propre(c.get_text(" "))
        if 5 <= len(t) <= 220 and not _GENERIQUE.match(t) and re.search(r"[^\W\d_]{3}", t) \
                and not (dates_exposition(t)[1] and len(t) < 60) and not re.fullmatch(rf"{_JOUR}\d{{1,2}}\s+{_M}(\s+\d{{4}})?", t, re.I):
            return t
    # Lien qui enveloppe toute l'annonce, résumé compris : son premier bloc court en est le titre.
    if ancres and len(_propre(ancres[0].get_text(" "))) > 220:
        for e in ancres[0].find_all(["div", "span", "p", "strong"]):
            t = _propre(e.get_text(" "))
            if 15 <= len(t) <= 220:
                return t
    # Titre hors du lien : « Mehr erfahren über: Weihnachten damals und heute », ou légende de l'image.
    for a in ancres:
        t = _propre((a.get("aria-label") or "").partition(": ")[2])
        if len(t) > 10:
            return t[:220]
    return next((t for i in carte.find_all("img", alt=True) if 25 <= len(t := _propre(i["alt"])) <= 220
                 and not re.search(r"_|\.(?:png|jpe?g|webp|gif|svg)\b", t, re.I)), "")


def _image(carte: Tag, page: str) -> str:
    for img in carte.find_all("img"):
        src = img.get("data-src") or img.get("data-lazy-src") or img.get("src") or ""
        if src and not src.startswith("data:"):
            return urljoin(page, src)
    return ""


def flux_declare(contenu: bytes, page: str) -> str:
    """Flux RSS propre à la page (celui d'une rubrique WordPress, par exemple), jamais celui des commentaires ni du site entier."""
    chemin = urlparse(page).path.rstrip("/")
    for l in BeautifulSoup(contenu, "html.parser").find_all("link", attrs={"type": re.compile("rss|atom", re.I)}):
        adresse = urljoin(page, l.get("href") or "")
        if chemin and urlparse(adresse).path.startswith(chemin + "/") and "comment" not in adresse and _site(adresse) == _site(page):
            return adresse
    return ""


def _corps(soup: BeautifulSoup) -> Tag:
    """La page sans menus, pied de page ni autres parties communes à tout le site."""
    for e in soup(["script", "style", "noscript", "template", "iframe", "svg", "nav", "footer"]):
        # Certains sites balisent en « nav » la liste même des actualités.
        if not e.decomposed and not (e.name == "nav" and e.find_parent("main") and len(e.find_all(["h2", "h3"])) >= 3):
            e.decompose()
    corps = soup.body or soup
    for e in corps.find_all("form"):  # certains sites mettent toute la page dans un formulaire
        if not e.decomposed and len(e.get_text()) < .3 * len(corps.get_text()):
            e.decompose()
    for e in corps.find_all(True):
        if e.decomposed or e.name in ("body", "main", "article"):
            continue
        noms = " ".join([*(c for c in e.get("class") or [] if not c.startswith("has-")), e.get("id") or ""])
        habillage = e.name == "header" and not e.find_parent(["article", "main", "li"]) and not e.find("main")
        # Un bloc qui contient l'essentiel de la page n'est pas un menu, quel que soit son nom.
        if habillage or (noms and _HABILLAGE.search(noms) and not e.find(["main", "article"])
                         and len(e.get_text()) < .5 * len(corps.get_text())):
            e.decompose()
    return corps


def _liste_json(soup: BeautifulSoup, page: str) -> list[dict]:
    """Nouvelles d'un canton suisse (Obwald, Nidwald, Uri) : son site les range dans un attribut, sans les afficher."""
    sortie = []
    for e in soup.find_all(attrs={"data-entities": True}):
        try:
            lignes = json.loads(e["data-entities"])["data"]
        except (ValueError, KeyError, TypeError):
            continue
        for l in lignes if isinstance(lignes, list) else []:
            a = BeautifulSoup(str(l.get("name") or ""), "html.parser").find("a", href=True) if isinstance(l, dict) else None
            jour = date_seule(str(l.get("datum") or "")) if a else ""
            titre = _propre(a.get_text(" ")) if a else ""
            if titre and jour:
                sortie.append({"titre": titre, "lien": urljoin(page, a["href"]), "chapo": "", "texte": titre, "image": "", "date": jour})
    return sorted(sortie, key=lambda x: x["date"], reverse=True)[:CARTES_MAX]


def extraire(contenu: bytes, page: str) -> list[dict]:
    """Les contenus annoncés par une page de liste : titre, lien, chapo, texte de la carte, image, date."""
    soup = BeautifulSoup(contenu, "html.parser")
    liste = _liste_json(soup, page)
    if liste:
        return liste
    base = soup.find("base", href=True)
    racine = urljoin(page, base["href"]) if base else page
    corps = _corps(soup)
    ici, chemin = cle_lien(page), unquote(urlparse(page).path).rstrip("/")
    liens: dict[str, list[Tag]] = {}
    for a in corps.find_all("a", href=True):
        href = a["href"].strip()
        if re.match(r"(?:mailto|tel|javascript|data):|#", href, re.I):
            continue
        lien = urldefrag(urljoin(racine, href))[0]
        c = unquote(urlparse(lien).path).rstrip("/")
        if not lien.startswith("http") or _site(lien) != _site(page) or _LIEN_IGNORE.search(c) or not c:
            continue
        # La page elle-même (filtres, pagination) et ses rubriques parentes ne sont pas des contenus.
        if (c == chemin and not re.search(r"[?&](?:id|p|article|idpage|uid)[^=]*=\d", lien)) or cle_lien(lien) == ici or chemin.startswith(c + "/"):
            continue
        a["data-cle"] = cle_lien(lien)
        a["data-lien"] = lien
        liens.setdefault(a["data-cle"], []).append(a)
    sortie, vus = [], set()
    for cle, ancres in liens.items():
        carte = ancres[0]
        while carte.parent is not None and carte.parent is not corps:
            haut = carte.parent
            if {x["data-cle"] for x in haut.find_all("a", attrs={"data-cle": True})} != {cle} or len(haut.get_text(" ")) > TEXTE_CARTE_MAX:
                break
            carte = haut
        titre = _titre(carte, ancres)
        texte = _propre(carte.get_text(" "))
        quand = carte.find("time")
        riche = carte.find(re.compile(r"^h[1-6]$")) or quand or carte.find("img") or len(texte) > len(titre) + 30 \
            or date_seule(texte) or date_adresse(ancres[0]["data-lien"])
        if not titre or not riche or titre.lower() in vus:
            continue
        vus.add(titre.lower())
        paras = [_propre(p.get_text(" ")) for p in carte.find_all("p")]
        chapo = max((p for p in paras if p != titre), key=len, default="")
        sortie.append({"titre": titre, "lien": ancres[0]["data-lien"], "chapo": chapo if len(chapo) > 25 else "", "texte": texte,
                       "image": _image(carte, racine),
                       "date": (date_seule(quand.get("datetime") or quand.get_text(" ")) if quand else "")
                       or date_adresse(ancres[0]["data-lien"]) or date_seule(texte)})
    return sortie[:CARTES_MAX]


def _dates_json(soup: BeautifulSoup) -> dict:
    """Dates données aux moteurs de recherche (JSON-LD)."""
    d: dict[str, str] = {}
    def visiter(x):
        if isinstance(x, list):
            for y in x:
                visiter(y)
        elif isinstance(x, dict):
            for k in ("datePublished", "startDate", "endDate"):
                if isinstance(x.get(k), str) and re.match(r"\d{4}-\d\d-\d\d", x[k]):
                    d.setdefault(k, x[k][:10])
            for y in x.values():
                visiter(y)
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            visiter(json.loads(s.string or ""))
        except ValueError:
            pass
    return d


RE_PARUTION = re.compile(r"\b(?:publié|pubblicat|publicad|publicat|published|veröffentlicht|objavljeno|zverejnen|zveřejněn|publicerad|offentliggjort)"
                         r"\w*\W+(.{6,40})", re.I)


def detail(contenu: bytes) -> dict:
    """Ce que la page d'un contenu ajoute à sa carte : date de parution, période, description, texte principal."""
    import trafilatura
    soup = BeautifulSoup(contenu, "html.parser")
    meta = lambda *noms: next((m["content"].strip() for n in noms for m in soup.find_all("meta", attrs={"property": n}) +
                               soup.find_all("meta", attrs={"name": n}) if (m.get("content") or "").strip()), "")
    dates = _dates_json(soup)
    texte = trafilatura.extract(contenu, include_comments=False, include_tables=False) or ""
    parution = date_seule(meta("article:published_time", "date", "DC.date.issued")) or dates.get("datePublished", "")
    for e in soup(["script", "style", "nav", "footer", "header", "aside"]):
        e.decompose()
    h1 = soup.find("h1")
    # Le titre et les premières lignes portent la période ; plus loin, une page parle souvent d'autres rendez-vous.
    visible = _propre((soup.find("main") or soup.body or soup).get_text(" "))
    if not parution:
        m = RE_PARUTION.search(visible)
        parution = date_seule(m.group(1)) if m else ""
    if h1 and _propre(h1.get_text(" ")) in visible:
        visible = visible[visible.index(_propre(h1.get_text(" "))):]
    debut, fin = dates_exposition(visible[:2500])
    if not fin:
        d2, f2 = dates_exposition(meta("og:description", "description") + " " + texte[:2000])
        debut, fin = (d2 or debut, f2) if f2 else (debut or dates.get("startDate", ""), dates.get("endDate", ""))
    return {"parution": parution, "debut": debut, "fin": fin, "chapo": _propre(meta("og:description", "description"))[:400], "texte": texte[:15000]}
