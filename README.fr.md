<p align="center">
  <img src="images/dushu-logo.svg" alt="牍枢 Logo" width="120" height="120">
</p>

# Dushu (牍枢)

[简体中文](README.md) | [繁體中文](README.zh-TW.md) | [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Español](README.es.md) | Français | [Deutsch](README.de.md) | [Português](README.pt-BR.md) | [Русский](README.ru.md)

> **Des connaissances fondées. Une collaboration encadrée.**

Dushu est un **agent de base de connaissances personnel** centré sur la souveraineté des données personnelles, avec un support de la collaboration multi-utilisateurs.

Il réunit une **base de connaissances privée, des questions-réponses avec citations, la continuité des projets, des permissions de collaboration appliquées par jeu de données, la délégation et la revue de tâches traçables, la gouvernance de la mémoire**, ainsi que des sauvegardes/mises à niveau/restaurations cohérentes, dans une application de bureau prête à l'emploi pour Windows, macOS et Linux. Les données personnelles et les limites de collaboration restent toujours sous le contrôle du propriétaire de l'espace.

## Positionnement

Dushu est un agent de base de connaissances destiné aux particuliers qui prend aussi en charge la collaboration entre plusieurs personnes. Le propriétaire contrôle la base de connaissances, les projets et les données, et peut inviter des assistants de collaboration de longue durée, des aides temporaires et des assistants IA à rechercher des documents, prendre des tâches, soumettre des résultats et terminer les revues dans des limites explicitement autorisées.

Les documents des utilisateurs sont souvent dispersés entre notes, fichiers bureautiques et conversations : introuvables, le contexte du projet ne se reprend pas, on aimerait de l'aide sans ouvrir tous ses documents, et les tâches déléguées ne disent pas clairement où en est le travail ni si le résultat a été accepté.

Dushu répond à quatre problèmes à la fois :

- **Documents retrouvables** — la base de connaissances locale fournit des réponses citées, chaque réponse renvoie au texte original et l'absence de preuve suffisante entraîne un refus explicite.
- **Contexte reprenable** — une nouvelle session peut reprendre les objectifs, décisions confirmées, points ouverts et progrès récents.
- **Collaboration autorisable** — le propriétaire accorde l'accès par projet ou par document ; les permissions sont appliquées à la fois par le serveur et par Cognee ACL et sont révocables à tout moment.
- **Tâches traçables** — une phrase comme « demande à l'assistant XXX de vérifier cet article » crée une tâche persistante suivie jusqu'à la soumission, la revue et l'adoption.

« Personnel » signifie que l'espace et les données sont contrôlés par le propriétaire, pas qu'un seul compte de connexion est permis. Cognee gère la modélisation des connaissances, les index graphe et vectoriels, la recherche et la mémoire à long terme ; Dushu apporte l'expérience bureau, l'authentification, l'autorisation par jeu de données, l'état des tâches, la remise des messages, les notifications, le routage des modèles, la vérification des citations et l'audit.

## Utilisateurs cibles

| Utilisateur | Besoin typique | Ce que propose Dushu |
|---|---|---|
| Propriétaire de l'espace personnel | Gérer au même endroit documents privés, projets, permissions des assistants et résultats | Espace privé, partage de projets, centre de mémoire, revue des tâches, sauvegarde et restauration |
| Assistant de collaboration durable | Chercher des documents, prendre des tâches et soumettre des résultats dans les projets assignés | Compte indépendant, projets partagés, boîte de réception, traitement et soumission des tâches |
| Aide temporaire | Ne traiter qu'un article ou un ensemble de documents attribué | Instantané dédié à la tâche, autorisation minimale, révocation automatique en fin de tâche |
| Assistant IA | Effectuer des vérifications, synthèses et tâches similaires dans un contexte restreint | Identité de service restreinte, file persistante, contraintes de preuve, résultats toujours envoyés en revue |

La collaboration vise des espaces personnels de 2 à 10 membres. La collaboration sur le réseau local est désactivée par défaut ; ce n'est qu'après activation explicite par le propriétaire que des appareils appairés peuvent s'y connecter via HTTPS, sans jamais exposer les services sur Internet.

## Exigences de partage

- **Privé par défaut, partage explicite** : les documents importés ne sont visibles que du propriétaire par défaut ; tout partage doit être initié par le propriétaire après confirmation du périmètre.
- **Autorisation par jeu de données, les rôles ne sont que des modèles** : le partage se fait par jeu de données avec des droits distincts read, write, delete et share. Avant de partager, l'interface doit montrer explicitement « quels projets le voient, s'il peut être mis à jour, supprimé ou repartagé », et non un simple nom de rôle abstrait.
- **Périmètre minimal nécessaire** : ne partager que les documents utiles à la tâche. La délégation d'un article utilise un jeu de données d'entrée de tâche indépendant comme frontière de sécurité ; l'aide ne peut rechercher que les documents explicitement joints et ne voit pas le reste du contenu privé.
- **Encadré par la classification des données** : les documents L1 peuvent utiliser des modèles cloud après autorisation ; les L2 restent traités localement par défaut et leur usage cloud exige une autorisation à chaque fois avec preuve minimisée ; les L3 ne quittent jamais la machine locale et n'entrent pas dans le périmètre de recherche partagé.
- **Partage d'identifiants interdit** : mots de passe, clés privées, jetons d'accès et codes de récupération sont rejetés avant l'import et ne peuvent jamais entrer dans un jeu partagé.
- **Repartage et suppression désactivés par défaut** : les collaborateurs, soumetteurs et membres en lecture seule ne peuvent ni supprimer ni repartager par défaut ; la gestion des membres, les changements de permissions et les réglages de sécurité sont réservés au propriétaire.
- **Révocable à tout moment** : la révocation met aussitôt à jour les ACL, incrémente la version de permissions, vide les caches de recherche et invalide les anciennes sessions ; la requête suivante est donc refusée. Les autorisations ponctuelles sont révoquées automatiquement à la clôture ou à l'expiration d'une tâche.
- **Le partage ne modifie pas les originaux** : les modifications collaboratives créent de nouvelles versions en conservant l'ID source stable et le hachage du contenu ; les soumissions fondées sur un hachage de base obsolète sont refusées afin de ne jamais écraser silencieusement le contenu d'autrui.

## Fonctionnalités

- **Base de connaissances personnelle fiable** : import TXT, Markdown, PDF, DOCX et notes manuelles ; recherche hybride exacte, sémantique, relationnelle, multi-sauts et temporelle ; les affirmations factuelles sont reliées aux documents et aux passages originaux ; en l'absence de preuve suffisante, la réponse est « aucune base fiable trouvée » plutôt qu'une invention.
- **Continuité des projets** : chaque projet et chaque session a un périmètre documentaire explicite ; une nouvelle session reprend le travail précédent en un clic et renvoie l'objectif actuel, les décisions confirmées, les points ouverts, les progrès récents et les prochaines étapes suggérées ; les faits contradictoires sont affichés comme actuels, historiques ou contestés sans écrasement silencieux.
- **Collaboration multi-membres contrôlée** : chaque membre possède un compte indépendant ; les rôles ne sont que des modèles et l'accès effectif est appliqué par l'ID de jeu de données à la fois sur le serveur et dans Cognee ACL ; la révocation s'applique dès la requête suivante et invalide anciennes sessions et appareils appairés ; la délégation d'un article utilise un jeu de données d'entrée dédié comme frontière de sécurité.
- **Délégation et revue de tâches traçables** : identifie le responsable, le type de tâche, le périmètre documentaire et l'échéance à partir du langage naturel, en posant d'abord une question en cas d'ambiguïté ; la fiche de confirmation montre explicitement le périmètre d'autorisation et ses conséquences ; tâches, messages et notifications sont persistants et idempotents ; soumettre n'est pas terminer — le propriétaire doit revoir chaque élément avant clôture, et les tâches refusées/annulées/terminées ne sont jamais rouvertes silencieusement.
- **Vérification d'articles** : par défaut, vérifie uniquement la logique interne, la cohérence des données et la cohérence avec les citations existantes ; chaque élément du rapport indique la position originale, l'extrait, la catégorie, la gravité, l'explication, la suggestion et la preuve ; l'original n'est pas modifié par défaut et les éléments adoptés créent une nouvelle version du document avec un enregistrement de revue.
- **Gouvernance de la mémoire** : modes de session temporaire, standard et apprentissage ; aperçu avant tout enregistrement explicite en mémoire ; la correction de mémoire privilégie la modification du document source de fait puis la reconstruction de la mémoire dérivée ; export de paquets mémoire chiffrés et reçus de suppression par étapes distinguant suppression logique, nettoyage de cache, suppression d'originaux, nettoyage d'historique, compactage physique et rotation des sauvegardes.
- **Confidentialité et classification des données** : les documents L1 peuvent utiliser des modèles cloud après autorisation ; les L2 restent locaux par défaut, avec autorisation à chaque usage cloud et preuve minimisée ; les L3 ne quittent jamais la machine ; mots de passe, clés privées, jetons et codes de récupération sont rejetés avant import ; le contenu récupéré est toujours traité comme une donnée non fiable et aucune action externe n'est exécutée sans confirmation humaine.
- **Journaux sans contenu par défaut** : les journaux n'enregistrent que l'état, la durée, la catégorie d'erreur et les métadonnées de routage — jamais les requêtes, réponses, documents, contenus de tâches ou sorties de modèles.
- **Originaux immuables et récupérables** : chaque modification crée une nouvelle version en conservant l'ID source stable et le hachage du contenu ; les soumissions sur hachage de base obsolète sont refusées ; les sauvegardes chiffrées couvrent originaux, métadonnées, index et registre de suppression ; le registre de suppression est rejoué avant restauration afin que le contenu supprimé ne revienne pas ; les paquets de mise à jour sont vérifiés par signature et, en cas d'échec, programme et stockage sont restaurés comme une seule unité.
- **Expérience bureau multiplateforme** : Windows, macOS et Linux ; le service central local est le seul écrivain et l'interface n'y accède que par l'API de boucle locale ; la désinstallation conserve les données utilisateur par défaut.

## Aperçu de l'interface

L'interface repose sur Raft Design System. Les captures se trouvent dans `prototype/shots/` (1440×900).

| Conversation et confirmation de tâche | Centre des tâches et revue |
|---|---|
| ![Conversation](prototype/shots/chat-1440.png) | ![Tâches](prototype/shots/tasks-detail-1440.png) |

| Projets et documents | Mémoire et confidentialité |
|---|---|
| ![Projets](prototype/shots/projects-doc-1440.png) | ![Confidentialité](prototype/shots/privacy-1440.png) |

## Arborescence du dépôt

```text
.
├─ core/          Service central local : API, authentification, ACL, tâches, messages, orchestration de recherche, sauvegarde/restauration, migrations
├─ prototype/     UI bureau : React 19 + Vite + TypeScript + Tailwind v4 + Raft UI, tests et captures d'écran
├─ src-tauri/     Coque bureau Tauri 2 : fenêtre sans cadre, supervision du sidecar, installateurs et crate lifecycle
├─ scripts/       Installation en ligne, empaquetage du runtime, vérification installation/mise à niveau, couverture et vérification
├─ docs/          PRD, manuel utilisateur, conception UI, carte des modules, jalons, registre d'erreurs et traçabilité
├─ plans/         Plan de mise en œuvre pas à pas et exigences de vérification
├─ tests/         Fixtures anonymisées et données d'évaluation hors ligne
├─ 项目索引.md    Index du dépôt : documents, responsabilités des dossiers, référence rapide du code
├─ 项目记忆.md    Mémoire projet inter-sessions : architecture, invariants, état actuel et points ouverts
├─ AGENTS.md      Contrat de fonctionnement du dépôt
├─ package.json   Tauri CLI racine et scripts d'orchestration
└─ LICENSE        MIT
```

Les sorties générées comme `src-tauri/resources/runtime/`, `src-tauri/target/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/` et `artifacts/` sont exclues par `.gitignore` et ne sont pas versionnées.

## Documentation

La plupart des documents sont actuellement rédigés en chinois simplifié ; les liens ci-dessous pointent vers les documents sources.

| Document | Contenu |
|---|---|
| [项目索引](项目索引.md) | Points d'entrée documentaires, responsabilités des dossiers, référence rapide du code et des scripts, commandes courantes |
| [项目记忆](项目记忆.md) | Positionnement, architecture, invariants sécurité et données, état actuel, changements récents et points ouverts |
| [UI 设计](docs/UI设计.md) | Principes de conception, disposition et routes, interactions par page, captures et critères d'acceptation |
| [模块地图](docs/模块地图.md) | Responsabilités frontend/backend/Rust, groupes d'API, flux de données typiques et localisation des changements |
| [里程碑](docs/里程碑.md) | État des jalons, avancement du plan, preuves clés, versions publiées et blocages |
| [错误台账](docs/错误台账.md) | Conventions de réponse d'erreur, catalogue des codes, messages utilisateur et règles de maintenance |
| [用户手册](docs/用户手册.md) | Permissions, niveaux de confidentialité, import, sauvegarde/restauration, mises à jour signées et désinstallation |
| [P0 追踪台账](docs/p0-traceability.md) / [P0 收口状态](docs/p0-closure-status.md) | Traçabilité des exigences et enregistrements de clôture |

## Installation en ligne (Windows / PowerShell)

Exécutez la ligne suivante dans PowerShell pour télécharger la dernière version de Dushu depuis GitHub Releases, vérifier son empreinte SHA-256 et l'installer silencieusement pour l'utilisateur courant (sans droits administrateur) :

```powershell
irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
```

Pour installer une version précise, définissez `$env:DUSHU_VERSION = 'v0.0.0'` avant la commande. Pour choisir le dossier d'installation, définissez `$env:DUSHU_INSTALL_DIR`.

## Démarrage rapide (PowerShell 7)

Outils prérequis : Node.js 22+, Rust stable, uv et Python 3.12 (`scripts/prepare-runtime.ps1` prépare le runtime privé). Les commandes ci-dessous utilisent PowerShell 7 ; sous macOS / Linux, utilisez `pwsh` ou des commandes équivalentes dans votre shell.

```powershell
# 1. Installer les dépendances
npm install                                # racine : Tauri CLI
npm --prefix prototype ci                  # dépendances frontend
uv --directory core sync --frozen          # environnement privé du service central

# 2. Prévisualiser le frontend dans le navigateur (http://127.0.0.1:5173)
npm --prefix prototype run dev

# 3. Lancer la coque bureau (mode développement)
npm run tauri -- dev

# 4. Exécuter les tests et contrôles
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run
uv --directory core run --frozen pytest -q
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml

# 5. Construire les installateurs de version
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
npm --prefix prototype run build
npm run tauri -- build
# Sortie : installateurs de la plateforme dans src-tauri/target/release/bundle/ (ex. NSIS Windows)

# 6. Vérification aller-retour installation/mise à niveau/désinstallation
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

Lorsque `npm run tauri -- build` est lancé depuis la racine, `src-tauri/tauri.conf.json` appelle `npm --prefix prototype run build` et utilise `../prototype/dist` comme dossier de sortie du frontend.

## Scripts de vérification

`scripts/verify.ps1` prend en charge plusieurs suites (`Baseline`, `DesktopLifecycle`, `SecurityBoundary`, `BackupRestoreUpdate`, `Release`, etc.). Les contrôles non exécutés ou échoués ne sont jamais comptés comme réussis. Voir `AGENTS.md`, `docs/用户手册.md` et `plans/dushu-plan-01.md` pour plus de contraintes.

## Contribution

Les Issues et Pull Requests sont bienvenues. Avant de soumettre, vérifiez les exigences suivantes :

- **Lire le contrat d'abord** : lisez `AGENTS.md`, `docs/牍枢（Dushu）个人知识库智能体 PRD.md` et `plans/dushu-plan-01.md` ; les changements doivent respecter le périmètre P0 actuel et le positionnement du produit, sans ajouter de fonctionnalité hors périmètre ni remplacer les choix technologiques existants.
- **Des changements ciblés** : une contribution résout un problème clair et une étape ne modifie pas plus de 15 fichiers ; pour une fonctionnalité ou un changement d'architecture important, ouvrez d'abord une Issue décrivant objectif, périmètre et plan de vérification, puis attendez l'accord.
- **Respecter les invariants de sécurité et de données** : ne cassez pas le contexte utilisateur réel, l'écrivain unique, la double application serveur et Cognee ACL, la frontière de délégation d'un article, la classification des données, l'immuabilité des originaux, la revue des tâches, le contenu récupéré non fiable, les journaux sans contenu, le rejeu du registre de suppression ou la fiabilité asynchrone.
- **Tests et vérifications réels** : exécutez avant soumission les builds, lint et tests concernés (`build` / `lint` / `test` frontend, `pytest` / `ruff` du cœur, `cargo test`, etc.) ; la couverture des modules centraux doit atteindre 80 % ; les preuves de permissions, révocation, suppression et restauration doivent utiliser un stockage persistant réel, pas des mocks ; ce qui n'a pas été exécuté ou a échoué ne doit pas être présenté comme réussi.
- **Données anonymisées uniquement** : les tests et exemples n'utilisent que les échantillons de `tests/fixtures/` ; tout nouveau fixture doit être enregistré dans `tests/fixtures/manifest.json` (avec `sha256` et taille en octets) ; ne jamais committer de données personnelles réelles, clés, jetons, identifiants ou configuration de production ; les expériences destructives ne se font que dans des dossiers de données jetables.
- **Dépendances verrouillées précisément** : toute dépendance ajoutée ou mise à jour doit être fixée à une version exacte (`==`) et les fichiers de verrouillage (`core/uv.lock`, `prototype/package-lock.json`) mis à jour ensemble ; les versions flottantes sont interdites.
- **Respecter les conventions d'interface et de rédaction** : la documentation utilisateur, les textes d'interface et les messages d'erreur sont en chinois simplifié ; les identifiants de code et clés de journaux sont en anglais ; ne remplacez pas les composants ou jetons de Raft UI ; un état ne repose jamais sur la couleur seule et les parcours centraux doivent être réalisables entièrement au clavier ; les erreurs doivent donner une action claire et les détails de diagnostic ne vont que dans des journaux anonymisés.
- **Ne pas committer les sorties générées** : `src-tauri/target/`, `src-tauri/resources/runtime/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, `artifacts/`, `.plan-backups/`, etc. sont locales et ne doivent pas être commitées.
- **Signaler les vulnérabilités en privé** : ne divulguez pas les détails d'une faille de sécurité ou de confidentialité dans une Issue publique ; contactez d'abord les mainteneurs en privé et discutez publiquement après correction.
- **Licence des contributions** : en soumettant une contribution, vous acceptez de la publier sous licence MIT de Dushu et confirmez disposer des droits nécessaires ; tout code ou ressource tiers doit mentionner sa source et sa licence et ne pas entrer en conflit avec MIT.

## Remerciements

Dushu s'appuie sur la communauté open source et remercie particulièrement deux projets :

- **[Cognee](https://github.com/topoteretes/cognee)** — moteur de mémoire de connaissances open source qui fournit à Dushu la modélisation des connaissances, les index graphe et vectoriels, la recherche hybride, la mémoire à long terme et le contrôle des permissions par jeu de données ; il constitue la base de la couche de connaissances privée de Dushu. Merci à l'équipe et à la communauté Cognee de faire avancer une infrastructure ouverte de mémoire de connaissances.
- **[Raft Design System](https://github.com/botiverse/raft-design)** — système de design et bibliothèque de composants UI open source qui apporte à Dushu un langage unifié de mise en page, de composants et d'interaction sur bureau. Merci à l'équipe et à la communauté Raft pour leur partage ouvert en design et en ingénierie.

Merci également à tous les mainteneurs des dépendances amont. Chaque projet open source tiers suit sa propre licence.

## Licence

Dushu est distribué en open source sous licence [MIT](LICENSE).