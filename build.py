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

import apropos
import audience
import newsletter
import referencement as seo
from strates import CSS, CSS_ARTICLE, couche, police, section_strate, objet, onde, COUCHES

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "articles.json"
EXPOS = BASE / "data" / "expositions.json"
AGENDA = BASE / "data" / "agenda.json"
SORTIE = BASE / "public"
DECISIONS = BASE / "data" / "decisions.json"
NOM_SITE = seo.NOM_SITE
# Adresse du site, pour le flux RSS et le plan du site. En ligne, le workflow Site la lit dans les réglages
# GitHub Pages : elle suit donc le nom de domaine choisi. La valeur par défaut sert aux essais locaux.
URL_SITE = (os.environ.get("URL_SITE") or "https://arkotheapp-rgb.github.io/Arkeosena").rstrip("/")

# Tag « À la Une » : l'article passe en tête, dans la limite de UNE_MAX articles et de UNE_JOURS jours
# (jour du tag compris, en heure UTC). Mêmes valeurs dans admin/validation.html.
UNE_MAX = 3
UNE_JOURS = 15
A_LIRE_AUSSI = 3  # articles proposés au bas de chaque article
AGENDA_ACCUEIL = 3  # prochains rendez-vous annoncés au bas des pages d'actualités
EXPOS_ACCUEIL = 3  # expositions annoncées au bas des pages d'actualités ; toutes sont sur la page Expositions


RUBRIQUES = [("index", "À la une", None), ("france", "France", "France"),
             ("europe", "Europe", "Europe"), ("monde", "Monde", "Monde")]
MENU = [(s, t) for s, t, _ in RUBRIQUES] + [("expositions", "Expositions"), ("agenda", "Agenda")]

def icone(prefixe: str = "") -> str:
    """Logo dans l'onglet du navigateur."""
    return f'<link rel="icon" type="image/svg+xml" href="{prefixe}logo.svg">'


def vers(slug: str, prefixe: str = "") -> str:
    """Lien vers une page de rubrique. L'accueil n'a qu'une adresse, la racine du site, sans « index.html »."""
    return (prefixe or "./") if slug == "index" else f"{prefixe}{slug}.html"


def menu(prefixe: str = "", actif: str = "") -> str:
    """Rubriques du haut de page, puis la newsletter, mise en avant comme un bouton dès que l'inscription est ouverte."""
    liens = [(s, t, "") for s, t in MENU] + ([("newsletter", "Newsletter", "abo")] if newsletter.FORMULAIRE else [])
    # Sur téléphone, « Expositions » devient « Expos » : les rubriques tiennent sur une ligne.
    court = {"expositions": ('<span>Expos<span class="reste">itions</span></span>', ' data-court="Expos"')}
    return "".join(f'<a href="{vers(s, prefixe)}" class="{" ".join(c for c in (genre, "actif" if s == actif else "") if c)}" '
                   f'data-titre="{t}"{court.get(s, ("", ""))[1]}>{court.get(s, (t, ""))[0]}</a>' for s, t, genre in liens)


def marque(prefixe: str = "") -> str:
    """Logo et nom du site, avec lien vers l'accueil. Le titre principal (h1) est celui de la page."""
    return (f'<div class="marque"><a href="{vers("index", prefixe)}"><img class="logo" src="{prefixe}logo.svg" alt="" width="47" height="54">'
            f'{NOM_SITE}</a></div>')


def pied(texte: str = "", prefixe: str = "", inviter: bool = True) -> str:
    """Bas de toutes les pages : invitation à la newsletter (sauf si la page a la sienne), puis mentions légales."""
    return (f'{newsletter.bandeau(prefixe) if inviter else ""}<footer><div class="colonne">{texte} <a href="{prefixe}a-propos.html">À propos et mentions légales</a>'
            f'<a href="{prefixe}rss.xml">Flux RSS</a></div></footer>')


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def date_fr(iso: str) -> str:
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]} {d.year}"


def lien_article(a: dict, prefixe: str = "") -> str:
    """Page Arkeosena si l'article a été rédigé (ou page de l'exposition), sinon la source."""
    if a.get("expo"):
        return f"{prefixe}expositions/{a['expo']['id']}.html"
    return f"{prefixe}articles/{a['id']}.html" if a.get("redaction") else escape(a["lien"])


def composer(t: str) -> str:
    """Titre ou chapô en HTML, sans coupure de ligne dans « 7 000 ans » ou « 150 m² »."""
    return re.sub(r"(?<=\d) (?=\d{3}(?!\d)|m²|ans\b|km\b|%)| (?=[:;?!»])|(?<=«) ", "\u00a0", escape(t or ""))


def paragraphes(t: str) -> str:
    return "".join(f"<p>{escape(p.strip())}</p>" for p in (t or "").split("\n\n") if p.strip())


def dates_publication() -> dict[str, tuple[str, str]]:
    """Pour chaque article, d'après le journal des décisions : (première mise en ligne, dernière modification)."""
    dates: dict[str, tuple[str, str]] = {}
    for d in json.loads(DECISIONS.read_text(encoding="utf-8")) if DECISIONS.exists() else []:
        if d["decision"] in ("publie", "modifie"):
            dates[d["id"]] = (dates.get(d["id"], (d["le"],))[0], d["le"])
    return dates


def a_lire_aussi(a: dict, publies: list[dict]) -> str:
    """Liens vers les articles les plus proches : même période, puis même zone, puis les plus récents."""
    def cle(x: dict) -> str:
        return couche((x.get("redaction") or {}).get("periode") or x.get("periode", ""))
    autres = [x for x in publies if x.get("redaction") and x["id"] != a["id"]]
    proches = sorted(autres, key=lambda x: (cle(x) != cle(a), x["zone"] != a["zone"]))[:A_LIRE_AUSSI]
    if not proches:
        return ""
    return ('<section class="colonne expos"><div class="intitule"><h2>À lire aussi</h2></div><div class="grille">'
            + "".join(f'<article class="expo"><div class="texte"><div class="meta">{surtitre(x)}</div>'
                      f'<h3><a href="{lien_article(x, "../")}">{composer(x["titre"])}</a></h3></div></article>' for x in proches)
            + "</div></section>")


def page_article(a: dict, publies: list[dict], dates: tuple[str, str] = ("", "")) -> str:
    """dates : (mise en ligne, dernière modification) sur Arkeosena ; la date du surtitre est celle de la source."""
    r = a["redaction"]
    quand = r.get("datation") or ("" if r.get("periode") == "Non précisée" else r.get("periode", ""))
    ou = ", ".join(x for x in [r.get("lieu"), r.get("pays")] if x)
    fiche = [("📍 Où ?", ou), ("📅 Quand ?", quand), ("⛏ Fouilles", r.get("fouilles", "")),
             ("🏛 Source", a["source"])]
    lignes = "".join(f"<li><b>{k}</b> {escape(v)}</li>" for k, v in fiche if v)
    ill = illustration(a, "../")
    img = (f'<figure class="illus">{balise_image(ill[0], cadre_article(a), 'class="une" ', haut_max=600, alt=texte_image(a))}'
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
    nav = menu("../")
    c = COUCHES[couche(r.get("periode") or a.get("periode", ""))]
    chemin = f"articles/{a['id']}.html"
    image = illustration(a)[0] if ill else ""
    en_ligne = f' Mis en ligne le <time datetime="{dates[0]}">{date_fr(dates[0])}</time>.' if dates[0] else ""
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{seo.balises(URL_SITE, chemin, f"{a['titre']} · {NOM_SITE}", a.get('chapo', ''), image, "article")}
{seo.donnees_article(URL_SITE, chemin, a, image, *dates)}
{icone('../')}
{audience.balise('../')}
<style>{police('../')}{CSS}{CSS_ARTICLE}</style></head><body>
<div class="bandeau"><header>{marque('../')}</header>
<nav>{nav}</nav></div><main><div class="ciel"><div class="lecture">
<div class="meta">{surtitre(a)}</div>
<h1 class="titre">{composer(a['titre'])}</h1>
<p class="chapo">{composer(a.get('chapo', ''))}</p></div></div>
<div class="lecture corps">{img}
{corps}{newsletter.encart("../")}</div>
<section class="strate" style="background:{c.fond};color:{c.texte}">{onde(1, c.fond)}<div class="lecture">
<div class="epoque">{objet(c)}<h2>{escape(c.nom)}</h2></div>
<ul class="fiche">{lignes}<li><b>🔗</b> <a href="{escape(a['lien'])}" target="_blank" rel="noopener">Voir la publication originale</a></li>{videos}{citees}</ul>
<p class="avert">Article rédigé par Arkeosena d'après {avert}.{en_ligne}</p>
</div></section>{a_lire_aussi(a, publies)}</main>
{pied("Chaque article résume une publication officielle et renvoie vers elle.", "../", inviter=False)}</body></html>"""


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


def balise_image(src: str, cadre: str | None, attributs: str = "", forme: float = 0, haut_max: int = 0,
                 alt: str = "") -> str:
    """Balise <img>, dans un cadre qui n'en montre qu'une partie si l'image est recadrée.

    forme : proportions imposées (largeur / hauteur), prises au centre du recadrage ; 0 pour le montrer entier.
    alt : description de l'image ; vide pour une vignette, à côté de son titre.
    haut_max : hauteur à ne pas dépasser, en pixels. Même calcul dans admin/validation.html.
    """
    zone = lire_cadre(cadre)
    if not zone:
        return f'<img {attributs}src="{escape(src)}" alt="{escape(alt)}">'
    x, y, l, h, ratio = zone
    if forme and l * ratio / h > forme:
        x, l = x + (l - h * forme / ratio) / 2, h * forme / ratio
    elif forme:
        y, h = y + (h - l * ratio / forme) / 2, l * ratio / forme
    proportions = l * ratio / h
    largeur = f"min(100%,{haut_max * proportions:.0f}px)" if haut_max else "100%"
    return (f'<span class="recadre" style="width:{largeur};aspect-ratio:{proportions:.4f}">'
            f'<img src="{escape(src)}" alt="{escape(alt)}" style="width:{100 / l:.2f}%;height:{100 / h:.2f}%;'
            f'left:{-100 * x / l:.2f}%;top:{-100 * y / h:.2f}%"></span>')


def texte_image(a: dict) -> str:
    """Description de la photo d'un article : celle de Wikimedia Commons, sinon le sujet qu'elle illustre."""
    image = (a.get("redaction") or {}).get("image") or {}
    return image.get("description") or f"Illustration de l'article : {a['titre']}"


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


def vignette(a: dict) -> str:
    """Chemin, sur le site, de l'image d'un article déjà recadrée pour la newsletter."""
    return f"lettre/{a['id']}.jpg"


def vignettes(publies: list[dict]) -> None:
    """Images de la newsletter : une messagerie ne sait pas recadrer, le recadrage est donc fait ici, à la largeur utile."""
    try:
        from PIL import Image, ImageOps
    except ImportError:  # essai local sans Pillow : l'image d'origine, non recadrée
        Image = None
    (SORTIE / "lettre").mkdir(exist_ok=True)
    for a in publies:
        ill = illustration(a, vignette=True)
        source = BASE / "data" / ill[0] if ill and ill[0].startswith("images/") else None
        if not source or not source.exists():
            continue
        cible = SORTIE / vignette(a)
        try:
            if not Image:
                raise OSError("Pillow absent")
            with Image.open(source) as brute:
                im = ImageOps.exif_transpose(brute)
                profil = im.info.get("icc_profile")
                x, y, l, h, _ = lire_cadre(cadre_article(a, vignette=True)) or (0, 0, 1, 1, 1)
                im = im.crop((round(x * im.width), round(y * im.height), round((x + l) * im.width), round((y + h) * im.height)))
                forme = 1.45  # comme les vignettes du site
                taille = (min(1072, im.width), round(min(1072, im.width) / forme))
                ImageOps.fit(im.convert("RGB"), taille).save(cible, quality=82, icc_profile=profil)
        except OSError as e:
            print(f"Image de newsletter non recadrée pour {a['id']} : {e}")
            shutil.copy(source, cible)


def carte(a: dict, tete: bool = False) -> str:
    """Un article : en tête de page (grand titre, grande image) ou dans la couche de sa période."""
    ill = illustration(a, vignette=True)
    attente = "" if tete else 'loading="lazy" '
    img = (f'<figure class="image">{balise_image(ill[0], cadre_article(a, vignette=True), attente, forme=1.2 if tete else 1.45)}'
           f'<figcaption>{ill[1]}</figcaption></figure>') if ill else ""
    n = 2 if tete else 3
    return f"""<article class="{'avec-image' if img else 'sans-image'}">{img}<div class="texte">
<div class="meta">{surtitre(a)}</div>
<h{n}><a href="{lien_article(a)}"{'' if a.get('redaction') else ' target="_blank" rel="noopener"'}>{composer(a['titre'])}</a></h{n}>
<p>{composer(a.get('chapo', ''))}</p>
<div class="source">Source officielle : <a href="{escape(a['lien'])}" target="_blank" rel="noopener">{escape(a['source'])}</a></div>
</div></article>"""


def corps_actus(articles: list[dict], expos: list[tuple[dict, str]], rdvs: list[dict] = ()) -> str:
    """Page d'actualités : l'article de tête et les autres « À la Une » en surface, puis une couche par période.

    articles : dans l'ordre d'affichage, les « À la Une » en premier (voir en_tete) ; expos : (exposition, état) ;
    rdvs : prochains rendez-vous de l'agenda.
    """
    une = [a for a in articles if a.get("en_tete")]
    # La tête de page a besoin d'une image : le dernier « À la Une » illustré, sinon le premier article.
    premier = next((a for a in une if illustration(a)), None) or next(iter(articles), None)
    if not premier:
        haut = '<div class="ciel"><p class="colonne">Aucune actualité pour le moment.</p></div>'
    else:
        autres = [a for a in une if a is not premier]
        haut = (f'<div class="ciel"><div class="colonne tete">{carte(premier, tete=True)}</div>'
                + (f'<div class="colonne autres">{"".join(carte(a) for a in autres)}</div>' if autres else "") + "</div>")
        articles = [a for a in articles if a is not premier and a not in autres]
    rangees: dict[str, list[str]] = {}
    for a in articles:
        cle = couche((a.get("redaction") or {}).get("periode") or a.get("periode", ""))
        rangees.setdefault(cle, []).append(carte(a))
    strates = "".join(section_strate(COUCHES[cle], rangees[cle], i)
                      for i, cle in enumerate(c for c in COUCHES if c in rangees))
    bas = ""
    if expos:
        bas = ('<section class="colonne expos"><div class="intitule"><h2>Expositions</h2>'
               '<a href="expositions.html">Toutes les expositions</a></div><div class="grille">'
               + "".join(carte_expo(e, etat) for e, etat in expos[:EXPOS_ACCUEIL]) + "</div></section>")
    if rdvs:
        bas += ('<section class="colonne expos"><div class="intitule"><h2>Agenda</h2>'
                '<a href="agenda.html">Tous les rendez-vous</a></div><div class="grille">'
                + "".join(f'<article class="expo"><div class="texte"><div class="meta"><b>{escape(dates_rdv(e))}</b></div>'
                          f'<h3><a href="agenda.html#rdv-{e["id"]}">{composer(e["titre"])}</a></h3>'
                          f'<ul class="pratique"><li>{escape(lieu_rdv(e))}</li></ul></div></article>'
                          for e in rdvs[:AGENDA_ACCUEIL]) + "</div></section>")
    return haut + strates + bas


def dates_expo(e: dict, etat: str = "") -> str:
    if etat == A_VENIR and not e.get("fin"):
        return f"À partir du {date_fr(e['debut'])}"
    return f"Du {date_fr(e['debut'])} au {date_fr(e['fin'])}" if e.get("fin") else f"Depuis le {date_fr(e['debut'])}"


# Pays rangés dans la rubrique « Europe » ; un pays absent de la liste va dans « Monde ».
PAYS_EUROPE = set("""albanie allemagne andorre angleterre autriche belgique bosnie-herzégovine bulgarie chypre croatie danemark
écosse espagne estonie finlande grèce hongrie irlande islande italie kosovo lettonie liechtenstein lituanie luxembourg
malte moldavie monaco monténégro norvège pays-bas pologne portugal roumanie royaume-uni serbie slovaquie slovénie suède
suisse tchéquie ukraine vatican gibraltar guernesey jersey""".split()) | {"île de man", "îles féroé", "macédoine du nord", "pays de galles", "république tchèque", "irlande du nord", "saint-marin"}


def zone_pays(pays: str) -> str:
    pays = (pays or "France").strip().lower()
    return "France" if pays == "france" else "Europe" if pays in PAYS_EUROPE else "Monde"


def actu_expo(e: dict, etat: str) -> dict:
    """L'actualité qui annonce une exposition : même forme qu'un article, avec un lien vers la page de l'exposition.

    Elle est classée à la date de début de l'exposition. Avant l'ouverture, elle garde sa date de publication :
    une date future la maintiendrait en tête du site pendant des semaines.
    """
    zone = zone_pays(e.get("pays"))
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


def image_expo(e: dict, classe: str, prefixe: str = "", haut_max: int = 240, alt: str = "") -> str:
    if not (e.get("image") and e.get("credit")):
        return ""
    return (f'<figure class="{classe}">{balise_image(prefixe + e["image"], e.get("cadre"), haut_max=haut_max, alt=alt)}'
            f'<figcaption>{escape(e["credit"])}</figcaption></figure>')


def carte_expo(e: dict, etat: str = EN_COURS) -> str:
    img = image_expo(e, "image affiche", haut_max=300)
    fiche = f"expositions/{e['id']}.html"
    return f"""<article class="expo">{img}<div class="texte">
<div class="meta">{surtitre_expo(e, etat)}</div>
<h3><a href="{fiche}">{composer(e['titre'])}</a></h3>
<p>{escape(e['resume'])}</p>
<ul class="pratique"><li><b>Lieu :</b> {escape(e['lieu'])}, {escape(e['ville'])}</li></ul>
<div class="source"><a href="{fiche}">{"Voir la présentation" if etat == TERMINEE else "Horaires, tarifs et accès"}</a> · Source officielle : <a href="{escape(e['lien'])}" target="_blank" rel="noopener">{escape(e['source'])}</a></div>
</div></article>"""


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
    img = image_expo(e, "illus affiche", "../", haut_max=600, alt=f"Visuel de l'exposition « {e['titre']} »")
    chemin = f"expositions/{e['id']}.html"
    nav = menu("../")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{seo.balises(URL_SITE, chemin, f"{e['titre']} : exposition ({e['ville']}) · {NOM_SITE}", e['resume'], e['image'] if img else "")}
{seo.donnees_expo(URL_SITE, chemin, e)}
{icone('../')}
{audience.balise('../')}
<style>{police('../')}{CSS}{CSS_ARTICLE}</style></head><body>
<div class="bandeau"><header>{marque('../')}</header>
<nav>{nav}</nav></div><main><div class="ciel"><div class="lecture large">
<div class="meta">{surtitre_expo(e, etat)}</div>
<h1 class="titre">{composer(e['titre'])}</h1></div></div>
<div class="lecture large corps{" duo" if img else ""}"><div class="cote">{img}<div class="texte">
<p>{escape(e['resume'])}</p>
<ul class="fiche infos">{lignes}<li><b>🔗 Source</b> <a href="{escape(e['lien'])}" target="_blank" rel="noopener">{escape(e['source'])}</a></li></ul>
<p class="avert">{avert}</p>
</div></div></div>
</main>
{pied("Les informations pratiques viennent de la source officielle citée.", "../")}</body></html>"""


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
    corps = "\n".join(f'<h2 class="partie">{t}</h2><div class="grille">' + "\n".join(carte_expo(e, etat) for e in liste) + "</div>"
                      for t, liste, etat in parties if liste) or "<p>Aucune exposition annoncée pour le moment.</p>"
    # Seul lien vers les archives : hors du menu, mais à portée des moteurs de recherche.
    return corps + ('<p class="source"><a href="archives-expositions.html">Archives des expositions</a></p>' if terminees else "")


def corps_archives(terminees: list[dict]) -> str:
    """Expositions terminées, par année de fermeture."""
    annees = sorted({e["fin"][:4] for e in terminees}, reverse=True)
    return ('<p class="source"><a href="expositions.html">Voir les expositions du moment</a></p>'
            + "\n".join(f'<h2 class="partie">Expositions terminées en {an}</h2><div class="grille">'
                        + "\n".join(carte_expo(e, TERMINEE) for e in terminees if e["fin"][:4] == an) + "</div>" for an in annees))


def rdvs_a_venir(rdvs: list[dict], jour: date | None = None) -> list[dict]:
    """Rendez-vous d'aujourd'hui et à venir, le plus proche d'abord ; un rendez-vous passé quitte le site la nuit suivante."""
    j = (jour or datetime.now(timezone.utc).date()).isoformat()
    return sorted((e for e in rdvs if (e.get("fin") or e["debut"]) >= j), key=lambda e: (e["debut"], e["titre"]))


def dates_rdv(e: dict) -> str:
    """« Vendredi 19 février 2027 » ou « Du 19 février 2027 au 21 février 2027 »."""
    if e.get("fin"):
        return dates_expo(e)
    return f"{JOURS[date.fromisoformat(e['debut']).weekday()]} {date_fr(e['debut'])}".capitalize()


def lieu_rdv(e: dict, adresse: bool = False) -> str:
    ville = e.get("ville", "") + (f" ({e['pays']})" if e.get("ville") and e.get("pays") not in ("", None, "France") else "")
    return ", ".join(x for x in [e["lieu"], e.get("adresse") if adresse else "", ville] if x)


def ligne_rdv(e: dict) -> str:
    """Un rendez-vous de la page Agenda : tout y est, il n'a pas de page à lui."""
    d, f = date.fromisoformat(e["debut"]), date.fromisoformat(e.get("fin") or e["debut"])
    jours = f"{d.day}" if d == f else f"{d.day}–{f.day}"
    lignes = "".join(f"<li><b>{k} :</b> {escape(v)}</li>" for k, v in [("Lieu", lieu_rdv(e, adresse=True)), ("Tarif", e.get("tarifs"))] if v)
    inscription = (f'<a href="{escape(e["reservation"])}" target="_blank" rel="noopener">S\'inscrire ou réserver</a> · '
                   if e.get("reservation") else "")
    return f"""<article class="rdv" id="rdv-{e['id']}"><div class="jour" aria-hidden="true">{jours}</div><div class="texte">
<div class="meta"><b>{escape(dates_rdv(e))}</b>{" · " + escape(e["horaires"]) if e.get("horaires") else ""}</div>
<h3><a href="{escape(e['lien'])}" target="_blank" rel="noopener">{composer(e['titre'])}</a></h3>
<p>{composer(e['resume'])}</p>
<ul class="pratique">{lignes}</ul>
<div class="source">{inscription}Source officielle : <a href="{escape(e['lien'])}" target="_blank" rel="noopener">{escape(e['source'])}</a></div>
</div></article>"""


def corps_agenda(rdvs: list[dict], jour: date | None = None) -> str:
    """Rendez-vous à venir, mois par mois ; celui qui a déjà commencé est rangé dans le mois en cours."""
    j = (jour or datetime.now(timezone.utc).date()).isoformat()
    mois: dict[str, list[str]] = {}
    for e in rdvs:
        mois.setdefault(max(e["debut"], j)[:7], []).append(ligne_rdv(e))
    return "".join(f'<h2 class="partie">{MOIS[int(m[5:]) - 1].capitalize()} {m[:4]}</h2><div class="rdvs">{"".join(lignes)}</div>'
                   for m, lignes in mois.items()) or "<p>Aucun rendez-vous annoncé pour le moment.</p>"


def page_simple(titre: str, corps: str) -> str:
    """Titre sur fond de ciel, puis le contenu."""
    return f'<div class="ciel"><h1 class="colonne titre">{escape(titre)}</h1></div><div class="colonne expos">{corps}</div>'


def page(slug: str, corps: str) -> str:
    """Page de rubrique. L'erreur 404 s'affiche à n'importe quelle adresse : ses liens partent de la racine du site."""
    perdue = slug == "404"
    prefixe = f"{urlparse(URL_SITE).path}/" if perdue else ""
    nav = menu(prefixe, slug)
    if perdue:
        entete, titre_lu = f'<title>Page introuvable · {NOM_SITE}</title>\n<meta name="robots" content="noindex">', ""
    else:
        titre, description, titre_lu = seo.PAGES[slug]
        entete = seo.balises(URL_SITE, f"{slug}.html", titre, description)
        if slug == "newsletter-confirmee":  # étape de l'inscription : inutile dans les résultats de recherche
            entete = entete.replace('content="max-image-preview:large"', 'content="noindex"')
        if slug == "index":
            entete += "\n" + seo.donnees_accueil(URL_SITE)
    h1 = f'<h1 class="lu">{escape(titre_lu)}</h1>' if titre_lu else ""
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{entete}
<link rel="alternate" type="application/rss+xml" href="{prefixe}rss.xml" title="{NOM_SITE}">
{icone(prefixe)}
{audience.balise(prefixe)}
<style>{police(prefixe)}{CSS}</style></head><body>
<div class="bandeau"><header>{marque(prefixe)}<p>Les découvertes et la recherche archéologiques, d'après les sources officielles</p></header>
<nav>{nav}</nav></div><main>{h1}{corps}</main>
{pied("Vérifiez les dates et les horaires auprès du lieu avant votre visite." if slug in ("expositions", "agenda") else "Chaque article résume une publication officielle et renvoie vers elle.", prefixe, inviter=slug not in ("newsletter", "newsletter-confirmee"))}
</body></html>"""


def rss(articles: list[dict]) -> str:
    items = []
    for a in articles[:50]:
        try:
            d = format_datetime(datetime.fromisoformat(a["date"].replace("Z", "+00:00")))
        except Exception:
            d = ""
        titre, lien = a["titre"], a["lien"]
        if a.get("expo") or a.get("redaction"):  # la page Arkeosena ; la source reste citée dans <source>
            lien = f"{URL_SITE}/{lien_article(a)}"
        if a.get("expo"):
            titre = f"Exposition : {titre}"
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
    # Une exposition est aussi annoncée dans le flux RSS et au bas des pages d'actualités, jusqu'à sa fermeture.
    actus = sorted(publies + [actu_expo(e, EN_COURS) for e in en_cours] + [actu_expo(e, A_VENIR) for e in a_venir],
                   key=lambda a: a.get("date") or "", reverse=True)
    tete = en_tete(publies)
    ordre = tete + [a for a in publies if a not in tete]
    # Le flux RSS suit les dates de publication : une exposition ajoutée après son ouverture y reste une nouveauté.
    flux = sorted(({**a, "date": a["expo"].get("publiee_le", "")} if a.get("expo") else a for a in actus),
                  key=lambda a: a.get("date") or "", reverse=True)
    annoncees = [(e, EN_COURS) for e in en_cours] + [(e, A_VENIR) for e in a_venir]
    rdvs = rdvs_a_venir(json.loads(AGENDA.read_text(encoding="utf-8")) if AGENDA.exists() else [])
    SORTIE.mkdir(exist_ok=True)
    for slug, _, zone in RUBRIQUES:
        liste = [{**a, "en_tete": a in tete} for a in ordre if zone is None or a["zone"] == zone]
        corps = corps_actus(liste,
                            [(e, etat) for e, etat in annoncees if zone is None or actu_expo(e, etat)["zone"] == zone],
                            [e for e in rdvs if zone is None or zone_pays(e.get("pays")) == zone])
        (SORTIE / f"{slug}.html").write_text(page(slug, corps), encoding="utf-8")
    (SORTIE / "expositions.html").write_text(
        page("expositions", page_simple("Expositions", corps_expos(en_cours, a_venir, terminees))), encoding="utf-8")
    (SORTIE / "agenda.html").write_text(page("agenda", page_simple("Agenda", corps_agenda(rdvs))), encoding="utf-8")
    archives = SORTIE / "archives-expositions.html"
    archives.unlink(missing_ok=True)
    if terminees:
        archives.write_text(page("archives-expositions",
                                 page_simple("Archives des expositions", corps_archives(terminees))), encoding="utf-8")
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
    dates = dates_publication()
    for a in publies:
        if a.get("redaction"):
            (SORTIE / "articles" / f"{a['id']}.html").write_text(page_article(a, publies, dates.get(a["id"], ("", ""))), encoding="utf-8")
    (SORTIE / "a-propos.html").write_text(
        page("a-propos", page_simple("À propos et mentions légales", apropos.corps())), encoding="utf-8")
    (SORTIE / "404.html").write_text(page("404", page_simple(
        "Page introuvable", '<p>Cette page n\'existe pas ou a été retirée.</p>'
        f'<p><a href="{urlparse(URL_SITE).path}/">Voir les dernières actualités de l\'archéologie</a></p>')), encoding="utf-8")
    vignettes(publies)
    inscription = SORTIE / "newsletter.html"
    inscription.unlink(missing_ok=True)
    confirmee = SORTIE / "newsletter-confirmee.html"
    confirmee.unlink(missing_ok=True)
    if newsletter.FORMULAIRE:
        derniers = [a for a in ordre if a.get("redaction")][:A_LIRE_AUSSI]
        confirmee.write_text(page("newsletter-confirmee", page_simple("Votre inscription est confirmée", newsletter.corps_confirmee(
            '<h2 class="partie suite">À lire en attendant</h2><div class="grille">' + "".join(
                f'<article class="expo"><div class="texte"><div class="meta">{surtitre(a)}</div>'
                f'<h3><a href="{lien_article(a)}">{composer(a["titre"])}</a></h3></div></article>' for a in derniers) + "</div>"))), encoding="utf-8")
        inscription.write_text(page("newsletter", page_simple("Recevoir la newsletter", newsletter.corps())), encoding="utf-8")
    chemins = [(f"{s}.html", "") for s, _ in MENU] + [("a-propos.html", "")] + ([("newsletter.html", "")] if newsletter.FORMULAIRE else []) + ([("archives-expositions.html", "")] if terminees else [])
    chemins += [(f"expositions/{e['id']}.html", "") for e in en_cours + a_venir + terminees]
    chemins += [(f"articles/{a['id']}.html", dates.get(a["id"], ("", ""))[1]) for a in publies if a.get("redaction")]
    (SORTIE / "sitemap.xml").write_text(seo.plan_du_site(URL_SITE, chemins), encoding="utf-8")
    (SORTIE / "robots.txt").write_text(seo.robots(URL_SITE), encoding="utf-8")
    if (BASE / "data" / "images").exists():
        shutil.copytree(BASE / "data" / "images", SORTIE / "images", dirs_exist_ok=True)
    shutil.copy(BASE / "assets" / "logo.svg", SORTIE / "logo.svg")
    shutil.copy(BASE / "assets" / "logo-lettre.png", SORTIE)  # les messageries n'affichent pas le SVG
    shutil.copy(BASE / "assets" / seo.IMAGE_PARTAGE, SORTIE)
    shutil.copy(BASE / "assets" / "icone-512.png", SORTIE)  # logo des données structurées
    for fichier in audience.FICHIERS if audience.DOMAINE else ():
        shutil.copy(BASE / "assets" / fichier, SORTIE)
    shutil.copytree(BASE / "assets" / "polices", SORTIE / "polices", dirs_exist_ok=True)
    # Page de validation (protégée par la clé GitHub de l'éditeur, non indexée)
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
