"""Publie chaque nouvel article sur Bluesky et sur la page Facebook d'Arkeosena, avec une image « repère ».

L'image situe la découverte (où, quand, frise des périodes) et pose la question encore ouverte. Elle est dessinée ici :
aucune photo n'est reprise. Les textes sont ceux que l'éditeur a relus avant de publier l'article.
Un réseau sans ses secrets est ignoré ; rien n'est publié tant qu'aucun n'est réglé (voir README).

    python reseaux.py --apercu dossier    # écrit les images et les textes, sans rien publier
    python reseaux.py --article ADRESSE   # annonce cet article tout de suite, même ancien
    python reseaux.py                     # publie ce qui est en attente (lancé par .github/workflows/reseaux.yml)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import build
from build import NOM_SITE, URL_SITE, composer
from strates import COUCHES, couche, objet, onde, police

SUIVI = build.BASE / "data" / "reseaux.json"  # {article: {réseau: {"ref": …, "le": …}}}
PARIS = ZoneInfo("Europe/Paris")
HEURES = range(8, 21)  # pas de publication la nuit (heure de Paris)
ECART = timedelta(minutes=110)  # entre deux publications sur un même réseau : dix articles validés d'un coup s'étalent
FRAICHEUR = timedelta(days=5)  # un article en ligne depuis plus longtemps n'est plus annoncé
GRAPH = "https://graph.facebook.com/v27.0"
BLUESKY = "https://bsky.social/xrpc"
BLUESKY_MAX = 300  # caractères par publication
FRISE = [("prehistoire", "Préhistoire"), ("neolithique", "Néolithique"), ("protohistoire", "Bronze et Fer"),
         ("antiquite", "Antiquité"), ("moyen-age", "Moyen Âge"), ("moderne", "Moderne")]


class Refus(Exception):
    """Le réseau a répondu non : rien n'a été publié, on pourra réessayer."""


# --- Textes ---------------------------------------------------------------------------------------------------------

def texte_reseau(a: dict) -> str:
    """Texte relu par l'éditeur ; le chapô pour un article antérieur à ce champ. Vide : l'éditeur ne veut pas l'annoncer."""
    return a["redaction"].get("reseau", a.get("chapo", "")).strip()


def source_courte(a: dict) -> str:
    """« BAEFE », « Inrap » : sans le nom développé ni « (page Facebook) »."""
    return re.split(r" — | \(", a["source"])[0]


def texte_bluesky(a: dict) -> tuple[str, list[dict]]:
    """Texte et zones cliquables, repérées en octets UTF-8 comme le demande Bluesky."""
    lien, mot = "Lire l'article", "#archéologie"
    fin = f"\n\n{lien} · Source : {source_courte(a)}\n{mot}"
    texte = textwrap.shorten(texte_reseau(a), BLUESKY_MAX - len(fin), placeholder="…") + fin

    def zone(extrait: str, action: dict) -> dict:
        debut = len(texte[:texte.rindex(extrait)].encode())
        return {"index": {"byteStart": debut, "byteEnd": debut + len(extrait.encode())}, "features": [action]}
    return texte, [zone(lien, {"$type": "app.bsky.richtext.facet#link", "uri": adresse(a)}),
                   zone(mot, {"$type": "app.bsky.richtext.facet#tag", "tag": mot[1:]})]


def texte_facebook(a: dict) -> str:
    """Sans adresse web : Facebook limite à quelques-unes par mois les publications d'une page qui contiennent un lien."""
    r = a["redaction"]
    interet = (r.get("interet") or "").split("\n\n")[0].strip()
    return "\n\n".join(x for x in [
        texte_reseau(a),
        f"Pourquoi c'est intéressant : {interet}" if interet else "",
        f"La question encore ouverte : {r['question']}" if r.get("question") else "",
        f"Source : {source_courte(a)}. L'article complet est sur le site {NOM_SITE}, dont l'adresse figure sur l'image et sur notre page.",
    ] if x)


def adresse(a: dict) -> str:
    return f"{URL_SITE}/articles/{a['id']}.html"


# --- Image ----------------------------------------------------------------------------------------------------------

def abreger(t: str, maximum: int = 90) -> str:
    """Un lieu ou une date trop long s'arrête à une virgule, un point-virgule ou une parenthèse, jamais au milieu d'une phrase."""
    if len(t) <= maximum:
        return t
    coupes = [m.start() for m in re.finditer(r"[,;] | \(", t[:maximum]) if t[:m.start()].count("(") == t[:m.start()].count(")")]
    return t[:coupes[-1]].rstrip() if coupes else textwrap.shorten(t, maximum, placeholder="…")


def reperes(a: dict) -> list[tuple[str, str]]:
    r = a["redaction"]
    # Les lieux répètent parfois le pays, déjà affiché au-dessus du titre.
    lieu = re.sub(r"^(\w+)\. (?=.*\b\1$)", "", r.get("lieu", ""))
    quand = r.get("datation") or ("" if r.get("periode") == "Non précisée" else r.get("periode", ""))
    return [(k, abreger(v)) for k, v in (("Où ?", lieu or r.get("pays", "")), ("Quand ?", quand)) if v]


def description(a: dict) -> str:
    """Texte lu à la place de l'image par les lecteurs d'écran."""
    question = a["redaction"].get("question")
    return " ".join([f"Fiche {NOM_SITE}. {a['titre']}."] + [f"{k} {v.rstrip('.…')}." for k, v in reperes(a)]
                    + ([f"La question encore ouverte : {question}"] if question else []))


def page_image(a: dict) -> str:
    r = a["redaction"]
    periodes = (r.get("periode") or a.get("periode", "")).split(" / ")
    c = COUCHES[couche(periodes[0])]
    actives = {couche(p) for p in periodes}
    pays = r.get("pays", "")
    surtitre = " · ".join(x for x in [a["zone"], pays if pays != a["zone"] else ""] if x)
    taille = 80 if len(a["titre"]) < 60 else 70 if len(a["titre"]) < 85 else 60
    lignes = "".join(f"<dt>{k}</dt><dd>{composer(v)}</dd>" for k, v in reperes(a))
    intitule, texte = ("La question encore ouverte", r["question"]) if r.get("question") else ("À retenir", texte_reseau(a))
    encadre = f'<div class="encadre"><b>{intitule}</b>{composer(texte)}</div>' if texte else ""
    frise = "".join(f'<i class="{"ici" if cle in actives else ""}" style="background:{COUCHES[cle].fond};color:{COUCHES[cle].texte}">{nom}</i>'
                    for cle, nom in FRISE) if actives - {"melee"} else ""
    base = (build.BASE / "assets").as_uri() + "/"
    return f"""<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><style>{police(base)}
*{{box-sizing:border-box;margin:0}}
body{{width:1080px;height:1350px;overflow:hidden;display:flex;flex-direction:column;font-family:'Familjen Grotesk',sans-serif;color:#2a1a10;background:#cfe6ea}}
.haut{{padding:56px 64px 20px}}
.marque{{display:flex;align-items:center;gap:18px;font-size:40px;font-weight:700}}.marque img{{height:66px}}
.meta{{margin-top:44px;font-size:32px;font-weight:700;color:#a8452c}}
h1{{margin-top:12px;font-size:{taille}px;line-height:1.08;letter-spacing:-.01em;text-wrap:balance}}
.onde{{display:block;width:100%;height:44px;margin-bottom:-1px}}
.bas{{flex:1;display:flex;flex-direction:column;justify-content:space-between;gap:24px;padding:24px 64px 52px;background:{c.fond};color:{c.texte}}}
.fiche{{display:flex;gap:44px;align-items:center}}.objet{{flex:none;width:150px;height:165px}}
dl{{font-size:36px;line-height:1.25}}dt{{font-weight:700;font-size:28px}}dd+dt{{margin-top:16px}}
.encadre{{padding:26px 32px;border-radius:6px;background:#fff;color:#2a1a10;font-size:36px;line-height:1.28}}.encadre b{{display:block;margin-bottom:6px;font-size:28px;color:#a8452c}}
.frise{{display:flex;height:64px;align-items:flex-end}}
.frise i{{flex:1;height:44px;display:grid;place-items:center;font:600 21px 'Familjen Grotesk',sans-serif;white-space:nowrap;box-shadow:inset 0 0 0 1px #ffffff55}}
.frise .ici{{flex:1.5;height:64px;font-size:27px;font-weight:700;box-shadow:inset 0 0 0 4px {c.texte}}}
.pied{{display:flex;justify-content:space-between;gap:30px;font-size:28px}}.pied b{{white-space:nowrap}}
</style><div class="haut"><div class="marque"><img src="{base}logo.svg" alt="">{NOM_SITE}</div>
<p class="meta">{escape(surtitre)}</p><h1>{composer(a["titre"])}</h1></div>
{onde(1, c.fond)}<div class="bas"><div class="fiche">{objet(c)}<dl>{lignes}</dl></div>{encadre}
{f'<div class="frise">{frise}</div>' if frise else ""}
<div class="pied"><span>Source : {composer(source_courte(a))}</span><b>{escape(URL_SITE.split("://")[1])}</b></div></div></html>"""


def image(a: dict) -> bytes:
    """L'image en JPEG de 1080 × 1350, photographiée par Chrome, déjà présent sur les machines de GitHub."""
    from PIL import Image
    chrome = os.environ.get("CHROME") or next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chrome"))), None)
    if not chrome:
        sys.exit("Chrome est introuvable : indiquez son chemin dans la variable CHROME.")
    with tempfile.TemporaryDirectory() as d:
        page, vue = Path(d, "carte.html"), Path(d, "carte.png")
        page.write_text(page_image(a), encoding="utf-8")
        subprocess.run([chrome, "--headless", "--no-sandbox", "--hide-scrollbars", "--allow-file-access-from-files", f"--user-data-dir={d}/profil",
                        "--window-size=1080,1350", "--virtual-time-budget=3000", f"--screenshot={vue}", page.as_uri()],
                       check=True, capture_output=True, timeout=90)
        sortie = io.BytesIO()
        Image.open(vue).convert("RGB").save(sortie, "JPEG", quality=88)
    return sortie.getvalue()


# --- Réseaux --------------------------------------------------------------------------------------------------------

def appel(methode: str, url: str, jeton: str = "", **options) -> dict:
    # Le jeton va dans l'en-tête, jamais dans l'adresse : le journal de ce dépôt est public.
    entetes = {**({"Authorization": f"Bearer {jeton}"} if jeton else {}), **options.pop("headers", {})}
    r = requests.request(methode, url, headers=entetes, timeout=60, **options)
    if not r.ok:
        raise Refus(f"{url.split('/')[2]} a répondu {r.status_code} : {r.text[:300]}")
    return r.json() if r.content else {}


class Bluesky:
    nom, secrets = "bluesky", ("BLUESKY_IDENTIFIANT", "BLUESKY_MOT_DE_PASSE")

    def ouvrir(self) -> None:
        s = appel("POST", f"{BLUESKY}/com.atproto.server.createSession",
                  json={"identifier": os.environ[self.secrets[0]].strip().lstrip("@"), "password": os.environ[self.secrets[1]].strip()})
        self.jeton, self.compte = s["accessJwt"], s["did"]

    def preparer(self, a: dict, jpeg: bytes) -> dict:
        blob = appel("POST", f"{BLUESKY}/com.atproto.repo.uploadBlob", self.jeton, data=jpeg, headers={"Content-Type": "image/jpeg"})["blob"]
        texte, zones = texte_bluesky(a)
        return {"$type": "app.bsky.feed.post", "text": texte, "facets": zones, "langs": ["fr"],
                "createdAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "embed": {"$type": "app.bsky.embed.images", "images": [
                    {"image": blob, "alt": description(a), "aspectRatio": {"width": 1080, "height": 1350}}]}}

    def publier(self, pret: dict) -> str:
        return appel("POST", f"{BLUESKY}/com.atproto.repo.createRecord", self.jeton,
                     json={"repo": self.compte, "collection": "app.bsky.feed.post", "record": pret})["uri"]

    def retirer(self, ref: str) -> None:
        appel("POST", f"{BLUESKY}/com.atproto.repo.deleteRecord", self.jeton,
              json={"repo": self.compte, "collection": "app.bsky.feed.post", "rkey": ref.rsplit("/", 1)[1]})


class Facebook:
    nom, secrets = "facebook", ("FACEBOOK_PAGE_ID", "FACEBOOK_JETON")

    def ouvrir(self) -> None:
        self.page, self.jeton = (os.environ[s].strip() for s in self.secrets)

    def preparer(self, a: dict, jpeg: bytes) -> dict:
        return {"data": {"caption": texte_facebook(a), "alt_text_custom": description(a)},
                "files": {"source": ("arkeosena.jpg", jpeg, "image/jpeg")}}

    def publier(self, pret: dict) -> str:
        r = appel("POST", f"{GRAPH}/{self.page}/photos", self.jeton, **pret)
        return r.get("post_id") or r["id"]

    def retirer(self, ref: str) -> None:
        appel("DELETE", f"{GRAPH}/{ref}", self.jeton)


# --- Choix de l'article et suivi ------------------------------------------------------------------------------------

def enregistrer(suivi: dict) -> None:
    SUIVI.write_text(json.dumps(suivi, ensure_ascii=False, indent=2), encoding="utf-8")


def en_attente(articles: list[dict], suivi: dict, reseau: str, maintenant: datetime) -> list[dict]:
    """Articles à annoncer sur ce réseau, le plus ancien d'abord ; aucun si le dernier envoi est trop récent."""
    envois = [datetime.fromisoformat(s[reseau]["le"]) for s in suivi.values() if reseau in s]
    if maintenant.astimezone(PARIS).hour not in HEURES or (envois and maintenant - max(envois) < ECART):
        return []
    dates = build.dates_publication()
    choisis = [(dates[a["id"]][0], a) for a in articles
               if a["statut"] == "publie" and a.get("redaction") and a["id"] in dates and reseau not in suivi.get(a["id"], {})
               and texte_reseau(a) and maintenant - datetime.fromisoformat(dates[a["id"]][0]) < FRAICHEUR]
    return [a for _, a in sorted(choisis, key=lambda x: x[0])]


def en_ligne(a: dict) -> bool:
    """La page de l'article répond : le lien annoncé ne doit pas mener à une erreur."""
    return requests.get(adresse(a), timeout=30).ok


def demande(articles: list[dict], adresse_article: str) -> dict:
    """L'article désigné par son adresse sur le site (ou son seul identifiant)."""
    trouve = re.search(r"([0-9a-f]{12})(\.html)?/?$", adresse_article.strip())
    a = next((a for a in articles if trouve and a["id"] == trouve[1] and a["statut"] == "publie" and a.get("redaction")), None)
    if not a:
        sys.exit("Aucun article en ligne à cette adresse : copiez celle de sa page sur le site.")
    return a


def traiter(reseau, articles: list[dict], suivi: dict, maintenant: datetime, voulu: dict | None = None) -> None:
    """Retire les annonces des articles supprimés du site, puis publie au plus un article (`voulu` s'il est donné)."""
    retires = [a["id"] for a in articles if a["statut"] != "publie" and reseau.nom in suivi.get(a["id"], {})]
    if voulu and reseau.nom in suivi.get(voulu["id"], {}):
        print(f"{reseau.nom} : cet article a déjà été annoncé")
        choix = []
    else:
        choix = [voulu] if voulu else en_attente(articles, suivi, reseau.nom, maintenant)
    a = next(filter(en_ligne, choix), None)
    reseau.ouvrir()  # même sans rien à annoncer : un mot de passe refusé se voit tout de suite
    if not a:
        print(f"{reseau.nom} : connexion réussie, rien à annoncer pour l'instant")
    for i in retires:
        ref = suivi[i][reseau.nom]["ref"]
        if ref:
            reseau.retirer(ref)
        del suivi[i][reseau.nom]
        if not suivi[i]:
            del suivi[i]
        enregistrer(suivi)
        print(f"{reseau.nom} : annonce de {i} retirée")
    if not a:
        return
    pret = reseau.preparer(a, image(a))
    # Noté avant l'envoi : si la réponse se perd en route, l'article est peut-être en ligne et ne doit pas partir deux fois.
    note = suivi.setdefault(a["id"], {})[reseau.nom] = {"ref": "", "le": maintenant.isoformat(timespec="seconds")}
    try:
        note["ref"] = reseau.publier(pret)
        print(f"{reseau.nom} : {a['titre']}")
    except Refus:
        del suivi[a["id"]][reseau.nom]
        if not suivi[a["id"]]:
            del suivi[a["id"]]
        raise
    finally:
        enregistrer(suivi)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apercu", type=Path, help="écrit dans ce dossier l'image et les textes de chaque article en ligne, sans rien publier")
    p.add_argument("--article", default="", help="adresse de l'article à annoncer tout de suite")
    o = p.parse_args()
    articles = json.loads(build.DATA.read_text(encoding="utf-8"))
    voulu = demande(articles, o.article) if o.article.strip() else None
    if o.apercu:
        o.apercu.mkdir(parents=True, exist_ok=True)
        for a in articles:
            if a["statut"] == "publie" and a.get("redaction"):
                (o.apercu / f"{a['id']}.jpg").write_bytes(image(a))
                (o.apercu / f"{a['id']}.txt").write_text(
                    f"BLUESKY\n{texte_bluesky(a)[0]}\n\nFACEBOOK\n{texte_facebook(a)}\n\nDESCRIPTION DE L'IMAGE\n{description(a)}\n", encoding="utf-8")
        return
    suivi = json.loads(SUIVI.read_text(encoding="utf-8")) if SUIVI.exists() else {}
    erreurs = []
    for reseau in (Bluesky(), Facebook()):
        if not all(os.environ.get(s, "").strip() for s in reseau.secrets):
            print(f"{reseau.nom} : pas encore relié (secrets {' et '.join(reseau.secrets)})")
            continue
        try:
            traiter(reseau, articles, suivi, datetime.now(timezone.utc), voulu)
        except (Refus, requests.RequestException, subprocess.SubprocessError) as e:  # l'autre réseau est servi quand même
            erreurs.append(f"{reseau.nom} : {e}")
    if erreurs:
        sys.exit("\n".join(erreurs))


if __name__ == "__main__":
    main()
