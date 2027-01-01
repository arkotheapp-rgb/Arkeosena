"""Veille des pages sans flux : musées et sources ajoutées dans la page d'administration.

Chaque page est lue au plus une fois par jour. Les contenus déjà vus sont notés dans `data/sources_vues.json` ;
seuls les nouveaux sont examinés, puis :
- une actualité rejoint « À trier », comme celles des flux RSS ;
- une exposition en cours ou à venir devient une fiche « à compléter » de l'onglet Expositions, avec ses dates ;
- le reste (visites, ateliers, informations pratiques, expositions terminées…) est écarté.

À la première lecture d'une page, seuls sont proposés les contenus datés : le reste est sans doute ancien.
"""
from __future__ import annotations

import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import feedparser
import requests

import collect
import expositions
import pages
import sources

VUES = collect.BASE / "data" / "sources_vues.json"
RELIRE_APRES = timedelta(hours=20)
# Par collecte ; le surplus attend la suivante. Marc doit pouvoir relire ce qui arrive.
ARTICLES_MAX, EXPOS_MAX = 20, 40
DETAILS_MAX = 12  # pages de contenu ouvertes par source et par lecture
AGE_MAX = timedelta(days=90)  # comme pour les flux RSS

# Sujets d'archéologie sans ambiguïté : « art roman », « romantique » ou « paléontologie » n'en sont pas.
RE_ARCHEO = re.compile(
    r"archéo|archeo|préhist|protohist|paléolith|néolith|mésolith|âges? d(?:u|e la|es) (?:bronze|fer|pierre|métaux)|gaulois|"
    r"\bcelt(?:e|iq)|gallo-romain|\bromaine?s?\b|\bantiqu(?:e|ité)|égypt|\bmomies?\b|pharaon|étrusque|mérovingien|carolingien|"
    r"viking|néandert|\bsapiens\b|\bfouilles\b|vestiges?\b|mégalith|dolmen|menhir|mosaïques?\b|nécropole|sépulture|oppidum|amphore|"
    # Les ministères étrangers écrivent dans leur langue ; la traduction ne vient qu'après ce tri.
    r"archaeolog|archäolog|arqueol|arqueòl|arkeolo|arkæolog|arheolo|arxeolo|régész|археол|αρχαιολ|հնագիտ|არქეოლ|fornleif|"
    r"pr[eä]hist|prähist|neolit|paleolit|mesolit|megalit|ne[ck]ropol|bronze age|iron age|bronzezeit|eisenzeit|römerzeit|"
    r"excavati|excavaci|escavaç|ausgrabung|opgraving|\bscavi\b|yacimiento|jaciment|wykopalisk|vykopáv|ásatás|săpătur|"
    r"fornlämning|fornminne|fortidsminne|fortidsminde|oldtid|muinais|gërmime|antik kent|höyük|tümülüs|kazılar|"
    r"gräberfeld|pfahlbau|steinzeit|\bkelt(?:en|isch)|νεκροταφ|νεκρόπολ|\bτάφ(?:ος|οι|ου|ων)\b|ψηφιδωτ|μυκηνα|μινωικ|νεολιθ|προϊστορ|"
    r"ανασκαφ|раскоп|розкоп|разкоп|ископав|"
    r"\bscavo\b|\bcolombari|\bmausole[io]\b|\bmansio\b|\betrusc|\bnuragh|\bnuragic|\bmosaic[oi]\b|\banfiteatro|\btomba\b|\brelitto\b|\breperti\b|\bmessapic|\bsannitic|"
    r"\b(?:età|epoca|villa|città|strada|domus|fonderia|terme|via \w+) (?:romane?|romana|greca|imperiale|repubblicana)\b|"
    # Espagnol, catalan et galicien.
    r"xacement|escavaci[óo]n|necr[óò]pol|neol[íi]tic|paleol[íi]tic|mesol[íi]tic|calcol[íi]tic|megal[íi]tic|d[óo]lmen|\bmosaic(?:os|s)\b|\bart[e]? rupestre|"
    r"(?:pinturas|pintures|grabados|gravats) rupestres|\bedad(?:e)? d(?:el|o|e los) (?:bronce|hierro|cobre|ferro|metales)|\bedat del (?:bronze|ferro|coure)|"
    r"\b[íi]beros\b|\bibers\b|tart[ée]ss|tartési|fenici[oa]s?\b|p[úu]nic[oa]s?\b|visigod|andalus[íi]|talai[oò]t|talay[oó]t|\bcastros\b|castrex|guanche|benahoarit|\bimperi[o]? rom(?:ano|à)\b|"
    r"\b(?:villa|vil·la|vila|ciudad|ciutat|cidade|[ée]poca|teatro|teatre|puente|calzada|muralla|termas|termes|acueducto|domus|campamento|campament|asentamiento|restos|"
    r"estatua|horno|alfar\w*|[áà]nfora) rom(?:an[oa]s?|à|anes|ans)\b|"
    # Allemand.
    r"\bgrabung(?:en|s\w+)?\b|bodendenkm[aä]l|bodenfund|\bfundst(?:ück|ell|ätt)|\bfund des monats|grabhügel|hügelgr[aä]b|gr[aä]bfund|brandgr[aä]b|urnengr[aä]b|fürstengr[aä]b|königsgr[aä]b|"
    r"hortfund|münzschatz|münzfund|schatzfund|moorleiche|schiffswrack|einb[aä]um|ringwall|\burgeschicht|\bfrühgeschicht|latènezeit|hallstattzeit|kupferzeit|"
    r"\brömer(?:lager|kastell|stra(?:ß|ss)e|stadt|villa)?\b|\brömisch(?!-kath)(?:e[nrsm]?)?\b(?! reich)|\bkastells?\b|\blimes\b|merowing|karoling|ottonisch|al[ae]mannisch|\bgermanen\b|\bwikinger|"
    r"höhlenmalerei|venusfigur|faustkeil|bestattungs(?:br[aä]uch|sitte)|metallzeit|spätantike|doppeläxte|grobkeramik|steinzeitlich|"
    # Anglais. « roman » seul est aussi un mot français et allemand.
    r"\bexcavated?\b|\bunearth|anglo-saxon|\bhoards?\b|hill-?forts?\b|\bbrochs?\b|\bcrannogs?\b|\bpict(?:s|ish)\b|\bstone age (?!au\b)\w|\bstone circle|\bhenge\b|stonehenge|\blong barrow|\bround barrow|burial (?:ground|mound|site|chamber)|"
    r"\bring-?forts?\b|\bogham\b|\bfulacht|\bbog (?:bod(?:y|ies)|butter)\b|\bburnt mounds?\b|\bhigh cross(?:es)?\b|monastic (?:site|settlement|enclosure)|"  # Irlande
    r"\b(?:chambered|passage|portal|wedge|court) (?:tomb|cairn)|shipwreck|neanderthal|palaeolith|medieval (?:village|hamlet|settlement|cemetery|burial|graves?)|\bwreck site|roundhouse|hunter-gatherer|\bancient dna\b|\bromano-british|hadrian.s wall|antonine wall|"
    r"\broman(?:[- ]era)? (?:britain|scotland|wales|emperor|villas?|forts?|fortress|towns?|cit(?:y|ies)|roads?|coins?|temple|cemeter(?:y|ies)|burials?|graves?|settlements?|baths?|bathhouse|army|empire|period|world|frontier|soldiers?|pottery|kilns?|remains|mosaics?|site|farmstead|finds?|artefacts?|objects?|sculpture|altar|times)\b", re.I)
# Le nom d'un musée ou d'un service ne dit rien du sujet de la page.
RE_ENSEIGNE = re.compile(r"(?:musées?|site|parc|service|centre|crypte|beaux-arts et|histoire et|art et)\s+(?:\w+\s+)?(?:d.|de (?:la )?)?"
                         r"(?:archéo\w*|préhist\w*|gallo-romaine?|antiques?|antiquités?)|"
                         r"archeologia,? belle arti(?: e|,) paesaggio|(?:parc(?:o|hi)|muse[oi]) archeologic[oi]|"
                         r"(?:conjuntos?|parques?|parcs?) (?:nacional )?arqueol[óoò]gic[os]*(?: y etnol[óo]gico)?|"
                         r"archäologische[nrs]? (?:(?:frei\w+|landes|staats)?(?:museum|museums|sammlung|park)s?|landesamt\w*|gesellschaft)\b|archäologie(?:park|museum)\w*|"
                         r"(?:museum|museums|institut|instituts|seminar) für (?:archäologie|(?:ur|vor)- und frühgeschicht\w*)|"
                         r"römer(?:kastell saalburg|museum)|(?:römische )?villa borg|keltenwelt(?: am glauberg)?", re.I)
RE_EXPO = re.compile(r"\bexpo(?:sition)?s?\b", re.I)
RE_PAS_EXPO = re.compile(
    r"\bvisites?\b|atelier|conférence|vernissage|finissage|\bstages?\b|animation|spectacle|concert|permanente|appel à|concours|"
    r"billet|nocturne|archives|passées?$|précédentes|livret|catalogue|réserv|rencontre|démontage|montage|virtuelle|location|louer|"
    r"à emprunter|en famille|fermé|fermeture|programm|saison culturelle|parcours permanent|collections?$|salles? d.expositions?$", re.I)
# Vie d'un musée : ce ne sont pas des nouvelles de l'archéologie.
RE_EVENEMENT = re.compile(
    r"\b(?:recrut|offres? d.emploi|stages?\b|postes?\b|conférence|participe|rendez-vous|formation|invit|expo|vacances|ateliers?\b|"
    r"visites?\b|animation|colloque|rencontre|nocturne|concert|spectacle|théâtre\b|festival|journées?\b|nuits?\b|noël|fêtes?\b|famil|"
    r"enfants?\b|jeune public|scolaire|programm|agenda|saison|horaires|ouvert(?:ure|s|es|e)?\b|fermé|fermeture|réouverture|billet|tarif|gratuit|"
    r"boutique|newsletter|lettre\b|gazette|inscri|bénévol|mécén|dons?\b|appel\b|concours|v(?:œ|oe)ux|vernissage|anniversaire|ouvrage|"
    r"livre|parution|dédicace|podcast|vidéo|escape|jeux?\b|canicule|travaux|réserv|mentions|accessibilité|partenaire|label|prix\b|"
    r"week-end|dimanche|samedi|mercredi|été\b|estival|printemps|automne|hiver|pâques|halloween|carnaval|cinéma|film|lecture|dégustation|"
    r"marché|temps forts?|calendrier|brocante|balade|randonnée|reconstitution|démonstration|chasse|enquête|assemblée générale|conseil municipal)", re.I)


def aujourdhui() -> str:
    return date.today().isoformat()


def _archeo(titre: str, chapo: str, texte: str = "") -> bool:
    if RE_ARCHEO.search(RE_ENSEIGNE.sub(" ", f"{titre} {chapo}")):
        return True
    return len(RE_ARCHEO.findall(RE_ENSEIGNE.sub(" ", texte))) >= 3


class Lecteur:
    """Lit les pages d'un même site, l'une après l'autre, en respectant son fichier robots.txt."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = collect.UA
        self.robots: dict[str, RobotFileParser] = {}

    def lire(self, url: str) -> bytes:
        u = urlparse(url)
        racine = f"{u.scheme}://{u.netloc}"
        if racine not in self.robots:
            regles = RobotFileParser()
            try:
                r = self.session.get(racine + "/robots.txt", timeout=15)
                regles.parse(r.text.splitlines() if r.ok and "<html" not in r.text[:500].lower() else [])
            except requests.RequestException:
                regles.parse([])
            self.robots[racine] = regles
        if not self.robots[racine].can_fetch(collect.UA, url):
            raise PermissionError("le site refuse la lecture automatique")
        time.sleep(.5)
        r = self.session.get(url, timeout=25)
        r.raise_for_status()
        if "pdf" in r.headers.get("Content-Type", "").lower():
            raise ValueError("cette adresse mène à un PDF")
        return r.content


def message(exc: Exception) -> str:
    """Raison d'un échec, en clair pour la page d'administration."""
    if isinstance(exc, requests.HTTPError):
        code = exc.response.status_code
        return {401: "le site refuse la lecture automatique (401)", 403: "le site refuse la lecture automatique (403)",
                404: "page introuvable (404)", 410: "page supprimée (410)", 429: "trop de demandes, à réessayer (429)"}.get(
                    code, f"erreur du site ({code})")
    if isinstance(exc, requests.exceptions.SSLError):
        return "certificat de sécurité du site invalide"
    if isinstance(exc, requests.Timeout):
        return "le site ne répond pas"
    if isinstance(exc, requests.ConnectionError):
        return "site injoignable"
    return str(exc)[:120] or type(exc).__name__


def _items(s: dict, lecteur: Lecteur) -> tuple[list[dict], str]:
    """Contenus de la page, et le flux RSS utilisé à sa place s'il y en a un."""
    contenu, flux = lecteur.lire(s["url"]), ""
    if not contenu.lstrip()[:200].lower().startswith((b"<?xml", b"<rss", b"<feed")) and s["usage"] == "actualites":
        flux = pages.flux_declare(contenu, s["url"])
        if flux:
            try:
                essai = lecteur.lire(flux)
                if feedparser.parse(essai).entries:
                    contenu = essai
                else:
                    flux = ""
            except Exception:  # flux annoncé mais absent : on lit la page
                flux = ""
    if flux or contenu.lstrip()[:200].lower().startswith((b"<?xml", b"<rss", b"<feed")) and feedparser.parse(contenu).entries:
        items = collect.depuis_rss({**s, "facebook": False}, contenu)
        return [{**i, "date": i["date"][:10], "texte": i["contenu"]} for i in items if i["titre"] and i["lien"]], flux or s["url"]
    items = pages.extraire(contenu, s["url"])
    if not items and len(contenu) < 1000:  # page réduite à un message du pare-feu du site
        raise PermissionError("le site refuse la lecture automatique")
    return items, ""


def _completer(it: dict, lecteur: Lecteur) -> None:
    """Ouvre la page du contenu pour y trouver ses dates et son texte."""
    try:
        d = pages.detail(lecteur.lire(it["lien"]))
    except Exception as exc:
        it["detail"] = message(exc)
        return
    it["detail"] = "lu"
    it["parution"] = d["parution"]
    if not it.get("fin") and (d["fin"] or not it.get("debut")):
        it["debut"], it["fin"] = d["debut"] or it.get("debut", ""), d["fin"]
    it["chapo"] = it["chapo"] or d["chapo"]
    if len(d["texte"]) > len(it.get("texte", "")):
        it["texte"] = d["texte"]


def classer(s: dict, it: dict, premiere: bool, ouvrir) -> tuple[str, str]:
    """(« expo », « article » ou « », raison). `ouvrir(it)` complète le contenu d'après sa page."""
    titre, jour = it["titre"], aujourdhui()
    filtre = s.get("filtre", False)
    it["debut"], it["fin"] = pages.dates_exposition(it["texte"][:1500])
    annonce_expo = bool(RE_EXPO.search(titre) or RE_EXPO.search(urlparse(it["lien"]).path.replace("_", " ").replace("-", " ")) and s["usage"] == "agenda"
                        or s["usage"] == "agenda" and re.match(r"\W*expositions?\b", it["texte"], re.I))
    if s["usage"] == "expositions" or annonce_expo:
        if RE_PAS_EXPO.search(titre):
            return "", "pas une exposition temporaire"
        if it["fin"] and it["fin"] < jour:
            return "", "exposition terminée"
        if not it["fin"] or not it["chapo"] or (filtre and not _archeo(titre, it["chapo"])):
            ouvrir(it)
        if it["fin"] and it["fin"] < jour:
            return "", "exposition terminée"
        if filtre and not _archeo(titre, it["chapo"], it["texte"]):
            return "", "hors archéologie"
        if it["fin"]:
            if it["debut"] and date.fromisoformat(it["fin"]) - date.fromisoformat(it["debut"]) < timedelta(days=7):
                return "", "événement court"
            return "expo", "en cours ou à venir"
        if it["debut"] and it["debut"] > (date.today() - timedelta(days=120)).isoformat():
            return "expo", "date de fin inconnue"
        if s["usage"] == "expositions" and not it["debut"] and not premiere:
            return "expo", "dates inconnues"
        return "", "exposition sans dates"
    if s["usage"] != "actualites":
        return "", "rendez-vous"
    # Un ministère annonce aussi ses découvertes à l'occasion d'une visite : le titre dit alors qu'il s'agit d'archéologie.
    annonce = s.get("origine") == "ajout" and _archeo(titre, "")
    if RE_EVENEMENT.search(titre) and not annonce or collect.EXCLURE_TITRES.search(titre):
        return "", "vie du musée"
    texte = f"{titre} {it['chapo']}"
    if filtre == "strict" and not collect.contient(texte.lower(), collect.MOTS_STRICTS) or filtre is True and not _archeo(titre, it["chapo"]):
        return "", "hors archéologie"
    if not it.get("date") or it["date"] > jour:
        ouvrir(it)
        it["date"] = it.get("parution", "") if it.get("parution", "") <= jour else ""
    if not it["date"]:
        return ("", "sans date, vu à la première lecture") if premiere else ("article", "nouveau, sans date")
    age = date.today() - date.fromisoformat(it["date"])
    if age > AGE_MAX:
        return "", "trop ancien"
    return "article", "récent"


def cle(it: dict) -> str:
    return collect.identifiant(pages.cle_lien(it["lien"]))


def lire_source(s: dict, vues: set[str], premiere: bool, lecteur: Lecteur) -> dict:
    """Lit une page et classe ses nouveautés. Ne lève jamais d'erreur."""
    res = {"source": s, "examines": [], "etat": {"lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds")}}
    try:
        items, flux = _items(s, lecteur)
    except Exception as exc:
        res["etat"]["erreur"] = message(exc)
        return res
    if flux and flux != s["url"]:
        res["etat"]["flux"] = flux
    res["etat"]["nb"] = len(items)
    if not items:
        res["etat"]["erreur"] = "aucun contenu reconnu sur cette page"
    ouvertes = 0

    def ouvrir(it: dict) -> None:
        nonlocal ouvertes
        if ouvertes < DETAILS_MAX and "detail" not in it:
            ouvertes += 1
            _completer(it, lecteur)

    for it in items:
        if cle(it) in vues:
            continue
        try:
            genre, raison = classer(s, it, premiere, ouvrir)
        except Exception as exc:  # une page inattendue ne bloque pas les autres
            genre, raison = "", f"illisible : {message(exc)}"
        res["examines"].append((genre, raison, it))
    return res


def _simplifier(t: str) -> str:
    return re.sub(r"\W+", " ", sources._simple(re.sub(r"\[[^\]]*\]|\bexpositions?\b(?: temporaire)?", " ", t, flags=re.I))).strip()


def titre_expo(t: str) -> str:
    """« Du 12 juin au 17 janvier 2027 Exposition temporaire "Mémoires" » -> « Mémoires »."""
    court = re.sub(r"^\W*(?:du |jusqu.au )?(?:\d[^\"«“]{0,60}\d{4}\W+)?(?:nouvelle )?(?:grande )?exposition(?: temporaire| itinérante)?\s*(?:[\]:–—|-]\s*|(?=[\"«“]))",
                   "", t, flags=re.I).strip()
    m = re.fullmatch(r"[\"«“]\s*([^\"»”]+?)\s*[\"»”]", court)
    return (m.group(1) if m else court) if len(court) > 3 else t


def fiche_expo(s: dict, it: dict) -> dict:
    """Fiche à compléter dans la page d'administration, au format de expositions.py."""
    e = {c: "" for c in (*expositions.CHAMPS, "communique")}
    return e | {"id": cle(it), "titre": titre_expo(it["titre"]),
                "source": s["nom"], "lien": it["lien"], "lieu": s["lieu"], "ville": s["ville"], "pays": s.get("pays") or ("France" if s.get("zone") == "France" else ""),
                "debut": it["debut"], "fin": it["fin"], "periode": collect.detecter_periode(f"{it['titre']} {it['chapo']}") or "Non précisée",
                "origine": "collecte"}


def fiche_article(s: dict, it: dict) -> dict:
    texte = f"{it['titre']} {it['chapo']}"
    return {"id": collect.identifiant(it["lien"]), "source_id": s["id"], "source": s["nom"], "titre": it["titre"][:200],
            "chapo": collect.texte_propre(it["chapo"] or it["texte"]), "lien": it["lien"], "date": it.get("date", ""), "image": it.get("image", ""),
            "contenu": it["texte"][:3000], "zone": collect.detecter_zone(texte, s.get("zone", "France")), "periode": collect.detecter_periode(texte),
            "credit_image": "", "statut": "a_valider", "collecte_le": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def collecter(regles: dict, connus: set[str], expos_connues: list[dict], essai: bool = False) -> dict:
    """Lit les pages à relire. Rend les fiches à proposer, l'état des sources, et de quoi noter ce qui a été vu."""
    etats, journal = ({}, {}) if essai else (sources.etats(), sources._json(VUES, {}))
    maintenant = datetime.now(timezone.utc)
    par_site: dict[str, list[dict]] = {}
    for s in sources.toutes():
        if s["type"] != "page" or not sources.suivie(s["id"], s["actif"], regles):
            continue
        e = etats.get(s["id"], {})
        if e.get("url") == s["url"] and e.get("lu_le") and not e.get("reste") and maintenant - datetime.fromisoformat(e["lu_le"]) < RELIRE_APRES:
            continue
        par_site.setdefault(urlparse(s["url"]).netloc.removeprefix("www."), []).append(s)

    def premiere(s: dict) -> bool:
        # Une page dont l'adresse a changé, ou jamais lue avec succès, repart de zéro.
        return s["id"] not in journal or etats.get(s["id"], {}).get("url") != s["url"]

    def lire_site(liste: list[dict]) -> list[dict]:
        lecteur = Lecteur()
        return [lire_source(s, set(journal.get(s["id"], [])), premiere(s), lecteur) for s in liste]

    with ThreadPoolExecutor(12) as pool:
        lectures = [r for lot in pool.map(lire_site, par_site.values()) for r in lot]

    liens_expos = {pages.cle_lien(e["lien"]) for e in expos_connues if e.get("lien")}
    titres_expos = {(_simplifier(e.get("titre", "")), sources._simple(e.get("ville", ""))) for e in expos_connues}
    articles, expos, rapport = [], [], []
    lectures.sort(key=lambda r: list(sources.USAGES).index(r["source"]["usage"]) != 1)  # la page Expositions d'abord : ses fiches sont plus complètes
    for r in lectures:
        s, etat = r["source"], r["etat"]
        vus, proposes = [], 0
        for genre, raison, it in r["examines"]:
            if genre and collect.exclu_par_regles(regles, s["id"], it["titre"]):
                genre, raison = "", "mot écarté par l'éditeur"
            if genre == "expo":
                double = (_simplifier(it["titre"]), sources._simple(s["ville"]))
                if pages.cle_lien(it["lien"]) in liens_expos or double in titres_expos:
                    genre, raison = "", "exposition déjà connue"
                elif len(expos) >= EXPOS_MAX and not essai:
                    etat["reste"] = True
                    continue
                else:
                    liens_expos.add(pages.cle_lien(it["lien"]))
                    titres_expos.add(double)
                    expos.append(fiche_expo(s, it))
                    proposes += 1
            elif genre == "article":
                if collect.identifiant(it["lien"]) in connus:
                    genre, raison = "", "article déjà connu"
                elif (_simplifier(it["titre"]), sources._simple(s["ville"])) in titres_expos:
                    genre, raison = "", "exposition déjà connue"
                elif len(articles) >= ARTICLES_MAX and not essai:
                    etat["reste"] = True
                    continue
                else:
                    connus.add(collect.identifiant(it["lien"]))
                    articles.append(fiche_article(s, it))
                    proposes += 1
            # Page du contenu en panne : on réessaiera, sauf à la première lecture, où rien d'incertain n'est proposé.
            if genre or premiere(s) or it.get("detail", "lu") == "lu":
                vus.append(cle(it))
            rapport.append({"source": s["id"], "nom": s["nom"], "filtre": s["filtre"], "genre": genre, "raison": raison, "titre": it["titre"], "date": it.get("date", ""),
                            "debut": it.get("debut", ""), "fin": it.get("fin", ""), "lien": it["lien"]})
        etat["proposes"] = proposes
        if etat.get("nb"):
            avant = [] if premiere(s) else journal.get(s["id"], [])
            journal[s["id"]] = (vus + avant)[:400]
        print(f"[{s['id']}] {etat.get('nb', 0)} lus, {proposes} proposé(s)" + (f" : {etat['erreur']}" if etat.get("erreur") else ""),
              file=sys.stderr if etat.get("erreur") else sys.stdout)
    return {"articles": articles, "expos": expos, "etats": {r["source"]["id"]: r["etat"] for r in lectures}, "vues": journal, "rapport": rapport,
            "sources": [r["source"] for r in lectures]}


def oublier(lecture: dict, expo: dict) -> None:
    """Retire une exposition de ce qui a été vu : elle sera proposée de nouveau."""
    vu = expo["id"]
    for sid, vus in lecture["vues"].items():
        if vu in vus:
            vus.remove(vu)
            if sid in lecture["etats"]:
                lecture["etats"][sid]["reste"] = True
