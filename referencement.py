"""Ce que lisent les moteurs de recherche et les réseaux sociaux : balises d'en-tête, données structurées, plan du site."""
from __future__ import annotations

import json
from html import escape

NOM_SITE = "Arkeosena"
DESCRIPTION_SITE = ("Les découvertes et la recherche archéologiques en France, en Europe et dans le monde, "
                    "d'après les sources officielles : fouilles, études et expositions.")
IMAGE_PARTAGE = "partage.png"  # montrée quand une page sans photo est partagée

# Pour chaque page de rubrique : titre dans les résultats de recherche, description, titre lu par les moteurs
# et les lecteurs d'écran (la rubrique est déjà signalée à l'œil dans le menu).
PAGES = {
    "index": (f"{NOM_SITE} : l'actualité de l'archéologie en France et dans le monde", DESCRIPTION_SITE,
              "L'actualité de l'archéologie en France, en Europe et dans le monde"),
    "france": (f"Archéologie en France : fouilles et découvertes récentes · {NOM_SITE}",
               "Les dernières découvertes archéologiques en France, d'après les sources officielles : fouilles préventives, "
               "sites antiques et médiévaux, recherche.",
               "Actualités de l'archéologie en France"),
    "europe": (f"Archéologie en Europe : fouilles et découvertes récentes · {NOM_SITE}",
               "Les dernières découvertes archéologiques en Europe, résumées en français d'après les sources officielles.",
               "Actualités de l'archéologie en Europe"),
    "monde": (f"Archéologie dans le monde : découvertes récentes · {NOM_SITE}",
              "Les dernières découvertes archéologiques dans le monde, résumées en français d'après les sources officielles.",
              "Actualités de l'archéologie dans le monde"),
    "expositions": (f"Expositions d'archéologie en cours et à venir · {NOM_SITE}",
                    "Les expositions d'archéologie à voir en ce moment et à venir : dates, lieux, horaires et tarifs.", ""),
    "agenda": (f"Agenda de l'archéologie : rencontres et conférences · {NOM_SITE}",
               "Les prochains rendez-vous de l'archéologie ouverts au public : rencontres, conférences, colloques et portes ouvertes.", ""),
    "a-propos": (f"À propos et mentions légales · {NOM_SITE}",
                 "Qui publie Arkeosena, d'après quelles sources et comment les articles sont préparés, relus et validés.", ""),
    "newsletter": (f"Newsletter : l'archéologie chaque semaine · {NOM_SITE}",
                   "Recevez chaque semaine par e-mail les découvertes archéologiques et les expositions à voir, d'après les sources officielles.", ""),
    "newsletter-confirmee": (f"Inscription confirmée · {NOM_SITE}", "Votre inscription à la newsletter d'Arkeosena est confirmée.", ""),
    "archives-expositions": (f"Archives des expositions d'archéologie · {NOM_SITE}",
                             "Les expositions d'archéologie terminées, classées par année de fermeture.", ""),
}


def adresse(url_site: str, chemin: str) -> str:
    """Adresse complète d'une page ou d'une image. L'accueil n'en a qu'une : la racine du site."""
    if chemin.startswith(("https://", "http://")):
        return chemin
    return f"{url_site}/{'' if chemin == 'index.html' else chemin}"


def balises(url_site: str, chemin: str, titre: str, description: str, image: str = "", genre: str = "website") -> str:
    """Titre, description, adresse de référence et aperçu de partage d'une page."""
    url = escape(adresse(url_site, chemin))
    # Le nom du site a sa propre balise dans l'aperçu de partage : inutile de le répéter dans le titre.
    court = titre.removesuffix(f" · {NOM_SITE}")
    return f"""<title>{escape(titre)}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{url}">
<meta name="robots" content="max-image-preview:large">
<meta property="og:type" content="{genre}">
<meta property="og:site_name" content="{NOM_SITE}">
<meta property="og:locale" content="fr_FR">
<meta property="og:title" content="{escape(court)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{escape(adresse(url_site, image or IMAGE_PARTAGE))}">
<meta name="twitter:card" content="summary_large_image">"""


def _script(*objets: dict) -> str:
    donnees = json.dumps({"@context": "https://schema.org", "@graph": list(objets)}, ensure_ascii=False)
    # « < » est codé : un texte de source ne peut pas refermer la balise.
    return f'<script type="application/ld+json">{donnees.replace("<", chr(92) + "u003c")}</script>'


def _editeur(url_site: str) -> dict:
    return {"@type": "Organization", "@id": f"{url_site}/#editeur", "name": NOM_SITE, "url": f"{url_site}/",
            "logo": {"@type": "ImageObject", "url": f"{url_site}/icone-512.png", "width": 512, "height": 512}}


def _fil(url_site: str, *etapes: tuple[str, str]) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": nom, "item": adresse(url_site, chemin)}
        for i, (nom, chemin) in enumerate(etapes, 1)]}


def donnees_accueil(url_site: str) -> str:
    return _script({"@type": "WebSite", "@id": f"{url_site}/#site", "name": NOM_SITE, "url": f"{url_site}/",
                    "description": DESCRIPTION_SITE, "inLanguage": "fr", "publisher": {"@id": f"{url_site}/#editeur"}},
                   _editeur(url_site))


def donnees_article(url_site: str, chemin: str, a: dict, image: str, publie: str, modifie: str) -> str:
    url = adresse(url_site, chemin)
    r = a["redaction"]
    lieu = ", ".join(x for x in [r.get("lieu"), r.get("pays")] if x)
    sources = [a["lien"]] + [c["lien"] for c in a.get("complements", []) if c.get("etat") == "lue" and c.get("lien")]
    article = {"@type": "NewsArticle", "headline": a["titre"], "description": a.get("chapo", ""), "url": url,
               "mainEntityOfPage": url, "inLanguage": "fr", "articleSection": a["zone"],
               "author": {"@id": f"{url_site}/#editeur"}, "publisher": {"@id": f"{url_site}/#editeur"},
               "isBasedOn": sources}
    if image:
        article["image"] = [adresse(url_site, image)]
    if publie:
        article |= {"datePublished": publie, "dateModified": modifie or publie}
    if lieu:
        article["contentLocation"] = {"@type": "Place", "name": lieu}
    return _script(article, _editeur(url_site), _fil(
        url_site, ("Accueil", "index.html"), (a["zone"], f"{a['zone'].lower()}.html"), (a["titre"], chemin)))


def donnees_expo(url_site: str, chemin: str, e: dict) -> str:
    adresse_lieu = {"@type": "PostalAddress", "addressLocality": e["ville"], "addressCountry": e.get("pays") or "France"}
    if e.get("adresse"):
        adresse_lieu["streetAddress"] = e["adresse"]
    expo = {"@type": "ExhibitionEvent", "name": e["titre"], "description": e["resume"], "startDate": e["debut"],
            "url": adresse(url_site, chemin), "inLanguage": "fr", "sameAs": e["lien"],
            "eventStatus": "https://schema.org/EventScheduled",
            "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
            "location": {"@type": "Place", "name": e["lieu"], "address": adresse_lieu}}
    if e.get("fin"):
        expo["endDate"] = e["fin"]
    if e.get("image") and e.get("credit"):
        expo["image"] = [adresse(url_site, e["image"])]
    return _script(expo, _fil(url_site, ("Accueil", "index.html"), ("Expositions", "expositions.html"), (e["titre"], chemin)))


def plan_du_site(url_site: str, chemins: list[tuple[str, str]]) -> str:
    """sitemap.xml : les pages à faire connaître aux moteurs de recherche, avec leur dernière modification si elle est connue."""
    urls = "".join(f"<url><loc>{escape(adresse(url_site, c))}</loc>{f'<lastmod>{maj}</lastmod>' if maj else ''}</url>"
                   for c, maj in chemins)
    return ('<?xml version="1.0" encoding="utf-8"?>'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')


def robots(url_site: str) -> str:
    """Tout est ouvert. La page d'administration porte « noindex » : la bloquer ici empêcherait de le lire."""
    return f"User-agent: *\nAllow: /\n\nSitemap: {url_site}/sitemap.xml\n"
