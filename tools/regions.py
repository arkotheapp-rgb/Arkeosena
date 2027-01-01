"""Prépare data/regions.json : les pays et leurs régions, en français, pour la fiche des musées.

Deux bases mondiales en libre accès, qui reprennent la norme ISO 3166-2 :
- Unicode CLDR (licence Unicode) : la liste des pays et le découpage de chacun ;
- Wikidata (CC0) : le nom français des régions.

Le premier niveau de découpage est retenu : régions en France et en Italie, communautés autonomes en Espagne, Länder en
Allemagne, provinces en Turquie. Là où il compte des dizaines de communes, `CHOISIES` donne un niveau plus utile.

    python tools/regions.py

À relancer seulement quand un pays change ses régions ; relire ensuite les différences : un musée dont la région
a changé de nom doit être corrigé.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sources  # noqa: E402

SORTIE = Path(__file__).resolve().parents[1] / "data" / "regions.json"
CLDR = "https://raw.githubusercontent.com/unicode-org/cldr-json/main/cldr-json/"
REQUETE = """SELECT ?code ?fr ?en ?fin WHERE { ?item wdt:P300 ?code .
 OPTIONAL{?item rdfs:label ?fr FILTER(lang(?fr)="fr")} OPTIONAL{?item rdfs:label ?en FILTER(lang(?en)="en")}
 OPTIONAL{?item wdt:P576 ?fin} }"""

# Noms déjà employés sur le site, ou plus courts que ceux du CLDR.
PAYS = {"VA": "Vatican", "HK": "Hong Kong", "MO": "Macao", "PS": "Palestine", "CD": "République démocratique du Congo",
        "CG": "République du Congo", "MM": "Birmanie"}
# Ce qui n'est pas un pays, n'a pas d'habitants ou figure parmi les régions d'un autre pays (France, Finlande, États-Unis).
IGNORES = set("AC AQ BV CC CP CQ CX DG EA EU EZ GS HM IC IO QO SJ TA TF UM UN XA XB ZZ "
              "BL GF GP MF MQ NC PF PM RE WF YT AX BQ AS GU MP PR VI".split())
CHOISIES = {
    "FR": ["Auvergne-Rhône-Alpes", "Bourgogne-Franche-Comté", "Bretagne", "Centre-Val de Loire", "Corse", "Grand Est",
           "Hauts-de-France", "Île-de-France", "Normandie", "Nouvelle-Aquitaine", "Occitanie", "Pays de la Loire",
           "Provence-Alpes-Côte d'Azur", "Guadeloupe", "Guyane", "La Réunion", "Martinique", "Mayotte", "Nouvelle-Calédonie",
           "Polynésie française", "Saint-Barthélemy", "Saint-Martin", "Saint-Pierre-et-Miquelon", "Wallis-et-Futuna"],
    "BE": ["Anvers", "Brabant flamand", "Brabant wallon", "Bruxelles-Capitale", "Flandre-Occidentale", "Flandre-Orientale",
           "Hainaut", "Liège", "Limbourg", "Luxembourg", "Namur"],
    "BI": ["Buhumuza", "Bujumbura", "Burunga", "Butanyerera", "Gitega"],  # depuis 2025
    "LV": ["Courlande", "Latgale", "Riga", "Vidzeme", "Zemgale"],
    "MC": [],
    "MG": ["Antananarivo", "Antsiranana", "Fianarantsoa", "Mahajanga", "Toamasina", "Toliara"],  # provinces historiques
    "MK": ["Est", "Nord-Est", "Pélagonie", "Polog", "Skopje", "Sud-Est", "Sud-Ouest", "Vardar"],
    "MT": ["Gozo et Comino", "Malte"],
    "SI": ["Basse-Save", "Carinthie slovène", "Drave", "Goriška", "Haute-Carniole", "Littoral-Carniole-Intérieure",
           "Littoral-Karst", "Mura", "Save centrale", "Savinja", "Slovénie centrale", "Slovénie du Sud-Est"],
    "XK": ["Ferizaj", "Gjakova", "Gjilan", "Mitrovica", "Peja", "Pristina", "Prizren"],
}
# Codes que le CLDR n'a pas encore, et codes à écarter : villes déjà comprises dans leur comitat, territoires listés ailleurs.
AJOUTS = {"NO": ["31", "32", "33", "39", "40", "55", "56"]}  # les comtés de 2024
RETRAITS = {"HU": "BC DE DU EG ER GY HV KM KV MI NK NY PS SD SF SH SK SN SS ST TB VM ZE".split(),
            "NL": ["AW", "BQ1", "BQ2", "BQ3", "CW", "SX"], "NO": ["22"], "RS": ["KM"], "CN": ["HK", "MO", "TW"], "US": ["UM"]}
NOMS = {"GE-AB": "Abkhazie", "HR-01": "Comitat de Zagreb", "HR-21": "Ville de Zagreb", "BG-22": "Sofia-ville",
        "BY-HM": "Minsk-ville", "UA-30": "Kiev-ville", "GR-69": "Mont Athos", "US-DC": "District de Columbia",
        # Sans nom dans Wikidata, ou réformées depuis peu
        "CD-KS": "Kasaï", "CI-MG": "Montagnes", "ET-SN": "Éthiopie du Sud", "KR-29": "Gwangju", "KR-46": "Jeolla du Sud",
        "PH-BTG": "Batangas", "PH-LAG": "Laguna", "PH-MAD": "Marinduque", "PH-QUE": "Quezon"}
GENRES = ("province|région|region|oblast|voblast|district|canton|comté|comitat|préfecture|voïvodie|département|gouvernorat|"
          "wilaya|land|périphérie|communauté|état|raion|raïon|județ|commune|municipalité|paroisse|division|émirat|"
          "gouvernement|région autonome|république autonome|comarque|quartier|kraï")
RE_GENRE = re.compile(rf"^(?:{GENRES}) (?:de la |de l['’]|du |des |de |d['’])(?=\S)", re.I)


def court(nom: str) -> str:
    """« oblast de Lviv » -> « Lviv »."""
    nom = re.sub(r" (?:municipality|district|county|region)$", "", RE_GENRE.sub("", nom.strip()), flags=re.I).replace("’", "'")
    return nom[:1].upper() + nom[1:]


def tri(nom: str) -> str:
    nom = nom.translate(str.maketrans("ŁłØøĐđƏəı", "LlOoDdEei"))
    return "".join(c for c in unicodedata.normalize("NFD", nom) if not unicodedata.combining(c)).lower()


def telecharger(adresse: str, **options) -> requests.Response:
    for essai in range(4):  # Wikidata est parfois saturé
        r = requests.get(adresse, headers={"User-Agent": "liste-des-regions/1.0", "Accept": "text/csv, application/json"}, timeout=90, **options)
        if r.status_code < 500:
            break
        time.sleep(5 * (essai + 1))
    r.raise_for_status()
    return r


def nommer(codes: dict[str, str]) -> list[str]:
    """Les noms courts ; deux régions qui auraient le même gardent leur nom complet."""
    courts = {c: NOMS.get(c) or court(n) for c, n in codes.items()}
    double = {n for n in courts.values() if list(courts.values()).count(n) > 1}
    return sorted({(codes[c][:1].upper() + codes[c][1:]) if n in double else n for c, n in courts.items()}, key=tri)


def main() -> None:
    territoires = telecharger(CLDR + "cldr-localenames-full/main/fr/territories.json").json()
    territoires = territoires["main"]["fr"]["localeDisplayNames"]["territories"]
    decoupage = telecharger(CLDR + "cldr-core/supplemental/subdivisionContainment.json").json()["supplemental"]["subdivisionContainment"]
    decoupage = decoupage.get("subgroup", decoupage)
    noms: dict[str, str] = {}
    for r in csv.DictReader(io.StringIO(telecharger("https://query.wikidata.org/sparql", params={"query": REQUETE}).content.decode("utf-8"))):
        # Une région supprimée porte une date de fin. Entre plusieurs noms, le plus court, toujours le même d'une fois à l'autre.
        nom = r["fr"] or r["en"]
        if nom and not r["fin"]:
            noms[r["code"]] = min(noms.get(r["code"], nom), nom, key=lambda n: (len(n), n))

    def regions(code: str) -> dict[str, str]:
        """Le premier niveau ; une région disparue ou un simple regroupement laisse la place à ce qu'il contient."""
        trouvees = {}
        for c in decoupage.get(code, {}).get("_contains", []):
            iso = f"{c[:2].upper()}-{c[2:].upper()}"
            if iso in noms or iso in NOMS:
                trouvees[iso] = noms.get(iso) or NOMS[iso]
            elif c in decoupage:
                trouvees |= regions(c)
            else:
                print("Sans nom, écartée :", iso, file=sys.stderr)
        return trouvees

    sortie = {}
    for code, nom in territoires.items():
        if not re.fullmatch(r"[A-Z]{2}", code) or code in IGNORES:
            continue
        nom = PAYS.get(code, nom).replace("’", "'")
        codes = {} if code in CHOISIES else regions(code)
        codes |= {f"{code}-{c}": noms[f"{code}-{c}"] for c in AJOUTS.get(code, [])}
        codes = {c: n for c, n in codes.items() if c[3:] not in RETRAITS.get(code, [])}
        sortie[nom] = {"zone": sources.zone_du_pays(nom), "regions": CHOISIES[code] if code in CHOISIES else nommer(codes)}
    absents = {p.replace("_", " ") for p in sources.EUROPE} - set(sortie)
    if absents:
        sys.exit(f"Pays d'Europe manquants : {', '.join(sorted(absents))}")
    lignes = [f" {json.dumps(p, ensure_ascii=False)}: {json.dumps(sortie[p], ensure_ascii=False)}" for p in sorted(sortie, key=tri)]
    SORTIE.write_text("{\n" + ",\n".join(lignes) + "\n}\n", encoding="utf-8")
    print(f"{len(sortie)} pays, {sum(len(p['regions']) for p in sortie.values())} régions")


if __name__ == "__main__":
    main()
