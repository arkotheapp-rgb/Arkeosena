"""Page de validation locale : relire, corriger, publier ou rejeter les fiches.

Usage : python admin.py   puis ouvrir http://127.0.0.1:8000
Chaque publication régénère aussitôt le site dans public/.
(En production, cette page sera remplacée par Decap CMS, protégé par connexion.)
"""
from __future__ import annotations

import json
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import build
import collect

ZONES = ["France", "Europe", "Monde"]
PERIODES = [""] + [p for p, _ in collect.PERIODES]

CSS = """body{font:15px system-ui,sans-serif;max-width:900px;margin:0 auto;padding:1rem;background:#f6f4f0;color:#222}
h1{font-size:1.3rem}.fiche{background:#fff;border:1px solid #ddd;border-radius:6px;padding:1rem;margin:1rem 0}
label{display:block;font-size:12px;color:#666;margin-top:.6rem}input,textarea,select{width:100%;font:inherit;padding:.4rem}
textarea{height:5rem}.rangee{display:flex;gap:.6rem}.rangee>*{flex:1}.boutons{display:flex;gap:.6rem;margin-top:.8rem}
button{padding:.5rem 1rem;border:0;border-radius:4px;cursor:pointer;font:inherit}.publier{background:#2f6d3a;color:#fff}
.rejeter{background:#eee}.meta{font-size:12px;color:#666}.vide{color:#666}"""


def options(valeurs, choisie):
    return "".join(f'<option{" selected" if v == choisie else ""}>{escape(v)}</option>' for v in valeurs)


def rendu() -> str:
    articles = collect.charger()
    attente = [a for a in articles if a["statut"] == "a_valider"]
    nb_pub = sum(a["statut"] == "publie" for a in articles)
    fiches = []
    for a in attente:
        fiches.append(f"""<form class="fiche" method="post">
<div class="meta">{escape(a['source'])} · {escape(a.get('date', ''))} · <a href="{escape(a['lien'])}" target="_blank" rel="noopener">voir l'original</a></div>
<input type="hidden" name="id" value="{a['id']}">
<label>Titre</label><input name="titre" value="{escape(a['titre'])}">
<label>Chapô</label><textarea name="chapo">{escape(a.get('chapo', ''))}</textarea>
<div class="rangee"><div><label>Zone</label><select name="zone">{options(ZONES, a['zone'])}</select></div>
<div><label>Période</label><select name="periode">{options(PERIODES, collect.separer_periodes(a.get('periode', ''))[0])}</select></div>
<div><label>Deuxième période (facultatif)</label><select name="periode2">{options(PERIODES, collect.separer_periodes(a.get('periode', ''))[1])}</select></div></div>
<div class="boutons"><button class="publier" name="action" value="publier">Publier</button>
<button class="rejeter" name="action" value="rejeter">Rejeter</button></div></form>""")
    corps = "".join(fiches) or '<p class="vide">Rien à valider pour le moment.</p>'
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Validation</title>
<style>{CSS}</style></head><body><h1>À valider : {len(attente)} · publiés : {nb_pub}</h1>{corps}</body></html>"""


class Gestion(BaseHTTPRequestHandler):
    def do_GET(self):
        self._envoyer(rendu())

    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", 0))
        champs = {k: v[0] for k, v in parse_qs(self.rfile.read(longueur).decode()).items()}
        articles = collect.charger()
        for a in articles:
            if a["id"] == champs.get("id"):
                for cle in ("titre", "chapo", "zone", "periode"):
                    if cle in champs:
                        a[cle] = champs[cle].strip()
                a["periode"] = collect.joindre_periodes(a.get("periode", ""), champs.get("periode2", ""))
                a["statut"] = "publie" if champs.get("action") == "publier" else "rejete"
        collect.enregistrer(articles)
        build.construire()
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def _envoyer(self, html: str):
        data = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    print("Page de validation : http://127.0.0.1:8000")
    HTTPServer(("127.0.0.1", 8000), Gestion).serve_forever()
