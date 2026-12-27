"""Page « À propos et mentions légales »."""
from __future__ import annotations

from html import escape

import audience
import newsletter

EDITEUR = "Marc Gaubert"  # éditeur du site et directeur de la publication
ADRESSE = ""  # adresse postale ; vide : non affichée
COURRIEL = "contact@arkeosena.com"  # adresse de contact ; vide : non affichée
# Hébergeur : ses coordonnées sont obligatoires, quel que soit l'éditeur.
HEBERGEUR = ("GitHub, Inc. (service GitHub Pages)", "88 Colin P. Kelly Jr. Street, San Francisco, CA 94107, États-Unis", "")


def _lignes(*lignes: str) -> str:
    return "<p>" + "<br>".join(x for x in lignes if x) + "</p>"


def corps() -> str:
    courriel = f'<a href="mailto:{escape(COURRIEL)}">{escape(COURRIEL)}</a>' if COURRIEL else ""
    signaler = f"<p>Une erreur, une correction, une question sur une photo ? Écrivez à {courriel}.</p>" if COURRIEL else ""
    nom, adresse, telephone = HEBERGEUR
    return f"""<div class="mentions">
<h2>Le site</h2>
<p>Arkeosena rassemble l'actualité de l'archéologie en France, en Europe et dans le monde, pour le grand public. Les articles
s'appuient sur des sources officielles : ministère de la Culture, CNRS, universités, services et opérateurs d'archéologie, musées.</p>
<h2>Comment les articles sont préparés</h2>
<p>Un programme relève les publications des organismes suivis. À partir de leur texte, une intelligence artificielle (Claude, d'Anthropic)
prépare une proposition d'article. L'éditeur la relit, la corrige si besoin et décide de la publier ou non : aucun article n'est mis en ligne
sans sa validation.</p>
<p>Chaque article cite sa source et renvoie vers elle. En cas d'écart, c'est la publication d'origine qui fait foi.</p>
{signaler}
<h2>Photos</h2>
<p>L'auteur ou l'organisme crédité est indiqué sous chaque photo. Celles qui viennent de Wikimedia Commons sont sous licence libre
ou dans le domaine public ; certaines illustrent un sujet proche et ne montrent pas la découverte elle-même.</p>
<h2 id="mentions-legales">Mentions légales</h2>
<h3>Éditeur et directeur de la publication</h3>
{_lignes(escape(EDITEUR), escape(ADRESSE), courriel)}
<h3>Hébergeur</h3>
{_lignes(escape(nom), escape(adresse), f"Téléphone : {escape(telephone)}" if telephone else "",
         '<a href="https://support.github.com" target="_blank" rel="noopener">support.github.com</a>')}
<h2 id="donnees-personnelles">Données personnelles</h2>
<p>Arkeosena ne dépose pas de cookie{"" if audience.DOMAINE else ", ne mesure pas l'audience"} et n'a {"pas de compte à créer" if newsletter.FORMULAIRE else "ni compte ni formulaire"}. Pour des raisons de sécurité, GitHub, qui
héberge le site, enregistre l'adresse IP des visiteurs
(<a href="https://docs.github.com/fr/site-policy/privacy-policies/github-general-privacy-statement" target="_blank" rel="noopener">politique
de confidentialité de GitHub</a>). Certaines photos sont chargées depuis les serveurs de Wikimedia, qui reçoivent alors aussi cette adresse.</p>
{audience.donnees_personnelles()}
{newsletter.donnees_personnelles() if newsletter.FORMULAIRE else ""}
</div>"""
