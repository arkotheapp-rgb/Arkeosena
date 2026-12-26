"""Copie la liste des abonnés à la newsletter, de Brevo vers le dépôt privé lu par la page d'administration.

Ce sont des données personnelles : elles ne vont ni dans ce dépôt ni dans le journal du workflow, tous deux publics.
La liste est en commentaires d'une issue du dépôt privé. Chaque mise à jour écrit de nouveaux commentaires, puis supprime
les anciens : une personne désinscrite ou effacée de Brevo ne reste donc dans aucun historique. Brevo fait foi.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone

import requests

from envoi_newsletter import brevo, liste_abonnes

DEPOT = "https://api.github.com/repos/arkotheapp-rgb/arkeosena-contacts"
TITRE = "Abonnés de la newsletter"
MARQUE = re.compile(r"<!-- arkeosena:abonnes (\{.*?\}) -->", re.S)  # même marque dans admin/validation.html
PAR_COMMENTAIRE = 400  # GitHub refuse un commentaire de plus de 65 536 caractères


def github(methode: str, chemin: str, **options):
    r = requests.request(methode, DEPOT + chemin, timeout=30, **options,
                         headers={"Authorization": f"Bearer {os.environ['CONTACTS_TOKEN']}", "Accept": "application/vnd.github+json"})
    if not r.ok:  # le détail n'est pas affiché : il pourrait citer des adresses
        sys.exit(f"GitHub refuse {methode} {chemin or '/'} sur le dépôt privé ({r.status_code}). Vérifiez le secret CONTACTS_TOKEN.")
    return r.json() if r.content else None


def pages(chemin: str) -> list[dict]:
    tout: list[dict] = []
    for page in range(1, 1000):
        lot = github("GET", chemin, params={"per_page": 100, "page": page, "state": "open"})
        tout += lot
        if len(lot) < 100:
            break
    return tout


def lire_brevo() -> tuple[list[list[str]], int]:
    """([adresse, date d'inscription] des abonnés actifs, nombre de désinscrits)."""
    numero, contacts = liste_abonnes(), {}
    for decalage in range(0, 10**7, 500):
        lot = brevo("GET", f"/contacts/lists/{numero}/contacts", params={"limit": 500, "offset": decalage, "sort": "asc"}).get("contacts") or []
        contacts.update({c["id"]: c for c in lot})
        if len(lot) < 500:
            break
    actifs = [c for c in contacts.values() if c.get("email") and not c.get("emailBlacklisted") and numero not in (c.get("listUnsubscribed") or [])]
    return sorted(([c["email"], c["createdAt"]] for c in actifs), key=lambda x: x[1], reverse=True), len(contacts) - len(actifs)


def marque(donnees: dict) -> str:
    return "<!-- arkeosena:abonnes " + json.dumps(donnees, ensure_ascii=False).replace("--", "-\\u002d") + " -->"


def lire_marque(texte: str | None) -> dict:
    trouve = MARQUE.search(texte or "")
    return json.loads(trouve[1]) if trouve else {}


def main() -> None:
    if not (os.environ.get("BREVO_API_KEY") and os.environ.get("CONTACTS_TOKEN")):
        print("Copie des abonnés non réglée : il faut les secrets BREVO_API_KEY et CONTACTS_TOKEN (voir README).")
        return
    if github("GET", "").get("private") is not True:
        sys.exit("Le dépôt des contacts n'est pas privé : rien n'est écrit.")
    abonnes, desinscrits = lire_brevo()
    issue = next((i for i in pages("/issues") if "pull_request" not in i and MARQUE.search(i.get("body") or "")), None)
    if not issue:
        issue = github("POST", "/issues", json={"title": TITRE, "body": marque({"parties": 0})})
    numero = issue["number"]
    anciens = [c for c in pages(f"/issues/{numero}/comments") if MARQUE.search(c["body"] or "")]
    etat = lire_marque(issue["body"])
    en_place = sorted((lire_marque(c["body"]) for c in anciens), key=lambda d: d["partie"])
    complet = len(en_place) == etat.get("parties") and all(d["lot"] == etat.get("lot") for d in en_place)
    maintenant = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not (complet and etat.get("lot") and [a for d in en_place for a in d["abonnes"]] == abonnes):
        parties = [abonnes[i:i + PAR_COMMENTAIRE] for i in range(0, len(abonnes), PAR_COMMENTAIRE)]
        for i, partie in enumerate(parties):
            github("POST", f"/issues/{numero}/comments", json={"body": marque({"lot": maintenant, "partie": i, "abonnes": partie})})
        etat = {"lot": maintenant, "parties": len(parties)}
    else:
        anciens = []
    # L'issue désigne le lot à lire ; les anciens commentaires ne sont supprimés qu'ensuite.
    github("PATCH", f"/issues/{numero}", json={"body": marque({**etat, "maj": maintenant, "desinscrits": desinscrits})
           + "\nListe copiée de Brevo pour la page d'administration. Ne la modifiez pas ici : elle est refaite à chaque mise à jour."})
    for c in anciens:
        github("DELETE", f"/issues/comments/{c['id']}")
    print(f"{len(abonnes)} abonné(s) copié(s) dans le dépôt privé.")


if __name__ == "__main__":
    main()
