# Arkeosena

Les actualités de l'archéologie en France, en Europe et dans le monde, d'après les sources officielles uniquement (ministère de la Culture, Inrap, CNRS, universités, centres de recherche).

## Comment ça marche
1. **Collecte** (toutes les 6 heures, workflow `Collecte`) : `collect.py` lit les sources de `sources.yaml`, écarte les doublons et les sujets hors archéologie, et prépare une fiche par nouveauté (titre, chapô, zone, période, lien).
   Le titre et le chapô d'une source en langue étrangère sont traduits en français (`traduction.py`, avec la clé `ANTHROPIC_API_KEY`).
   Le titre d'origine, le texte de la source et le lien vers l'original restent dans la fiche. Si la traduction échoue, la fiche arrive dans sa langue.
2. **À valider** : chaque fiche devient une issue avec l'étiquette « à valider ». GitHub vous prévient (courriel ou application mobile).
3. **Validation** : chaque issue montre le texte et l'image de la source, avec un lien vers l'original. Corrigez le texte si besoin (bouton *Edit*), puis posez l'étiquette **publier**. Pour rejeter, cochez un motif, ajoutez un commentaire, éventuellement des mots à écarter à l'avenir, puis posez l'étiquette **rejeter**.
   - « Ne plus suivre cette source » retire la source des collectes suivantes.
   - Un article déjà en ligne se corrige ou se retire dans l'onglet « Publiés » de la page de validation (étiquettes **modifier** et **supprimer**). Pour remettre en ligne un article supprimé, posez de nouveau l'étiquette **publier** sur son issue.
   - Les mots indiqués écartent, dans toutes les sources, les titres qui les contiennent.
   - Toutes les décisions sont gardées dans `data/decisions.json`, les règles dans `data/regles.json`.
4. **Mise en ligne** (workflow `Validation`, puis `Site`) : la fiche est enregistrée dans `data/articles.json`, le site est reconstruit par `build.py` et publié sur GitHub Pages en une à deux minutes.

## Réglages à faire une fois dans GitHub
- *Settings → Pages → Build and deployment → Source* : **GitHub Actions**.
- *Settings → Actions → General → Workflow permissions* : **Read and write permissions**.
- Onglet *Actions* : lancer une première fois **Collecte** puis **Site** (bouton *Run workflow*).

## Nom de domaine
Le nom de domaine se règle dans *Settings → Pages → Custom domain*, avant les enregistrements DNS chez le registraire. Le flux RSS et
`sitemap.xml` prennent la nouvelle adresse à la mise en ligne suivante (workflow **Site**) : il n'y a rien à changer dans le code.
GitHub Pages n'accepte qu'un domaine par site : le second se redirige vers le premier chez le registraire. À la nouvelle adresse, la page
de validation redemande la clé d'accès une fois par appareil.

## Newsletter
Chaque vendredi matin, le workflow **Newsletter** compose la lettre avec les articles mis en ligne du vendredi précédent au jeudi : un article
de tête (le dernier « À la Une » illustré), trois articles avec image, le titre des autres, puis les expositions nouvelles, qui ouvrent
ou qui ferment bientôt. L'objet est « Newsletter Arkeosena - date du jour », suivi des premiers titres dans l'aperçu. Il la dépose **en brouillon** dans Brevo et envoie un test à l'adresse du secret `NEWSLETTER_TEST` (à défaut, l'adresse de contact), qui doit être abonnée. Relisez, corrigez si besoin,
puis validez l'envoi dans la rubrique **Newsletter** de l'administration (ou depuis Brevo, *Marketing → Campagnes*) : rien ne part aux abonnés sans vous. Une semaine sans article, il n'y a pas de lettre.
Relancer le workflow le même jour refait le brouillon, et efface donc vos corrections ; une lettre programmée ou envoyée n'est pas touchée.

Le bouton « Envoyer aux abonnés » demande confirmation, puis pose l'étiquette `envoyer` sur l'issue de la lettre, ouverte par le workflow **Newsletter**.
Le workflow **Envoi de la newsletter** envoie alors la version qui se trouve dans Brevo, corrections comprises, et ferme l'issue. Il n'obéit qu'au
propriétaire du dépôt, et une lettre déjà partie n'est jamais envoyée deux fois.

Mise en route, une seule fois :
1. Dans Brevo, authentifiez le domaine `arkeosena.com` (*Paramètres → Expéditeurs, domaines, IP*) et ajoutez l'expéditeur `contact@arkeosena.com`.
2. Créez une liste nommée exactement **Newsletter Arkeosena**, et inscrivez-y l'adresse qui recevra les tests (secret `NEWSLETTER_TEST`).
3. Dans *Paramètres → Contacts → Consentement au suivi par pixel*, activez l'option et refusez le suivi des contacts sans réponse (recommandation de la CNIL).
4. Créez un formulaire d'inscription relié à cette liste, avec **double confirmation** et captcha (Turnstile de préférence).
5. Créez une clé API et ajoutez-la dans GitHub : *Settings → Secrets and variables → Actions*, sous le nom `BREVO_API_KEY`. Ne l'écrivez jamais dans le dépôt.
6. Dans les paramètres du formulaire, indiquez `https://arkeosena.fr/newsletter-confirmee.html` comme page affichée après la confirmation.
7. Collez le lien direct du formulaire dans `FORMULAIRE`, en tête de `newsletter.py` : l'invitation à s'inscrire apparaît alors sur tout le site.

L'offre gratuite de Brevo envoie 300 e-mails par jour : au-delà de 300 abonnés, il faut relancer l'envoi chaque jour ou passer à une offre payante.
Les adresses des abonnés ne sont jamais dans ce dépôt public. Pour voir la lettre sans rien envoyer :
`python envoi_newsletter.py --apercu lettre.html`.

### Abonnés
La rubrique **Newsletter** de l'administration montre les abonnés, leur date d'inscription et le nombre de désinscriptions. Quatre fois par jour, le
workflow **Abonnés** copie la liste de Brevo dans une issue du dépôt privé `arkeosena-contacts`. La copie précédente est supprimée à chaque changement :
une adresse retirée de Brevo disparaît donc aussi d'ici. On ne modifie pas la liste dans cette rubrique, Brevo fait foi.

Mise en route, une seule fois :
1. Sur GitHub, créez une [clé](https://github.com/settings/personal-access-tokens/new) nommée « Arkeosena abonnés », limitée au dépôt `arkeosena-contacts`, avec la permission *Issues : Read and write*.
2. Ajoutez-la dans *Settings → Secrets and variables → Actions* du dépôt Arkeosena, sous le nom `CONTACTS_TOKEN`.
3. Onglet *Actions* : lancez **Abonnés** une première fois. À l'expiration de la clé, refaites ces étapes.

## Réseaux sociaux
Chaque nouvel article est annoncé sur Bluesky et sur la page Facebook d'Arkeosena par le workflow **Réseaux sociaux**, sans autre action de votre part.
- **Le texte** se relit avec l'article, dans la page de validation : champs « Texte pour Bluesky et Facebook » et « La question encore ouverte ».
  Videz le premier pour ne pas annoncer un article. Une fois l'annonce partie, corriger l'article ne la change pas.
- **L'image** est dessinée par `reseaux.py` : où, quand, frise des périodes, question encore ouverte. Aucune photo n'y est reprise, donc aucun droit à demander.
- **Le rythme** : une annonce toutes les deux heures au plus par réseau, entre 8 h et 21 h. Les autres articles attendent leur tour, cinq jours au plus.
- **Annoncer un article plus ancien** : onglet *Actions*, **Réseaux sociaux**, *Run workflow*, puis collez l'adresse de sa page sur le site.
- **Supprimer un article** du site retire aussi ses annonces. `data/reseaux.json` garde la trace de ce qui est parti.
- **Facebook n'a pas de lien cliquable** : Meta limite, selon les pages, le nombre de publications mensuelles contenant un lien. L'adresse du site est sur l'image ; mettez-la aussi dans les informations de la page.

Chaque réseau démarre dès que ses deux secrets existent dans *Settings → Secrets and variables → Actions*. À la mise en route, les articles des cinq
derniers jours partent aussi, un par un. Pour arrêter un réseau, supprimez un de ses secrets.

Bluesky :
1. Créez un compte, puis indiquez dans sa présentation que les annonces sont automatiques. Le nom du compte peut devenir `arkeosena.fr` (*Paramètres → Compte → Pseudo*).
2. Dans *Paramètres → Confidentialité et sécurité → Mots de passe d'application*, créez-en un pour Arkeosena.
3. Ajoutez les secrets `BLUESKY_IDENTIFIANT` (le nom du compte) et `BLUESKY_MOT_DE_PASSE` (le mot de passe d'application, jamais celui du compte).

Facebook :
1. Créez la page, puis une application sur [developers.facebook.com](https://developers.facebook.com/apps) avec le compte qui administre la page.
2. Obtenez un jeton **de page** de longue durée avec les autorisations `pages_show_list`, `pages_read_engagement` et `pages_manage_posts`.
3. Passez l'application en mode **Live** : en mode développement, ses publications ne sont visibles que de vous.
4. Ajoutez les secrets `FACEBOOK_PAGE_ID` et `FACEBOOK_JETON`. Un changement de mot de passe Facebook peut annuler le jeton : le workflow échoue alors, et GitHub vous prévient.

Pour voir les images et les textes sans rien publier : `python reseaux.py --apercu dossier` (il faut Chrome).

## Mesure d'audience
Le site compte ses visites avec [Plausible](https://plausible.io) (données dans l'Union européenne, sans cookie, donc sans bandeau). Mise en route,
une seule fois : créez un compte Plausible et ajoutez-y le site `arkeosena.fr`, fuseau Europe/Paris. Il n'y a pas de code à coller : le programme
de mesure est déjà dans le site. Tant que ce site n'existe pas dans Plausible, rien n'est compté.
- Les clics vers les sources, musées et expositions apparaissent dans *Goals*, sous « Outbound Link: Click ». Ils comptent dans le volume facturé.
- La page de validation n'est pas mesurée. Pour ne pas compter vos propres visites, cliquez sur « Refuser la mesure d'audience » au bas de la page « À propos ».
- `audience.py` règle la mesure et le texte destiné aux visiteurs, qui doit rester exact. `DOMAINE` vide coupe tout.
- `assets/plausible.js` est une copie du paquet npm `@plausible-analytics/tracker` (version en tête du fichier).

## Recensement des sources en Europe
Le 2 de chaque mois, le workflow **Recensement des sources** cherche des sources archéologiques dans 50 pays d'Europe et complète la rubrique
**Sources**, onglet « À brancher ». Il part des organismes clés de `tools/monde/europe/socle.csv`, ajoute les musées, instituts, sociétés et revues
d'archéologie que connaît Wikidata, et essaie de nouveau les adresses vues il y a plus de 80 jours. Il ne branche rien sur la collecte et ne touche
pas aux fiches que vous avez modifiées ou écartées. Pour ajouter un organisme, ajoutez une ligne à `socle.csv`. Pour le lancer tout de suite, sur
quelques pays ou sur tous : onglet *Actions*, **Recensement des sources**, *Run workflow*.

La France, l'Allemagne, l'Espagne, l'Italie, le Royaume-Uni et l'Irlande ont été recensés à la main : seules leurs adresses sont essayées.

## Fichiers
- `audience.py` : la mesure d'audience et l'information des visiteurs.
- `abonnes.py` : la copie des abonnés de Brevo vers le dépôt privé.
- `newsletter.py` : l'invitation et la page d'inscription. `envoi_newsletter.py` : la composition de la lettre et son dépôt dans Brevo.
- `reseaux.py` : les annonces sur Bluesky et Facebook.
- `sources.yaml` : les sources suivies et leurs réglages.
- `collect.py` : la collecte et la préparation des fiches.
- `traduction.py` : la traduction des fiches à trier.
- `veille.py` et `pages.py` : la lecture des pages sans flux, celles des musées en premier lieu.
- `sources.py` : la liste de toutes les sources, avec vos réglages, et le registre des sources repérées.
- `issues.py` : la validation par issues GitHub.
- `expositions.py` : les fiches d'exposition.
- `agenda.py` : les rendez-vous de l'agenda.
- `musees.py` : la base des musées et ses corrections.
- `tools/recenser.py` : le recensement des sources en Europe.
- `tools/regions.py` : la liste des pays et de leurs régions.
- `build.py` : la génération du site (accueil, France, Europe, Monde, Expositions, Agenda, flux RSS).
- `referencement.py` : les titres, descriptions et données lus par les moteurs de recherche et les réseaux sociaux.
- `apropos.py` : la page « À propos et mentions légales » (éditeur, contact, hébergeur).
- `strates.py` : l'habillage du site (couleurs, police, couches de terre par période). Un article va dans la couche de sa période ; « Non précisée » et « Plusieurs périodes » vont dans « Toutes époques ». La période se corrige dans l'onglet « Publiés » de la page de validation.
- `admin.py` : une page de validation locale, utile pour essayer sans GitHub.

## Essai local (sans réseau)
```
pip install -r requirements.txt
python collect.py --fixtures tests/fixtures --depuis-jours 9999
python admin.py        # puis ouvrir http://127.0.0.1:8000
```
Les fichiers de `tests/fixtures` sont des données d'exemple : leurs liens ne mènent pas à de vrais articles.

Pour voir le site construit : `python -m http.server -d public`, puis ouvrir http://127.0.0.1:8000.

## Référencement
Chaque page a un titre, une description, une adresse de référence, un aperçu de partage et des données structurées (article, exposition,
nom du site). Les titres et descriptions des rubriques se modifient dans `referencement.py`. Pour un article, ce sont le titre et le chapô
de sa fiche. `robots.txt` et `sitemap.xml` sont refaits à chaque mise en ligne ; les dates viennent de `data/decisions.json`.
Sans photo, une page partagée montre `assets/partage.png`. Le flux RSS mène aux articles d'Arkeosena, qui renvoient à la source.

## Points ouverts
- L'Inrap et le musée de la Romanité refusent les robots (erreur 403) : demander l'autorisation de lire leur flux RSS. En attendant, leurs nouvelles viennent de leur page Facebook, si elle est dans le flux RSS.app.
- Ajouter la page d'actualités de chaque DRAC.
- Compléter les sources : universités, UMR, écoles françaises à l'étranger, DRASSM.

## Photos

Les photos des sources sont protégées par le droit d'auteur : Arkeosena ne les publie pas, sauf si
la source l'autorise. Dans ce cas, ajoutez à la source dans `sources.yaml` la ligne
`images_autorisees: "© Nom de l'auteur ou de l'organisme"` : ce crédit s'affiche sous la photo.

Sinon, à la rédaction, Arkeosena cherche sur Wikimedia Commons des photos du site archéologique
sous licence libre (Creative Commons BY ou BY-SA, CC0, domaine public). Dans l'onglet « À relire »
de la page de validation, vous choisissez l'une d'elles, en cherchez d'autres, ou n'en mettez
aucune. Vous pouvez aussi ajouter une image depuis votre ordinateur, avec son crédit : elle est réduite
à 1 400 pixels au plus et enregistrée dans `data/images`. L'auteur et la licence s'affichent sous la photo, comme ces licences l'exigent.

### Recadrer une image

Dans la fiche d'un article ou d'une exposition, sous l'image choisie, **Recadrer l'image** ouvre un outil où l'on déplace
et redimensionne le cadre. La page montre tout le cadre. La vignette d'un article en montre le centre, au format paysage ;
**Recadrer la vignette** lui donne son propre cadre, sans toucher à la grande image. L'image d'origine n'est pas modifiée : le recadrage peut être changé
ou retiré à tout moment, y compris sur une fiche déjà en ligne. Pour une photo de Wikimedia Commons, le crédit
indique « image recadrée », comme la licence le demande.

## Ajouter un article à la main

Dans la page de validation, le bouton **+ Ajouter un article** crée une fiche pour un sujet que la collecte n'a pas
trouvé, par exemple une vidéo officielle. Indiquez l'organisme, la page officielle ou la vidéo, et ce que dit la source :
la rédaction s'appuie sur ce texte et sur la page officielle, car elle ne regarde pas les vidéos. La fiche suit ensuite
le chemin habituel (« À trier », « À relire », « Publiés »). Les vidéos sont citées en lien au bas de l'article.

## Ajouter des sources à un article à relire

Dans l'onglet « À relire », le cadre **Sources supplémentaires** accepte des liens et des textes copiés-collés. **Réécrire
l'article avec ces sources** lance une nouvelle rédaction, qui part de la version affichée, corrections comprises, et garde
la photo choisie. Si une page ne peut pas être lue, la fiche le signale : collez alors son texte. Les PDF, les vidéos et
les pages Facebook ne sont pas lus. Les sources utilisées sont citées au bas de l'article, sauf un texte collé sans nom ni lien.

## Mettre un article « À la Une »

Dans les onglets « À relire » et « Publiés », cochez **Tag « À la Une »**, puis publiez ou enregistrez. L'article passe en
tête de l'accueil et de sa rubrique pendant 15 jours, le dernier tagué en premier. Trois articles au plus sont en tête : au
quatrième, le plus anciennement tagué reprend sa place par date. Un article qui n'est plus en tête garde son tag, visible sur
le site, tant que vous ne le décochez pas ; la case **Remettre en tête** le relance pour 15 jours. Si vous retirez un article
de la tête, le tagué précédent y revient s'il a encore des jours devant lui. Le site est reconstruit chaque nuit pour
appliquer la limite de 15 jours. Le flux RSS reste chronologique.

## Ajouter une exposition

Dans la page de validation, la rubrique **Expositions** a trois onglets : « À compléter », « Publiées » (en cours et à venir)
et « Archives ». **+ Ajouter une exposition** ouvre une fiche vide. Collez le communiqué de
presse (ou indiquez la page officielle) puis cliquez sur **Préremplir d'après la source** : Arkeosena remplit les champs
vides et propose un résumé de cinq lignes, à relire avant de publier. Vous pouvez aussi tout saisir à la main.
L'exposition en cours d'ajout est gardée dans le navigateur jusqu'à son envoi, même après une erreur ou un rechargement de la page.
Une illustration peut être ajoutée avec son crédit : elle s'affiche en vignette dans la liste et en grand sur la page de l'exposition.
Dès sa publication, l'exposition est aussi annoncée parmi les actualités (accueil, rubrique du pays et flux RSS), avec un lien vers
sa page. L'annonce suit les corrections de la fiche et disparaît à la fin de l'exposition.
Elle est classée à la date de début de l'exposition ; avant l'ouverture, elle reste à sa date de publication.
Le lendemain de sa date de fin, une exposition publiée passe d'elle-même de « Publiées » à « Archives ». Repousser la date de fin
l'en ressort. Sans date de fin, elle reste dans « Publiées ».
Sur le site, l'onglet « Expositions » montre celles en cours, puis celles à venir ; une exposition terminée quitte
l'onglet la nuit suivante. Sa page reste en ligne à la même adresse, sans les informations de visite, et rejoint la page
« Archives des expositions », accessible en bas de l'onglet. Toutes les pages sont listées pour les moteurs de recherche
dans `sitemap.xml`. Les fiches publiées sont dans `data/expositions.json`.

## Mettre un rendez-vous à l'agenda

Une annonce qui ne mérite pas un article (rencontre, conférence, colloque, portes ouvertes) peut rejoindre l'agenda du site.
Dans « À trier » ou « À relire », le bouton **Agenda** envoie la fiche dans la rubrique **Agenda** de l'administration, où Arkeosena
la complète d'après la source : date, horaires, lieu, tarif et courte description. Relisez-la, surtout la date, puis publiez. Si la source se
contredit, la fiche le signale. **Remettre dans « Articles »** annule ce choix, et **+ Ajouter un rendez-vous** en crée un à la main.
Sur le site, l'onglet « Agenda » liste les rendez-vous par mois, chacun avec un lien vers sa source ; les trois prochains sont aussi
annoncés au bas de l'accueil et de la rubrique du pays. Un rendez-vous passé quitte le site la nuit suivante et rejoint l'onglet
« Passés » de l'administration. Les rendez-vous publiés sont dans `data/agenda.json`. Ils n'entrent ni dans le flux RSS, ni dans la newsletter.

## Administration du site

La page `validation.html` (`admin/validation.html` dans le dépôt) est l'outil d'administration du site. Elle est organisée en
rubriques : **Articles** (la validation : « À trier », « À relire », « Publiés »), **Expositions**, **Agenda**, **Musées** et **Sources**. Pour ajouter
une rubrique, complétez la liste `RUBRIQUES` de la page. L'adresse et la clé d'accès sont celles de la page de validation.

### Musées

La rubrique liste les musées et sites archéologiques qui serviront à collecter actualités, expositions et horaires. Elle
accueille aussi les musées d'autres pays : chaque fiche porte un **pays** et une **région ou province**, choisis dans des listes. Elle
permet de chercher, filtrer, corriger, ajouter ou retirer un musée, et de confirmer les comptes Facebook, Instagram et YouTube.
Dans la liste, un « V » sur fond vert signale une fiche validée, un « x » sur fond orange une fiche qui reste à valider ; les filtres
« À valider » et « Validés » les isolent. **Valider la fiche** enregistre vos corrections et pose le tag « Validé » ; **Enregistrer sans
valider** garde la fiche à valider. Une fiche validée se corrige sans perdre son tag ; **Remettre à valider** le retire.
Le cadre **Photo** enregistre une photo du musée, depuis l'ordinateur ou le téléphone, avec son crédit obligatoire. Elle est réduite à
1 400 pixels au plus et rangée dans `data/images` ; une photo remplacée ou retirée en est effacée.
Cette base n'est pas affichée sur le site public, mais ses photos, comme tout le dépôt, sont accessibles à qui en connaît l'adresse. Le relevé est dans `data/musees.json` et peut être remplacé en entier par un relevé plus
récent ; vos modifications sont à part, dans `data/musees_corrections.json`, et l'emportent toujours. `musees.charger()`
rend la base corrigée. Un nouveau relevé doit indiquer le `pays` et la `region` de chaque musée.

Les pays et leurs régions sont dans `data/regions.json`, tirés de deux bases mondiales en libre accès qui suivent la norme
ISO 3166-2 : [Unicode CLDR](https://cldr.unicode.org) (licence Unicode) et [Wikidata](https://www.wikidata.org) (CC0).
`python tools/regions.py` refait ce fichier ; n'y corrigez rien à la main, mais dans les exceptions du programme.

Le cadre **Contacts** d'une fiche garde autant de contacts que nécessaire : email et service, et si besoin prénom, nom et fonction.
Ce sont des données personnelles : elles ne sont jamais écrites dans ce dépôt, qui est public, mais dans les issues du dépôt privé
`arkeosena-contacts`, une par musée. La clé d'accès de la page doit donc aussi ouvrir ce dépôt, avec la même permission Issues.
Un contact retiré reste dans l'historique de l'issue ; si une personne demande l'effacement de ses données, supprimez l'issue sur GitHub,
puis ressaisissez les autres contacts.

### Sources

La rubrique réunit tout ce que la collecte suit : `sources.yaml`, les pages Facebook, les pages des musées et celles que vous
ajoutez. Chaque source se suspend ou s'active d'un bouton, et montre le résultat de sa dernière lecture ; le filtre « Actives,
lecture en échec » liste celles à vérifier. « Ne plus suivre cette source », au rejet d'un article, la suspend aussi.
Vos choix sont dans `data/regles.json`, vos ajouts dans `data/sources_ajoutees.json`. `data/sources.json` est réécrit par la
collecte : ne le corrigez pas à la main. L'adresse d'une page de musée se corrige dans la fiche du musée.

La rubrique a trois onglets :
- **Suivies** : ce que lit la collecte ;
- **À brancher** : les sources repérées que rien ne suit encore, avec pays, famille, priorité, remarque et résultat de l'essai de lecture ;
- **Écartées** : celles que vous ne voulez plus voir proposées.

**Suivre cette source** la fait passer dans « Suivies », et la collecte la lit dès son prochain passage. Une source retirée de « Suivies »
revient dans « À brancher » si elle est au registre. Ce registre est `data/sources_reperees.json` : il remplace les tableaux Excel dressés
pays par pays. Une source y est reconnue comme déjà suivie à son adresse, à celle de son site ou de son flux.
Pour y verser un nouveau tableau (.xlsx ou .csv), sans doublon et sans toucher à vos corrections :
`python tools/importer_sources.py tableau.xlsx --pays Portugal --releve "Liste Portugal"`. Ne tenez plus de liste à part.
Avec `--teste-le 2026-12-31`, les essais d'accès du tableau remplacent ceux du registre s'ils sont au moins aussi récents.

Les ministères de la Culture européens (ou l'organisme équivalent) sont parmi les sources « Ajoutées par vous ». Leurs titres sont triés
dans leur langue : `RE_ARCHEO`, dans `veille.py`, contient les mots de l'archéologie, et `pages.py` les noms de mois. Les fiches retenues
sont ensuite traduites en français. Ceux dont le site refuse les robots, ne répond pas ou s'affiche par un programme sont suspendus.

Le **canal réel** d'une source dit où l'organisme publie vraiment ses nouvelles : son site, Facebook ou Instagram. Il se choisit dans la fiche
et sert de filtre dans la liste. Il ne change rien à la collecte : une page Facebook se suit par RSS.app (voir « Pages Facebook »).

Les 26 cantons suisses y sont, d'après la liste officielle de l'Office fédéral de la culture. Quand le service archéologique n'a pas de page de
nouvelles lisible, la collecte lit les communiqués du canton. Ceux dont le site ne peut pas être lu sont suspendus, avec la raison dans leur fiche.

### Pages des musées

Une fois par jour, la collecte lit les pages Actualités, Expositions et Agenda de la base des musées :
- les actualités qui parlent d'archéologie rejoignent « À trier ». Visites, ateliers, conférences et horaires sont écartés ;
- les expositions en cours ou à venir arrivent dans la rubrique Expositions, avec leur titre, leur lieu et leurs dates quand la
  page les donne. Il reste à les préremplir, les relire et les publier, ou à les abandonner : une exposition abandonnée ne revient pas ;
- pour un musée généraliste ou le site d'une commune, seules sont gardées celles qui touchent à l'archéologie.

À la première lecture d'une page, ce qui n'a pas de date est ignoré. Une collecte propose au plus 40 expositions et 20 articles
de musées, le reste attend la suivante. Les sites qui refusent les robots ne sont pas lus. Certaines pages s'affichent par un programme que la collecte n'exécute pas : elles
sont signalées « aucun contenu reconnu ». `tools/essai_pages.csv` donne, pour le dernier essai, la raison de chaque choix.

## Valider depuis un téléphone

La page de validation s'adapte au téléphone : la liste, puis la fiche en plein écran, avec les boutons de décision toujours
visibles. Les photos se prennent avec l'appareil ou se choisissent dans la galerie. Pour l'utiliser comme une app, ajoutez-la
à l'écran d'accueil (iPhone : *Partager → Sur l'écran d'accueil* ; Android : *⋮ → Ajouter à l'écran d'accueil*), puis
connectez-vous depuis l'icône : sur iPhone, la clé saisie dans Safari n'est pas reprise par l'app.

## Pages Facebook

Facebook ne fournit pas de flux RSS et interdit la lecture automatique de ses pages. Arkeosena lit donc
un flux groupé créé avec RSS.app. Pour ajouter une page, ajoutez-la à ce flux sur RSS.app, puis à la liste
`pages` de la source `facebook` dans `sources.yaml`. Une page absente de cette liste est ignorée.
Pour une page étrangère, ajoutez `zone: Europe` : ses publications sont alors triées dans leur langue.
Les publications sans texte et les annonces (expositions, conférences, recrutements) sont écartées, et
les photos ne sont pas reprises. La rédaction s'appuie sur le texte du flux et sur la page du site de
l'organisme quand la publication en donne l'adresse complète.
