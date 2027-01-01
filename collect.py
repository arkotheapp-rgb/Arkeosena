"""Collecteur : lit les sources officielles et prépare des fiches « à valider ».

Usage :
    python collect.py                       # collecte réelle (réseau)
    python collect.py --fixtures tests/fixtures   # lit <id>.xml / <id>.html en local

Les sources de sources.yaml sont lues ici ; les pages sans flux (musées, sources ajoutées) par veille.py.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import feedparser
import requests
import yaml
from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "articles.json"
ATTENTE_MAX = 300  # secondes ; un site qui demande plus attend la collecte suivante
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
    r"fermeture|v(?:œ|oe)ux|appel à candidatures|appel d.offres|marché public|"
    r"\bband[io]\b|\bborse di\b|\bconcorso\b|convocatoria|stellenausschreibung|vacancy|call for applications|call for papers|fellowships?\b|"
    r"\w(?:[*:]|/-)in\b|[-–,]\s?\d{2,3}\s?%\W*$|aufruf für beiträge|betriebsferien|"  # offres d'emploi suisses : « Kurator:in », « 80-100% »
    r"προκήρυξη|διακήρυξη|διαγωνισμ", re.I)

# Pour les flux généraux (mairies, départements) : il faut un mot sans ambiguïté.
MOTS_STRICTS = ["archéolog", "archeolog", "fouille", "paléolithique", "néolithique", "nécropole"]

# Même liste que dans redaction.py et admin/validation.html. Le premier mot trouvé l'emporte : dans chaque
# époque, les périodes précises passent avant le terme général, qui sert quand la source n'en dit pas plus.
PERIODES = [
    ("Paléolithique ancien", ["paléolithique ancien", "paléolithique inférieur", "acheuléen",
                              "lower paleolithic", "lower palaeolithic", "acheulean"]),
    ("Paléolithique moyen", ["paléolithique moyen", "moustérien", "middle paleolithic", "middle palaeolithic", "mousterian"]),
    ("Paléolithique supérieur", ["paléolithique supérieur", "aurignacien", "gravettien", "solutréen", "magdalénien",
                                 "upper paleolithic", "upper palaeolithic"]),
    ("Mésolithique", ["mésolithique", "mesolithic"]),
    ("Néolithique", ["néolithique", "neolithic"]),
    ("Préhistoire", ["préhisto", "paléolithique", "paleolithic", "palaeolithic", "neandert", "néandert"]),
    ("Âge du Bronze", ["âge du bronze", "bronze age"]),
    ("Âge du Fer", ["âge du fer", "gaulois", "celte", "iron age"]),
    ("Protohistoire", ["protohisto"]),
    ("Antiquité tardive", ["antiquité tardive", "bas-empire", "late antiqu"]),
    ("Antiquité", ["antiquité", "antique", "gallo-romain", "romain", "grec", "égypt",
                   "roman", "greek", "egypt"]),
    ("Haut Moyen Âge", ["haut moyen âge", "haut moyen-âge", "mérovingien", "carolingien", "early medieval", "viking"]),
    ("Moyen Âge", ["moyen âge", "moyen-âge", "médiéval", "medieval"]),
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


# Un site à cheval sur deux périodes les porte dans un seul champ : « Âge du Fer / Antiquité ».
# Même séparateur dans admin/validation.html.
ENTRE_PERIODES = " / "


def joindre_periodes(premiere: str, seconde: str) -> str:
    """Réunit deux périodes. Seule une vraie période peut en compléter une autre."""
    if seconde in ("", "Aucune", "Non précisée", "Plusieurs périodes", premiere) or premiere == "Plusieurs périodes":
        return premiere
    return seconde if premiere in ("", "Non précisée") else premiere + ENTRE_PERIODES + seconde


def separer_periodes(periode: str) -> tuple[str, str]:
    premiere, _, seconde = (periode or "").partition(ENTRE_PERIODES)
    return premiere, seconde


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


def attente_demandee(exc: Exception) -> int:
    """Secondes à attendre avant de relire un site saturé (429 ou 503) ; 0 si réessayer ne sert à rien."""
    if not isinstance(exc, requests.HTTPError) or exc.response.status_code not in (429, 503):
        return 0
    delai = exc.response.headers.get("Retry-After", "")
    secondes = max(int(delai), 1) if delai.isdigit() else 60
    return secondes if secondes <= ATTENTE_MAX else 0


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


def lettres_simples(t: str) -> str:
    """Remplace les faux caractères gras de Facebook (𝗙𝗼𝘂𝗶𝗹𝗹𝗲) par des lettres normales."""
    return re.sub("[\U0001d400-\U0001d7ff]", lambda m: unicodedata.normalize("NFKC", m.group(0)), t)


def sans_emoji(t: str) -> str:
    """Retire emojis et mots-dièse, fréquents dans les publications Facebook."""
    t = re.sub(r"#\w+", " ", t)
    t = "".join(c for c in t if unicodedata.category(c) not in ("So", "Sk", "Cf", "Cs", "Co", "Cn")
                and c not in "\ufe0f\u20e3")
    return re.sub(r"\s+", " ", t).strip()


def adapter_facebook(source: dict, it: dict) -> dict | None:
    """Met au propre une publication Facebook ; None si elle est à écarter (page inconnue, sans texte, exclue)."""
    lien = it["lien"].replace("://m.facebook.com/", "://www.facebook.com/")
    brut, chapo, contenu = (lettres_simples(it[c]) for c in ("titre", "chapo", "contenu"))
    # Un flux groupé réunit plusieurs pages : chaque publication est attribuée à son organisme par son adresse.
    m = re.search(r"facebook\.com/(?:people/[^/]+/|(?:profile|permalink)\.php\?(?:[^#]*&)?id=)?([^/?&]+)", lien)
    cle = m.group(1).lower() if m else ""
    page = {str(k).lower(): v for k, v in source["pages"].items()}.get(cle)
    if not page:
        print(f"[{source['id']}] page non répertoriée dans sources.yaml : {lien[:80]}", file=sys.stderr)
        return None
    # Le motif entre crochets ou barres ([Exposition], // FORMATION //) compte pour l'exclusion, pas pour le titre.
    if source.get("exclure") and re.search(source["exclure"], sans_emoji(brut), re.I):
        return None
    titre = re.sub(r"^(?:\[[^\]]*\]\s*|//[^/]*//\s*)+", "", sans_emoji(brut)).strip()
    if len(re.findall(r"\w", titre)) < 15 or titre.endswith(" Posted"):  # « Nom de la page Posted » : photo sans texte
        return None
    # Si la publication cite une page du site de l'organisme, la rédaction lira cette page.
    # Facebook abrège souvent ces adresses avec « … » : elles sont alors inutilisables.
    officiel = ""
    for adresse in re.findall(r"https?://[^\s<>\"]+", contenu):
        if "…" not in adresse and re.match(r"https?://(?:www\.)?" + re.escape(page["site"]) + r"/\w", adresse):
            officiel = adresse.rstrip(".,;:!?)")
            break
    return {**it, "titre": titre, "chapo": sans_emoji(chapo), "contenu": contenu, "lien": lien,
            "image": "",  # les adresses d'images de Facebook expirent, et ses photos sont protégées
            "lien_officiel": officiel,
            "source_id": f"fb-{cle}", "source": f"{page['nom']} (page Facebook)",
            **({"zone": page["zone"]} if page.get("zone") else {})}


def deja_sur_le_site(it: dict, liens: list[str]) -> bool:
    """Vrai si la publication Facebook cite un article déjà collecté sur le site, même avec une adresse abrégée par « … »."""
    for adresse in re.findall(r"https?://[^\s<>\"]+", it.get("contenu", "")):
        if len(adresse.split("/", 3)[-1]) < 12:
            continue  # page d'accueil ou adresse trop courte pour être sûre
        motif = ".*".join(re.escape(p) for p in adresse.rstrip(".,;:!?)").split("…"))
        if any(re.fullmatch(motif + "/?", lien) for lien in liens):
            return True
    return False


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
            "titre": lettres_simples(texte_propre(e.get("title"), 200)),
            "chapo": lettres_simples(texte_propre(e.get("summary") or e.get("description"))),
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
    return {"sources_ignorees": [], "sources_reactivees": [], "mots_exclus": {"*": []}}


def exclu_par_regles(regles: dict, source_id: str, titre: str) -> bool:
    t = titre.lower()
    mots = regles.get("mots_exclus", {})
    return any(m.lower() in t for m in mots.get("*", []) + mots.get(source_id, []))


def expositions_connues(issues) -> list[dict]:
    """Expositions en ligne, à compléter ou écartées : la collecte ne les propose pas de nouveau."""
    import expositions
    return expositions.charger() + issues.fiches_expositions()


def collecter(fixtures: Path | None = None, depuis_jours: int = 90, essai: Path | None = None) -> list[dict]:
    import issues  # validation par issues GitHub, active seulement dans GitHub Actions
    import sources as registre
    import veille
    sources = yaml.safe_load((BASE / "sources.yaml").read_text(encoding="utf-8"))["sources"]
    articles = charger()
    connus = {a["id"] for a in articles} | {identifiant(a["lien"]) for a in articles}
    liens_site = [a["lien"] for a in articles if "facebook.com/" not in a["lien"]]
    # L'adresse d'une publication Facebook peut changer d'une lecture à l'autre : on la reconnaît à sa date exacte.
    facebook_vues = {(a["source_id"], a.get("date")) for a in articles if "facebook.com/" in a["lien"]}
    nouveaux = []
    examines = []  # essai seulement : ce que publient les flux en langue étrangère, avec la raison de chaque choix
    regles = charger_regles()
    actives = {s["id"] for s in sources if registre.suivie(s["id"], s.get("actif", True), regles)}
    # Dans un flux Facebook groupé, chaque page est une source à part entière.
    actives |= {f"fb-{str(p).lower()}" for s in sources if s["id"] in actives for p in s.get("pages", {})
                if f"fb-{str(p).lower()}" not in regles.get("sources_ignorees", [])}
    etats: dict[str, dict] = {}  # résultat de chaque lecture, affiché dans la page d'administration
    deja_suivies = {a["source_id"] for a in articles}
    muets: dict[str, int] = {}  # délais dépassés de suite, par hébergeur (« cultura.gov.it » porte 40 sites italiens)
    a_lire = [s for s in sources if s["id"] in actives]
    relire: dict[str, float] = {}  # sites saturés, relus une seule fois, après les autres : heure à partir de laquelle
    for s in a_lire:  # la liste s'allonge des sites à relire
        premiere_fois = s["id"] not in deja_suivies
        if s["id"] in relire:
            time.sleep(max(0, relire[s["id"]] - time.monotonic()))
        etats[s["id"]] = etat = {"lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        hebergeur = ".".join(urlparse(s["url"]).netloc.split(".")[-3:])
        try:
            if muets.get(hebergeur, 0) >= 3:  # inutile d'attendre 30 secondes de plus pour chacun de ses sites
                raise requests.Timeout(f"{hebergeur} ne répond pas, site non essayé")
            brut = lire(s, fixtures)
            items = depuis_rss(s, brut) if s["type"] == "rss" else depuis_html(s, brut)
        except Exception as exc:  # une source en panne ne bloque pas les autres
            attente = attente_demandee(exc) if s["id"] not in relire else 0
            if attente:
                print(f"[{s['id']}] saturé ({exc.response.status_code}), relu dans {attente} s")
                relire[s["id"]] = time.monotonic() + attente
                a_lire.append(s)
                continue
            print(f"[{s['id']}] échec : {exc}", file=sys.stderr)
            etat["erreur"] = veille.message(exc)
            muets[hebergeur] = muets.get(hebergeur, 0) + 1 if isinstance(exc, requests.Timeout) else 0
            continue
        muets[hebergeur] = 0
        avant = len(nouveaux)
        for it in items:
            if not it["lien"] or not it["titre"]:
                continue
            texte = f"{it['titre']} {it['chapo']}"
            if essai and s.get("multilingue"):
                examines.append({"source": s["nom"], "raison": "écarté", **{k: it[k] for k in ("titre", "date", "chapo", "lien")}})
            sid = it.get("source_id", s["id"])
            if sid not in actives or exclu_par_regles(regles, sid, it["titre"]):
                continue
            if EXCLURE_TITRES.search(it["titre"]) or (s.get("exclure") and re.search(s["exclure"], it["titre"], re.I)):
                continue  # offres d'emploi, pages administratives…
            if s.get("filtre") == "strict" and not contient(texte.lower(), MOTS_STRICTS):
                continue
            if s.get("filtre") is True and not (veille._archeo(*(re.sub(s.get("neutre") or r"(?!)", " ", it[k], flags=re.I) for k in ("titre", "chapo", "contenu"))) if s.get("multilingue")
                                                 else veille.RE_ARCHEO.search(texte) if it.get("zone") == "Europe"
                                                 else est_archeo(texte)):
                if examines and examines[-1]["lien"] == it["lien"]:
                    examines[-1]["raison"] = "hors archéologie"
                continue
            aid = identifiant(it["lien"])
            if aid in connus or (s.get("facebook") and deja_sur_le_site(it, liens_site)):
                continue  # déjà vu, sur Facebook ou sur le site de l'organisme
            if s.get("facebook") and it["date"]:
                if (sid, it["date"]) in facebook_vues:
                    continue
                facebook_vues.add((sid, it["date"]))
            connus.add(aid)
            fiche = {
                "id": aid,
                "source_id": sid,
                "source": s["nom"],
                **it,
                "zone": s["zone"] if s.get("zone_fixe") else detecter_zone(texte, it.get("zone") or s.get("zone", "France")),
                # Les mots des périodes sont français et anglais : une autre langue attend d'être traduite.
                "periode": "" if s.get("multilingue") else detecter_periode(texte),
                # Crédit à afficher si la source autorise la reprise de ses photos (sources.yaml).
                "credit_image": s.get("images_autorisees", ""),
                # Un article sans date vu lors de la toute première lecture d'une source
                # est sans doute ancien : on ne le propose pas.
                "statut": "a_valider" if recent(it["date"], depuis_jours)
                and not (premiere_fois and not it["date"]) else "ancien",
                "collecte_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            nouveaux.append(fiche)
            if examines and examines[-1]["lien"] == it["lien"]:
                examines[-1]["raison"] = "proposé" if fiche["statut"] == "a_valider" else "trop ancien"
            if "facebook.com/" not in it["lien"]:
                liens_site.append(it["lien"])
        print(f"[{s['id']}] {len(items)} lus")
        etat |= {"nb": len(items), "proposes": sum(f["statut"] == "a_valider" for f in nouveaux[avant:])}
    pages = None
    if not fixtures:
        pages = veille.collecter(regles, connus, expositions_connues(issues), bool(essai))
        nouveaux += pages["articles"]
        actives |= {s["id"] for s in pages["sources"]}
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
        with open(essai.with_name("essai_flux.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, ["source", "raison", "titre", "date", "chapo", "lien"])
            w.writeheader()
            w.writerows(examines)
        if pages:  # tout ce que la veille des pages a examiné, avec la raison de chaque choix
            with open(essai.with_name("essai_pages.csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, ["source", "nom", "filtre", "genre", "raison", "titre", "date", "debut", "fin", "lien"])
                w.writeheader()
                w.writerows(pages["rapport"])
        print(f"Essai : {len(a_valider)} fiche(s) et {len(pages['expos']) if pages else 0} exposition(s) seraient proposées -> {essai}")
        return a_valider
    import traduction
    traduction.traduire_toutes(a_valider)
    for f in a_valider:
        if f.get("langue") and not f.get("periode"):
            f["periode"] = detecter_periode(f"{f['titre']} {f['chapo']}")
        # Les mots à écarter sont surtout notés en français : on les cherche aussi dans le titre traduit.
        if f.get("langue") and exclu_par_regles(regles, f["source_id"], f["titre"]):
            f["statut"] = "rejete"
    a_valider = [f for f in a_valider if f["statut"] == "a_valider"]
    issues.ouvrir(a_valider)
    if pages:
        for e in issues.ouvrir_expositions(pages["expos"]):
            veille.oublier(pages, e)
        registre._ecrire(veille.VUES, pages["vues"])
        registre.publier_catalogue(etats | pages["etats"])
        print(f"{len(pages['expos'])} exposition(s) à compléter")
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
