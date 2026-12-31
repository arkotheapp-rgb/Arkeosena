"""Validation par issues GitHub.

- `ouvrir(fiches)` : crée une issue « à valider » par nouvelle fiche (appelé par collect.py).
- `python issues.py` : lancé par le workflow quand une étiquette est posée sur une issue.
  Étiquette « publier » -> la fiche (avec les corrections faites dans l'issue) est publiée.
  Étiquette « rejeter » -> la fiche est écartée. Dans les deux cas l'issue est fermée.
  Article déjà en ligne : « modifier » -> le texte corrigé remplace l'ancien ;
  « supprimer » -> l'article est retiré du site.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time

import requests

import agenda
import collect
import expositions
import musees
import sources

API = "https://api.github.com"
ETIQUETTES = {
    "à valider": ("d9a441", "Fiche préparée automatiquement, en attente de relecture"),
    "publier": ("2f6d3a", "Poser cette étiquette pour mettre l'article en ligne"),
    "rejeter": ("b0b0b0", "Poser cette étiquette pour écarter l'article"),
    "valide": ("1f4e9c", "Sujet retenu : Arkeosena rédige une proposition d'article"),
    "modifier": ("1f4e9c", "Article en ligne : remplacer le texte publié par celui de l'issue"),
    "supprimer": ("b3261e", "Article en ligne : le retirer du site"),
    "à relire": ("8a4b2a", "Article rédigé par Arkeosena, à relire avant publication"),
    "exposition": ("6b4e9c", "Exposition saisie dans la page de validation"),
    "agenda": ("a8452c", "Rendez-vous de l'agenda, sans article"),
    "musée": ("2b6f77", "Correction de la base des musées, saisie dans la page d'administration"),
    "source": ("7a6a1f", "Source activée, suspendue ou ajoutée dans la page d'administration"),
}
# Étiquette posée -> décision notée dans data/decisions.json
DECISIONS = {"publier": "publie", "modifier": "modifie", "rejeter": "rejete", "supprimer": "supprime"}
EN_LIGNE = "<!-- arkeosena:en-ligne -->"  # nouvelle version à relire d'un article déjà publié
ECHEC = "<!-- arkeosena:echec -->"  # la dernière rédaction avec des sources supplémentaires n'a pas abouti
CHAMPS = ["Titre", "Chapô", "Zone", "Période"]


def _session() -> tuple[requests.Session, str]:
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                      "Accept": "application/vnd.github+json"})
    return s, os.environ["GITHUB_REPOSITORY"]


def actif() -> bool:
    return bool(os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY"))


MOTIFS = [
    "Hors sujet : ce n'est pas de l'archéologie",
    "Vie interne de l'organisme (événement, colloque, parution, visite…)",
    "Trop ancien ou déjà publié",
    "Trop technique ou trop pointu pour le grand public",
    "Ne plus suivre cette source",
]


def _citation(texte: str) -> str:
    return "\n".join("> " + l if l else ">" for l in texte.splitlines())


def titre_complet(f: dict) -> str:
    """Titre réécrit par Arkeosena (pays et période s'affichent à part, au-dessus), sinon le titre d'origine."""
    r = f.get("redaction")
    return (r or {}).get("titre") or f["titre"]


def bloc_redaction(f: dict) -> str:
    if not f.get("redaction"):
        return ""
    # JSON caché dans un commentaire HTML : « -- » est interdit dans un commentaire, on l'échappe.
    j = json.dumps(f["redaction"], ensure_ascii=False).replace("--", "-\\u002d")
    r = f["redaction"]
    avis = "Hors cadre selon Arkeosena" if r.get("avis") == "hors_cadre" else "À publier selon Arkeosena"
    return f"""<!-- arkeosena:redaction {j} -->
**Avis** : {avis}. {r.get('motif_avis', '')}
"""


def lire_redaction(texte: str) -> dict | None:
    m = re.search(r"<!-- arkeosena:redaction (\{.*?\}) -->", texte or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def bloc_traduction(f: dict) -> str:
    """Langue et titre d'origine d'une fiche traduite, lus par la page de validation."""
    if not f.get("langue"):
        return ""
    j = json.dumps({"langue": f["langue"], "titre": f["titre_source"]}, ensure_ascii=False).replace("--", "-\\u002d")
    return f"<!-- arkeosena:traduction {j} -->\n**Traduction automatique** ({f['langue']}). Titre d'origine : {f['titre_source']}\n"


def bloc_complements(f: dict) -> str:
    """Sources ajoutées par l'éditeur dans « À relire », cachées dans l'issue comme la rédaction."""
    if not f.get("complements"):
        return ""
    j = json.dumps(f["complements"], ensure_ascii=False).replace("--", "-\\u002d")
    return f"<!-- arkeosena:complements {j} -->\n"


def lire_complements(texte: str) -> list[dict] | None:
    """Sources ajoutées par l'éditeur ; None si l'issue n'en dit rien."""
    m = re.search(r"<!-- arkeosena:complements (\[.*?\]) -->", texte or "", re.S)
    if not m:
        return None
    try:
        liste = json.loads(m.group(1))
    except ValueError:
        return None
    propres = [{k: str(c.get(k) or "").strip() for k in ("nom", "lien", "texte", "etat")} for c in liste]
    return [c for c in propres if (c["lien"] or c["texte"]) and (not c["lien"] or re.match(r"https?://", c["lien"]))]


def reprendre_une(fiche: dict, texte: str) -> None:
    """Tag « À la Une » : la page de validation note dans l'issue le moment où il a été posé (UTC)."""
    m = re.search(r"<!-- arkeosena:une (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) -->", texte or "")
    if m:
        # Une horloge en avance ne doit pas garder l'article en tête plus longtemps que prévu.
        maintenant = collect.datetime.now(collect.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        fiche["une"] = min(m.group(1), maintenant)
    else:
        fiche.pop("une", None)


def fiche_manuelle(issue: dict) -> dict | None:
    """Fiche ajoutée à la main depuis la page de validation : l'issue la décrit entièrement.

    Le dépôt étant public, seules comptent les issues ouvertes par ses responsables.
    """
    texte = issue.get("body") or ""
    m = re.search(r"<!-- arkeosena:manuel (\{.*?\}) -->", texte, re.S)
    if not m or issue.get("author_association") not in ("OWNER", "MEMBER", "COLLABORATOR"):
        return None
    d = json.loads(m.group(1))
    aid, champs = lire_corps(texte)
    videos = [v for v in d.get("videos", []) if re.match(r"https?://", v)]
    if not re.match(r"https?://", d["lien"]) or aid != collect.identifiant(d["lien"]):
        print("Fiche manuelle incohérente pour l'issue", issue["number"], file=sys.stderr)
        return None
    return {"id": aid, "source_id": "manuel", "source": d["source"], "titre": champs.get("Titre", ""),
            "chapo": champs.get("Chapô", ""), "lien": d["lien"], "date": d.get("date", ""), "image": "",
            "contenu": d.get("contenu", ""), "videos": videos, "zone": champs.get("Zone") or "Monde",
            "periode": "" if champs.get("Période") == "Non précisée" else champs.get("Période", ""),
            "credit_image": "", "statut": "a_valider", "issue": issue["number"],
            "collecte_le": collect.datetime.now(collect.timezone.utc).isoformat(timespec="seconds")}


def trouver_fiche(articles: list[dict], aid: str | None, issue: dict) -> dict | None:
    """La fiche de l'issue ; une fiche ajoutée à la main rejoint les autres à sa première décision."""
    fiche = next((a for a in articles if a["id"] == aid), None)
    saisie = fiche_manuelle(issue)
    if saisie and not fiche:
        articles.append(saisie)
        return saisie
    if saisie and fiche["statut"] != "publie":
        # Sujet déjà connu (par exemple rejeté) puis ajouté de nouveau : la nouvelle saisie l'emporte.
        fiche.clear()
        fiche.update(saisie)
    return fiche


def corps(f: dict) -> str:
    image = f"\n![]({f['image']})\n" if f.get("image") else ""
    texte = f.get("contenu") or f.get("chapo") or "_La source ne fournit pas de texte : ouvrez l'original._"
    motifs = "\n".join(f"- [ ] {m}" for m in MOTIFS)
    en_ligne = f"{EN_LIGNE}\n" if f["statut"] == "publie" else ""
    une = f"<!-- arkeosena:une {f['une']} -->\n" if f.get("une") else ""
    return f"""<!-- arkeosena:id={f['id']} source={f.get('source_id', '')} -->
{une}{en_ligne}**Source** : {f['source']} · **[Ouvrir l'article original]({f['lien']})** · {f.get('date', '')[:10]}
{bloc_traduction(f)}{bloc_redaction(f)}{bloc_complements(f)}{image}
<details open><summary><b>Texte de la source</b> (extrait du flux officiel)</summary>

{_citation(texte)}

</details>

---
Pour **publier** : corrigez si besoin le texte ci-dessous (bouton « Edit »), puis posez l'étiquette **publier**.
Pour **rejeter** : cochez un ou plusieurs motifs, ajoutez un commentaire si utile, puis posez l'étiquette **rejeter**.

### Titre
{titre_complet(f)}

### Chapô
{(f.get('redaction') or {}).get('chapo') or f.get('chapo', '')}

### Zone
{f['zone']}

### Période
{f.get('periode', '') or 'Non précisée'}

### Motifs de rejet
{motifs}

### À l'avenir, écarter les titres contenant (un mot ou une expression par ligne)


### Commentaire

"""


def lire_corps(texte: str) -> tuple[str | None, dict]:
    m = re.search(r"arkeosena:id=([0-9a-f]+)", texte or "")
    champs = {}
    for nom in CHAMPS + ["Motifs de rejet", "Commentaire"]:
        m2 = re.search(rf"^### {re.escape(nom)}[^\n]*\n(.*?)(?=^### |\Z)", texte or "", re.S | re.M)
        if m2:
            champs[nom] = m2.group(1).strip()
    m3 = re.search(r"^### À l'avenir, écarter[^\n]*\n(.*?)(?=^### |\Z)", texte or "", re.S | re.M)
    champs["mots"] = [l.strip(" -•\t") for l in (m3.group(1) if m3 else "").splitlines() if l.strip(" -•\t")]
    champs["motifs"] = re.findall(r"^- \[[xX]\] (.+)$", champs.get("Motifs de rejet", ""), re.M)
    return (m.group(1) if m else None), champs


def noter_decision(fiche: dict, decision: str, champs: dict, issue: int) -> None:
    """Garde une trace de chaque décision et en tire des règles pour les prochaines collectes."""
    chemin = collect.BASE / "data" / "decisions.json"
    journal = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else []
    journal.append({"issue": issue, "id": fiche["id"], "source_id": fiche["source_id"],
                    "titre": fiche["titre"], "decision": decision, "motifs": champs.get("motifs", []),
                    "mots_exclus": champs.get("mots", []), "commentaire": champs.get("Commentaire", ""),
                    "le": collect.datetime.now(collect.timezone.utc).isoformat(timespec="seconds")})
    chemin.write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
    if decision not in ("rejete", "supprime"):
        return
    regles = collect.charger_regles()
    if "Ne plus suivre cette source" in champs.get("motifs", []):
        if fiche["source_id"] not in regles["sources_ignorees"]:
            regles["sources_ignorees"].append(fiche["source_id"])
    for mot in champs.get("mots", []):
        liste = regles.setdefault("mots_exclus", {}).setdefault("*", [])
        if mot not in liste:
            liste.append(mot)
    collect.REGLES.write_text(json.dumps(regles, ensure_ascii=False, indent=2), encoding="utf-8")


def creer_etiquettes(s: requests.Session, depot: str) -> None:
    for nom, (couleur, desc) in ETIQUETTES.items():
        s.post(f"{API}/repos/{depot}/labels", json={"name": nom, "color": couleur, "description": desc})


def ouvrir(fiches: list[dict]) -> None:
    if not actif() or not fiches:
        return
    s, depot = _session()
    creer_etiquettes(s, depot)
    for f in fiches:
        r = s.post(f"{API}/repos/{depot}/issues", json={
            "title": f"[{f['zone']}] {f['titre']}"[:250],
            "body": corps(f),
            "labels": ["à valider"],
        })
        if r.ok:
            f["issue"] = r.json()["number"]
        else:
            print(f"Issue non créée pour {f['id']} : {r.status_code} {r.text[:200]}", file=sys.stderr)


def fiches_expositions() -> list[dict]:
    """Toutes les fiches d'exposition des issues, ouvertes ou fermées."""
    if not actif():
        return []
    s, depot = _session()
    fiches, page = [], 1
    while True:
        r = s.get(f"{API}/repos/{depot}/issues", params={"state": "all", "labels": "exposition", "per_page": 100, "page": page})
        r.raise_for_status()
        lot = r.json()
        fiches += [json.loads(m.group(1)) for i in lot if (m := expositions.RE_EXPO.search(i.get("body") or ""))]
        if len(lot) < 100:
            return fiches
        page += 1


def ouvrir_expositions(fiches: list[dict]) -> list[dict]:
    """Une issue « exposition » par exposition trouvée : elle attend dans l'onglet Expositions, à compléter.

    Rend les fiches que GitHub a refusées, pour que la collecte suivante les propose de nouveau.
    """
    if not actif() or not fiches:
        return []
    refusees = []
    s, depot = _session()
    for e in fiches:
        r = s.post(f"{API}/repos/{depot}/issues", json={
            "title": f"[Exposition] {e['titre']}"[:250], "body": expositions.corps(e), "labels": ["exposition"]})
        if not r.ok:
            print(f"Issue non créée pour l'exposition {e['id']} : {r.status_code} {r.text[:200]}", file=sys.stderr)
            refusees.append(e)
        time.sleep(1)  # GitHub limite les créations rapprochées
    return refusees


def traiter_evenement(chemin: str) -> bool:
    ev = json.load(open(chemin, encoding="utf-8"))
    etiquette = (ev.get("label") or {}).get("name")
    if etiquette not in (*DECISIONS, "valide"):
        print("Étiquette sans effet :", etiquette)
        return False
    issue = ev["issue"]
    if actif():
        # L'issue a pu être corrigée de nouveau pendant l'attente : on relit sa version actuelle.
        s, depot = _session()
        r = s.get(f"{API}/repos/{depot}/issues/{issue['number']}")
        r.raise_for_status()
        issue = r.json()
    if agenda.est_agenda(issue):
        return agenda.traiter(etiquette, issue)
    if expositions.est_expo(issue):
        return expositions.traiter(etiquette, issue)
    if musees.est_musee(issue):
        return musees.traiter(etiquette, issue)
    if sources.est_source(issue):
        return sources.traiter(etiquette, issue)
    if etiquette == "valide":
        return rediger_issue(issue)
    return traiter(etiquette, issue)


def recuperer_image(fiche: dict, num: int) -> None:
    """Recompose dans data/images une image envoyée par la page de validation.

    La page la découpe en base64 dans des commentaires de l'issue. Le dépôt étant public, seuls
    comptent les commentaires de ses responsables.
    """
    url = ((fiche.get("redaction") or {}).get("image") or {}).get("url", "")
    if not url.startswith("images/"):
        return
    if not re.fullmatch(rf"images/{fiche['id']}-[0-9a-z]+\.jpg", url):
        raise ValueError(f"Nom d'image inattendu : {url}")
    chemin = collect.BASE / "data" / url
    if chemin.exists():
        return
    s, depot = _session()
    morceaux, commentaires, total, page = {}, [], 0, 1
    while True:
        r = s.get(f"{API}/repos/{depot}/issues/{num}/comments", params={"per_page": 100, "page": page})
        r.raise_for_status()
        for c in r.json():
            m = re.match(rf"<!-- arkeosena:image {re.escape(url)} (\d+)/(\d+) -->.*<!-- ([A-Za-z0-9+/=]+) -->", c["body"], re.S)
            if m and c.get("author_association") in ("OWNER", "MEMBER", "COLLABORATOR"):
                morceaux[int(m[1])], total = m[3], int(m[2])
                commentaires.append(c["id"])
        if len(r.json()) < 100:
            break
        page += 1
    if not total or set(morceaux) != set(range(1, total + 1)):
        raise ValueError(f"Image incomplète pour l'issue {num} : {len(morceaux)}/{total} morceau(x)")
    image = base64.b64decode("".join(morceaux[i] for i in range(1, total + 1)), validate=True)
    if not image.startswith(b"\xff\xd8\xff"):
        raise ValueError("L'image envoyée n'est pas un JPEG")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(image)
    for c in commentaires:
        s.delete(f"{API}/repos/{depot}/issues/comments/{c}")


def traiter(etiquette: str, issue: dict) -> bool:
    aid, champs = lire_corps(issue.get("body", ""))
    articles = collect.charger()
    fiche = trouver_fiche(articles, aid, issue)
    if not fiche:
        print("Fiche introuvable pour l'issue", issue["number"], file=sys.stderr)
        return False
    reprendre_une(fiche, issue.get("body", ""))
    red = lire_redaction(issue.get("body", ""))
    if red:
        fiche["redaction"] = red
    complements = lire_complements(issue.get("body", ""))
    if complements is not None:
        fiche["complements"] = complements
    en_ligne = etiquette in ("publier", "modifier")
    if en_ligne:
        recuperer_image(fiche, issue["number"])
        if not fiche.get("titre_source"):
            fiche["titre_source"] = fiche["titre"]
        fiche["titre"] = champs.get("Titre") or fiche["titre"]
        fiche["chapo"] = champs.get("Chapô", fiche.get("chapo", ""))
        if champs.get("Zone") in ("France", "Europe", "Monde"):
            fiche["zone"] = champs["Zone"]
        per = champs.get("Période", "")
        fiche["periode"] = "" if per == "Non précisée" else per
        fiche["statut"] = "publie"
    else:
        fiche["statut"] = "rejete"
    noter_decision(fiche, DECISIONS[etiquette], champs, issue["number"])
    collect.enregistrer(articles)
    if actif():
        s, depot = _session()
        # L'issue garde une seule étiquette d'état : « publier » (en ligne) ou « rejeter » (écartée).
        etat, contraire = ("publier", "rejeter") if en_ligne else ("rejeter", "publier")
        s.post(f"{API}/repos/{depot}/issues/{issue['number']}/labels", json={"labels": [etat]})
        for lab in ("à valider", "à relire", "modifier", "supprimer", contraire):
            s.delete(f"{API}/repos/{depot}/issues/{issue['number']}/labels/{requests.utils.quote(lab)}")
        s.patch(f"{API}/repos/{depot}/issues/{issue['number']}",
                json={"state": "closed", "state_reason": "completed" if en_ligne else "not_planned"})
    print(f"Fiche {aid} : {fiche['statut']}")
    return True


def rediger_issue(issue: dict) -> bool:
    """Sujet retenu : Arkeosena rédige l'article, puis la fiche passe « à relire ».

    Depuis « À relire », l'éditeur peut ajouter des sources et redemander une rédaction : elle part
    alors de la version relue. Si elle échoue, cette version reste en place.

    Si l'article est déjà en ligne, l'ancienne version y reste : la nouvelle n'est écrite que dans
    l'issue, rouverte, et ne remplace l'ancienne qu'avec l'étiquette « publier ».
    """
    import redaction
    aid, champs = lire_corps(issue.get("body", ""))
    articles = collect.charger()
    fiche = trouver_fiche(articles, aid, issue)
    if not fiche:
        print("Fiche introuvable pour l'issue", issue["number"], file=sys.stderr)
        return False
    s, depot = _session()
    num = issue["number"]
    if not redaction.actif():
        # Pas de clé API : on publie directement le texte tel que corrigé.
        print("Pas de clé API Claude : publication directe")
        return traiter("publier", issue)
    reprendre_une(fiche, issue.get("body", ""))
    complements = lire_complements(issue.get("body", ""))
    if complements is not None:
        fiche["complements"] = complements
    precedente = lire_redaction(issue.get("body", "")) if complements else None
    if not precedente:
        fiche["titre"] = champs.get("Titre") or fiche["titre"]
        fiche["chapo"] = champs.get("Chapô", fiche.get("chapo", ""))
    avant = [c["etat"] for c in fiche.get("complements", [])]
    red = redaction.rediger(fiche, precedente=precedente)
    fin = f"{API}/repos/{depot}/issues/{num}/labels/{requests.utils.quote('valide')}"
    if not red and precedente:
        # La page de validation affiche l'échec et les sources illisibles ; l'article relu ne change pas.
        fiche["redaction"] = precedente
        for c, etat in zip(fiche["complements"], avant):
            if c["etat"] == "lue":  # lue, mais l'article n'en a rien repris : elle ne doit pas être citée
                c["etat"] = etat
        if fiche["statut"] != "publie":
            collect.enregistrer(articles)
        s.patch(f"{API}/repos/{depot}/issues/{num}", json={"body": corps(fiche).replace("\n", f"\n{ECHEC}\n", 1)})
        s.delete(fin)
        return True
    if not red:
        s.delete(fin)
        s.post(f"{API}/repos/{depot}/issues/{num}/comments",
               json={"body": "La rédaction automatique a échoué. Reposez l'étiquette « valide » pour réessayer, "
                             "ou publiez le texte tel quel avec « publier »."})
        return False
    fiche["redaction"] = red
    if fiche["statut"] != "publie":
        collect.enregistrer(articles)
    creer_etiquettes(s, depot)
    s.patch(f"{API}/repos/{depot}/issues/{num}", json={"body": corps(fiche), "state": "open"})
    s.post(f"{API}/repos/{depot}/issues/{num}/labels", json={"labels": ["à relire"]})
    # « valide » part en dernier : tant qu'elle est là, la page de validation empêche de publier.
    for lab in ("à valider", "publier", "valide"):
        s.delete(f"{API}/repos/{depot}/issues/{num}/labels/{requests.utils.quote(lab)}")
    print(f"Fiche {aid} rédigée, à relire")
    return True


def rafraichir(relire_sources: bool = True) -> None:
    """Relit les sources pour compléter les fiches ouvertes (texte, image), puis réécrit leurs issues."""
    import yaml
    sources = yaml.safe_load((collect.BASE / "sources.yaml").read_text(encoding="utf-8"))["sources"]
    articles = collect.charger()
    ouvertes = [a for a in articles if a["statut"] == "a_valider"]
    par_lien = {a["lien"]: a for a in ouvertes}
    for s in (sources if relire_sources else []):
        if s.get("actif", True) is False or not ({s["id"], *(f"fb-{str(p).lower()}" for p in s.get("pages", {}))} & {a["source_id"] for a in ouvertes}):
            continue
        try:
            brut = collect.lire(s, None)
            items = collect.depuis_rss(s, brut) if s["type"] == "rss" else collect.depuis_html(s, brut)
        except Exception as exc:
            print(f"[{s['id']}] échec : {exc}", file=sys.stderr)
            continue
        for it in items:
            a = par_lien.get(it["lien"])
            if a:
                a["contenu"] = it.get("contenu") or a.get("contenu", "")
                a["image"] = a.get("image") or it.get("image", "")
    collect.enregistrer(articles)
    s, depot = _session()
    par_id = {a["id"]: a for a in ouvertes}
    page = 1
    while True:
        r = s.get(f"{API}/repos/{depot}/issues", params={"state": "open", "per_page": 100, "page": page})
        lot = r.json()
        if not lot:
            break
        for issue in lot:
            if agenda.est_agenda(issue):  # sortie des articles : rien à réécrire
                continue
            aid, champs = lire_corps(issue.get("body", ""))
            if aid in par_id:
                a = par_id[aid]  # garder la rédaction et les corrections déjà faites dans l'issue
                reprendre_une(a, issue.get("body", ""))
                a["redaction"] = lire_redaction(issue.get("body", "")) or a.get("redaction")
                complements = lire_complements(issue.get("body", ""))
                if complements is not None:
                    a["complements"] = complements
                if not a["redaction"]:
                    a["titre"] = champs.get("Titre") or a["titre"]
                    a["chapo"] = champs.get("Chapô", a.get("chapo", ""))
                s.patch(f"{API}/repos/{depot}/issues/{issue['number']}", json={"body": corps(par_id[aid])})
        page += 1
    print(f"{len(ouvertes)} fiche(s) rafraîchie(s)")


if __name__ == "__main__":
    if "--rafraichir" in sys.argv:
        rafraichir()
    else:
        traiter_evenement(os.environ["GITHUB_EVENT_PATH"])
