"""Validation par issues GitHub.

- `ouvrir(fiches)` : crée une issue « à valider » par nouvelle fiche (appelé par collect.py).
- `python issues.py` : lancé par le workflow quand une étiquette est posée sur une issue.
  Étiquette « publier » -> la fiche (avec les corrections faites dans l'issue) est publiée.
  Étiquette « rejeter » -> la fiche est écartée. Dans les deux cas l'issue est fermée.
"""
from __future__ import annotations

import json
import os
import re
import sys

import requests

import collect

API = "https://api.github.com"
ETIQUETTES = {
    "à valider": ("d9a441", "Fiche préparée automatiquement, en attente de relecture"),
    "publier": ("2f6d3a", "Poser cette étiquette pour mettre l'article en ligne"),
    "rejeter": ("b0b0b0", "Poser cette étiquette pour écarter l'article"),
    "valide": ("1f4e9c", "Sujet retenu : Arkeosena rédige une proposition d'article"),
    "à relire": ("8a4b2a", "Article rédigé par Arkeosena, à relire avant publication"),
}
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
    """« Pays · Période · Titre » si Arkeosena a rédigé l'article, sinon le titre d'origine."""
    r = f.get("redaction")
    if not r:
        return f["titre"]
    return " · ".join(x for x in [r.get("pays"), r.get("periode") if r.get("periode") != "Non précisée" else "",
                                  r.get("titre")] if x)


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


def corps(f: dict) -> str:
    image = f"\n![]({f['image']})\n" if f.get("image") else ""
    texte = f.get("contenu") or f.get("chapo") or "_La source ne fournit pas de texte : ouvrez l'original._"
    motifs = "\n".join(f"- [ ] {m}" for m in MOTIFS)
    return f"""<!-- arkeosena:id={f['id']} source={f.get('source_id', '')} -->
**Source** : {f['source']} · **[Ouvrir l'article original]({f['lien']})** · {f.get('date', '')[:10]}
{bloc_redaction(f)}{image}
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
    if decision != "rejete":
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


def traiter_evenement(chemin: str) -> bool:
    ev = json.load(open(chemin, encoding="utf-8"))
    etiquette = (ev.get("label") or {}).get("name")
    if etiquette not in ("publier", "rejeter", "valide"):
        print("Étiquette sans effet :", etiquette)
        return False
    issue = ev["issue"]
    if etiquette == "valide":
        return rediger_issue(issue)
    return traiter(etiquette, issue)


def traiter(etiquette: str, issue: dict) -> bool:
    aid, champs = lire_corps(issue.get("body", ""))
    articles = collect.charger()
    fiche = next((a for a in articles if a["id"] == aid), None)
    if not fiche:
        print("Fiche introuvable pour l'issue", issue["number"], file=sys.stderr)
        return False
    red = lire_redaction(issue.get("body", ""))
    if red:
        fiche["redaction"] = red
    if etiquette == "publier":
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
    noter_decision(fiche, fiche["statut"], champs, issue["number"])
    collect.enregistrer(articles)
    if actif():
        s, depot = _session()
        for lab in ("à valider", "à relire"):
            s.delete(f"{API}/repos/{depot}/issues/{issue['number']}/labels/{requests.utils.quote(lab)}")
        s.patch(f"{API}/repos/{depot}/issues/{issue['number']}",
                json={"state": "closed", "state_reason": "completed" if etiquette == "publier" else "not_planned"})
    print(f"Fiche {aid} : {fiche['statut']}")
    return True


def rediger_issue(issue: dict) -> bool:
    """Sujet retenu : Arkeosena rédige l'article, puis la fiche passe « à relire »."""
    import redaction
    aid, champs = lire_corps(issue.get("body", ""))
    articles = collect.charger()
    fiche = next((a for a in articles if a["id"] == aid), None)
    if not fiche:
        print("Fiche introuvable pour l'issue", issue["number"], file=sys.stderr)
        return False
    s, depot = _session()
    num = issue["number"]
    if not redaction.actif():
        # Pas de clé API : on publie directement le texte tel que corrigé.
        print("Pas de clé API Claude : publication directe")
        return traiter("publier", issue)
    fiche["titre"] = champs.get("Titre") or fiche["titre"]
    fiche["chapo"] = champs.get("Chapô", fiche.get("chapo", ""))
    red = redaction.rediger(fiche)
    s.delete(f"{API}/repos/{depot}/issues/{num}/labels/{requests.utils.quote('valide')}")
    if not red:
        s.post(f"{API}/repos/{depot}/issues/{num}/comments",
               json={"body": "La rédaction automatique a échoué. Reposez l'étiquette « valide » pour réessayer, "
                             "ou publiez le texte tel quel avec « publier »."})
        return False
    fiche["redaction"] = red
    collect.enregistrer(articles)
    creer_etiquettes(s, depot)
    s.patch(f"{API}/repos/{depot}/issues/{num}", json={"body": corps(fiche)})
    s.delete(f"{API}/repos/{depot}/issues/{num}/labels/{requests.utils.quote('à valider')}")
    s.post(f"{API}/repos/{depot}/issues/{num}/labels", json={"labels": ["à relire"]})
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
        if s.get("actif", True) is False or s["id"] not in {a["source_id"] for a in ouvertes}:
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
                a["contenu"] = it.get("contenu", "")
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
            aid, champs = lire_corps(issue.get("body", ""))
            if aid in par_id:
                a = par_id[aid]  # garder les corrections déjà faites dans l'issue
                if not a.get("redaction") and not lire_redaction(issue.get("body", "")):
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
