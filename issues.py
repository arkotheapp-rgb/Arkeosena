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
}
CHAMPS = ["Titre", "Chapô", "Zone", "Période"]


def _session() -> tuple[requests.Session, str]:
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                      "Accept": "application/vnd.github+json"})
    return s, os.environ["GITHUB_REPOSITORY"]


def actif() -> bool:
    return bool(os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY"))


def corps(f: dict) -> str:
    return f"""<!-- arkeosena:id={f['id']} -->
**Source** : {f['source']} · [voir l'original]({f['lien']}) · {f.get('date', '')[:10]}

Relisez et corrigez le texte sous chaque titre si besoin (bouton « Edit »), puis posez l'étiquette **publier** ou **rejeter**.

### Titre
{f['titre']}

### Chapô
{f.get('chapo', '')}

### Zone
{f['zone']}

### Période
{f.get('periode', '') or 'Non précisée'}
"""


def lire_corps(texte: str) -> tuple[str | None, dict]:
    m = re.search(r"arkeosena:id=([0-9a-f]+)", texte or "")
    champs = {}
    for nom in CHAMPS:
        m2 = re.search(rf"^### {nom}\s*\n(.*?)(?=^### |\Z)", texte or "", re.S | re.M)
        if m2:
            champs[nom] = m2.group(1).strip()
    return (m.group(1) if m else None), champs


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
    if etiquette not in ("publier", "rejeter"):
        print("Étiquette sans effet :", etiquette)
        return False
    issue = ev["issue"]
    aid, champs = lire_corps(issue.get("body", ""))
    articles = collect.charger()
    fiche = next((a for a in articles if a["id"] == aid), None)
    if not fiche:
        print("Fiche introuvable pour l'issue", issue["number"], file=sys.stderr)
        return False
    if etiquette == "publier":
        fiche["titre"] = champs.get("Titre") or fiche["titre"]
        fiche["chapo"] = champs.get("Chapô", fiche.get("chapo", ""))
        if champs.get("Zone") in ("France", "Europe", "Monde"):
            fiche["zone"] = champs["Zone"]
        per = champs.get("Période", "")
        fiche["periode"] = "" if per == "Non précisée" else per
        fiche["statut"] = "publie"
    else:
        fiche["statut"] = "rejete"
    collect.enregistrer(articles)
    if actif():
        s, depot = _session()
        s.delete(f"{API}/repos/{depot}/issues/{issue['number']}/labels/{requests.utils.quote('à valider')}")
        s.patch(f"{API}/repos/{depot}/issues/{issue['number']}",
                json={"state": "closed", "state_reason": "completed" if etiquette == "publier" else "not_planned"})
    print(f"Fiche {aid} : {fiche['statut']}")
    return True


if __name__ == "__main__":
    traiter_evenement(os.environ["GITHUB_EVENT_PATH"])
