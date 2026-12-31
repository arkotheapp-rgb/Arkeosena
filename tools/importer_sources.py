"""Verse un tableau de sources (.xlsx ou .csv) dans le registre `data/sources_reperees.json`.

Usage : python tools/importer_sources.py tableau.xlsx [--feuille "Sources classées"] [--pays Espagne] [--releve "Liste Espagne"]

Le registre alimente les onglets « À brancher » et « Écartées » de la rubrique Sources. Les colonnes sont reconnues à leur
nom (voir COLONNES). Une source déjà au registre, même adresse ou même nom dans le même pays, est complétée et non doublée ;
un essai d'accès au moins aussi récent (--teste-le) y remplace l'ancien.
Ce que l'éditeur a saisi dans la page d'administration l'emporte toujours. Il faut openpyxl pour lire un .xlsx.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sources  # noqa: E402

COLONNES = {
    "pays": ["Pays"],
    "nom": ["Structure", "Source", "Organisme / source", "Ministère ou équivalent", "Organisme", "nom"],
    "url": ["Adresse", "URL de veille / portail", "Site internet", "Adresse Facebook", "url"],
    "flux": ["Flux RSS", "RSS/API confirmé", "flux"],
    "famille": ["Famille", "Famille de source", "Type", "famille"],
    "priorite": ["Priorité", "priorite"],
    "acces": ["Accès le 31/12/2026", "Accès", "Test automatisé"],
    "suivi": ["Connecté à Arkeosena"],
    "ville": ["Ville ou région"],
    "note": ["Remarque", "À noter", "Pourquoi"],
    "fiabilite": ["Fiabilité", "Vérification", "Vérification (31/12/2026)"],
}
FAMILLES = [  # premier motif reconnu
    (r"autorité nationale|ministère|services? de l.état|établissement public", "Autorité nationale"),
    (r"entreprise|opérateur", "Opérateurs de fouilles"),
    (r"territorial|collectivité", "Service territorial"),
    (r"instituts étrangers", "Instituts étrangers"),
    (r"recherche|université|laboratoire", "Recherche et universités"),
    (r"revue|société|association|réseau", "Revues et sociétés savantes"),
    (r"musée", "Musées et sites"),
    (r"relais", "Relais public"),
]


def texte(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def lire(chemin: Path, feuille: str | None) -> list[dict]:
    if chemin.suffix == ".csv":
        with chemin.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    import openpyxl
    classeur = openpyxl.load_workbook(chemin, data_only=True)
    lignes = list((classeur[feuille] if feuille else classeur.worksheets[0]).iter_rows(values_only=True))
    return [dict(zip([texte(c) for c in lignes[0]], l)) for l in lignes[1:] if any(l)]


def acces(brut: str, suivi: str, url: str, flux: str) -> str:
    if re.search(r"(?:facebook|instagram)\.com/", url):
        return "Passe par RSS.app"
    if "inactif" in suivi:
        return "Flux à l'arrêt"
    if "403" in suivi:
        return "Robot refusé"
    connus = {"Pas de flux": "Page à lire", "Injoignable": "Ne répond pas au robot", "Flux trouvé": "Flux actif"}
    if not url:
        return "Adresse à retrouver"
    return connus.get(brut) or (brut if brut in sources.ACCES else "Pas encore testé")


def convertir(ligne: dict, pays: str, releve: str, teste_le: str) -> dict | None:
    v = {k: next((texte(ligne[c]) for c in noms if texte(ligne.get(c))), "") for k, noms in COLONNES.items()}
    if not v["nom"]:
        return None
    debut = re.split(r" : |, ", v["nom"])[0]  # « Suisse, Vaud : Archéologie cantonale »
    pays = v["pays"] or pays or (debut if sources.zone_du_pays(debut) == "Europe" else "")
    precision = re.search(r"^(.+?) \((.+)\)$", pays)  # « Belgique (flamande) »
    if precision:
        pays = precision[1]
        v["ville"] = v["ville"] or precision[2].capitalize()
    url = v["url"] if re.fullmatch(r"https?://[^\s<>\"]+", v["url"]) else ""
    flux = v["flux"] if re.fullmatch(r"https?://[^\s<>\"]+", v["flux"]) else ""
    famille = next((f for motif, f in FAMILLES if re.search(motif, v["famille"], re.I)), "") if v["famille"] else ""
    notes = [v["note"]]
    if v["ville"] and sources._simple(v["ville"]) not in sources._simple(v["nom"]):
        notes.insert(0, v["ville"])
    if re.search(r"confirmer|vérifier|introuvable|non ouverte?|déduit", v["fiabilite"], re.I):
        notes.append(v["fiabilite"])
    etat = acces(v["acces"], v["suivi"], url, flux)
    s = {"id": "S" + hashlib.sha1(f"{pays}|{url or v['nom']}".encode()).hexdigest()[:10], "nom": v["nom"], "url": url, "flux": flux,
         "pays": pays, "zone": sources.zone_du_pays(pays), "famille": famille,
         "priorite": (re.search(r"[123]", v["priorite"]) or [""])[0], "acces": etat,
         "note": " ".join(n.rstrip(".") + "." for n in notes if n), "releve": releve}
    if teste_le and etat not in ("Pas encore testé", "Passe par RSS.app", "Adresse à retrouver"):
        s["teste_le"] = teste_le
    return {k: x for k, x in s.items() if x}


def verser(registre: list[dict], nouvelles: list[dict]) -> tuple[int, int]:
    index = {c: s for s in registre for c in sources.cles(s)}
    ajoutees = completees = 0
    for n in nouvelles:
        s = next((index[c] for c in sources.cles(n) if c in index), None)
        if s is None:
            registre.append(n)
            s, ajoutees = n, ajoutees + 1
        else:
            completees += 1
            if not s.get("modifie") and n.get("teste_le", "") >= s.get("teste_le", "0"):
                if "flux" not in n:
                    s.pop("flux", None)
                s.update({k: n[k] for k in ("acces", "teste_le", "flux") if k in n})
            for k, x in n.items():
                if k != "id" and k not in s and not s.get("modifie"):
                    s[k] = x
        for c in sources.cles(s):
            index.setdefault(c, s)
    return ajoutees, completees


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tableau", type=Path)
    p.add_argument("--feuille")
    p.add_argument("--pays", default="")
    p.add_argument("--releve", default="", help="d'où vient la liste, affiché dans la fiche")
    p.add_argument("--teste-le", default="", help="date des tests d'accès, AAAA-MM-JJ")
    a = p.parse_args()
    lignes = [s for l in lire(a.tableau, a.feuille) if (s := convertir(l, a.pays, a.releve or a.tableau.stem, a.teste_le))]
    registre = sources.reperees()
    print("%s : %d ajoutées, %d déjà au registre" % (a.tableau.name, *verser(registre, lignes)))
    sources._ecrire(sources.REPEREES, registre)
    sources.publier_catalogue()
