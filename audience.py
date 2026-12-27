"""Mesure d'audience avec Plausible : sans cookie, donc sans bandeau. Page d'administration non comprise.

Le programme de mesure est servi par le site lui-même (assets/plausible.js) ; seuls les comptages partent chez Plausible.
"""
from __future__ import annotations

# Nom du site tel qu'il est déclaré dans Plausible ; vide : aucune mesure, et la page « À propos » le dit.
DOMAINE = "arkeosena.fr"
FICHIERS = ("audience.js", "plausible.js")  # dans assets/


def balise(prefixe: str = "") -> str:
    """À placer dans l'en-tête des pages publiques."""
    return f'<script type="module" src="{prefixe}audience.js" data-audience="{DOMAINE}"></script>' if DOMAINE else ""


def donnees_personnelles() -> str:
    """Paragraphes de la page « À propos » : information des visiteurs et droit d'opposition, demandés par la CNIL."""
    if not DOMAINE:
        return ""
    return """<p id="audience"><b>Mesure d'audience.</b> Pour savoir quelles pages sont lues, Arkeosena utilise Plausible, un service
édité par une société estonienne et hébergé dans l'Union européenne. Il compte les pages vues, le temps passé et la part de la page parcourue, les clics vers d'autres sites, le site de provenance, le type
d'appareil et de navigateur, et le lieu approximatif (pays, région, ville). Il ne dépose aucun cookie. Pour ne pas compter deux fois
le même visiteur dans la journée, il calcule une empreinte à partir de l'adresse IP et du navigateur ; la clé de ce calcul est
effacée toutes les 24 heures, et l'adresse IP n'est pas conservée. Ces statistiques servent uniquement à Arkeosena, ne permettent pas
de vous identifier ni de vous suivre d'un site à l'autre
(<a href="https://plausible.io/data-policy" target="_blank" rel="noopener">données traitées par Plausible</a>).</p>
<p>Vous pouvez refuser cette mesure. Votre choix est gardé dans ce navigateur, sans être transmis.
<span id="audience-etat" role="status"></span></p>
<p><button type="button" class="bouton" id="audience-choix" hidden>Refuser la mesure d'audience</button></p>
<noscript><p>JavaScript est désactivé dans votre navigateur : vos visites ne sont pas comptées.</p></noscript>"""
