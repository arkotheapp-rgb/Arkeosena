"""Sources : tout ce que la collecte suit, réuni pour la rubrique « Sources » de la page d'administration.

Quatre origines :
- « liste » : `sources.yaml` ;
- « facebook » : les pages du flux Facebook groupé, chacune étant une source à part entière ;
- « musee » : les pages actualités, expositions et agenda de la base des musées (`musees.charger()`) ;
- « ajout » : les pages ajoutées par l'éditeur, dans `data/sources_ajoutees.json`.

`data/regles.json` dit ce que l'éditeur a suspendu (`sources_ignorees`, aussi rempli par « Ne plus suivre cette
source ») ou activé alors que la source est en pause par défaut (`sources_reactivees`). `data/sources.json` est le
catalogue lu par la page d'administration, avec le résultat de la dernière lecture : ne pas le corriger à la main.

`data/sources_reperees.json` est le registre des sources repérées, suivies ou non : pays, priorité, accès constaté,
remarque. La collecte ne le lit pas. Une source suivie y est reconnue à son identifiant ou à son adresse ; les autres
forment les onglets « À brancher » et « Écartées ». `tools/importer_sources.py` y verse un tableau.
Lancé par issues.py quand la page d'administration pose l'étiquette « modifier » sur une issue « source ».
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from urllib.parse import unquote, urlparse

import yaml

import collect
import musees

CATALOGUE = collect.BASE / "data" / "sources.json"
AJOUTS = collect.BASE / "data" / "sources_ajoutees.json"
REPEREES = collect.BASE / "data" / "sources_reperees.json"
MARQUE = "<!-- arkeosena:source "
RE_SOURCE = re.compile(r"<!-- arkeosena:source (\{.*?\}) -->", re.S)
# Mêmes valeurs dans admin/validation.html
USAGES = {"actualites": "Actualités", "expositions": "Expositions", "agenda": "Agenda"}
# Là où l'organisme publie vraiment ses nouvelles : certains n'alimentent plus que leur page Facebook ou Instagram.
CANAUX = {"site": "Site", "facebook": "Facebook", "instagram": "Instagram"}
# Ce qu'a donné l'essai de lecture d'une source repérée. Mêmes valeurs dans admin/validation.html
ACCES = ["Flux actif", "Page à lire", "Passe par RSS.app", "Pas encore testé", "Flux à l'arrêt", "Certificat du site incomplet",
         "Robot refusé", "Ne répond pas au robot", "Adresse à retrouver"]
EUROPE = set("""Albanie Allemagne Andorre Arménie Autriche Azerbaïdjan Belgique Biélorussie Bosnie-Herzégovine Bulgarie Chypre Croatie
Danemark Espagne Estonie Finlande Géorgie Grèce Hongrie Irlande Islande Italie Kosovo Lettonie Liechtenstein Lituanie Luxembourg
Macédoine_du_Nord Malte Moldavie Monaco Monténégro Norvège Pays-Bas Pologne Portugal Roumanie Royaume-Uni Russie Saint-Marin Serbie
Slovaquie Slovénie Suède Suisse Tchéquie Turquie Ukraine Vatican Gibraltar Guernesey Jersey Île_de_Man Îles_Féroé""".split())
FILTRES = {"non": False, "oui": True, "strict": "strict"}
ETAT = ["lu_le", "nb", "proposes", "erreur", "reste", "flux"]  # résultat de la dernière lecture


def _json(chemin, defaut):
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else defaut


def _ecrire(chemin, contenu) -> None:
    chemin.write_text(json.dumps(contenu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# --- Musées ---

_MOTS_MUSEE = re.compile(r"mus(?:ee|eum|eo|al|at)|archeo|prehist|grotte|neandert|tumulus|megalith|menhir|crypte")
_MOTS_VAGUES = set("musee musees archeologique archeologiques archeologie site departemental departementale municipal municipale "
                   "gallo romain romaine histoire prehistoire parc centre interpretation regional national antique nationale "
                   "collection collections maison beaux jardin".split())


def _simple(t: str) -> str:
    return unicodedata.normalize("NFD", unquote(t).lower()).encode("ascii", "ignore").decode()


def page_propre(m: dict, url: str) -> bool:
    """Vrai si la page est celle d'un musée, faux si c'est celle d'une commune ou d'un office de tourisme."""
    u = urlparse(url)
    adresse = _simple(u.netloc + u.path)
    if _MOTS_MUSEE.search(adresse):
        return True
    mots = {x for x in re.split(r"[^a-z0-9]+", _simple(m["nom"])) if len(x) > 4} - _MOTS_VAGUES
    if m["type"] != musees.TYPES[1]:  # un site archéologique porte souvent le nom du lieu ; un musée, celui de sa commune
        mots -= set(re.split(r"[^a-z0-9]+", _simple(m["ville"])))
    return any(x in _simple(u.netloc).replace("-", "") for x in mots)


def nom_musee(m: dict) -> str:
    return m["nom"] if _simple(m["ville"]) in _simple(m["nom"]) else f"{m['nom']} ({m['ville']})"


def des_musees() -> list[dict]:
    import veille
    from pages import cle_lien
    sortie, vues = [], set()
    for m in musees.charger():
        for usage in USAGES:
            url = (m.get("rss") if usage == "actualites" else "") or m.get(usage) or ""
            # Plusieurs musées d'une même ville partagent parfois une page, et un musée la même pour deux usages.
            if not re.match(r"https?://", url) or cle_lien(url) in vues:
                continue
            vues.add(cle_lien(url))
            propre = page_propre(m, url)
            # Une ville qui réunit ses musées sur un même site y mêle beaux-arts et archéologie ; un musée d'histoire aussi.
            archeo = (m["type"] == musees.TYPES[1] or m["type"] == musees.TYPES[0] and bool(veille.RE_ARCHEO.search(m["nom"]))) \
                and not re.search(r"(?:^|[./-])musees[./-]", _simple(url).split("//")[-1])
            # Les actualités d'un musée parlent surtout de sa vie : on n'y garde que ce qui touche à l'archéologie.
            archeo = archeo and usage != "actualites"
            sortie.append({"id": f"{m['id']}-{usage}", "nom": nom_musee(m), "type": "page", "url": url, "usage": usage,
                           "zone": zone_du_pays(m["pays"]), "pays": m["pays"], "origine": "musee", "musee": m["id"], "lieu": m["nom"], "ville": m["ville"],
                           "filtre": False if propre and archeo else True if propre else "strict", "actif": True})
    return sortie


# --- Registre des sources repérées ---

def reperees() -> list[dict]:
    return _json(REPEREES, [])


def zone_du_pays(pays: str) -> str:
    return "France" if pays == "France" else "Europe" if pays.replace(" ", "_") in EUROPE else "Monde"


def _hote(url: str) -> str:
    """Le nom du site si l'adresse est sa page d'accueil, sinon une chaîne vide."""
    u = urlparse(url)
    accueil = re.fullmatch(r"/?(?:[a-z]{2}(?:[-_][a-z]{2})?/?)?(?:(?:index|inicio|home|accueil|default)(?:\.\w+)?/?)?", u.path, re.I)
    return u.netloc.lower().removeprefix("www.") if accueil and not u.query else ""


def cles(s: dict) -> list[str]:
    """Ce qui identifie une source repérée : son identifiant, ses adresses, son nom dans son pays."""
    from pages import cle_lien
    adresses = [a for a in (s.get("url"), s.get("flux")) if a]
    nom = _simple(s["nom"])
    if len(re.findall(r"\w", nom)) < len(re.findall(r"\w", s["nom"])) / 2:  # grec, cyrillique… : rien n'en resterait
        nom = s["nom"].lower()
    return [s["id"], *(cle_lien(a).lower() for a in adresses), *(h for a in adresses if (h := _hote(a))),
            f"{s.get('pays', '')}|{nom}"]


def rapprocher(catalogue: list[dict]) -> None:
    """Note dans chaque source suivie les fiches du registre qu'elle couvre, et en reprend pays, famille et priorité."""
    from pages import cle_lien
    registre = reperees()
    par_cle: dict[str, list[dict]] = {}
    for r in registre:
        for c in cles(r):
            par_cle.setdefault(c, []).append(r)
    connus = {r["pays"] for r in registre if r.get("pays")} | {p.replace("_", " ") for p in EUROPE}
    for s in catalogue:
        # Le site d'une ville porte aussi la page de son musée : suivre l'une n'est pas suivre l'autre.
        hote = "" if s["origine"] in ("musee", "facebook") else urlparse(s["url"]).netloc.lower().removeprefix("www.")
        pays, _, nom = s["nom"].partition(" : ")
        fiches = {r["id"]: r for c in (s["id"], cle_lien(s["url"]).lower(), hote, f"{pays}|{_simple(nom)}" if nom else "")
                  if c for r in par_cle.get(c, [])}
        if fiches:
            s["reperees"] = list(fiches)
        debut = re.split(r" : |, ", s["nom"])[0]
        pays = next((r["pays"] for r in fiches.values() if r.get("pays")), "") or (debut if debut in connus else "") \
            or s.get("pays") or ("France" if s.get("zone") == "France" else "")
        s.update({k: x for k, x in (("pays", pays), *((k, next((r[k] for r in fiches.values() if r.get(k)), ""))
                                                      for k in ("famille", "priorite"))) if x})


# --- Catalogue ---

def toutes() -> list[dict]:
    """Toutes les sources, avec leurs réglages par défaut. Les pages Facebook restent dans leur flux groupé."""
    liste = yaml.safe_load((collect.BASE / "sources.yaml").read_text(encoding="utf-8"))["sources"]
    liste = [{"origine": "liste", "usage": "actualites", **s, "actif": s.get("actif", True)} for s in liste]
    ajouts = [{**a, "type": "page", "origine": "ajout", "lieu": a["nom"], "ville": "", "actif": True,
               "filtre": FILTRES[a["filtre"]]} for a in _json(AJOUTS, [])]
    return liste + ajouts + des_musees()


def suivie(sid: str, defaut: bool, regles: dict) -> bool:
    return sid not in regles.get("sources_ignorees", []) and (defaut or sid in regles.get("sources_reactivees", []))


def etats() -> dict[str, dict]:
    return {s["id"]: s for s in _json(CATALOGUE, [])}


def publier_catalogue(lectures: dict[str, dict] | None = None) -> None:
    """Réécrit le catalogue. `lectures` : résultats de la collecte en cours, par source."""
    anciens, lectures = etats(), lectures or {}
    sortie = []
    for s in toutes():
        lignes = [s]
        if s.get("facebook"):
            lignes += [{"id": f"fb-{str(p).lower()}", "nom": v["nom"], "url": f"https://www.facebook.com/{p}", "usage": "actualites", "canal": "facebook",
                        "origine": "facebook", **({"note": v["note"]} if v.get("note") else {}), "filtre": s.get("filtre", False), "actif": s["actif"], "flux_groupe": s["id"], "zone": v.get("zone", "France")}
                       for p, v in s["pages"].items()]
        for l in lignes:
            avant = anciens.get(l["id"], {})
            etat = {k: avant[k] for k in ETAT if k in avant} if avant.get("url") == l["url"] else {}
            etat = lectures.get(l["id"], etat)
            filtre = next(k for k, v in FILTRES.items() if v == l.get("filtre", False))
            sortie.append({**{k: l[k] for k in ("id", "nom", "url", "usage", "origine", "actif", "musee", "flux_groupe", "zone", "note") if k in l},
                           "canal": l.get("canal") or ("facebook" if l.get("facebook") else "site"),
                           "filtre": filtre, **etat})
    rapprocher(sortie)
    _ecrire(CATALOGUE, sortie)


# --- Demandes de la page d'administration ---

def est_source(issue: dict) -> bool:
    return MARQUE in (issue.get("body") or "")


def lire(issue: dict) -> dict | None:
    """La demande de l'éditeur. Le dépôt étant public, seules comptent les issues de ses responsables."""
    m = RE_SOURCE.search(issue.get("body") or "")
    if not m or issue.get("author_association") not in ("OWNER", "MEMBER", "COLLABORATOR"):
        return None
    try:
        d = json.loads(m.group(1))
        if d["action"] not in ("activer", "suspendre", "enregistrer", "retirer", "noter", "suivre") or not re.fullmatch(r"[\w.-]{2,60}", d["id"]):
            return None
        d["champs"] = {k: str(v or "").strip() for k, v in (d.get("champs") or {}).items()}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return d


def erreur(c: dict, autres: list[dict]) -> str:
    from pages import cle_lien
    if not c.get("nom"):
        return "nom manquant"
    if not re.fullmatch(r"https?://[^\s<>\"]+", c.get("url", "")):
        return "adresse invalide"
    if re.search(r"(?:facebook|instagram)\.com/", c["url"]):
        return "les pages Facebook et Instagram passent par RSS.app"
    if c.get("usage") not in USAGES or c.get("filtre") not in FILTRES or c.get("zone") not in ("France", "Europe", "Monde"):
        return "réglage inconnu"
    if c.get("canal", "site") not in CANAUX:
        return "canal inconnu"
    double = next((s for s in autres if cle_lien(s["url"]) == cle_lien(c["url"])), None)
    return f"page déjà suivie sous le nom « {double['nom']} »" if double else ""


CHAMPS_REPEREE = ["nom", "url", "flux", "pays", "famille", "priorite", "note", "etat"]


def noter(sid: str, champs: dict) -> str:
    """Enregistre la fiche d'une source repérée ; rend l'erreur, ou une chaîne vide."""
    registre = reperees()
    s = next((r for r in registre if r["id"] == sid), None)
    c = {k: champs.get(k, "") for k in CHAMPS_REPEREE}
    if not re.fullmatch(r"S[0-9a-f]{4,12}", sid):
        return "identifiant inconnu"
    if not c["nom"]:
        return "nom manquant"
    if any(c[k] and not re.fullmatch(r"https?://[^\s<>\"]+", c[k]) for k in ("url", "flux")):
        return "adresse invalide"
    if c["priorite"] not in ("", "1", "2", "3") or c["etat"] not in ("", "ecartee"):
        return "réglage inconnu"
    if s is None:
        s = {"id": sid, "releve": "Ajoutée par vous"}
        registre.append(s)
    if any(c[k] != s.get(k, "") for k in ("url", "flux")) or not s.get("acces"):  # l'essai portait sur l'ancienne adresse
        s["acces"] = "Adresse à retrouver" if not (c["url"] or c["flux"]) else \
            "Passe par RSS.app" if re.search(r"(?:facebook|instagram)\.com/", c["url"]) else "Pas encore testé"
        s.pop("teste_le", None)
    for k, x in {**c, "zone": zone_du_pays(c["pays"]) if c["pays"] else champs.get("zone") or "Monde"}.items():
        s.pop(k, None)
        if x:
            s[k] = x
    s["modifie"] = True
    _ecrire(REPEREES, registre)
    return ""


def en_suivi(champs: dict) -> dict:
    """Les réglages de collecte d'une source repérée que l'éditeur décide de suivre ; il peut les changer ensuite."""
    nom, pays = champs.get("nom", ""), champs.get("pays", "")
    return {"nom": f"{pays} : {nom}" if nom and pays and pays != "France" and not nom.startswith(pays) else nom,
            "url": champs.get("flux") or champs.get("url", ""), "usage": "actualites", "filtre": "oui",
            "zone": zone_du_pays(pays) if pays else champs.get("zone") or "Monde", "canal": "site"}


def appliquer(d: dict) -> str:
    """Enregistre la demande ; rend l'erreur, ou une chaîne vide."""
    sid, action = d["id"], d["action"]
    if action in ("noter", "suivre"):
        if action == "suivre":
            probleme = erreur(en_suivi(d["champs"]), [s for s in toutes() if s["id"] != sid])
            if probleme:
                return probleme
        probleme = noter(sid, {**d["champs"], **({"etat": ""} if action == "suivre" else {})})
        if probleme:
            return probleme
        if action == "noter":
            publier_catalogue()
            return ""
        d = {**d, "action": "enregistrer", "champs": en_suivi(d["champs"])}
        action = "enregistrer"
    regles = collect.charger_regles()
    ignorees, reactivees = regles.setdefault("sources_ignorees", []), regles.setdefault("sources_reactivees", [])
    if action in ("enregistrer", "retirer"):
        if not re.fullmatch(r"S[0-9a-f]{4,12}", sid):
            return "seules les sources ajoutées à la main peuvent être modifiées ici"
        avant = next((a for a in _json(AJOUTS, []) if a["id"] == sid), {})
        ajouts = [a for a in _json(AJOUTS, []) if a["id"] != sid]
        if action == "enregistrer":
            champs = {k: d["champs"].get(k, "") for k in ("nom", "url", "usage", "filtre", "zone")}
            champs["canal"] = d["champs"].get("canal") or avant.get("canal") or "site"
            if avant.get("note") and avant["url"] == champs["url"]:  # la remarque porte sur l'adresse
                champs["note"] = avant["note"]
            probleme = erreur(champs, [s for s in toutes() if s["id"] != sid])
            if probleme:
                return probleme
            ajouts.append({"id": sid, **champs})
        _ecrire(AJOUTS, ajouts)
    if action != "enregistrer":  # une source retirée ne laisse pas de réglage derrière elle
        for liste in (ignorees, reactivees):
            if sid in liste:
                liste.remove(sid)
    if action in ("activer", "suspendre"):
        (reactivees if action == "activer" else ignorees).append(sid)
    collect.REGLES.write_text(json.dumps(regles, ensure_ascii=False, indent=2), encoding="utf-8")
    publier_catalogue()
    return ""


def traiter(etiquette: str, issue: dict) -> bool:
    import issues

    if etiquette != "modifier":
        return False
    d = lire(issue)
    if not d:
        print("Demande illisible pour l'issue", issue["number"], file=sys.stderr)
        return False
    probleme = appliquer(d)
    if issues.actif():
        s, depot = issues._session()
        adresse = f"{issues.API}/repos/{depot}/issues/{issue['number']}"
        if probleme:
            # Sans « modifier », l'issue restée ouverte signale l'échec dans la page d'administration.
            s.post(f"{adresse}/comments", json={"body": f"Source non enregistrée : {probleme}."})
        s.delete(f"{adresse}/labels/modifier")
        if not probleme:
            s.patch(adresse, json={"state": "closed", "state_reason": "completed"})
    print(f"Source {d['id']} : {probleme or d['action']}", file=sys.stderr if probleme else sys.stdout)
    return not probleme


if __name__ == "__main__":
    publier_catalogue()
