"""Recense automatiquement les sources archéologiques des pays d'Europe et les verse au registre.

Trois étapes, enchaînées chaque mois par le workflow « Recensement des sources » :
1. `lister`   réunit, pays par pays, les organismes clés de `tools/monde/europe/socle.csv`, ce que Wikidata connaît (musées et
              parcs archéologiques, instituts, sociétés, revues, avec leur site) et les sources du registre jamais essayées ou
              essayées il y a longtemps. Cherche aussi dans Wikidata l'adresse qui manque à certaines.
2. `sonder`   essaie chaque adresse (accès, flux, date la plus récente, mots d'archéologie) : voir sonder_monde.py.
3. `verser`   classe le résultat et complète `data/sources_reperees.json`. Rien n'est branché sur la collecte, et ce que
              l'éditeur a modifié ou écarté ne change pas.

Usage : python tools/recenser.py lister|sonder|verser [--pays "Pologne,Norvège"] [--anciennete 80]
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import importer_sources as imp  # noqa: E402  (ajoute la racine du dépôt au chemin)
import sonder_monde  # noqa: E402
import sources  # noqa: E402

DOSSIER = Path(__file__).resolve().parent / "monde" / "europe"
SOCLE, LISTE, RAPPORT = DOSSIER / "socle.csv", DOSSIER / "liste.csv", DOSSIER / "rapport.csv"
COLS = ["pays", "famille", "nom", "url", "priorite", "origine", "langue"]
WDQS = "https://query.wikidata.org/sparql"
# Pays : (identifiant Wikidata, langues dans l'ordre de préférence des noms)
PAYS = {
    "Albanie": ("Q222", "sq"), "Allemagne": ("Q183", "de"), "Andorre": ("Q228", "ca"), "Arménie": ("Q399", "hy"),
    "Autriche": ("Q40", "de"), "Azerbaïdjan": ("Q227", "az"), "Belgique": ("Q31", "fr,nl"), "Biélorussie": ("Q184", "be,ru"),
    "Bosnie-Herzégovine": ("Q225", "bs,hr,sr"), "Bulgarie": ("Q219", "bg"), "Chypre": ("Q229", "el"), "Croatie": ("Q224", "hr"),
    "Danemark": ("Q35", "da"), "Espagne": ("Q29", "es"), "Estonie": ("Q191", "et"), "Finlande": ("Q33", "fi"),
    "France": ("Q142", "fr"), "Géorgie": ("Q230", "ka"), "Grèce": ("Q41", "el"), "Hongrie": ("Q28", "hu"),
    "Irlande": ("Q27", "en"), "Islande": ("Q189", "is"), "Italie": ("Q38", "it"), "Kosovo": ("Q1246", "sq,sr"),
    "Lettonie": ("Q211", "lv"), "Liechtenstein": ("Q347", "de"), "Lituanie": ("Q37", "lt"), "Luxembourg": ("Q32", "fr,lb,de"),
    "Macédoine du Nord": ("Q221", "mk"), "Malte": ("Q233", "en,mt"), "Moldavie": ("Q217", "ro"), "Monaco": ("Q235", "fr"),
    "Monténégro": ("Q236", "sr,hr"), "Norvège": ("Q20", "nb"), "Pays-Bas": ("Q55", "nl"), "Pologne": ("Q36", "pl"),
    "Portugal": ("Q45", "pt"), "Roumanie": ("Q218", "ro"), "Royaume-Uni": ("Q145", "en"), "Russie": ("Q159", "ru"),
    "Saint-Marin": ("Q238", "it"), "Serbie": ("Q403", "sr"), "Slovaquie": ("Q214", "sk"), "Slovénie": ("Q215", "sl"),
    "Suède": ("Q34", "sv"), "Suisse": ("Q39", "fr,de,it"), "Tchéquie": ("Q213", "cs"), "Turquie": ("Q43", "tr"),
    "Ukraine": ("Q212", "uk"), "Vatican": ("Q237", "it"),
}
# Recensés à la main, avec contrôle : Wikidata n'y ajouterait que des musées secondaires. On y essaie ce qui ne l'a pas été.
COMPLETS = {"France", "Allemagne", "Espagne", "Italie", "Royaume-Uni", "Irlande"}
CLASSES = "wd:Q3329412 wd:Q3363945 wd:Q636819 wd:Q12649070 wd:Q21834496"  # musée, parc, musée de plein air, société, revue
MOTS = ("archaeolog* OR archeolog* OR archäolog* OR arkeolog* OR arheolog* OR arqueolog* OR археолог* OR археалог* OR αρχαιολογ* OR "
        "régészet* OR fornleif* OR arkeoloj* OR არქეოლოგ* OR հնագիտ* OR arxeolog*")
# Familles d'après le type donné par Wikidata ; premier motif reconnu. Un type absent de cette liste est laissé de côté.
TYPES = [
    (r"journal|periodical|magazine|learned society|archaeological society|scientific society|association|voluntary", "Revues et sociétés savantes"),
    (r"government agency|heritage (?:agency|organi)|public authority|directorate", "Autorité nationale"),
    (r"museum|archaeological park|open-air", "Musées et sites"),
    (r"research|institut|universit|facult|department|academ|laborator", "Recherche et universités"),
    (r"business|company|enterprise|commercial", "Opérateurs de fouilles"),
    (r"organi[sz]ation|foundation|publisher|publishing", "Revues et sociétés savantes"),
]
PARE_FEU = re.compile(r"^(?:one|just a) moment|attention required|access denied|security check|js check|verify(?:ing)? you", re.I)
HORS_SUJET = re.compile(r"fotograf|photograph|post office|station|railway|school building|street|hotel|film|video game|album", re.I)
SUSPECT = re.compile(r"casino|\bbet\b|betting|domain (?:is )?(?:for sale|parked|name)|for sale|parked|buy this domain|"
                     r"account suspended|default web ?page|welcome to nginx|apache2|under construction|404|not found|hostinger|godaddy", re.I)

# Éditeurs internationaux et annuaires : leurs pages décrivent une revue ou un musée, elles n'annoncent rien.
SANS_NOUVELLES = re.compile(r"brill|ingentaconnect|swetswise|sciencedirect|elsevier|tandfonline|springer|wiley|cambridge\.org|oup\.com|"
                            r"academic\.oup|jstor|degruyter|peeters|brepols|persee|doi\.org|muse\.jhu|worldcat|issn|odysseus\.culture|"
                            r"archaeologicalmuseums\.gr|(?:^|\.)museum\.ru|muze\.gov\.tr|archive\.org|sites\.google|tripod|geocities", re.I)


def simple(t: str) -> str:
    return " ".join(re.findall(r"\w+", t.lower()))


def sparql(requete: str) -> list[dict]:
    for essai in range(4):
        try:
            r = requests.get(WDQS, params={"query": requete, "format": "json"}, timeout=65,
                             headers={"User-Agent": "ArkeosenaBot/0.1 (recensement mensuel de sources)"})
            if r.status_code == 200:
                return [{k: v["value"] for k, v in l.items()} for l in r.json()["results"]["bindings"]]
            attente = int(r.headers.get("retry-after") or 0) if r.headers.get("retry-after", "0").isdigit() else 0
        except (requests.RequestException, ValueError):
            attente = 0
        time.sleep(max(attente, 5 * (essai + 1)))
    raise RuntimeError("Wikidata ne répond pas")


def recherche(entree: str, limite: str = "max") -> str:
    return ("SERVICE wikibase:mwapi { bd:serviceParam wikibase:endpoint 'www.wikidata.org'; wikibase:api 'Search'; "
            "mwapi:srsearch %s; mwapi:srlimit '%s'; wikibase:limit 'once'. ?i wikibase:apiOutputItem mwapi:title. }" % (entree, limite))


def famille_de(types: str) -> str:
    return next((f for motif, f in TYPES if re.search(motif, types, re.I)), "")


def wikidata(pays: str) -> list[dict]:
    """Organismes archéologiques d'un pays qui ont un site, d'après Wikidata."""
    q, langues = PAYS[pays]
    if re.search(r"hy|be|bg|el|ka|mk|ru|uk|sr", langues):  # l'éditeur ne lit ni le grec, ni le cyrillique, ni l'arménien
        langues = "fr,en," + langues
    fin = ("?i wdt:P856 ?u. FILTER NOT EXISTS { ?i wdt:P576|wdt:P3999 ?fin } "  # ni dissous ni fermé
           "OPTIONAL { ?i wdt:P31 ?t. ?t rdfs:label ?tl FILTER(lang(?tl) = 'en') } "
           f"SERVICE wikibase:label {{ bd:serviceParam wikibase:language '{langues},en,fr,de,mul'. }} }} GROUP BY ?i ?iLabel")
    # Sans cette consigne, Wikidata réordonne la requête et dépasse son délai.
    tete = "SELECT ?i ?iLabel (SAMPLE(?u) AS ?url) (GROUP_CONCAT(DISTINCT ?tl; separator='/') AS ?types) WHERE { hint:Query hint:optimizer 'None'. "
    lignes = sparql(f"{tete} VALUES ?c {{ {CLASSES} }} ?i wdt:P31 ?c; wdt:P17|wdt:P495 wd:{q}. {fin}")
    lignes += sparql(tete + recherche(f"'haswbstatement:P17={q} haswbstatement:P856 ({MOTS})'") + " " + fin)
    sortie = {}
    for l in lignes:
        types, nom, url = l.get("types", ""), l.get("iLabel", ""), l.get("url", "")
        famille = famille_de(types)
        if famille and not HORS_SUJET.search(types + " " + nom) and url.startswith("http") and not re.fullmatch(r"Q\d+", nom):
            sortie.setdefault(l["i"], {"pays": pays, "famille": famille, "nom": nom, "url": url, "priorite": "",
                                       "origine": "Wikidata " + l["i"].rsplit("/", 1)[-1], "langue": langues})
    return list(sortie.values())


def adresses_manquantes(pays: str, fiches: list[dict]) -> list[dict]:
    """Cherche dans Wikidata le site des sources du registre dont on n'a que le nom. Le nom doit concorder."""
    q, langues = PAYS[pays]
    trouvees = []
    for i in range(0, len(fiches), 15):
        lot = {re.sub(r"['\"\\]", " ", re.sub(r"\(.*?\)", " ", f["nom"])).strip(): f for f in fiches[i:i + 15]}
        valeurs = " ".join(f"('{n}' 'haswbstatement:P17={q} haswbstatement:P856 {re.sub(r'[^\w ]', ' ', n)}')" for n in lot)
        lignes = sparql(f"SELECT ?n ?i ?l (SAMPLE(?u) AS ?url) WHERE {{ VALUES (?n ?s) {{ {valeurs} }} {recherche('?s', '8')} ?i wdt:P856 ?u. "
                        "FILTER NOT EXISTS { ?i wdt:P576 [] } ?i rdfs:label|skos:altLabel ?l. } GROUP BY ?n ?i ?l")
        notes: dict[str, tuple] = {}
        for l in lignes:
            note = difflib.SequenceMatcher(None, simple(l["n"]), simple(l["l"])).ratio()
            if " " not in simple(l["n"]) and simple(l["n"]) not in urlparse(l["url"]).netloc.lower():
                continue  # un nom d'un seul mot est trop souvent celui d'un autre
            if note > notes.get(l["n"], (0.84,))[0]:
                notes[l["n"]] = (note, l["url"], l["i"].rsplit("/", 1)[-1])
        for n, (_, url, qid) in notes.items():
            f = lot[n]
            trouvees.append({"pays": pays, "famille": f.get("famille", ""), "nom": f["nom"], "url": url, "priorite": f.get("priorite", ""),
                             "origine": f"registre, adresse Wikidata {qid}", "langue": langues})
    return trouvees


def lire(chemin: Path) -> list[dict]:
    with chemin.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def ecrire(chemin: Path, lignes: list[dict]) -> None:
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(lignes[0]) if lignes else COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(lignes)


def facebook(url: str) -> bool:
    return bool(re.search(r"(?:facebook|instagram|youtube|twitter|x)\.com/|wikipedia\.org", url))


def lister(pays: list[str], anciennete: int) -> None:
    registre = [s for s in sources.reperees() if s.get("pays") in pays and s.get("etat") != "ecartee"]
    connus = {c for s in registre if s.get("url") for c in sources.cles(s)}
    limite = (date.today() - timedelta(days=anciennete)).isoformat()
    lignes = [dict(l, origine="socle", langue=PAYS[l["pays"]][1]) for l in lire(SOCLE) if l["pays"] in pays and l["url"]]
    lignes += [{"pays": s["pays"], "famille": s.get("famille", ""), "nom": s["nom"], "url": s["url"], "priorite": s.get("priorite", ""),
                "origine": "registre", "langue": PAYS[s["pays"]][1]}
               for s in registre if s.get("url") and not facebook(s["url"]) and s.get("teste_le", "") < limite]
    sans = collections.defaultdict(list)
    for s in registre:
        if not s.get("url"):
            sans[s["pays"]].append(s)
    rates = []

    def chercher(tache):
        fonction, p, *reste = tache
        debut = time.monotonic()
        try:
            trouvees = fonction(p, *reste)
        except RuntimeError:
            rates.append(p)
            trouvees = []
        print(f"{p}, {fonction.__name__} : {len(trouvees)} en {time.monotonic() - debut:.0f} s", flush=True)
        return trouvees
    taches = [(wikidata, p) for p in pays if p not in COMPLETS] + [(adresses_manquantes, p, f) for p, f in sans.items()]
    with ThreadPoolExecutor(2) as pool:  # Wikidata n'accepte que quelques requêtes à la fois
        for trouvees in pool.map(chercher, taches):
            lignes += trouvees
    # Revendiqué par la Russie et par un autre pays (Crimée) : gardé dans l'autre pays.
    ailleurs = {l["origine"] for l in lignes if l["origine"].startswith("Wikidata") and l["pays"] != "Russie"}
    lignes = [l for l in lignes if l["pays"] != "Russie" or l["origine"] not in ailleurs]
    # Plusieurs fiches sur un même site : c'est un portail, pas le site de chacun.
    par_site = collections.Counter(urlparse(l["url"]).netloc for l in lignes if l["origine"].startswith("Wikidata"))
    lignes = [l for l in lignes if not l["origine"].startswith("Wikidata")
              or par_site[urlparse(l["url"]).netloc] < 4 and not SANS_NOUVELLES.search(urlparse(l["url"]).netloc)]
    # Une même page ne se sonde qu'une fois ; l'ordre ci-dessus dit qui l'emporte : socle, registre, Wikidata.
    vues, gardees = set(), []
    for l in lignes:
        s = {"id": "", **l}
        cles = {c for c in sources.cles(s) if c}
        if facebook(l["url"]) or cles & vues or (l["origine"].startswith("Wikidata") and cles & connus):
            continue
        if l["origine"] == "socle" and cles & connus and not any(
                r.get("teste_le", "") < limite for r in registre if cles & set(sources.cles(r))):
            continue  # essayée récemment
        vues |= cles
        gardees.append({k: l[k] for k in COLS})
    ecrire(LISTE, gardees)
    print(f"{len(gardees)} sources à essayer :", dict(collections.Counter(l["origine"].split(" Q")[0] for l in gardees)))
    if rates:
        print("Wikidata n'a pas répondu pour :", ", ".join(sorted(set(rates))))


def sonder() -> None:
    lignes = lire(LISTE)

    def encore(r: dict) -> dict:
        """Second essai, plus tard et moins de sites à la fois : un silence passager ne doit pas passer pour un refus."""
        if r["http"] != "injoignable" or introuvable(r) or not sonder_monde.lire(requests.Session(), r["url"])[0]:
            return r
        return sonder_monde.sonder({k: r[k] for k in COLS})
    with ThreadPoolExecutor(64) as pool:
        res = list(pool.map(sonder_monde.sonder, lignes))
    with ThreadPoolExecutor(32) as pool:
        ecrire(RAPPORT, list(pool.map(encore, res)))


def introuvable(r: dict) -> bool:
    return bool(re.search("resolve|name or service", r["erreur"], re.I))


def acces(r: dict) -> str:
    http, err = r["http"], r["erreur"].lower()
    if not r["flux"] and PARE_FEU.search(r["titre_page"]):
        return "Robot refusé"
    if http == "200":
        if not r["flux"]:
            return "Page à lire"
        frais = (date.today() - timedelta(days=183)).isoformat()
        return "Flux actif" if (r["dernier"] or r["date_page"]) >= frais else "Flux à l'arrêt"
    if http in ("202", "307", "401", "403", "406", "418", "429", "473", "503"):
        return "Robot refusé"
    if http in ("404", "410") or introuvable(r):
        return "Adresse à retrouver"
    return "Certificat du site incomplet" if "certificate" in err or "ssl" in err else "Ne répond pas au robot"


def parle_d_archeologie(r: dict) -> bool:
    texte = f"{r['nom']} {r['titre_page']} {r['titres']} {unquote(r['url'])}"
    return bool(sonder_monde.ARCHEO.search(texte)) or int(r["mots_archeo"] or 0) > 0


def priorite(r: dict) -> str:
    """Celle du socle ou du registre ; sinon 2 pour ce qui parle d'archéologie et publie encore, 3 pour le reste."""
    if r["priorite"]:
        return r["priorite"]
    frais = (date.today() - timedelta(days=365)).isoformat()
    return "2" if parle_d_archeologie(r) and max(r["dernier"], r["date_page"]) >= frais else "3"


def remarques(r: dict) -> str:
    n = []
    if SUSPECT.search(r["titre_page"]):
        n.append("Le site semble avoir changé de main ou être hors service : à vérifier")
    elif r["http"] == "200" and r["origine"] != "socle" and not PARE_FEU.search(r["titre_page"]) and not parle_d_archeologie(r):
        n.append("Aucun mot d'archéologie sur la page : à vérifier")
    avant, apres = (urlparse(r[k]).netloc.removeprefix("www.") for k in ("url", "url_finale"))
    if apres and avant.split(".")[-2:] != apres.split(".")[-2:]:
        n.append(f"Renvoie vers {apres}")
    if r["pays"] == "Ukraine" and (apres or avant).endswith(".ru"):
        n.append("Site russe d'un lieu situé en Ukraine : à examiner avant de le suivre")
    if r["origine"].startswith("Wikidata"):
        n.append("Trouvée automatiquement")
    elif "adresse Wikidata" in r["origine"]:
        n.append("Adresse trouvée automatiquement")
    return ". ".join(n)


def meme_organisme(a: dict, b: dict) -> bool:
    """Deux noms d'un même organisme : même site, même famille et un mot distinctif commun (« Archéologie cantonale, Vaud »)."""
    site = [urlparse(x.get("url", "")).netloc.lower().removeprefix("www.") for x in (a, b)]
    mots = [{m for m in sources._simple(x["nom"]).replace("'", " ").split() if len(m) > 4} for x in (a, b)]
    return bool(site[0]) and site[0] == site[1] and a.get("famille") == b.get("famille") and bool(mots[0] & mots[1])


def rapprocher(fiches: list[dict], registre: list[dict]) -> list[dict]:
    """Écarte les nouvelles fiches d'un organisme déjà au registre sous un autre nom ; lui donne leur adresse si la sienne échoue."""
    lisible, gardees = ("Flux actif", "Page à lire"), []
    connus = {c for s in registre for c in sources.cles(s)}
    for f in fiches:
        double = None if connus & set(sources.cles(f)) else next(
            (s for s in registre + gardees if s.get("pays") == f["pays"] and meme_organisme(s, f)), None)
        if double is None:
            gardees.append(f)
        elif f["acces"] in lisible and double.get("acces") not in lisible and not double.get("modifie"):
            double.update({k: f[k] for k in ("url", "flux", "acces", "teste_le") if k in f})
    return gardees


def verser(teste_le: str) -> None:
    lignes = []
    for r in lire(RAPPORT):
        if r["origine"].startswith("Wikidata") and (r["http"] != "200" or SUSPECT.search(r["titre_page"])):
            continue  # une adresse morte trouvée par un robot n'apprend rien à l'éditeur
        etat = acces(r)
        if r["origine"] == "socle" and introuvable(r):
            r["url"] = ""  # l'adresse du socle n'existe pas ou plus : mieux vaut aucune adresse qu'une fausse
        lignes.append({"Pays": r["pays"], "Source": r["nom"], "Adresse": r["url"], "Flux RSS": r["flux"], "Famille": r["famille"],
                       "Priorité": priorite(r), "Accès": etat, "Remarque": remarques(r)})
    registre = sources.reperees()
    avant = collections.Counter(s.get("pays") for s in registre)
    fiches = [f for l in lignes if (f := imp.convertir(l, "", "Recensement automatique", teste_le))]
    fiches = rapprocher(fiches, registre)
    print("%d ajoutées, %d complétées" % imp.verser(registre, fiches))
    sources._ecrire(sources.REPEREES, registre)
    sources.publier_catalogue()
    print("\n| Pays | Nouvelles | Total | Flux actif | Page à lire |\n|---|---|---|---|---|")
    for p in PAYS:
        du_pays = [s for s in registre if s.get("pays") == p]
        etats = collections.Counter(s.get("acces") for s in du_pays)
        print(f"| {p} | {len(du_pays) - avant[p]} | {len(du_pays)} | {etats['Flux actif']} | {etats['Page à lire']} |")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("etape", choices=["lister", "sonder", "verser"])
    a.add_argument("--pays", default="", help="séparés par des virgules ; tous par défaut")
    a.add_argument("--anciennete", type=int, default=80, help="jours au bout desquels une source est essayée de nouveau")
    a.add_argument("--teste-le", default=date.today().isoformat())
    o = a.parse_args()
    choisis = [p.strip() for p in o.pays.split(",") if p.strip()] or list(PAYS)
    if inconnus := set(choisis) - set(PAYS):
        a.error("pays inconnu : " + ", ".join(sorted(inconnus)))
    {"lister": lambda: lister(choisis, o.anciennete), "sonder": sonder, "verser": lambda: verser(o.teste_le)}[o.etape]()
