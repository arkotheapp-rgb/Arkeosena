"""Habillage du site : on descend dans le temps comme dans une fouille, une couche de terre par grande période."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape

PAR_COUCHE = 6  # articles montrés par couche ; les plus anciens se déplient à la demande


@dataclass(frozen=True)
class Couche:
    nom: str
    reperes: str
    fond: str
    texte: str
    dessin: str  # intérieur du SVG (100 × 110) ; FOND est remplacé par la couleur de la couche


_TRAIT = 'fill="none" stroke="FOND" stroke-width="3" stroke-linejoin="round"'
# De la surface vers la profondeur : l'ordre du dictionnaire est celui de la page.
COUCHES = {
    "melee": Couche("Toutes époques", "Périodes multiples ou non précisées", "#3f4a2c", "#fff",
                    '<path d="M8 82L70 20L82 32L20 94L4 98Z"/><path d="M74 16L84 6L96 18L86 28Z"/>'),
    "moderne": Couche("Époque moderne et contemporaine", "Depuis la fin du XVe siècle", "#7d5f3c", "#fff",
                      '<path d="M44 14H56V30C56 38 68 42 68 56V98Q50 106 32 98V56C32 42 44 38 44 30Z"/>'
                      f'<path {_TRAIT} d="M32 64H68M32 84H68"/>'),
    "moyen-age": Couche("Moyen Âge", "Du Ve au XVe siècle", "#5a3d2b", "#fff",
                        '<path fill-rule="evenodd" d="M50 14a41 41 0 1 1 0 82a41 41 0 1 1 0-82ZM50 20a35 35 0 1 0 0 70a35 35 0 1 0 0-70Z"/>'
                        '<path d="M45 27h10v23h23v10H55v23H45V60H22V50h23Z"/>'),
    "antiquite": Couche("Antiquité", "Jusqu’au Ve siècle", "#a8452c", "#fff",
                        '<path transform="translate(-61.5 -36) scale(1.24)" d="M71.2 35H107.4Q109.6 36 108.2 38C105.5 41.5 104 44 104 47C104 50 106 52 109.5 54.8'
                        'C115 59.5 117.2 65 116.9 72.6L106.5 79.5L105.7 86.7L93.5 96.8L89.5 107L96 99.5L111 90.3L111.3 84.7L116 81C114 94 109 106 102.7 117L103.3 120'
                        'H75.2L76 117C69 104 62 88 61.8 68L64.8 71L65.9 77.5L71.7 82.7L76.8 95.2L75 81.5L70.5 77.2L71.7 66L64.8 60C67.5 56.5 70 54.5 72 52.5'
                        'C74.5 50 75 48 74.7 45.5C74.3 42 72 40 70.2 37.8Q69.2 35.6 71.2 35Z"/>'),
    "protohistoire": Couche("Protohistoire", "Âges du bronze et du fer", "#e0a13f", "#2a1a10",
                            '<path d="M35 91A40 40 0 1 1 65 91L61 81A29 29 0 1 0 39 81Z"/><circle cx="36" cy="92" r="9"/><circle cx="64" cy="92" r="9"/>'),
    "neolithique": Couche("Néolithique", "Les premiers agriculteurs", "#ecd2a0", "#2a1a10",
                          '<path d="M38 10Q50 4 62 10C66 34 74 62 80 88Q50 114 20 88C26 62 34 34 38 10Z"/>'
                          f'<path {_TRAIT} d="M24 82Q50 99 76 82"/>'),
    "prehistoire": Couche("Préhistoire", "Avant l’agriculture", "#47555c", "#fff",
                          '<path d="M50 4C66 24 82 52 80 76C78 96 64 106 50 106C36 106 22 96 20 76C18 52 34 24 50 4Z"/>'
                          f'<path {_TRAIT} d="M50 14L45 38L54 60L47 84L51 100M45 38L29 48M54 60L74 56M47 84L28 82M54 60L70 82M45 38L60 30"/>'),
}

_PERIODES = {
    "Époque moderne et contemporaine": "moderne", "Haut Moyen Âge": "moyen-age", "Moyen Âge": "moyen-age",
    "Antiquité": "antiquite", "Antiquité tardive": "antiquite",
    "Protohistoire": "protohistoire", "Âge du Bronze": "protohistoire", "Âge du Fer": "protohistoire",
    "Néolithique": "neolithique", "Préhistoire": "prehistoire", "Mésolithique": "prehistoire",
    "Paléolithique ancien": "prehistoire", "Paléolithique moyen": "prehistoire", "Paléolithique supérieur": "prehistoire",
}


def couche(periode: str) -> str:
    """Clé de la couche d'un article. À cheval sur deux périodes (« Âge du Fer / Antiquité »), il va dans la première."""
    return _PERIODES.get((periode or "").split(" / ")[0], "melee")


def objet(c: Couche) -> str:
    """Le petit objet dessiné à côté du nom de la couche."""
    return (f'<svg class="objet" viewBox="0 0 100 110" width="84" height="92" aria-hidden="true" fill="currentColor">'
            f'{c.dessin.replace("FOND", c.fond)}</svg>')


_ONDES = ["M0 26C160 6 300 10 470 24S800 42 980 20S1200 8 1280 18V44H0Z", "M0 14C190 34 350 36 540 20S880 2 1040 18S1210 34 1280 28V44H0Z",
          "M0 30C120 14 330 2 560 16S900 40 1090 26S1230 10 1280 12V44H0Z", "M0 12C210 8 340 34 600 32S930 8 1100 14S1240 30 1280 34V44H0Z"]


def onde(rang: int, couleur: str) -> str:
    """Limite irrégulière en haut d'une couche."""
    return (f'<svg class="onde" viewBox="0 0 1280 44" preserveAspectRatio="none" aria-hidden="true">'
            f'<path fill="{couleur}" d="{_ONDES[rang % len(_ONDES)]}"/></svg>')


def section_strate(c: Couche, cartes: list[str], rang: int) -> str:
    """Une couche : son nom, son objet et ses articles, du plus récemment publié au plus ancien."""
    suite = cartes[PAR_COUCHE:]
    plus = (f'<details><summary>Voir {len(suite)} article{"s" if len(suite) > 1 else ""} de plus</summary>'
            f'<div class="articles">{"".join(suite)}</div></details>') if suite else ""
    seule = " seule" if len(cartes) == 1 else ""
    return (f'<section class="strate" style="background:{c.fond};color:{c.texte}">{onde(rang, c.fond)}<div class="colonne">'
            f'<div class="epoque">{objet(c)}<div><h2>{escape(c.nom)}</h2><p>{escape(c.reperes)}</p></div></div>'
            f'<div><div class="articles{seule}">{"".join(cartes[:PAR_COUCHE])}</div>{plus}</div></div></section>')


def police(prefixe: str = "") -> str:
    """Familjen Grotesk (licence OFL), servie par le site lui-même : aucun appel à un service extérieur."""
    plages = {"latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,"
                           "U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
              "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,"
                       "U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}
    return "".join(f"@font-face{{font-family:'Familjen Grotesk';font-weight:400 700;font-display:swap;"
                   f"src:url({prefixe}polices/familjen-grotesk-{n}.woff2) format('woff2');unicode-range:{p}}}"
                   for n, p in plages.items())


CSS = """
:root{--ciel:#cfe6ea;--encre:#2a1a10;--accent:#a8452c}
*{box-sizing:border-box;min-width:0}body{margin:0;font:17px/1.5 'Familjen Grotesk',system-ui,sans-serif;background:#fff;color:var(--encre)}
/* La barre de défilement est toujours là : sans elle, les pages courtes se décaleraient vers la droite. */
html{overflow-y:scroll;scroll-padding-top:7rem}
.colonne{max-width:1240px;margin-inline:auto;padding-inline:32px}
/* Titre lu par les moteurs de recherche et les lecteurs d'écran ; à l'œil, le menu indique déjà la rubrique. */
.lu{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
h1,h2,h3,p,figure{margin:0}h1,h2,h3{font-weight:600;letter-spacing:-.02em;text-wrap:balance}
a{color:inherit;text-underline-offset:.2em}a:focus-visible,summary:focus-visible{outline:3px solid currentColor;outline-offset:3px}
.marque a,h2 a,h3 a{text-decoration:none}h2 a:hover,h3 a:hover{text-decoration:underline;text-decoration-thickness:2px}
/* Logo et rubriques restent en haut pendant le défilement. */
.bandeau{position:sticky;top:0;z-index:2;background:var(--ciel);display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0 28px;
padding:14px max(32px,calc(50% - 588px))}
header{display:flex;flex-wrap:wrap;align-items:center;gap:0 18px}.marque{font-size:1.7rem;font-weight:700;letter-spacing:-.02em}
.marque a{display:inline-flex;align-items:center;gap:.65rem}header .logo{display:block;height:3rem;width:auto}header p{font-size:14px;max-width:20rem;line-height:1.3}
nav{display:flex;flex-wrap:wrap;gap:0 26px;font-size:17px}
/* Copie invisible en gras : chaque rubrique garde la même largeur, active ou non. */
nav a{display:inline-flex;flex-direction:column;justify-content:center;min-height:44px;text-decoration:none}
nav a::after{content:attr(data-titre);height:0;overflow:hidden;visibility:hidden;font-weight:600}
nav a:hover{box-shadow:inset 0 -2px currentColor}nav a.actif{font-weight:600;box-shadow:inset 0 -3px var(--accent)}
nav .abo{min-height:36px;align-self:center;padding:0 16px;background:var(--encre);color:#fff;font-weight:600}nav .abo:hover,nav .abo.actif{background:var(--accent);box-shadow:none}
.meta,.source,figcaption{font-size:14px;line-height:1.4}.meta b{font-weight:700}
.meta .tag{display:inline-block;background:var(--accent);color:#fff;border-radius:3px;padding:.1rem .5rem;margin-right:.5rem;font-weight:600}
figcaption{margin-top:6px}article .texte{display:grid;gap:8px;align-content:start}
img{display:block;max-width:100%}.image img{width:100%;aspect-ratio:1.45;object-fit:cover}
/* Image recadrée dans la page de validation : voir balise_image(). */
.recadre{display:block;position:relative;overflow:hidden}
.recadre img{position:absolute;aspect-ratio:auto!important;max-width:none!important;max-height:none!important;object-fit:fill!important}
/* Surface : l'article de tête, puis les autres « À la Une ». */
.ciel{background:var(--ciel);padding:26px 0 76px}
.tete article{display:grid;gap:56px;align-items:center}.tete .avec-image{grid-template-columns:7fr 5fr}.tete .image{order:1}.tete .image>img{aspect-ratio:1.2}
.tete .texte{gap:18px}.tete h2{font-size:clamp(34px,4.3vw,56px);line-height:1.04}.tete .texte>p{font-size:20px;line-height:1.45;max-width:36em}
.autres{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px 48px;margin-top:44px}.autres article{border-top:2px solid var(--encre);padding-top:16px}
.autres .avec-image{display:grid;grid-template-columns:200px minmax(0,1fr);gap:22px;align-items:start}.autres h3{font-size:25px;line-height:1.14}
.autres article:only-child{grid-column:1/-1}
/* Les couches de terre. */
.strate{position:relative;padding:44px 0 92px}.strate:last-of-type{padding-bottom:64px}
.onde{position:absolute;left:0;bottom:calc(100% - 1px);width:100%;height:44px;display:block}
.strate>.colonne{display:grid;grid-template-columns:250px minmax(0,1fr);gap:48px}
.epoque h2{font-size:34px;line-height:1.05;margin:16px 0 6px}.epoque p{font-size:16px}
.articles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:38px 40px}.articles h3{font-size:24px;line-height:1.14}
.articles .avec-image{display:grid;gap:14px;align-content:start}
/* Le premier article illustré d'une couche en prend toute la largeur. */
.articles .avec-image:first-child{grid-column:1/-1;grid-template-columns:repeat(2,minmax(0,1fr));gap:40px}
.articles .avec-image:first-child h3,.seule h3{font-size:30px}.seule .sans-image{grid-column:1/-1;max-width:700px}
summary{display:inline-flex;align-items:center;min-height:44px;margin-top:28px;font-weight:600;cursor:pointer;text-decoration:underline;text-underline-offset:.2em}
details .articles{margin-top:24px}
/* Expositions. */
.expos{padding-block:52px 60px}.intitule{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:8px 24px;margin-bottom:26px}
.intitule h2,.partie{font-size:36px;line-height:1.1}.intitule a{font-weight:600}.partie{margin:0 0 24px}.grille+.partie,.partie.suite{margin-top:52px}.grille+.source,.source+.partie{margin-top:40px}
.grille{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:44px 36px}.expo{display:grid;gap:16px;align-content:start}
.expo h3{font-size:23px;line-height:1.15}
/* Une affiche d'exposition, souvent verticale, se montre en entier. */
.affiche img{width:auto;aspect-ratio:auto;height:300px;object-fit:contain;object-position:left bottom}.affiche .recadre img{height:auto}
.pratique{list-style:none;padding:0;margin:0;font-size:16px}
/* Agenda : une ligne par rendez-vous, le jour en grand à gauche. */
.rdvs{max-width:900px}.rdv{display:grid;grid-template-columns:112px minmax(0,1fr);gap:28px;border-top:2px solid var(--encre);padding:20px 0 30px;scroll-margin-top:7rem}
.rdv .jour{font-size:44px;font-weight:600;line-height:1;letter-spacing:-.03em;color:var(--accent);white-space:nowrap}.rdv h3{font-size:25px;line-height:1.15}
.rdvs+.partie{margin-top:36px}.expos+.expos{padding-top:0}
/* Page « À propos ». */
.mentions{max-width:728px}.mentions h2{font-size:27px;line-height:1.15;margin:2.2rem 0 .6rem;color:var(--accent)}.mentions h2:first-child{margin-top:0}
.mentions h3{font-size:19px;margin:1.2rem 0 .3rem}.mentions p{margin:0 0 .9rem}
/* Newsletter. */
.lettre{background:var(--ciel);padding:34px 0}.lettre .colonne{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:18px 40px}
.lettre h2{font-size:28px;line-height:1.1;margin-bottom:6px}.lettre p{max-width:44rem}
.bouton{display:inline-flex;align-items:center;min-height:48px;padding:0 26px;background:var(--encre);color:#fff;font-weight:600;text-decoration:none}.bouton:hover{background:var(--accent)}
button.bouton{border:0;font:inherit;font-weight:600;cursor:pointer}.bouton[hidden]{display:none}
.formulaire{display:block;width:100%;height:620px;border:0;margin:20px 0}
footer{background:var(--encre);color:#fff;padding:30px 0;font-size:15px}footer a{margin-left:18px}
.titre{font-size:clamp(34px,4vw,50px);line-height:1.06}
@media(max-width:1260px){header p{display:none}}
@media(max-width:1000px){.strate>.colonne{grid-template-columns:minmax(0,1fr);gap:28px}
.epoque{display:flex;align-items:center;gap:18px}.epoque h2{margin:0 0 2px;font-size:32px}.objet{width:60px;height:66px;flex:none}.grille{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:700px){html{scroll-padding-top:8rem}.colonne{padding-inline:20px}.bandeau{padding:8px 20px 0}.marque{font-size:1.45rem}header .logo{height:2.3rem}
nav{gap:0 clamp(7px,2.7vw,18px);font-size:clamp(12.5px,3.9vw,15px)}nav .reste{display:none}nav a[data-court]::after{content:attr(data-court)}.ciel{padding:14px 0 66px}
/* Sur téléphone, le bouton Newsletter se place à droite du logo : les rubriques tiennent toujours sur une ligne. */
nav .abo{position:absolute;top:9px;right:20px}
.tete .avec-image,.autres,.articles,.articles .avec-image:first-child,.grille{grid-template-columns:minmax(0,1fr)}.tete article{gap:22px}.tete .image{order:0}.tete .texte{gap:12px}.tete .texte>p{font-size:18px}
.articles .avec-image:first-child{gap:14px}.articles .avec-image:first-child h3,.seule h3{font-size:25px}.autres .avec-image{grid-template-columns:104px minmax(0,1fr);gap:16px}.autres h3{font-size:21px}
.autres .image img{aspect-ratio:1}.affiche img{height:auto;max-height:300px}.strate{padding:28px 0 76px}.expos{padding-block:36px 44px}footer a{margin-left:0;display:block;margin-top:8px}
.rdv{grid-template-columns:66px minmax(0,1fr);gap:14px;scroll-margin-top:8rem}.rdv .jour{font-size:24px}.rdv h3{font-size:22px}}
/* Téléphone tenu à l'horizontale : le bandeau prendrait trop de place, il défile avec la page. */
@media(max-height:480px){html{scroll-padding-top:0}.bandeau{position:relative}}
"""


CSS_ARTICLE = """
.lecture{max-width:1240px;margin-inline:auto;padding-inline:32px max(32px,calc(100% - 792px))}.lecture.large{padding-inline:32px}
.ciel .titre{margin:.5rem 0 .9rem;max-width:18em}.chapo{font-size:1.25rem;line-height:1.45}.ciel{padding-bottom:40px}
.corps{padding-block:36px 84px}.corps h2{font-size:27px;line-height:1.15;margin:2rem 0 .6rem;color:var(--accent)}.corps p{margin:0 0 .9rem}
.encart{background:var(--ciel);padding:26px 28px 28px;margin-top:2.6rem}.corps .encart h2{margin:0 0 .5rem;color:inherit}.corps .encart p{margin-bottom:1.1rem}
.illus{margin:0 0 1.6rem}.une{width:100%;max-height:460px;object-fit:cover}
.fiche{list-style:none;padding:0;margin:1.4rem 0;font-size:16px}.fiche li{display:flex;gap:12px;padding:10px 0;border-top:1px solid currentColor}
.fiche b{flex:none;width:8.6rem;font-weight:600}.fiche span{white-space:pre-line}.fiche li>*{overflow-wrap:anywhere}.avert{font-size:14px}
.strate .epoque{display:flex;align-items:center;gap:18px}.strate .epoque h2{margin:0}
/* Avec une affiche : texte et informations à gauche, affiche à droite ; l'un sous l'autre sur petit écran. */
.illus.affiche img{width:auto;height:auto;max-height:600px}.lecture.large .texte{max-width:760px}
@media(min-width:860px){.duo .cote{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,400px);gap:56px;align-items:start}.duo .illus{grid-area:1/2;margin:0}.duo .texte{grid-area:1/1}}
@media(max-width:700px){.lecture,.lecture.large{padding-inline:20px}.fiche b{width:7rem}.corps{padding-block:24px 68px}}
"""
