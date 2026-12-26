"""Inscription à la newsletter : encart à la fin des articles, bandeau au bas des autres pages et page du formulaire.

La liste des abonnés est chez Brevo, jamais dans ce dépôt, qui est public. Tant que FORMULAIRE est vide, le site
n'annonce pas la newsletter. La composition et la préparation de chaque lettre sont dans envoi_newsletter.py.
"""
from __future__ import annotations

from html import escape

# Lien direct du formulaire Brevo ; vide : l'invitation et la page d'inscription disparaissent du site.
FORMULAIRE = ("https://daf5cf28.sibforms.com/serve/MUIFAILadMi0xQH_NiKW91dPySNtQsf1TWLODKrXQz0yQ5gup63oy8dr6xXYw6Rn"
              "Ob4MHRJM-FWwhF1bXw21KD2Ps9pDJZexgZM7zg8VePx4Z493yKFbeOt7UgA7VxTDiV3okM85i1BYz1MCZ2hWPwHwsTq75KPDrZGlo4u6CXEOyrxAokesi8cQ7-shu4R9VIKY66ltPoeeu8iu2g==")
JOUR = "vendredi"  # jour annoncé aux lecteurs ; à garder en accord avec .github/workflows/newsletter.yml

PROMESSE = f"Chaque {JOUR}, l'essentiel des découvertes de la semaine et les expositions à voir. Gratuit, désinscription en un clic."


def bandeau(prefixe: str = "") -> str:
    """Invitation à s'inscrire, au bas des pages. Aucun appel à Brevo : seule la page du formulaire en fait."""
    if not FORMULAIRE:
        return ""
    return (f'<aside class="lettre"><div class="colonne"><div><h2>La newsletter d\'Arkeosena</h2><p>{PROMESSE}</p></div>'
            f'<a class="bouton" href="{prefixe}newsletter.html">S\'inscrire</a></div></aside>')


def encart(prefixe: str = "") -> str:
    """Invitation à s'inscrire placée juste après le texte d'un article, à la place du bandeau."""
    if not FORMULAIRE:
        return ""
    return (f'<aside class="encart"><h2>Envie d\'en lire d\'autres ?</h2><p>Recevez la newsletter d\'Arkeosena. {PROMESSE}</p>'
            f'<a class="bouton" href="{prefixe}newsletter.html">S\'inscrire à la newsletter</a></aside>')


def corps() -> str:
    """Page d'inscription, avec le formulaire de Brevo."""
    f = escape(FORMULAIRE)
    return f"""<div class="mentions">
<p>{PROMESSE}</p>
<p>Après l'envoi du formulaire, vous recevez un e-mail : votre inscription n'est effective qu'une fois son lien ouvert.</p>
<iframe class="formulaire" src="{f}" title="Formulaire d'inscription à la newsletter"></iframe>
<p><a href="{f}" target="_blank" rel="noopener">Le formulaire ne s'affiche pas ? Ouvrez-le dans une nouvelle page.</a></p>
<p>Votre adresse sert uniquement à vous envoyer cette lettre.
<a href="a-propos.html#donnees-personnelles">Données personnelles</a></p>
</div>"""


def corps_confirmee(derniers: str) -> str:
    """Page où Brevo ramène le lecteur après son clic de confirmation ; derniers : les derniers articles, en HTML."""
    return f"""<div class="mentions">
<p>Merci ! Vous recevrez la newsletter d'Arkeosena chaque {JOUR} : l'essentiel des découvertes de la semaine et les expositions à voir.</p>
<p>Pour être sûr de la recevoir, ajoutez contact@arkeosena.com à vos contacts.</p>
</div>{derniers}
<p class="source"><a href="./">Voir toutes les actualités</a> · <a href="expositions.html">Voir les expositions</a></p>"""


def donnees_personnelles() -> str:
    """Paragraphes de la page « À propos », une fois la newsletter ouverte."""
    return """<p><b>Newsletter.</b> Si vous vous inscrivez, votre adresse e-mail est enregistrée, avec votre accord, pour vous envoyer
la newsletter d'Arkeosena, et rien d'autre. Elle n'est ni vendue ni transmise à des partenaires. Elle est conservée jusqu'à votre
désinscription, possible à tout moment par le lien placé au bas de chaque lettre. Les envois et la liste des abonnés sont confiés
à Brevo, une société française (<a href="https://www.brevo.com/fr/legal/privacypolicy/" target="_blank" rel="noopener">politique
de confidentialité de Brevo</a>), dont le formulaire s'affiche sur la page d'inscription.
Une copie de la liste, mise à jour plusieurs fois par jour, est gardée dans un espace privé chez GitHub, réservé à l'éditeur. Vous pouvez demander à consulter, corriger
ou effacer vos données en écrivant à l'adresse de contact ci-dessus, et adresser une réclamation à la
<a href="https://www.cnil.fr/fr/plaintes" target="_blank" rel="noopener">CNIL</a>.</p>"""
