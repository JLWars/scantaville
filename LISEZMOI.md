# Scan ta ville : application locale

Carte de prospection gratuite. Tu choisis une zone sur la carte, puis l'application liste :

- **les entreprises sans site** : aucun site, seulement un réseau social ou un annuaire, domaine mort ou site hors service ;
- **ou les sites au SEO faible** : chaque site de la zone est réellement audité (audit SEO & GEO), et l'application garde ceux dont la note SEO ne dépasse pas le seuil choisi.

Tout tourne sur ton PC. Aucun compte, aucune clé, aucun abonnement.

## Installation sur Mac (une seule fois)

1. Installe **Python 3.10 ou plus récent** pour macOS depuis https://www.python.org/downloads/ (double-clic sur le `.pkg`). Le Python fourni par Apple est trop ancien.
2. Dézippe `ScanTaVille-app.zip`, puis range le dossier `ScanTaVille` dans `Documents`.
3. **Première ouverture** : clic droit (ou Ctrl + clic) sur **`Demarrer Scan ta ville.command`**, puis **Ouvrir**, puis **Ouvrir** dans l'alerte. Le premier lancement installe les modules et le navigateur d'analyse : environ 5 minutes et 300 Mo.
4. Ensuite, un simple double-clic suffit.

## Icône dans le Dock, avec mise à jour automatique (Mac)

Double-clic sur **`Installer dans le Dock.command`** (une seule fois). Il crée l'application **Scan ta ville** dans le dossier Applications de ton dossier personnel et ajoute son icône au Dock.

Ensuite, un clic sur l'icône du Dock :

- vérifie s'il existe une nouvelle version et l'installe toute seule (sans Internet, la version actuelle démarre) ;
- démarre l'application en arrière-plan, **sans fenêtre de Terminal**, puis ouvre le navigateur ;
- si l'application tourne déjà, installe la mise à jour éventuelle (sauf pendant un scan) puis rouvre simplement la page.

Pour arrêter : bouton « Arrêter » dans l'application. Au premier clic, si macOS demande l'accès au dossier Documents, clique sur « Autoriser ». Les journaux de démarrage sont dans `~/ScanTaVille/journal.txt` et `~/ScanTaVille/lancement.txt`. Si tu déplaces le dossier ScanTaVille, relance `Installer dans le Dock.command` depuis son nouvel emplacement.

**Si macOS refuse d'ouvrir le fichier** (« développeur non identifié ») : ouvre **Réglages Système > Confidentialité et sécurité**, descends jusqu'au message sur « Demarrer Scan ta ville.command », clique sur **Ouvrir quand même**, puis relance.

**Si le Mac dit que le fichier n'a pas les droits d'exécution**, ou si rien ne marche, utilise le Terminal (Applications > Utilitaires > Terminal). Colle cette ligne, puis appuie sur Entrée :

```
cd ~/Documents/ScanTaVille && bash "Demarrer Scan ta ville.command"
```

Pour redonner le droit d'exécution au fichier une fois pour toutes :

```
chmod +x ~/Documents/ScanTaVille/"Demarrer Scan ta ville.command"
```

## Installation sur Windows

Installe Python depuis python.org, puis clic droit sur `Demarrer Scan ta ville.cmd` et **Ouvrir**. Le lanceur cherche Python même si l'option PATH n'a pas été cochée.

## Utilisation

- **Démarrer** : clic sur l'icône Scan ta ville du Dock (Mac, voir plus haut), double-clic sur `Demarrer Scan ta ville.command` (Mac) ou `.cmd` (Windows). Le navigateur s'ouvre sur http://127.0.0.1:8765. L'application n'est accessible que depuis ton PC.
- **Arrêter** : bouton « Arrêter » en haut à gauche de l'application, ou fermer la fenêtre du Terminal.
- **Scanner** : tape une ville ou une adresse, ou clique sur la carte. Règle le rayon, coche les activités, choisis « Entreprises sans site » ou « Sites au SEO faible », puis « Lancer le scan ».
- **Filtres** : dans la liste des résultats, le bloc « Filtres » trie sans relancer le scan : activité, présence en ligne (Facebook ou Instagram, Foursquare, Bing Maps, Uberall, d'après Overture), fiabilité de la fiche, ancienneté de l'entreprise, téléphone connu, inscription dans Sirene, situation du site ou note SEO maximale. L'export CSV reprend exactement la liste affichée. Les étoiles et avis Google ne sont pas disponibles : aucune source gratuite et autorisée ne les fournit.
- **Résultats** : ils apparaissent sur la carte et dans la liste au fil du scan. Clique sur une entreprise pour ouvrir sa fiche : situation du site, audit SEO & GEO, et tes boutons de vérification. « Exporter (CSV) » ouvre la liste dans Excel.
- **Scans précédents** : tout est enregistré. Le menu « Scans précédents » rouvre un ancien scan sans le relancer.
- **Fermer puis rouvrir** : l'application reprend là où tu l'avais laissée. Elle rouvre le dernier scan, la même position et le même zoom de carte, et les mêmes réglages. Tes vérifications, audits et scans sont dans la base et ne se perdent pas. Un scan coupé en cours de route est marqué « interrompu » et garde ses résultats partiels.
- **Relancer** : double-clic sur `Demarrer Scan ta ville.command`, ou dans le Terminal `cd ~/Documents/ScanTaVille && bash "Demarrer Scan ta ville.command"`. L'installation ne se refait pas.
- **Arrêter proprement** : bouton « Arrêter », ou Ctrl + C dans la fenêtre du Terminal. Fermer seulement l'onglet du navigateur n'arrête pas un scan en cours.

## Mettre à jour l'application

Quand une nouvelle version existe, un bouton **Mettre à jour** apparaît en haut, à côté d'« Arrêter ». Clique dessus, puis sur **Confirmer**. L'application télécharge la nouvelle version, redémarre toute seule et recharge la page. Tu n'as plus besoin de supprimer ni de redézipper quoi que ce soit.

- Tes scans, vérifications, audits et réglages sont gardés. Ils sont dans `~/ScanTaVille`, à part du programme.
- La mise à jour attend la fin d'un scan en cours.
- La version précédente est gardée en secours dans le dossier caché `.ancienne-version`.
- Le code vient du dépôt public GitHub `JLWars/scantaville`. Il ne contient aucune donnée ni aucune clé.

## Durées indicatives

- Scan « sans site » sur 500 m en centre-ville : 1 à 3 minutes. 24 entreprises sont vérifiées en même temps, une seule requête à la fois par site. La recherche de sites non déclarés allonge la durée ; on peut la décocher.
- Scan « SEO faible » : environ 25 secondes par site audité (3 sites explorés en même temps), environ 1 minute par site si Lighthouse est installé, car la vitesse est mesurée un site à la fois pour rester juste. Le nombre de sites audités par scan est plafonné, 25 par défaut. Les audits de moins de 30 jours sont réutilisés.

## Où sont mes données ?

Dans le dossier `ScanTaVille` de ton dossier personnel (`~/ScanTaVille` sur Mac) : la base `scantaville.db` et les collectes d'audit. Les 50 fiches de la phase 0, avec tes vérifications et leurs audits, sont reprises au premier lancement.

## Options facultatives

- **Vitesse mobile (Lighthouse)** : installe Node.js (https://nodejs.org), puis tape `sudo npm install -g lighthouse` dans le Terminal. Sans Lighthouse, les critères de vitesse sont marqués « non évalué » et la couverture de l'audit baisse d'environ 10 points.
- **Autorité (liens entrants)** : place le fichier `cc_ranks.tsv` (graphe Common Crawl filtré) dans ce même dossier `~/ScanTaVille`. Sans lui, l'autorité est « non évaluée ». La procédure est dans `audit/LISEZMOI.md` du projet.

## Scan à partir de Google Maps (recommandé)

Case « Partir de Google Maps » cochée, l'appli cherche les commerces de la zone sur Google Maps. Elle ne garde que ceux qui sont ouverts et qui atteignent la note minimale et le nombre d'avis choisis (4 étoiles et 20 avis par défaut). Elle vérifie ensuite leur site : absent, réseau social seul, domaine mort, ou SEO faible selon le mode. Chaque commerce est rattaché à sa fiche Sirene quand c'est possible : SIRET, raison sociale, mention « Ne pas démarcher ».

- Coût : environ 15 à 40 recherches Google par scan, sur 1 000 gratuites par mois. L'appli s'arrête à 900. Au-delà, Google facture 35 $ les 1 000 recherches, mais l'appli ne dépasse pas sans que tu montes le plafond.
- Ce qui est enregistré : l'identifiant Google du lieu, les données Sirene, la situation du site, les audits et tes vérifications. Les noms, notes, avis, adresses et téléphones Google ne sont pas enregistrés, car les conditions de Google l'interdisent. Après une relance, le bouton « Recharger les noms et notes Google » les redemande, à raison d'un appel par commerce.
- L'export CSV contient les données Sirene et un lien vers chaque fiche Google Maps. Il ne contient pas les notes Google.
- Case décochée : ancien scan sur les sources ouvertes (Overture et Sirene), sans clé Google.

## Notes Google (étoiles), gratuites avec plafond

L'appli peut demander à Google la note et le nombre d'avis des entreprises affichées. Google offre 1 000 demandes par mois. L'appli s'arrête d'elle-même à 900 recherches et 900 fiches par mois. La limite par jour ci-dessous bloque en plus côté Google. Tu restes donc à 0 €.

1. Va sur https://console.cloud.google.com et connecte-toi avec ton compte Google. Crée un projet nommé « Scan ta ville ».
2. Menu **Facturation** : associe un compte de facturation. Google demande une carte, mais tu ne seras pas débité tant que tu restes sous la limite gratuite.
3. Menu **API et services > Bibliothèque** : cherche « Places API (New) », puis clique sur **Activer**.
4. Menu **API et services > Identifiants** : **Créer des identifiants > Clé API**. Ouvre ensuite la clé, puis dans « Restrictions relatives aux API » choisis seulement « Places API (New) » et enregistre.
5. Limite de sécurité : **API et services > Places API (New) > Quotas et limites du système**. Mets à **30 par jour** les lignes « par jour » de Text Search et de Place Details. Ça fait au plus 930 par mois, sous les 1 000 gratuits.
6. Facultatif : **Facturation > Budgets et alertes**, crée un budget de 1 € pour être prévenu par e-mail. Une alerte ne bloque rien, c'est la limite de l'étape 5 qui bloque.
7. Dans l'appli : ouvre un scan, puis **Filtres > Notes Google automatiques**. Colle la clé et clique sur « Demander la note… ». Ensuite, filtre avec « Note Google » et « Nombre d'avis Google ».

Règle de Google : les notes ne peuvent pas être enregistrées. L'appli les garde tant qu'elle est ouverte. Après une relance, il faut les redemander, ce qui compte dans le quota. Seul l'identifiant Google du lieu est gardé. Il permet de redemander ensuite la note plus vite. Les notes ne sont pas dans l'export CSV. La note relevée à la main dans la fiche est gardée et exportée.

Une note n'est rattachée à une entreprise que si la fiche Google est à moins de 150 m et porte un nom proche. Sinon l'appli l'indique, et tu peux relever la note à la main avec « Ouvrir sur Google Maps ».

## Sources et règles

- **Lieux** : Overture Maps Places, la dernière publication mensuelle lue à distance zone par zone (licence CDLA Permissive 2.0).
- **Établissements** : Insee Sirene, via l'API Recherche d'entreprises de l'État (gratuite, environ 7 requêtes par seconde).
- **Fond de carte** : OpenStreetMap. **Recherche d'adresse** : Base Adresse Nationale.
- **RGPD** : les entreprises opposées à la prospection commerciale dans Sirene sont marquées « Ne pas démarcher ». Elles sont masquées des listes et exclues des exports par défaut. Les noms des dirigeants ne sont pas enregistrés.
- Une entreprise n'est comptée « avec site » que si le site répond et lui appartient. Un domaine probable n'est retenu que si la page montre son SIREN, son téléphone, ou son nom avec sa localité.
