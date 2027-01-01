"""Musées : la base affichée dans la rubrique « Musées » de la page d'administration.

- `data/musees.json` : le relevé (Muséofile, Wikidata, sites officiels). Il peut être remplacé en entier
  par un relevé plus récent : ne pas le corriger à la main.
- `data/musees_corrections.json` : ce que l'éditeur a corrigé, ajouté ou retiré, par identifiant. Ces valeurs
  l'emportent sur le relevé.

- `data/regions.json` : les pays et leurs régions, proposés dans la fiche ; préparé par `tools/regions.py`.

`charger()` rend la base corrigée, à utiliser pour toute collecte. Lancé par issues.py quand la page
d'administration pose l'étiquette « modifier » sur une issue « musée ».
"""
from __future__ import annotations

import json
import re
import sys

import collect

RELEVE = collect.BASE / "data" / "musees.json"
REGIONS = collect.BASE / "data" / "regions.json"
CORRECTIONS = collect.BASE / "data" / "musees_corrections.json"
MARQUE = "<!-- arkeosena:musee "
RE_MUSEE = re.compile(r"<!-- arkeosena:musee (\{.*?\}) -->", re.S)
# Mêmes listes dans admin/validation.html
LIENS = ["site", "facebook", "instagram", "youtube", "actualites", "expositions", "agenda", "infos_pratiques", "rss", "reference"]
CHAMPS = ["nom", "ville", "pays", "region", "type", "adresse", "telephone", *LIENS, "horaires", "note",
          "facebook_titulaire", "facebook_source", "instagram_titulaire", "instagram_source",
          "youtube_titulaire", "youtube_source",
          "image", "credit",  # photo du musée, dans data/images, et son auteur
          "valide"]  # valide : date à laquelle l'éditeur a validé la fiche, vide si elle reste à valider
OBLIGATOIRES = ["nom", "ville", "pays", "type"]  # et la région, si le pays en a
TYPES = ["Musée d'archéologie", "Site archéologique ou centre d'interprétation",
         "Musée généraliste avec fonds archéologique"]


def _json(chemin, defaut):
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else defaut


def fusionner(releve: list[dict], corrections: dict[str, dict]) -> list[dict]:
    """Le relevé corrigé, avec les musées ajoutés et sans les musées retirés."""
    connus = {m["id"] for m in releve}
    ajouts = [{"id": i} for i in corrections if i.startswith("E")]
    # Une correction d'un musée disparu du relevé est ignorée, mais reste dans le fichier.
    tous = [{**m, **corrections.get(m["id"], {})} for m in releve + [a for a in ajouts if a["id"] not in connus]]
    return [{k: v for k, v in m.items() if k != "retire"} for m in tous if not m.get("retire")]


def charger() -> list[dict]:
    return fusionner(_json(RELEVE, []), _json(CORRECTIONS, {}))


def est_musee(issue: dict) -> bool:
    return MARQUE in (issue.get("body") or "")


def lire(issue: dict) -> tuple[str, dict] | None:
    """Identifiant et champs modifiés. Le dépôt étant public, seules comptent les issues de ses responsables."""
    m = RE_MUSEE.search(issue.get("body") or "")
    if not m or issue.get("author_association") not in ("OWNER", "MEMBER", "COLLABORATOR"):
        return None
    try:
        d = json.loads(m.group(1))
        champs = d["champs"]
        if not re.fullmatch(r"[A-Z][0-9A-Za-z]{1,15}", d["id"]):
            return None
        propres = {k: str(champs[k] or "").strip() for k in CHAMPS if k in champs}
    except (ValueError, KeyError, TypeError):
        return None
    if "retire" in champs:
        propres["retire"] = champs["retire"] is True
    return d["id"], propres


def erreur(m: dict) -> str:
    """Ce qui empêche d'enregistrer la fiche ; vide si tout va bien."""
    manquants = [c for c in OBLIGATOIRES if not m.get(c)]
    if manquants:
        return "champs manquants : " + ", ".join(manquants)
    pays = _json(REGIONS, {}).get(m["pays"])
    if not pays:
        return "pays inconnu"
    if pays["regions"] and not m.get("region"):
        return "champs manquants : region"
    if m.get("region") and m["region"] not in pays["regions"]:
        return f"région inconnue pour ce pays ({m['pays']})"
    if m["type"] not in TYPES:
        return "type inconnu"
    if m.get("valide") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", m["valide"]):
        return "date de validation invalide"
    if m.get("image") and not re.fullmatch(rf"images/{m['id']}-[0-9a-z]+\.jpg", m["image"]):
        return "nom de photo inattendu"
    if m.get("image") and not m.get("credit"):
        return "crédit de la photo manquant"
    mauvais = [c for c in LIENS if m.get(c) and not re.fullmatch(r"https?://[^\s<>\"]+", m[c])]
    return "adresse invalide : " + ", ".join(mauvais) if mauvais else ""


def oublier_photos(mid: str, gardee: str) -> None:
    """Efface les photos que la fiche n'utilise plus : elles ne doivent pas rester en ligne."""
    for chemin in (collect.BASE / "data" / "images").glob(f"{mid}-*.jpg"):
        if f"images/{chemin.name}" != gardee:
            chemin.unlink()


def corriger(mid: str, champs: dict, recuperer=None) -> str:
    """Enregistre les champs modifiés ; rend l'erreur, ou une chaîne vide.

    `recuperer` range dans data/images la photo reçue ; appelé une fois la fiche vérifiée.
    """
    corrections = _json(CORRECTIONS, {})
    origine = next((m for m in _json(RELEVE, []) if m["id"] == mid), None)
    if origine is None and not mid.startswith("E"):
        return f"musée {mid} inconnu"
    nouvelles = {**corrections.get(mid, {}), **champs}
    if not nouvelles.get("retire"):
        nouvelles.pop("retire", None)
        probleme = erreur({**(origine or {}), **nouvelles, "id": mid})
        if probleme:
            return probleme
    if recuperer and champs.get("image"):
        try:
            recuperer(champs["image"])
        except ValueError as exc:
            return str(exc)
    photo = nouvelles.get("image", (origine or {}).get("image", ""))
    if origine:  # une valeur identique au relevé n'est plus une correction
        nouvelles = {k: v for k, v in nouvelles.items() if k == "retire" or v != origine.get(k, "")}
    corrections.pop(mid, None)
    if nouvelles:
        corrections[mid] = nouvelles
    CORRECTIONS.write_text(json.dumps(dict(sorted(corrections.items())), ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")
    oublier_photos(mid, photo)
    return ""


def traiter(etiquette: str, issue: dict) -> bool:
    import issues

    if etiquette != "modifier":
        return False
    lue = lire(issue)
    if not lue:
        print("Fiche de musée illisible pour l'issue", issue["number"], file=sys.stderr)
        return False

    def recuperer(url: str) -> None:
        issues.recuperer_image({"id": lue[0], "redaction": {"image": {"url": url}}}, issue["number"])

    probleme = corriger(*lue, recuperer if issues.actif() else None)
    if issues.actif():
        s, depot = issues._session()
        adresse = f"{issues.API}/repos/{depot}/issues/{issue['number']}"
        if probleme:
            # Sans « modifier », l'issue restée ouverte signale l'échec dans la page d'administration.
            s.post(f"{adresse}/comments", json={"body": f"Musée non enregistré : {probleme}."})
        s.delete(f"{adresse}/labels/modifier")
        if not probleme:
            s.patch(adresse, json={"state": "closed", "state_reason": "completed"})
    print(f"Musée {lue[0]} : {probleme or 'enregistré'}", file=sys.stderr if probleme else sys.stdout)
    return not probleme
