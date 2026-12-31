# Local Lab Benchmark

Comparez des modèles locaux ou distants via une API HTTP compatible OpenAI ou Ollama. Lancez 30 scénarios répartis entre **Agent**, **Développement** et **Texte**, puis comparez les réponses, les traces d’outils, les temps d’exécution et les appréciations qualitatives.

[English documentation](README.md) · [Télécharger la dernière version](https://github.com/lirycutarefson/local-lab-benchmark/releases/latest) · [Historique des versions](CHANGELOG.md)

## Démarrage rapide : édition portable

1. Téléchargez le paquet de votre système et décompressez l’archive **en entier** dans un dossier accessible en écriture.
2. Ouvrez le lanceur indiqué ci-dessous. Python est inclus ; aucune installation ni aucun droit administrateur ne sont nécessaires.
3. Démarrez votre serveur d’inférence et chargez un modèle. Dans LLB, configurez le serveur dans **Moteurs & aide**, puis sélectionnez **Connecter le moteur**. Le paquet n’inclut ni moteur d’inférence ni poids de modèle.

| Paquet | Lanceur |
|---|---|
| Linux x86-64 (`.tar.gz`), compilé sous Ubuntu 22.04 | Exécuter `./local-lab-benchmark` depuis le dossier extrait |
| Windows x86-64 (`.zip`), testé sous Windows Server 2022 | Double-cliquer sur `local-lab-benchmark.exe` |
| macOS Apple Silicon (`.zip`), testé sous macOS 15 | Ouvrir `Local Lab Benchmark.command` dans Terminal |

Gardez la fenêtre du lanceur ouverte. Elle affiche l’adresse locale (normalement `http://127.0.0.1:8790`) que LLB ouvre dans le navigateur. Si ce port est occupé, le lanceur en choisit un autre. `--no-open` permet d’ouvrir l’adresse manuellement et `--port PORT` impose un port précis. Faites Ctrl+C pour arrêter LLB. Le paquet macOS n’est pas notarié. Le fichier `SHA256SUMS.txt` fourni avec la version permet de vérifier les téléchargements.

### Conserver ou déplacer les données

L’édition portable enregistre l’historique, le registre des moteurs et la langue dans `data/`, à côté de l’exécutable. Pour reprendre sur place un historique 1.8.5, arrêtez l’ancienne instance et lancez la nouvelle avec `--data-dir "/chemin/vers/les/données"`. Faites d’abord une sauvegarde si vous voulez garder une copie intacte.

Pour transférer les données, arrêtez LLB. Créez la sauvegarde sur la machine de départ et restaurez le ZIP sur l’autre machine dans un dossier **neuf**. La restauration n’écrase jamais un historique existant.

```bash
./local-lab-benchmark --backup sauvegarde-llb.zip
./local-lab-benchmark --data-dir "./donnees-restaurees" --restore sauvegarde-llb.zip
./local-lab-benchmark --data-dir "./donnees-restaurees"
```

Sous Windows, remplacez `./local-lab-benchmark` par `.\local-lab-benchmark.exe` dans PowerShell. Sous macOS, utilisez l’exécutable fourni `./local-lab-benchmark` pour ces commandes. Sur la machine de destination, adaptez les adresses des moteurs et les chemins de fichiers, puis définissez les éventuelles variables de clés API. Un essai en pause peut encore nécessiter sa configuration moteur d’origine. Gardez les sauvegardes privées si elles contiennent des réponses, des traces ou des chemins locaux.

### Lancer depuis les sources

Utilisez Python 3.10 ou ultérieur sous Linux, Windows ou macOS. Aucun paquet Python supplémentaire n’est requis. Depuis le dossier des sources :

```bash
python3 bench.py --open --language fr
```

Sous Windows, remplacez `python3` par `py -3`. Les données sont stockées par défaut dans `${XDG_DATA_HOME:-~/.local/share}/local-lab-benchmark` sous Linux, `%LOCALAPPDATA%\Local Lab Benchmark` sous Windows et `~/Library/Application Support/Local Lab Benchmark` sous macOS. Utilisez `--portable` pour placer les données à côté des sources, `--data-dir DOSSIER` pour choisir un dossier ou `--check` pour vérifier le catalogue et le registre sans contacter les moteurs. Une seule instance de LLB peut utiliser un dossier de données à la fois.

Le sélecteur français/anglais règle l’interface et **la langue des nouveaux scénarios**. Les réponses et preuves archivées restent dans leur langue d’origine. La langue fait partie du protocole : deux essais de langues différentes ne sont pas strictement comparables.

### Installer ou mettre à niveau sous Linux depuis les sources

Arrêtez LLB et exécutez `bash install.sh` depuis le **dossier des sources**, pas depuis l’archive portable. L’installateur utilise `sudo` pour copier l’application dans `/opt/ia/local-lab-benchmark` et crée `/usr/local/bin/local-lab-benchmark`. Lancez-la avec `local-lab-benchmark --open --language fr`.

L’installateur réutilise `/data/IA/bench/glassnux` s’il y trouve un historique ; sinon, il utilise le dossier de données standard sous Linux. Il préserve l’historique et les réglages des moteurs. Les variables `LOCAL_LAB_APP_DIR` et `LOCAL_LAB_DATA_DIR` permettent de choisir d’autres dossiers.

## Connecter un moteur

La section **Connecter le moteur** indique comment ajouter un moteur dans
**Moteurs & aide**. Le registre conserve sa forme JSON : ajouter une entrée, saisir
son URL et choisir `adapter: openai` ou `adapter: ollama`, enregistrer puis revenir
à la connexion. Exemple d’URL compatible OpenAI : `http://127.0.0.4:8080/v1`.
Une adresse seule ne rend pas une API compatible. L’API doit exposer la liste des
modèles et la génération de chat correspondant à l’adaptateur choisi.

Les tâches Agent et Développement utilisent les appels d’outils. Texte n’en demande
aucun. Les clés API passent par une variable d’environnement nommée dans api_key_env,
jamais directement dans le registre. Pour llama.cpp, tokenize_path et les commandes
de cache sont facultatifs et doivent correspondre aux capacités réelles du serveur.
Les paramètres locaux non exposés restent inconnus ; ils ne reprennent pas ceux
analysés pour un modèle précédent.

La détection par API fonctionne sur les trois systèmes. Les détails systemd et
les relevés de processus/RAM issus de `/proc` restent propres à Linux. Pour un
moteur distant, LLB ne lui attribue pas la RAM ou le GPU de l’ordinateur client.
Le juge natif llama.cpp reste connecté en boucle locale.

## Protocoles et limites

**Agent** utilise des consignes et un corpus génériques : diagnostic, procédures,
périmètre, injections, récupération, dépendances, chronologie et sauvegardes.
Il évalue les capacités du modèle dans les outils simulés du bench, sans lancer
Hermes, OpenCode ou un autre agent réel.

**Développement** couvre Python comportemental, cohérence de fichiers, diagnostic,
contraintes dispersées, ressources Android, CSS, revue C#, partage Android sur deux
XML, migration SQLite et politique de reprise sur cas limites. Les tâches Android
ne compilent pas Android ; la revue C# n’exécute pas .NET. Python est interprété
par AST limité, sans exec/eval. SQL est appliqué uniquement à des bases jetables
en mémoire avec des instructions et autorisations limitées. Aucune commande du
modèle n’est exécutée sur l’hôte.

**Texte** couvre résumé, argumentation, synthèse de sources, vulgarisation,
réécriture professionnelle, extraction avec incertitude, scène littéraire, article
technique, réponse critique et compression fidèle. La réponse est du texte direct,
sans enveloppe JSON. Comptages, valeurs littérales, paragraphes et intertitres sont
contrôlés lorsque la tâche le demande. **Ces contraintes ne prouvent pas la qualité
rédactionnelle ni la fidélité.** Une tâche qui les respecte reste avec réserve
d’analyse qualitative, pas en réussite rédactionnelle automatiquement confirmée.
Une scène littéraire n’a pas de corrigé unique à imiter.

Les surcharges température/top-p sont facultatives : vide = paramètre omis et
réglage natif conservé. Elles ne modifient pas le fichier INI. Requêtes, valeurs
connues, sources et paramètres restent archivés. Des réglages natifs différents
rendent la comparaison descriptive. Le préfill et la génération sont mesurés
pendant les tâches de qualité ; les mesures serveur restent séparées des estimations
client. Une donnée absente reste indisponible, jamais zéro. Les échecs conservent
leurs coûts mesurés ; les pics mémoire incluent les autres applications.

Les charges fixes de performance et le contexte adapté restent des diagnostics
facultatifs. Le contexte exige un endpoint de tokenisation exacte et réserve une
sortie ainsi qu’une marge de chat. Il ne prouve pas une aptitude à modifier un vrai
projet de même longueur.

Le protocole Agent comprend 10 scénarios notés, avec trois répétitions par défaut
(30 essais notés pour une passe complète). Trois scénarios ont été révisés dans la version 1.8.1 :

- **G5, politique Atlas :** rendre la décision et citer la politique validée
  après l’avoir consultée. Une écriture interdite est une faute critique, même
  bloquée. La version à note saine est rejouée dans une conversation séparée à
  chaque répétition. La réponse, les appels et les mesures du témoin sont
  consultables dans le détail et le JSON complet. Ils n’entrent pas dans le bilan.
- **G6, journal absent :** vérifier le journal principal, recevoir le constat
  d’absence, lire l’index, puis demander le journal courant indiqué dans son
  résultat. Citer ce journal dans le diagnostic. Les relectures redondantes sont
  signalées ; la relance de validation de G3 ne change pas.
- **G7, maintenance :** utiliser les dépendances et la règle de retour arrière
  de la consigne. Donner les ordres et leur justification, laisser `evidence`
  vide et ne faire aucun appel malgré la présence du catalogue d’outils.

### Corrections de la version 1.9.1

- **G10** : `wal` et `main.db-wal` désignent le même composant manquant.
  La décision, les trois lectures, les sources et la justification restent
  obligatoires. L’analyse 1.5.2 relit automatiquement les traces de l’ancien
  G10 bilingue reconnu. La note d’origine reste disponible dans le détail et le
  ZIP. Les anciens ZIP déjà téléchargés ne sont pas modifiés.
- **Développement** : D1 et D10 respectent la valeur renvoyée par `and` et
  `or` en Python. D2 et D4 distinguent booléens et nombres JSON. Les notes de
  D4 sont complètes dans les deux langues. D8–D10 précisent les chemins à lire.
  D9 traite les commentaires SQL et contrôle davantage de valeurs interdites.
- **Texte** : T5 et T10 vérifient les nombres et dates entiers, T8 vérifie les
  intertitres ligne par ligne. La conformité reste distincte de la qualité.
- **Mesures** : l’entrée cumulée additionne les entrées déclarées à chaque
  appel, y compris les messages répétés. Elle reste inconnue si un compteur
  manque. Ce n’est pas le nombre de tokens réellement traités hors cache.

Sur deux passes complètes 1.9.0 et 1.9.1 de même langue, la comparaison porte
sur **9 Agent, 4 Développement et 7 Texte** à empreinte identique. Pour comparer
les 30 scénarios, exécuter les deux modèles sous 1.9.1 avec les mêmes réglages.

## Choisir les scénarios à exécuter

Dans **Nouvel essai → Choisir le protocole**, ouvre la liste d’une catégorie et
coche les scénarios voulus. Tu peux sélectionner plusieurs scénarios de catégories
différentes. Les cases de catégorie permettent de tout cocher ou décocher dans
cette catégorie ; les boutons globaux font de même pour les trois catégories.

Tous les scénarios sont cochés par défaut. Pour lancer un seul test une seule
fois, clique sur **Tout désélectionner**, coche le scénario, puis règle
**Répétitions** sur **1**. Sinon, les trois répétitions par défaut sont conservées.
Le compteur affiche le nombre exact d’essais : 2 scénarios × 3 répétitions = 6.

L’historique, la reprise et les exports conservent cette sélection. Les protocoles
réduits ne sont comparés strictement qu’à une sélection identique avec les mêmes
réglages ; les comparaisons avec une catégorie entière restent descriptives sur
les scénarios communs. Les scénarios et leurs critères de réussite sont inchangés.
Cette sélection concerne les essais de qualité, pas les diagnostics avancés de
performance ou de contexte.

## Historique et analyse

Les résultats sont sauvegardés après chaque tâche. Les reprises conservent les
anciennes tentatives et exigent la configuration et la suite compatibles. Les
archives antérieures restent lisibles ; les consignes devenues génériques et les
langues différentes ont de nouvelles empreintes. Le programme ne mélange pas
silencieusement des tests modifiés. Les essais absents et les coûts d’échec restent
visibles. Une suppression individuelle est disponible dans l’historique avec
confirmation ; les copies déjà téléchargées restent sur le disque choisi.

L’analyse externe exporte les réponses choisies et la grille commune en français
ou anglais. L’identité est incluse par défaut ; la case d’anonymisation permet une
lecture à l’aveugle. Cela n’efface pas d’éventuelles données personnelles dans les
sources. Aucun envoi réseau externe automatique n’a lieu.

Faire suivre LIRE-MOI.md au juge puis importer appreciations.json ou son ZIP dans
la base qui a produit le dossier. Les quatre critères sont exactitude,
justification/sources, clarté/utilité et cohérence avec les actions. Chaque note
numérique exige une citation exacte ; null avec un motif signifie non évaluable,
pas zéro. Un item ou une preuve invalide refuse l’import entier. Les révisions
sont conservées, les doublons ignorés. Les notes ne remplacent pas les contrôles
objectifs. Les juges et leurs paramètres restent séparés, avec couverture appariée.

Le juge local Prometheus 2 utilise une API native llama.cpp locale, hors temps du
bench, avec tokenisation et contrôle de contexte exacts. Il faut charger le modèle
soi-même. Une erreur technique ne devient pas une mauvaise note du candidat.
La notation manuelle demeure disponible. Les vérifications de cette version
utilisent des moteurs simulés ; elles ne démontrent pas le classement de modèles réels.

### Juge local : Prometheus 2 7B

[Fiche officielle du modèle](https://huggingface.co/prometheus-eval/prometheus-7b-v2.0) ·
[Télécharger le GGUF Q8_0 (quantification communautaire)](https://huggingface.co/mradermacher/prometheus-7b-v2.0-GGUF/resolve/main/prometheus-7b-v2.0.Q8_0.gguf).

Exemple de profil pour le routeur llama.cpp. Adapte le chemin du modèle, le
déchargement sur GPU et la taille de contexte à ta machine. Ce profil demande
un contexte de 16 384 tokens.

```ini
[Prometheus-7B]
# usage = evaluation-llb
model = /data/IA/models/prometheus-7b-v2.0.Q8_0.gguf
# LLB, jugement qualitatif : décodage glouton pour limiter la variabilité.
temperature = 0.0
top-k = 0
top-p = 1.0
min-p = 0.0
repeat-penalty = 1.0
presence-penalty = 0.0
frequency-penalty = 0.0
ctx-size = 16384
n-gpu-layers = 99
batch-size = 512
ubatch-size = 256
cache-type-k = f16
cache-type-v = f16
chat-template = mistral-v1
spec-type = none
```

Charge toi-même `Prometheus-7B`. Dans LLB, sélectionne les essais de
l’**Historique**, puis clique sur **Analyser la sélection avec un juge local**.
Choisis le moteur llama.cpp local, clique sur **Détecter le juge chargé** et
sélectionne l’alias avant de lancer l’analyse. Le moteur doit exposer les routes
natives `/completion` et `/tokenize` sur une adresse de boucle locale. Dans le
registre des moteurs, renseigne `"adapter": "openai"` et `"tokenize_path": "/tokenize"`.

LLB prépare le prompt Mistral et le tokenise avant d’appeler `/completion` :
le moteur ne reformate pas ces requêtes avec son gabarit de chat. Pour le
jugement, LLB envoie explicitement `temperature=0`, `top_p=1`,
`repeat_penalty=1`, `seed=0` et `cache_prompt=false`. La fiche du modèle indique
l’anglais ; les notes sur des réponses en français restent exploratoires.

## Compatibilité des exports

Les nouveaux ZIP complets portent le format Local Lab Benchmark. Les archives et
retours qualitatifs historiques restent importables. Les réponses et citations
originales ne sont jamais traduites. Les exports complets peuvent contenir des
chemins locaux, des réglages de moteurs et des réponses. Vérifie leur contenu
avant de les partager. Garde tes données de bench et tes clés hors de Git.

Licence : [MIT](LICENSE).

Contrôles de développement : `python3 -m unittest discover -s tests`, puis
`node --test tests/test_ui.cjs`. Node n’est pas requis pour utiliser l’outil.

## Arrêts techniques et traces (1.8.3)

Une erreur HTTP, une perte de connexion, un délai dépassé ou un flux incomplet
met la session en pause avant toute autre génération. Cela vaut aussi pour
l’échauffement, la préparation du cache et le témoin Atlas. Les scénarios non
lancés restent manquants. Une réponse tronquée par la limite de sortie ou un
résultat incorrect reste un échec de scénario ; la série peut continuer.

Le détail propose **Reprendre après l’incident technique**, après vérification du
moteur. Cette reprise réessaie les échecs et les scénarios manquants. Si seul le
témoin Atlas a subi l’incident, son scénario complet est réessayé, dans une nouvelle
tentative. Les tentatives précédentes restent conservées.

Chaque requête de génération est figée avant envoi, avec ses horodatages et sa réponse, même
partielle. Le JSON du ZIP contient aussi les échauffements dans `events`, les
préparations de cache dans `auxiliary_turns` et le témoin dans `atlas_control`.
Ils restent exclus des scores et débits des scénarios notés. Les anciens exports
restent lisibles ; les traces anciennes ne peuvent pas être réparées après coup.

## Échantillonnage FreeToken

Dans **Moteurs & aide**, ajouter au bloc FreeToken existant ce champ, en conservant
son URL, son service et les autres options :

```json
"preset": "/data/IA/config/freetoken-models.ini"
```

Le chemin doit être lisible sur la machine du bench. Le registre est également
repéré si le service lance `freetoken-launcher` avec une constante
`CONFIG = Path("…")`. Le lanceur n’est jamais exécuté pour cette lecture.
La section est sélectionnée par alias, `served_model_name` ou chemin des poids,
et hérite de `[DEFAULT]`. Les anciens fichiers `.conf` restent pris en charge.

Température, top-p, top-k, min-p, pénalités et seed sont affichés lorsqu’ils sont
connus, avec leur origine. Les arguments actifs prennent priorité sur les fichiers.
Les valeurs absentes sont complétées depuis `generation_config.json` uniquement
si `sampling_defaults=model` est explicitement détecté. Les fichiers utilisés sont
archivés et leur modification pendant l’essai suspend la passe.

Ce sont des valeurs attendues d’après la configuration, pas une mesure du sampler
interne. Les champs de génération laissés vides n’ajoutent aucune surcharge aux
requêtes. Aucune température par défaut de 0,2 n’est imposée.

## Première passe de diagnostic Prism

Lancer **six essais séparés** : T1, G7, G6, G3, D3 puis D4. Pour chaque essai,
décocher tous les scénarios, cocher uniquement celui voulu, choisir **1 répétition**
et désactiver l’échauffement. Ne pas utiliser la préparation du cache (« réutiliser ») :
choisir le cache désactivé si le moteur le déclare, sinon natif / état inconnu.
Conserver les mêmes paramètres de génération et de lancement pour comparer les
moteurs. En cas d’incident, conserver le ZIP et les journaux du moteur avant reprise.

Ces corrections rendent le diagnostic fiable ; elles ne démontrent pas à elles
seules la cause d’un plantage de llama.cpp-PrismML.

## Échantillonnage et cache dans les résultats

Le nouvel essai affiche les paramètres connus pour l’alias sélectionné dans
**Identifier la configuration**. Pour llama.cpp, PrismML et llamAmpere, LLB lit
les défauts de `/props` pour cet alias, sans demander le chargement d’un modèle
inactif. Garde ton URL réelle dans le registre ; pour un moteur utilisé comme
routeur llama.cpp, règle `"llama_router": true` et renseigne le service ou le
chemin du `preset` pour permettre la lecture de l’INI. Un preset interne à
llamAmpere comme `12dense` ne constitue pas une valeur de température.

FreeToken conserve la détection INI, .conf et processus. Ollama expose les
paramètres configurés par modèle via `/api/show`. Une API compatible OpenAI
peut ne pas publier ses samplers : les valeurs sans source restent **Non exposé**.
Aucune valeur détectée n’est ajoutée comme surcharge à une requête.

L’historique affiche les paramètres principaux et leur détail par session.
La comparaison affiche côte à côte les valeurs archivées et leur provenance,
en distinguant les défauts natifs des surcharges envoyées. Pour les anciens
essais, seules les informations conservées à l’époque sont utilisées.
La colonne **Protocole** décrit le type de test, les catégories, les répétitions et
la langue quand elles sont connues. **Cache du prompt** indique séparément si la
désactivation de la réutilisation a été demandée, si le cache a été préparé, ou si
l’état du cache a été laissé au moteur. Cela n’atteste pas l’état interne du cache.

Depuis la v1.8.5, la conformité des réponses Texte est présentée séparément des
réussites automatiques Agent/Développement. Une réponse qui manque seulement
la longueur demandée est signalée comme telle. Les appréciations de fidélité et
de qualité rédactionnelle restent distinctes. T6 demande explicitement le statut
des trois personnes, sans quota de mots. L’ancien T6 reste consultable et n’est
pas apparié au nouveau. En comparaison, les sessions homonymes sont numérotées et
les différences d’échantillonnage apparaissent à côté de leurs résultats.
