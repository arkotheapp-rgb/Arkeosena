"""Génère le site public (HTML statique + flux RSS) à partir des fiches publiées."""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from html import escape
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "articles.json"
EXPOS = BASE / "data" / "expositions.json"
SORTIE = BASE / "public"
NOM_SITE = "Arkeosena"
# Adresse du site, pour le flux RSS et le plan du site. En ligne, le workflow Site la lit dans les réglages
# GitHub Pages : elle suit donc le nom de domaine choisi. La valeur par défaut sert aux essais locaux.
URL_SITE = (os.environ.get("URL_SITE") or "https://arkotheapp-rgb.github.io/Arkeosena").rstrip("/")

# Tag « À la Une » : l'article passe en tête, dans la limite de UNE_MAX articles et de UNE_JOURS jours
# (jour du tag compris, en heure UTC). Mêmes valeurs dans admin/validation.html.
UNE_MAX = 3
UNE_JOURS = 15


def fond(prefixe: str) -> str:
    """Sanglier gaulois en filigrane, très pâle, fixe derrière le texte.

    Dessiné deux fois au même endroit : dans le bandeau, dont le fond opaque masque les articles qui
    défilent, et derrière la page. Les deux partent du bas du bandeau, puis remontent pour que la frise de
    chevrons du haut (centre à 6,7 % de la hauteur de l'image) tombe sur la ligne des rubriques.
    """
    return (".bandeau::after,main::before{content:'';position:fixed;z-index:-1;left:50%;pointer-events:none;"
            "width:min(1200px,96vw);aspect-ratio:1400/788;transform:translate(-50%,calc(-6.7% - 21.7px));"
            f"background:url({prefixe}sanglier.webp) center/100% 100% no-repeat}}"
            "main::before{margin-top:-1rem}")  # annule la marge intérieure de main


RUBRIQUES = [("index", "À la une", None), ("france", "France", "France"),
             ("europe", "Europe", "Europe"), ("monde", "Monde", "Monde")]
MENU = [(s, t) for s, t, _ in RUBRIQUES] + [("expositions", "Expositions")]

CSS = """
:root{--fond:#faf7f2;--texte:#2b2620;--doux:#6b6358;--accent:#8a4b2a;--ligne:#e4ddd2}
*{box-sizing:border-box}body{margin:0;font:17px/1.55 Georgia,serif;background:var(--fond);color:var(--texte)}
/* Logo et rubriques restent en haut pendant le défilement ; clip-path retient le filigrane dans le bandeau. */
/* La barre de défilement est toujours là : sans elle, les pages courtes se décaleraient vers la droite. */
html{overflow-y:scroll;scroll-padding-top:11rem}.bandeau{position:sticky;top:0;z-index:1;background:var(--fond);clip-path:inset(0)}
/* Logo, nom et rubriques partent du bord gauche de la colonne des articles (820 px, marge de 1rem). */
header,nav{--bord:max(1rem,calc(50% - 410px + 1rem))}
header{border-bottom:1px solid var(--ligne);padding:1.2rem var(--bord)}
header h1{margin:0;font-size:1.7rem;letter-spacing:.02em}header h1 a{display:inline-flex;vertical-align:top;align-items:center;gap:.6rem;color:inherit;text-decoration:none}
header .logo{display:block;height:3.4rem;width:auto}header p{margin:.2rem 0 0;color:var(--doux);font:14px system-ui,sans-serif}
nav{display:flex;gap:1.4rem;padding:.7rem var(--bord);border-bottom:1px solid var(--ligne);font:15px system-ui,sans-serif}
nav a{color:var(--texte);text-decoration:none}nav a.actif{color:var(--accent);font-weight:600}
/* Copie invisible en gras : chaque rubrique garde la même largeur, active ou non. */
nav a{display:inline-flex;flex-direction:column}nav a::after{content:attr(data-titre);height:0;overflow:hidden;visibility:hidden;font-weight:600}
main{max-width:820px;margin:0 auto;padding:1rem}
article{display:grid;grid-template-columns:1fr 160px;gap:1rem;padding:1.2rem 0;border-bottom:1px solid var(--ligne)}
article.sans-image{grid-template-columns:1fr}
article img{width:160px;height:110px;object-fit:cover;border-radius:4px}
figure{margin:0}figcaption{font-size:.7rem;color:#7a7063;line-height:1.3;margin-top:.2rem}
.vignette figcaption{width:160px}.illus{margin:0 0 1.2rem}
.meta{font:13px system-ui,sans-serif;color:var(--doux);margin-bottom:.3rem}
.meta b{color:var(--accent);font-weight:600}
.meta .tag{display:inline-block;background:var(--accent);color:#fff;border-radius:3px;padding:.12rem .45rem 0;margin-right:.5rem;font-weight:600}
article h2{font-size:1.2rem;margin:.1rem 0 .4rem}article h2 a{color:inherit;text-decoration:none}
article p{margin:0}.source{font:13px system-ui,sans-serif;margin-top:.5rem}.source a{color:var(--accent)}
footer{max-width:820px;margin:2rem auto;padding:1rem;color:var(--doux);font:13px system-ui,sans-serif}
.partie{font-size:1.35rem;color:var(--accent);margin:1.6rem 0 0}
/* Image recadrée dans la page de validation : voir balise_image(). */
.recadre{display:block;position:relative;overflow:hidden;border-radius:4px}.illus .recadre{border-radius:6px}
.recadre img{position:absolute;max-width:none!important;max-height:none!important;object-fit:fill!important;border-radius:0!important}
article h3{font-size:1.2rem;margin:.1rem 0 .4rem}article h3 a{color:inherit;text-decoration:none}
.pratique{list-style:none;padding:0;margin:.7rem 0 0;font:14px/1.6 system-ui,sans-serif}.pratique b{font-weight:600;color:var(--doux)}
@media(max-width:600px){nav{gap:.3rem .5rem;flex-wrap:wrap}article{grid-template-columns:1fr}article img{width:100%;height:180px}.vignette figcaption{width:auto}
header{padding-block:.5rem}header h1{font-size:1.4rem}header .logo{height:2.4rem}header p{font-size:12px;line-height:1.3}}
/* Téléphone tenu à l'horizontale : le bandeau prendrait trop de place, il défile avec la page. */
@media(max-height:480px){html{scroll-padding-top:0}.bandeau{position:static}}
/* Une affiche d'exposition, souvent verticale, se montre en entier. */
article .affiche img{height:auto;max-height:240px;object-fit:contain;object-position:left top}
.illus.affiche img{display:block;max-width:100%;max-height:600px;border-radius:6px}
"""


CSS_ARTICLE = """
.lecture{max-width:720px;margin-left:max(0px,calc(50% - 410px))}.titre{font-size:2rem;line-height:1.15;margin:.3rem 0 .8rem}
.chapo{font-size:1.2rem;color:#3d362e;margin:0 0 1.2rem}.une{width:100%;max-height:420px;object-fit:cover;border-radius:6px}
.lecture h2{font-size:1.25rem;margin:1.8rem 0 .5rem;color:var(--accent)}.lecture p{margin:0 0 .9rem}
.fiche{list-style:none;padding:1rem 1.2rem;margin:2rem 0 1rem;border:1px solid var(--ligne);border-radius:8px;background:#fff;font:15px/1.8 system-ui,sans-serif}
.fiche b{display:inline-block;min-width:7.5rem}/* Le titre d'une exposition peut dépasser la colonne de texte ; plus long, il se partage en lignes égales. */
.titre.large{text-wrap:balance}@media(min-width:960px){.titre.large{margin-right:-100px}}
@media(max-width:600px){.titre.large{font-size:1.6rem}}
/* Avec une affiche : texte et informations à gauche, affiche à droite ; l'un sous l'autre sur petit écran. */
@media(min-width:860px){.lecture.duo{max-width:1040px}.duo .titre.large{margin-right:0}
.duo .cote{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:2rem;align-items:start}
.duo .illus{grid-area:1/2;margin:.4rem 0 0}.duo .texte{grid-area:1/1}.duo .fiche{margin-top:1.4rem}}
.infos li{display:flex}.infos b{flex:none}.infos span{white-space:pre-line}.avert{font:13px system-ui,sans-serif;color:var(--doux)}
"""


def icone(prefixe: str = "") -> str:
    """Logo dans l'onglet du navigateur."""
    return f'<link rel="icon" type="image/svg+xml" href="{prefixe}logo.svg">'


def marque(prefixe: str = "") -> str:
    """Logo et nom du site, avec lien vers l'accueil."""
    return (f'<h1><a href="{prefixe}index.html"><img class="logo" src="{prefixe}logo.svg" alt="" width="47" height="54">'
            f'{NOM_SITE}</a></h1>')


def date_fr(iso: str) -> str:
    if not iso:
        return ""
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre"]
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    return f"{d.day} {mois[d.month - 1]} {d.year}"


def lien_article(a: dict, prefixe: str = "") -> str:
    """Page Arkeosena si l'article a été rédigé (ou page de l'exposition), sinon la source."""
    if a.get("expo"):
        return f"{prefixe}expositions/{a['expo']['id']}.html"
    return f"{prefixe}articles/{a['id']}.html" if a.get("redaction") else escape(a["lien"])


def paragraphes(t: str) -> str:
    return "".join(f"<p>{escape(p.strip())}</p>" for p in (t or "").split("\n\n") if p.strip())


def page_article(a: dict) -> str:
    r = a["redaction"]
    quand = r.get("datation") or ("" if r.get("periode") == "Non précisée" else r.get("periode", ""))
    ou = ", ".join(x for x in [r.get("lieu"), r.get("pays")] if x)
    fiche = [("📍 Où ?", ou), ("📅 Quand ?", quand), ("⛏ Fouilles", r.get("fouilles", "")),
             ("🏛 Source", a["source"])]
    lignes = "".join(f"<li><b>{k}</b> {escape(v)}</li>" for k, v in fiche if v)
    ill = illustration(a, "../")
    img = (f'<figure class="illus">{balise_image(ill[0], cadre_article(a), 'class="une" ', haut_max=600)}'
           f'<figcaption>{ill[1]}</figcaption></figure>') if ill else ""
    sections = [("Ce qui a été découvert", r.get("decouverte")), ("Pourquoi c'est intéressant", r.get("interet")),
                ("Ce que l'on sait", r.get("ce_que_l_on_sait")), ("Ce que l'on ne sait pas encore", r.get("ce_que_l_on_ne_sait_pas"))]
    corps = "".join(f"<h2>{t}</h2>{paragraphes(v)}" for t, v in sections if v)
    videos = "".join(f'<li><b>▶</b> <a href="{escape(v)}" target="_blank" rel="noopener">Voir la vidéo officielle'
                     f'{f" n° {i}" if len(a["videos"]) > 1 else ""}</a></li>'
                     for i, v in enumerate(a.get("videos", []), 1) if v != a["lien"])
    # Sources ajoutées à la relecture : seules celles qui ont servi à la rédaction sont citées.
    autres = [c for c in a.get("complements", []) if c.get("etat") == "lue" and (c.get("lien") or c.get("nom"))]
    citees = "".join(f'<li><b>➕ Autre source</b> ' + (
        f'<a href="{escape(c["lien"])}" target="_blank" rel="noopener">{escape(c.get("nom") or urlparse(c["lien"]).netloc.removeprefix("www."))}</a>'
        if c.get("lien") else escape(c["nom"])) + "</li>" for c in autres)
    avert = ("les publications citées, qui font foi" if citees else "la publication officielle citée, qui fait foi")
    nav = "".join(f'<a href="../{s}.html" data-titre="{t}">{t}</a>' for s, t in MENU)
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(a['titre'])} · {NOM_SITE}</title>
<meta name="description" content="{escape(a.get('chapo', ''))}">
{icone('../')}
<style>{CSS}{CSS_ARTICLE}{fond('../')}</style></head><body>
<div class="bandeau"><header>{marque('../')}</header>
<nav>{nav}</nav></div><main class="lecture">
<div class="meta">{surtitre(a)}</div>
<h1 class="titre">{escape(a['titre'])}</h1>
<p class="chapo">{escape(a.get('chapo', ''))}</p>{img}
{corps}
<ul class="fiche">{lignes}<li><b>🔗</b> <a href="{escape(a['lien'])}" target="_blank" rel="noopener">Voir la publication originale</a></li>{videos}{citees}</ul>
<p class="avert">Article rédigé par Arkeosena d'après {avert}.</p>
</main></body></html>"""


def surtitre(a: dict) -> str:
    """Petite ligne au-dessus du titre : zone · pays · période · date."""
    r = a.get("redaction") or {}
    pays = r.get("pays", "")
    periode = r.get("periode") or a.get("periode", "")
    if periode == "Non précisée":
        periode = ""
    tag = '<span class="tag">À la Une</span>' if a.get("une") else ""
    return tag + " · ".join(x for x in [f"<b>{escape(a['zone'])}</b>",
                                        escape(pays) if pays and pays != a["zone"] else "",
                                        escape(periode), escape(date_fr(a.get("date", "")))] if x)


def lire_cadre(cadre: str | None) -> tuple[float, ...] | None:
    """Recadrage choisi dans la page de validation : « x y largeur hauteur ratio ».

    Les quatre premiers sont des fractions de l'image d'origine, qui reste entière dans le dépôt ;
    ratio est sa largeur divisée par sa hauteur. None si l'image n'est pas recadrée.
    """
    if not re.fullmatch(r"\d+\.\d+( \d+\.\d+){4}", cadre or ""):
        return None
    x, y, l, h, ratio = (float(v) for v in cadre.split())
    if not (l > 0 and h > 0 and ratio > 0 and x + l <= 1.001 and y + h <= 1.001):
        return None
    return x, y, l, h, ratio


def balise_image(src: str, cadre: str | None, attributs: str = "", forme: float = 0, haut_max: int = 0) -> str:
    """Balise <img>, dans un cadre qui n'en montre qu'une partie si l'image est recadrée.

    forme : proportions imposées (largeur / hauteur), prises au centre du recadrage ; 0 pour le montrer entier.
    haut_max : hauteur à ne pas dépasser, en pixels. Même calcul dans admin/validation.html.
    """
    zone = lire_cadre(cadre)
    if not zone:
        return f'<img {attributs}src="{escape(src)}" alt="">'
    x, y, l, h, ratio = zone
    if forme and l * ratio / h > forme:
        x, l = x + (l - h * forme / ratio) / 2, h * forme / ratio
    elif forme:
        y, h = y + (h - l * ratio / forme) / 2, l * ratio / forme
    proportions = l * ratio / h
    largeur = f"min(100%,{haut_max * proportions:.0f}px)" if haut_max else "100%"
    return (f'<span class="recadre" style="width:{largeur};aspect-ratio:{proportions:.4f}">'
            f'<img src="{escape(src)}" alt="" style="width:{100 / l:.2f}%;height:{100 / h:.2f}%;'
            f'left:{-100 * x / l:.2f}%;top:{-100 * y / h:.2f}%"></span>')


def cadre_article(a: dict, vignette: bool = False) -> str:
    """Recadrage de l'image ; la vignette suit celui de la page si elle n'a pas le sien."""
    image = (a.get("redaction") or {}).get("image") or {}
    return (vignette and image.get("cadre_vignette")) or image.get("cadre", "")


def illustration(a: dict, prefixe: str = "", vignette: bool = False) -> tuple[str, str] | None:
    """(adresse de l'image, crédit HTML) seulement si la reprise est permise, sinon None."""
    choisie = (a.get("redaction") or {}).get("image")
    if choisie and choisie.get("url", "").startswith("images/"):  # envoyée depuis la page de validation
        return prefixe + choisie["url"], f'Photo : {escape(choisie.get("auteur", ""))}'
    if choisie and choisie.get("url"):
        lic = escape(choisie.get("licence", ""))
        if choisie.get("licence_url"):
            lic = f'<a href="{escape(choisie["licence_url"])}" target="_blank" rel="license noopener">{lic}</a>'
        credit = (f'Photo : {escape(choisie.get("auteur", ""))}, {lic}, '
                  f'via <a href="{escape(choisie.get("page", ""))}" target="_blank" rel="noopener">Wikimedia Commons</a>'
                  # Les licences Creative Commons demandent de signaler toute modification.
                  f'{", image recadrée" if lire_cadre(cadre_article(a, vignette)) else ""}')
        return choisie["url"], credit
    if a.get("image") and a.get("credit_image"):
        return a["image"], f'Photo : {escape(a["credit_image"])}'
    return None


def carte(a: dict) -> str:
    e = a.get("expo")
    ill = None if e else illustration(a, vignette=True)
    img = image_expo(e, "vignette affiche") if e else (f'<figure class="vignette">{balise_image(ill[0], cadre_article(a, vignette=True), 'loading="lazy" ', forme=16 / 11)}'
           f'<figcaption>{ill[1]}</figcaption></figure>') if ill else ""
    meta = ('<span class="tag">Exposition</span>' if e else "") + surtitre(a)
    visite = f'<ul class="pratique"><li>{escape(dates_expo(e, a["etat"]))}, {escape(e["lieu"])}, {escape(e["ville"])}</li></ul>' if e else ""
    return f"""<article class="{'' if img else 'sans-image'}"><div>
<div class="meta">{meta}</div>
<h2><a href="{lien_article(a)}"{'' if e or a.get('redaction') else ' target="_blank" rel="noopener"'}>{escape(a['titre'])}</a></h2>
<p>{escape(a.get('chapo', ''))}</p>{visite}
<div class="source">Source officielle : <a href="{escape(a['lien'])}" target="_blank" rel="noopener">{escape(a['source'])}</a></div>
</div>{img}</article>"""


def dates_expo(e: dict, etat: str = "") -> str:
    if etat == A_VENIR and not e.get("fin"):
        return f"À partir du {date_fr(e['debut'])}"
    return f"Du {date_fr(e['debut'])} au {date_fr(e['fin'])}" if e.get("fin") else f"Depuis le {date_fr(e['debut'])}"


# Pays rangés dans la rubrique « Europe » ; un pays absent de la liste va dans « Monde ».
PAYS_EUROPE = set("""albanie allemagne andorre angleterre autriche belgique bosnie-herzégovine bulgarie chypre croatie danemark
écosse espagne estonie finlande grèce hongrie irlande islande italie kosovo lettonie liechtenstein lituanie luxembourg
malte moldavie monaco monténégro norvège pays-bas pologne portugal roumanie royaume-uni serbie slovaquie slovénie suède
suisse tchéquie ukraine vatican""".split()) | {"macédoine du nord", "pays de galles", "république tchèque", "irlande du nord", "saint-marin"}


def actu_expo(e: dict, etat: str) -> dict:
    """L'actualité qui annonce une exposition : même forme qu'un article, avec un lien vers la page de l'exposition.

    Elle est classée à la date de début de l'exposition. Avant l'ouverture, elle garde sa date de publication :
    une date future la maintiendrait en tête du site pendant des semaines.
    """
    pays = (e.get("pays") or "France").strip().lower()
    zone = "France" if pays == "france" else "Europe" if pays in PAYS_EUROPE else "Monde"
    return {"expo": e, "etat": etat, "id": f"expo-{e['id']}", "titre": e["titre"], "chapo": e["resume"], "zone": zone,
            "periode": e.get("periode", ""), "source": e["source"], "lien": e["lien"],
            "date": e.get("publiee_le", "") if etat == A_VENIR else e["debut"]}


EN_COURS, A_VENIR, TERMINEE = "en cours", "à venir", "terminée"


def surtitre_expo(e: dict, etat: str = EN_COURS) -> str:
    dates = dates_expo(e, etat)
    if etat == TERMINEE:
        dates = "Terminée · " + dates
    periode = "" if e.get("periode") == "Non précisée" else e.get("periode", "")
    ville = e["ville"] + (f" ({e['pays']})" if e.get("pays") not in ("", None, "France") else "")
    return " · ".join(x for x in [f"<b>{escape(dates)}</b>", escape(ville), escape(periode)] if x)


def image_expo(e: dict, classe: str, prefixe: str = "", haut_max: int = 240) -> str:
    if not (e.get("image") and e.get("credit")):
        return ""
    return (f'<figure class="{classe}">{balise_image(prefixe + e["image"], e.get("cadre"), haut_max=haut_max)}'
            f'<figcaption>{escape(e["credit"])}</figcaption></figure>')


def carte_expo(e: dict, etat: str = EN_COURS) -> str:
    img = image_expo(e, "vignette affiche")
    fiche = f"expositions/{e['id']}.html"
    return f"""<article class="{'' if img else 'sans-image'}"><div>
<div class="meta">{surtitre_expo(e, etat)}</div>
<h3><a href="{fiche}">{escape(e['titre'])}</a></h3>
<p>{escape(e['resume'])}</p>
<ul class="pratique"><li><b>Lieu :</b> {escape(e['lieu'])}, {escape(e['ville'])}</li></ul>
<div class="source"><a href="{fiche}">{"Voir la présentation" if etat == TERMINEE else "Horaires, tarifs et accès"}</a> · Source officielle : <a href="{escape(e['lien'])}" target="_blank" rel="noopener">{escape(e['source'])}</a></div>
</div>{img}</article>"""


def page_expo(e: dict, etat: str = EN_COURS) -> str:
    """Présentation d'une exposition : illustration en grand, résumé et informations pratiques."""
    avert = "Vérifiez les dates et les horaires auprès du lieu avant votre visite."
    if etat == TERMINEE:  # la page reste en ligne pour les archives, sans les informations de visite
        e = {**e, **dict.fromkeys(["horaires", "tarifs", "acces", "telephone", "public",
                                   "programmation", "reservation"], "")}
        avert = (f'Cette exposition s\'est terminée le {date_fr(e["fin"])}. '
                 '<a href="../expositions.html">Voir les expositions du moment</a>')
    pratique = [("📍 Lieu", ", ".join(x for x in [e["lieu"], e.get("adresse"), e["ville"]] if x)),
                ("🕘 Horaires", e.get("horaires")), ("🎟 Tarifs", e.get("tarifs")), ("🚇 Accès", e.get("acces")),
                ("📞 Téléphone", e.get("telephone")), ("👥 Public", e.get("public")),
                ("🎧 À faire", e.get("programmation")), ("🏛 Commissariat", e.get("commissariat"))]
    lignes = "".join(f"<li><b>{k}</b> <span>{escape(v)}</span></li>" for k, v in pratique if v)
    if e.get("reservation"):
        lignes += (f'<li><b>🎫</b> <a href="{escape(e["reservation"])}" target="_blank" rel="noopener">'
                   "Réserver</a></li>")
    img = image_expo(e, "illus affiche", "../", haut_max=600)
    nav = "".join(f'<a href="../{s}.html" data-titre="{t}">{t}</a>' for s, t in MENU)
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(e['titre'])} · {NOM_SITE}</title>
<meta name="description" content="{escape(e['resume'])}">
{icone('../')}
<style>{CSS}{CSS_ARTICLE}{fond('../')}</style></head><body>
<div class="bandeau"><header>{marque('../')}</header>
<nav>{nav}</nav></div><main class="lecture{" duo" if img else ""}">
<div class="meta">{surtitre_expo(e, etat)}</div>
<h1 class="titre large">{escape(e['titre'])}</h1>
<div class="cote">{img}<div class="texte">
<p>{escape(e['resume'])}</p>
<ul class="fiche infos">{lignes}<li><b>🔗 Source</b> <a href="{escape(e['lien'])}" target="_blank" rel="noopener">{escape(e['source'])}</a></li></ul>
<p class="avert">{avert}</p>
</div></div>
</main></body></html>"""


def repartir_expos(expos: list[dict], jour: date | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """Expositions en cours (la première à fermer d'abord), à venir, et terminées (la dernière fermée d'abord)."""
    j = (jour or datetime.now(timezone.utc).date()).isoformat()
    en_cours = sorted((e for e in expos if e["debut"] <= j and (not e.get("fin") or e["fin"] >= j)),
                      key=lambda e: e.get("fin") or "9999")
    a_venir = sorted((e for e in expos if e["debut"] > j), key=lambda e: e["debut"])
    terminees = sorted((e for e in expos if e.get("fin") and e["fin"] < j), key=lambda e: e["fin"], reverse=True)
    return en_cours, a_venir, terminees


def corps_expos(en_cours: list[dict], a_venir: list[dict], terminees: list[dict]) -> str:
    parties = [("En ce moment", en_cours, EN_COURS), ("À venir", a_venir, A_VENIR)]
    corps = "\n".join(f'<h2 class="partie">{t}</h2>' + "\n".join(carte_expo(e, etat) for e in liste)
                      for t, liste, etat in parties if liste) or "<p>Aucune exposition annoncée pour le moment.</p>"
    # Seul lien vers les archives : hors du menu, mais à portée des moteurs de recherche.
    return corps + ('<p class="source"><a href="archives-expositions.html">Archives des expositions</a></p>' if terminees else "")


def corps_archives(terminees: list[dict]) -> str:
    """Expositions terminées, par année de fermeture."""
    annees = sorted({e["fin"][:4] for e in terminees}, reverse=True)
    return ('<p class="source"><a href="expositions.html">Voir les expositions du moment</a></p>'
            + "\n".join(f'<h2 class="partie">Expositions terminées en {an}</h2>'
                        + "\n".join(carte_expo(e, TERMINEE) for e in terminees if e["fin"][:4] == an) for an in annees))


def plan_du_site(chemins: list[str]) -> str:
    """sitemap.xml : les pages à faire connaître aux moteurs de recherche."""
    urls = "".join(f"<url><loc>{URL_SITE}/{c}</loc></url>" for c in chemins)
    return ('<?xml version="1.0" encoding="utf-8"?>'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')


def page(slug: str, titre: str, corps: str) -> str:
    nav = "".join(f'<a href="{s}.html" class="{"actif" if s == slug else ""}" data-titre="{t}">{t}</a>'
                  for s, t in MENU)
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(titre)} · {NOM_SITE}</title>
<link rel="alternate" type="application/rss+xml" href="rss.xml" title="{NOM_SITE}">
{icone()}
<style>{CSS}{fond('')}</style></head><body>
<div class="bandeau"><header>{marque()}<p>Les découvertes et la recherche archéologiques, d'après les sources officielles</p></header>
<nav>{nav}</nav></div><main>{corps}</main>
<footer>{"Vérifiez les dates et les horaires auprès du lieu avant votre visite." if slug == "expositions" else "Chaque article résume une publication officielle et renvoie vers elle."} <a href="rss.xml">Flux RSS</a></footer>
</body></html>"""


def rss(articles: list[dict]) -> str:
    items = []
    for a in articles[:50]:
        try:
            d = format_datetime(datetime.fromisoformat(a["date"].replace("Z", "+00:00")))
        except Exception:
            d = ""
        titre, lien = a["titre"], a["lien"]
        if a.get("expo"):
            titre, lien = f"Exposition : {titre}", f"{URL_SITE}/{lien_article(a)}"
        items.append(f"<item><title>{escape(titre)}</title><link>{escape(lien)}</link>"
                     f"<guid isPermaLink=\"false\">{a['id']}</guid><description>{escape(a.get('chapo', ''))}</description>"
                     f"{f'<pubDate>{d}</pubDate>' if d else ''}<source url=\"{escape(a['lien'])}\">{escape(a['source'])}</source></item>")
    now = format_datetime(datetime.now(timezone.utc))
    return (f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>{NOM_SITE}</title>'
            f"<link>{URL_SITE}</link><description>Actualités archéologiques issues de sources officielles</description>"
            f"<language>fr</language><lastBuildDate>{now}</lastBuildDate>{''.join(items)}</channel></rss>")


def en_tete(publies: list[dict], maintenant: datetime | None = None) -> list[dict]:
    """Articles « À la Une » à placer en tête, le dernier tagué d'abord.

    Au-delà de UNE_MAX articles ou de UNE_JOURS jours, un article garde son tag mais reprend sa place
    dans l'ordre chronologique.
    """
    premier_jour = (maintenant or datetime.now(timezone.utc)).date() - timedelta(days=UNE_JOURS - 1)
    recents = [a for a in publies if a.get("une", "")[:10] >= premier_jour.isoformat()]
    return sorted(recents, key=lambda a: a["une"], reverse=True)[:UNE_MAX]


def construire() -> int:
    articles = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else []
    publies = sorted((a for a in articles if a["statut"] == "publie"),
                     key=lambda a: a.get("date") or "", reverse=True)
    expos = json.loads(EXPOS.read_text(encoding="utf-8")) if EXPOS.exists() else []
    en_cours, a_venir, terminees = repartir_expos(expos)
    # Une exposition est aussi annoncée parmi les actualités, jusqu'à sa fermeture (place : voir actu_expo).
    actus = sorted(publies + [actu_expo(e, EN_COURS) for e in en_cours] + [actu_expo(e, A_VENIR) for e in a_venir],
                   key=lambda a: a.get("date") or "", reverse=True)
    tete = en_tete(publies)
    ordre = tete + [a for a in actus if a not in tete]
    # Le flux RSS suit les dates de publication : une exposition ajoutée après son ouverture y reste une nouveauté.
    flux = sorted(({**a, "date": a["expo"].get("publiee_le", "")} if a.get("expo") else a for a in actus),
                  key=lambda a: a.get("date") or "", reverse=True)
    SORTIE.mkdir(exist_ok=True)
    for slug, titre, zone in RUBRIQUES:
        liste = [a for a in ordre if zone is None or a["zone"] == zone]
        corps = "\n".join(carte(a) for a in liste) or "<p>Aucune actualité pour le moment.</p>"
        (SORTIE / f"{slug}.html").write_text(page(slug, titre, corps), encoding="utf-8")
    (SORTIE / "expositions.html").write_text(
        page("expositions", "Expositions", corps_expos(en_cours, a_venir, terminees)), encoding="utf-8")
    archives = SORTIE / "archives-expositions.html"
    archives.unlink(missing_ok=True)
    if terminees:
        archives.write_text(page("archives-expositions", "Archives des expositions", corps_archives(terminees)), encoding="utf-8")
    (SORTIE / "expositions").mkdir(exist_ok=True)
    for ancienne in (SORTIE / "expositions").glob("*.html"):
        ancienne.unlink()  # les expositions supprimées ne doivent pas rester en ligne
    for liste, etat in [(en_cours, EN_COURS), (a_venir, A_VENIR), (terminees, TERMINEE)]:
        for e in liste:
            (SORTIE / "expositions" / f"{e['id']}.html").write_text(page_expo(e, etat), encoding="utf-8")
    (SORTIE / "rss.xml").write_text(rss(flux), encoding="utf-8")
    (SORTIE / "articles").mkdir(exist_ok=True)
    for ancienne in (SORTIE / "articles").glob("*.html"):
        ancienne.unlink()  # les articles supprimés ne doivent pas rester en ligne
    for a in publies:
        if a.get("redaction"):
            (SORTIE / "articles" / f"{a['id']}.html").write_text(page_article(a), encoding="utf-8")
    chemins = [f"{s}.html" for s, _ in MENU] + (["archives-expositions.html"] if terminees else [])
    chemins += [f"expositions/{e['id']}.html" for e in en_cours + a_venir + terminees]
    chemins += [f"articles/{a['id']}.html" for a in publies if a.get("redaction")]
    (SORTIE / "sitemap.xml").write_text(plan_du_site(chemins), encoding="utf-8")
    if (BASE / "data" / "images").exists():
        shutil.copytree(BASE / "data" / "images", SORTIE / "images", dirs_exist_ok=True)
    shutil.copy(BASE / "assets" / "logo.svg", SORTIE / "logo.svg")
    # Page de validation (protégée par la clé GitHub de l'éditeur, non indexée)
    shutil.copy(BASE / "assets" / "sanglier.webp", SORTIE / "sanglier.webp")
    admin = BASE / "admin" / "validation.html"
    if admin.exists():
        (SORTIE / "validation.html").write_text(admin.read_text(encoding="utf-8"), encoding="utf-8")
        # Installation sur l'écran d'accueil du téléphone
        shutil.copy(admin.with_name("validation.webmanifest"), SORTIE)
        for icone in (BASE / "assets").glob("icone-*.png"):
            shutil.copy(icone, SORTIE)
    print(f"Site généré : {len(publies)} article(s) publié(s) dans {SORTIE}")
    return len(publies)


if __name__ == "__main__":
    construire()
