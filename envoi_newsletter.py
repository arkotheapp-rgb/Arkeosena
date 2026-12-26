"""Compose la newsletter de la semaine et la dépose en brouillon chez Brevo. Rien n'est envoyé aux abonnés.

L'éditeur reçoit un e-mail de test, relit, corrige si besoin dans Brevo, puis valide l'envoi dans la page d'administration.
Une issue GitHub par lettre relie les deux : son étiquette « envoyer » déclenche l'envoi (.github/workflows/envoi.yml).

    python envoi_newsletter.py --apercu lettre.html    # compose sans rien envoyer, pour voir le résultat
    python envoi_newsletter.py                         # dépose le brouillon (variable BREVO_API_KEY)
    python envoi_newsletter.py --envoyer 230           # envoie aux abonnés la lettre suivie par l'issue 230
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import textwrap
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import apropos
import build
from build import A_VENIR, EN_COURS, NOM_SITE, URL_SITE, composer, date_fr

API = "https://api.brevo.com/v3"
LISTE = "Newsletter Arkeosena"  # nom exact de la liste d'abonnés dans Brevo
MARQUE = re.compile(r"<!-- arkeosena:lettre (\{.*?\}) -->", re.S)  # même marque dans admin/validation.html
SUIVI, ENVOYER = "newsletter", "envoyer"  # étiquettes de l'issue : suivi d'une lettre, envoi demandé
PARIS = ZoneInfo("Europe/Paris")
JOURS = 7
AVEC_IMAGE = 3  # articles présentés avec image et chapô, après celui de tête ; les suivants n'ont que leur titre
EXPOS = 3
FERMETURE = 14  # une exposition est rappelée quand elle ferme dans ce nombre de jours

ENCRE, CIEL, ACCENT = "#2a1a10", "#cfe6ea", "#a8452c"  # couleurs du site (strates.py)
POLICE = "font-family:Helvetica,Arial,sans-serif"
# Outlook pour Windows ignore max-width : sans ce cadre, la lettre prendrait toute la largeur de la fenêtre.
OUTLOOK = ('<!--[if mso]><table role="presentation" width="600" cellpadding="0" cellspacing="0"><tr><td><![endif]-->',
           '<!--[if mso]></td></tr></table><![endif]-->')


def charger(chemin: Path) -> list[dict]:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else []


def jour_paris(iso: str) -> date | None:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(PARIS).date() if iso else None


def articles_de_la_semaine(articles: list[dict], jour: date) -> list[dict]:
    """Articles mis en ligne pendant les sept jours pleins qui précèdent `jour`.

    Le jour même est laissé à la lettre suivante : d'une semaine à l'autre, rien n'est oublié ni répété.
    Les « À la Une » viennent d'abord, puis les derniers mis en ligne.
    """
    dates = build.dates_publication()
    choisis = []
    for a in articles:
        le = dates.get(a["id"], ("", ""))[0]
        if a["statut"] == "publie" and a.get("redaction") and le and jour - timedelta(days=JOURS) <= jour_paris(le) < jour:
            choisis.append((a.get("une") or "", le, a))
    choisis.sort(key=lambda x: x[:2], reverse=True)
    liste = [a for *_, a in choisis]
    # L'article de tête a besoin d'une image, comme sur le site.
    tete = next((a for a in liste if image(a)), None)
    return [tete] + [a for a in liste if a is not tete] if tete else liste


def expos_a_signaler(expos: list[dict], jour: date) -> list[tuple[dict, str]]:
    """Expositions annoncées cette semaine sur le site, qui ouvrent sous sept jours ou qui ferment bientôt."""
    en_cours, a_venir, _ = build.repartir_expos(expos, jour)
    debut, bientot, fin = jour - timedelta(days=JOURS), jour + timedelta(days=JOURS), jour + timedelta(days=FERMETURE)

    def nouvelle(e: dict) -> bool:
        le = jour_paris(e.get("publiee_le", ""))
        return bool(le) and debut <= le < jour
    ferment = [(e, EN_COURS) for e in en_cours if e.get("fin") and e["fin"] <= fin.isoformat()]
    ouvrent = [(e, A_VENIR) for e in a_venir if e["debut"] < bientot.isoformat()]
    nouvelles = [(e, etat) for liste, etat in [(en_cours, EN_COURS), (a_venir, A_VENIR)] for e in liste if nouvelle(e)]
    retenues: list[tuple[dict, str]] = []
    for x in ferment + ouvrent + nouvelles:
        if x not in retenues:
            retenues.append(x)
    return retenues[:EXPOS]


def image(a: dict) -> tuple[str, str] | None:
    """(adresse complète, crédit HTML) de l'image d'un article, ou None.

    Une messagerie ne sait pas recadrer : les images du site sont prises dans leur version recadrée (build.vignettes).
    """
    ill = build.illustration(a, vignette=True)
    if not ill:
        return None
    if ill[0].startswith("images/"):
        return f"{URL_SITE}/{build.vignette(a)}", ill[1]
    return None if build.lire_cadre(build.cadre_article(a, vignette=True)) else ill


def sur(html: str) -> str:
    """Neutralise les accolades : Brevo exécuterait « {{ … }} » dans un texte de source."""
    return html.replace("{", "&#123;").replace("}", "&#125;")


def lien(url: str, texte: str, style: str = "") -> str:
    return f'<a href="{url}" style="color:{ENCRE};{style}">{texte}</a>'


def ligne(contenu: str, marge: str = "0 32px 28px", fond: str = "#ffffff") -> str:
    return f'<tr><td style="padding:{marge};background:{fond};{POLICE};color:{ENCRE}">{contenu}</td></tr>'


def titre_partie(texte: str) -> str:
    return ligne(f'<h2 style="margin:0;padding-top:24px;border-top:2px solid {ENCRE};font-size:22px;line-height:1.2">{texte}</h2>', "8px 32px 18px")


def surtitre(a: dict) -> str:
    r = a["redaction"]
    pays, periode = r.get("pays", ""), r.get("periode") or a.get("periode", "")
    morceaux = [a["zone"], pays if pays != a["zone"] else "", "" if periode == "Non précisée" else periode]
    return f'<p style="margin:0 0 6px;font-size:13px;color:{ACCENT}">{" · ".join(composer(x) for x in morceaux if x)}</p>'


def article(a: dict, tete: bool = False) -> str:
    url = f"{URL_SITE}/articles/{a['id']}.html"
    img = image(a)
    bloc = ""
    if img:
        bloc = (f'<a href="{url}"><img src="{build.escape(img[0])}" width="536" alt="{build.escape(build.texte_image(a))}" '
                f'style="display:block;width:100%;max-width:536px;height:auto;border:0"></a>'
                f'<p style="margin:6px 0 14px;font-size:11px;line-height:1.4;color:#6b5d52">{img[1]}</p>')
    taille = 28 if tete else 21
    return ligne(sur(
        f'{bloc}{surtitre(a)}<h{1 if tete else 3} style="margin:0 0 8px;font-size:{taille}px;line-height:1.2">'
        f'{lien(url, composer(a["titre"]), "text-decoration:none")}</h{1 if tete else 3}>'
        f'<p style="margin:0 0 8px;font-size:16px;line-height:1.5">{composer(a.get("chapo", ""))}</p>'
        f'<p style="margin:0;font-size:15px">{lien(url, "Lire l&#39;article", "font-weight:bold")}</p>'))


def composer_lettre(articles: list[dict], expos: list[tuple[dict, str]], jour: date) -> dict[str, str]:
    """Objet, texte d'aperçu et contenu HTML de la lettre."""
    tete, suite, titres = articles[0], articles[1:1 + AVEC_IMAGE], articles[1 + AVEC_IMAGE:]
    # Logo et nom dans deux cellules : Outlook pour Windows n'aligne pas une image avec le texte qui la suit.
    # Le nom est centré sur le disque du logo, sans compter sa pointe.
    accueil = f'<a class="nom" href="{URL_SITE}/" style="color:{ENCRE};text-decoration:none;font-size:26px;font-weight:bold">'
    lignes = [ligne(f'<table role="presentation" cellpadding="0" cellspacing="0"><tr><td width="47" valign="top" style="padding:0 12px 0 0">'
                    f'<a href="{URL_SITE}/"><img src="{URL_SITE}/logo-lettre.png" width="47" height="54" alt="" style="display:block;border:0"></a></td>'
                    f'<td valign="top" style="{POLICE};mso-line-height-rule:exactly;line-height:46px">{accueil}Newsletter {NOM_SITE}</a></td></tr></table>'
                    f'<p style="margin:10px 0 0;font-size:14px">L\'actualité de l\'archéologie · {date_fr(jour.isoformat())}</p>', "24px 32px", CIEL),
              ligne("", "0 0 28px"), article(tete, tete=True)]
    if suite:
        lignes += [titre_partie("À lire cette semaine")] + [article(a) for a in suite]
    if titres:
        lignes.append(titre_partie("Et aussi"))
        lignes += [ligne(sur(surtitre(a) + '<p style="margin:0;font-size:17px;line-height:1.35;font-weight:bold">'
                             + lien(f"{URL_SITE}/articles/{a['id']}.html", composer(a["titre"])) + "</p>"), "0 32px 18px") for a in titres]
    if expos:
        lignes.append(titre_partie("Expositions"))
        for e, etat in expos:
            lignes.append(ligne(sur(
                f'<p style="margin:0 0 4px;font-size:17px;line-height:1.35;font-weight:bold">'
                f'{lien(f"{URL_SITE}/expositions/{e["id"]}.html", composer(e["titre"]))}</p>'
                f'<p style="margin:0;font-size:15px;line-height:1.45">{composer(e["lieu"])}, {composer(e["ville"])}<br>'
                f'{build.dates_expo(e, etat)}</p>'), "0 32px 18px"))
    gris = "color:#ffffff"
    lignes.append(ligne("", "0 0 16px"))
    # {{ mirror }} et {{ unsubscribe }} sont remplacés par Brevo dans chaque e-mail.
    lignes.append(ligne(
        f'<div style="font-size:13px;line-height:1.6;color:#ffffff">Chaque article résume une publication officielle et renvoie vers elle. '
        f"Les articles sont préparés avec l'aide d'une intelligence artificielle, puis relus et validés par l'éditeur.<br><br>"
        f'Vous recevez cette lettre à la suite de votre inscription sur <a href="{URL_SITE}/" style="{gris}">{NOM_SITE}</a>. '
        f'Éditeur : {build.escape(apropos.EDITEUR)}, <a href="mailto:{apropos.COURRIEL}" style="{gris}">{apropos.COURRIEL}</a>.<br><br>'
        f'<a href="{{{{ unsubscribe }}}}" style="{gris}">Se désinscrire</a> · <a href="{{{{ mirror }}}}" style="{gris}">Voir dans le navigateur</a> · '
        f'<a href="{URL_SITE}/a-propos.html" style="{gris}">Mentions légales</a></div>', "24px 32px", ENCRE))
    objet = f"Newsletter {NOM_SITE} - {date_fr(jour.isoformat())}"
    html = (f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{objet}</title><style>@media (max-width:480px){{.nom{{font-size:20px !important}}}}</style></head><body style="margin:0;padding:0;background:#f3efe8">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3efe8"><tr><td align="center" style="padding:16px 0">'
            f'{OUTLOOK[0]}'
            f'<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#ffffff">'
            f'{"".join(lignes)}</table>{OUTLOOK[1]}</td></tr></table></body></html>')

    def brut(t: str) -> str:
        return t.replace("{", "(").replace("}", ")")
    return {"subject": objet, "htmlContent": html,
            # Affiché après l'objet dans la boîte de réception : les titres de la semaine, celui de tête en premier.
            "previewText": textwrap.shorten(brut(" · ".join(a["titre"] for a in articles[:3])), 150, placeholder="…")}


def brevo(methode: str, chemin: str, **options) -> dict:
    r = requests.request(methode, API + chemin, timeout=30,
                         headers={"api-key": os.environ["BREVO_API_KEY"], "accept": "application/json"}, **options)
    if not r.ok:
        sys.exit(f"Brevo refuse {methode} {chemin} ({r.status_code}) : {r.text[:400]}")
    return r.json() if r.content else {}


def liste_abonnes() -> int:
    listes, decalage = [], 0
    while True:
        page = brevo("GET", "/contacts/lists", params={"limit": 50, "offset": decalage}).get("lists") or []
        listes += page
        decalage += 50
        if len(page) < 50:
            break
    ids = [x["id"] for x in listes if x["name"].strip() == LISTE]
    if len(ids) != 1:
        sys.exit(f"Il faut dans Brevo une liste, et une seule, nommée « {LISTE} ». Listes trouvées : "
                 + (", ".join(x["name"] for x in listes) or "aucune"))
    return ids[0]


def github(methode: str, chemin: str, **options):
    r = requests.request(methode, f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}{chemin}", timeout=30, **options,
                         headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return r.json() if r.content else None


def contenu_issue(suivi: dict) -> dict[str, str]:
    marque = "<!-- arkeosena:lettre " + json.dumps(suivi, ensure_ascii=False).replace("--", "-\\u002d") + " -->"
    return {"title": f"[Newsletter] {suivi['objet']}",
            "body": f"{marque}\nLettre préparée en brouillon dans Brevo (campagne {suivi['campagne']}). "
                    "Relisez l'e-mail de test, puis validez l'envoi dans la rubrique Newsletter de l'administration."}


def lire_suivi(issue: dict) -> dict:
    trouve = MARQUE.search(issue.get("body") or "")
    return json.loads(trouve[1]) if trouve else {}


def suivre(numero: int, objet: str, titres: list[str]) -> None:
    """Ouvre l'issue de la lettre, ou remet à jour la sienne. Celles des lettres précédentes jamais envoyées sont fermées."""
    contenu = contenu_issue({"campagne": numero, "objet": objet, "titres": titres})
    en_place = False
    for i in github("GET", "/issues", params={"state": "open", "labels": SUIVI, "creator": "github-actions[bot]", "per_page": 100}):
        if lire_suivi(i).get("campagne") == numero:
            github("PATCH", f"/issues/{i['number']}", json=contenu)
            en_place = True
        else:
            github("PATCH", f"/issues/{i['number']}", json={"state": "closed", "state_reason": "not_planned"})
    if not en_place:
        # Sans l'étiquette d'envoi, la page d'administration n'aurait rien à poser.
        existantes = {e["name"] for e in github("GET", "/labels", params={"per_page": 100})}
        for nom, couleur in ((SUIVI, "2b6f77"), (ENVOYER, "2f6d3a")):
            if nom not in existantes:
                github("POST", "/labels", json={"name": nom, "color": couleur})
        github("POST", "/issues", json={**contenu, "labels": [SUIVI]})


def envoyer(numero_issue: int) -> None:
    """Envoie aux abonnés la campagne suivie par cette issue, telle qu'elle est dans Brevo à cet instant."""
    issue = github("GET", f"/issues/{numero_issue}")
    suivi = lire_suivi(issue)
    # Une issue peut être ouverte par n'importe qui : seules comptent celles écrites par le workflow.
    if issue["user"]["login"] != "github-actions[bot]" or not suivi:
        sys.exit("Cette issue ne suit pas une lettre : rien n'est envoyé.")
    try:
        campagne = brevo("GET", f"/emailCampaigns/{suivi['campagne']}")
        etat, partie = campagne["status"], campagne.get("sentDate")
        if etat == "draft":
            brevo("POST", f"/emailCampaigns/{suivi['campagne']}/sendNow")
            print("Envoi aux abonnés lancé.")
        elif etat == "suspended":
            sys.exit("La campagne est suspendue dans Brevo : rien n'est envoyé.")
        else:
            print(f"La lettre est déjà programmée ou partie ({etat}) : elle n'est pas envoyée une seconde fois.")
    except (SystemExit, requests.RequestException) as e:
        erreur = str(e) if isinstance(e, SystemExit) else "Brevo n'a pas répondu : vérifiez dans Brevo si la campagne est partie."
        github("PATCH", f"/issues/{numero_issue}", json=contenu_issue({**suivi, "echec": erreur}))
        github("DELETE", f"/issues/{numero_issue}/labels/{ENVOYER}")
        sys.exit(erreur)
    suivi.pop("echec", None)
    github("PATCH", f"/issues/{numero_issue}", json={**contenu_issue({**suivi, "envoyee": partie or datetime.now(timezone.utc).isoformat(timespec="seconds")}),
                                                     "state": "closed", "state_reason": "completed"})


def deposer(lettre: dict[str, str], jour: date) -> int:
    """Crée le brouillon, ou refait celui du jour s'il existe déjà, puis envoie un test à l'éditeur. Renvoie son numéro."""
    nom = f"Newsletter du {date_fr(jour.isoformat())}"
    campagne = {"name": nom, "sender": {"name": NOM_SITE, "email": apropos.COURRIEL}, "replyTo": apropos.COURRIEL,
                "recipients": {"listIds": [liste_abonnes()]}, "mirrorActive": True, **lettre}
    recentes = brevo("GET", "/emailCampaigns", params={"limit": 50, "sort": "desc", "excludeHtmlContent": "true"}).get("campaigns") or []
    deja = next((c for c in recentes if c["name"] == nom), None)
    if deja and deja["status"] != "draft":
        sys.exit(f"« {nom} » est déjà programmée ou envoyée : elle n'est pas modifiée.")
    if deja:
        brevo("PUT", f"/emailCampaigns/{deja['id']}", json=campagne)
    numero = deja["id"] if deja else brevo("POST", "/emailCampaigns", json=campagne)["id"]
    # Brevo n'envoie de test qu'à un abonné. L'adresse vient d'un secret : ce dépôt et son journal sont publics.
    print(f"Brouillon « {nom} » déposé dans Brevo (campagne {numero}).")
    brevo("POST", f"/emailCampaigns/{numero}/sendTest", json={"emailTo": [os.environ.get("NEWSLETTER_TEST", "").strip() or apropos.COURRIEL]})
    print("E-mail de test envoyé à l'éditeur.")
    return numero


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--apercu", type=Path, help="écrit la lettre dans ce fichier, sans rien déposer chez Brevo")
    p.add_argument("--jour", type=date.fromisoformat, default=datetime.now(PARIS).date(), help="date de la lettre, AAAA-MM-JJ")
    p.add_argument("--envoyer", type=int, metavar="ISSUE", help="envoie aux abonnés la lettre suivie par cette issue")
    o = p.parse_args()
    if o.envoyer:
        envoyer(o.envoyer)
        return
    articles = articles_de_la_semaine(charger(build.DATA), o.jour)
    if not articles:
        print("Aucun article mis en ligne cette semaine : pas de newsletter.")
        return
    lettre = composer_lettre(articles, expos_a_signaler(charger(build.EXPOS), o.jour), o.jour)
    print(f"{len(articles)} article(s). Objet : {lettre['subject']}")
    if o.apercu:
        o.apercu.write_text(lettre["htmlContent"], encoding="utf-8")
    elif not os.environ.get("BREVO_API_KEY"):
        print("Newsletter pas encore reliée à Brevo : ajoutez le secret BREVO_API_KEY (voir README).")
    else:
        numero = deposer(lettre, o.jour)
        if os.environ.get("GITHUB_TOKEN"):
            suivre(numero, lettre["subject"], [a["titre"] for a in articles])


if __name__ == "__main__":
    main()
