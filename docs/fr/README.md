# Jalonne en français

**Avant de partir, laisse un repère. Au retour, reprends le fil.** Jalonne t’aide à repérer les changements locaux, à retrouver tes projets et à contrôler la révision annoncée par un serveur Git. Le tableau de bord fonctionne hors ligne, sans compte Jalonne ni abonnement.

[Accueil du projet](../../README.md) · [Commandes](../commands.md) · [Confidentialité](../privacy.md) · [Contribuer](../../CONTRIBUTING.md)

La [version 0.9.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.9.0) signale un tag resté derrière tes derniers commits et, si tes règles l’exigent avec `executable`, un script enregistré sous Windows qui risque de ne pas démarrer ailleurs. Elle dit aussi comment mettre fin à l’alerte sur les tags déjà envoyés. La commande `j`, les sessions enregistrées et les liens de téléchargement restent valides.

## Essayer Jalonne en deux minutes

Depuis une copie de confiance des sources, utilise un compilateur C17, Make et Git 2.45 ou plus récent sur un système POSIX. Prévois Python 3.9 ou plus récent pour les tests. Sous WSL, exécute ces commandes dans ta distribution Linux.

```sh
git --version
make
make test
./j
./j -i
```

Les paquets Git fournis par défaut avec Ubuntu 22.04, Ubuntu 24.04 et Debian 12 sont antérieurs à la version 2.45. Si `git --version` affiche une version trop ancienne, suis les [indications pour Ubuntu et Debian](../distribution.md#git-on-ubuntu-lts-and-debian-stable) avant de continuer. Sous WSL, vérifie la version dans ta distribution Linux. Sur une machine de l’école, demande une version plus récente à l’administrateur.

Dans la vue interactive, utilise les flèches ou **j** et **k** pour te déplacer. **Entrée** ouvre une session, **Échap** revient à la liste, **r** actualise et **q** quitte. **d** vérifie le dépôt du répertoire courant, même si tu as sélectionné un autre projet. Sur une connexion SSH ou dans un petit terminal, essaie `./j --plain`.

## Un push réussi, un Makefile absent du rendu

Depuis les sources, lance `make demo-receipt` avec Python 3.9 ou plus récent. La démo crée un dépôt temporaire et un serveur Git local, puis les supprime à la fin. Elle fonctionne sans réseau.

Le tag `submission` précède l’ajout du Makefile. Le push de `main` réussit et le répertoire est propre. Pourtant, le contrôle du fichier affiche `FAIL` sur le tag et `PASS` sur la branche. Vérifie la référence demandée pour ton rendu. Seule la plateforme peut confirmer son acceptation.

## Essayer la vue multi-projets

Dans le dossier de Jalonne, lance `make demo`. Trois dépôts fictifs sont créés dans un espace temporaire. Avec **shell** sélectionné, appuie sur **c** pour voir les fichiers ajoutés, supprimés ou modifiés dans les commits depuis la pause. Utilise **j** et **k** pour changer de page, puis **Échap** pour revenir à la sélection. Appuie sur **s** pour voir les trois situations. Le projet shell a des changements locaux, lexer correspond au cache Git et allocator n’a pas de branche distante suivie. Pour approfondir le diagnostic d’un projet en pause depuis un autre dossier, utilise `j departure --project NOM` hors de la démo.

![Vue des projets à vérifier](../demo/sweep.svg)

- **f** masque les projets sans alerte. Les totaux continuent de décrire toute la session.
- **↑** et **↓** déplacent la sélection. **Entrée** révèle le chemin et la note enregistrée.
- **r** relance le contrôle de cette liste. **Échap** masque la note, interrompt un contrôle ou revient à l’accueil.
- **q** ferme la démo et supprime ses données temporaires.

Dans `j -i`, utilise **s** uniquement si tu fais toujours confiance aux projets mis en pause. Le cache Git peut être ancien. La ligne **IN REPO** suggère une commande à lancer dans le projet sélectionné. Jalonne ne l’exécute pas.

## Installer avec Homebrew sur macOS

Vérifie que la commande `j` est libre avec `type -a j`. En cas de migration depuis une installation précédente, consulte le [guide de migration](../distribution.md#homebrew) avant de continuer. Le dépôt de formules installe une version stable depuis les sources. La formule passe à une nouvelle version dans une étape séparée, après la publication. Vérifie le résultat avec `j --version`.

Sur un Mac Intel, compile Jalonne [depuis les sources](../distribution.md#install-from-source), avec ou sans Homebrew. Aucune archive native n’est publiée pour cette architecture.

```sh
brew tap fallrod2/jalonne https://github.com/Fallrod2/Jalonne.git
brew install --build-from-source fallrod2/jalonne/jalonne
brew test fallrod2/jalonne/jalonne
```

## Installer sans sudo

Vérifie avec `command -v j` si une autre commande porte déjà ce nom. Depuis le répertoire des sources, lance ensuite ces commandes.

```sh
make install
"$HOME/.local/bin/j" --version
```

Si le shell ne trouve pas `j`, ajoute le dossier des exécutables à ton chemin de recherche. Pour la session actuelle, utilise `export PATH="$HOME/.local/bin:$PATH"` sous Bash ou Zsh, ou `set -gx PATH "$HOME/.local/bin" $PATH` sous Fish. Vérifie à nouveau la commande avec `command -v j`.

Lance `j doctor` pour diagnostiquer ton installation. Utilise `j doctor --json` dans un script. Si tu as installé depuis les sources, lance `make uninstall` dans la même copie avec le même préfixe pour retirer le programme. Les [instructions de distribution](../distribution.md) couvrent aussi les mises à jour et la vérification d’une archive par son empreinte SHA-256.

## Retrouver un projet

Choisis un dossier parent de confiance qui contient tes dépôts. Remplace les noms suivants par les tiens.

```sh
j scan "$HOME/dev"
j find api
j go equipe/api
```

`j scan` remplace l’index précédent par les chemins découverts. `j find` cherche dans cet index local, même avec quelques lettres du nom. Si plusieurs résultats sont à égalité, précise le chemin. Relance le scan après avoir déplacé un projet.

Par défaut, `j go` affiche le chemin. Pour que ton shell change aussi de répertoire, choisis la ligne adaptée et examine le code produit par les deux commandes.

| Shell | Navigation | Complétion |
| --- | --- | --- |
| Bash | `j init bash` | `j completion bash` |
| Zsh | `j init zsh` | `j completion zsh` |
| Fish | `j init fish` | `j completion fish` |

Ces commandes affichent du code sans modifier ton profil. Si tu souhaites l’activer, copie le code vérifié dans `~/.bashrc`, `~/.zshrc` ou `~/.config/fish/config.fish`, puis ouvre un nouveau terminal. Sous Zsh, charge la complétion après `compinit`. Voir le [guide des projets](../projects.md).

### Quand deux projets portent le même nom

Chaque scan remplace l’index précédent. Pour essayer cet exemple sans toucher à ton index habituel, copie le bloc entier dans un shell POSIX avec `j` sur ton `PATH`. Les parenthèses isolent les changements d’environnement. Deux dossiers `.git` vides suffisent à simuler les projets pour le scan.

```sh
(
    set -eu
    demo=$(mktemp -d /tmp/jalonne.XXXXXXXX)
    trap 'rm -r "$demo"' EXIT
    HOME=$(cd "$demo" && pwd -P)
    export HOME XDG_STATE_HOME="$HOME/etat"
    mkdir -p "$HOME/projets/labs/api/.git" "$HOME/projets/team/api/.git"
    command j scan "$HOME/projets"
    command j find api
    command j go api || test "$?" -eq 1
    command j go team/api
)
```

`j find api` liste les deux projets. `j go api` est ambigu et refuse de choisir à ta place (code 1). Précise le dossier parent avec `j go team/api`. Ici, `command j` appelle directement l’exécutable, qui affiche le chemin absolu sans changer ton dossier courant. L’[intégration au shell](../shell.md) permet à `j go` de changer de dossier. Les fichiers de l’exemple sont supprimés à la fin du bloc.

## Reprendre le fil sur la même machine

Dans ton dépôt, note la prochaine action à effectuer.

```sh
j pause "Vérifier le cas du fichier vide"
j recent
j resume 1
```

Une nouvelle pause remplace la note du même projet. `j pause` sans texte efface aussi la note précédente. Utilise `j pause --keep-note` pour la garder. La note est liée au chemin du dossier : si tu déplaces ou renommes un projet, relis l’ancienne note avec `j recent` puis `j resume NUMÉRO`, et [enregistre-la à nouveau depuis le nouveau dossier](../workspace.md#move-a-note-after-renaming-a-project) avant d’effacer l’ancienne entrée. Les 32 projets les plus récents sont conservés. `j resume` compare la branche et le commit avec ceux de la pause. Ta branche et tes fichiers ne changent pas. La session et sa note restent sur cette machine et ne sont envoyées nulle part. Pour continuer sur un autre ordinateur, suis les étapes de [Changer de machine](#changer-de-machine).

`j resume --changes` affiche les chemins qui diffèrent entre le commit de la pause et le commit local actuel. Pour choisir une session depuis un autre dossier, utilise `j resume --project api --changes`. Les fichiers ajoutés, supprimés, modifiés ou ayant changé de type apparaissent sans le contenu ni la note. Les changements en attente restent hors du calcul. Chaque nouvelle pause remplace le point de comparaison.

Depuis la version 0.3.0, `j pause --keep-note` actualise les compteurs sans effacer ta note. Pour la lire depuis un fichier privé, utilise `j pause --stdin < "$HOME/prochaine-etape.txt"`. La note reste en clair sur ta machine. Pour retrouver un projet après une autre pause, essaie `j resume --project api`. Si deux dossiers portent le même nom, précise le chemin avec `j resume --project equipe/api`.

| Question | Commande | Ce que tu obtiens |
| --- | --- | --- |
| Quels projets ai-je laissés en cours ? | `j sweep` | Un contrôle hors ligne des projets mis en pause, sans afficher tes notes. |
| Qu’est-ce que je laisse dans ce dépôt ? | `j departure` | Les changements locaux, conflits, branches, tags, opérations Git inachevées (merge, rebase, etc.), modifications mises de côté avec `git stash`, autres copies de travail et un dossier courant ignoré par Git. |
| Quel commit le serveur annonce-t-il ? | `j receipt --remote origin --branch main` | Une comparaison en direct avec la branche indiquée. |

Le tableau de bord, `j sweep` et `j departure` s’appuient sur les informations locales. Le cache Git peut être obsolète. `j sweep` ne parcourt pas tous les projets de l’index. Pour automatiser ces contrôles, utilise `j sweep --json` ou `j departure --json`. Consulte les guides des [sessions](../workspace.md) et du [départ](../departure.md).

Sous WSL, si `j departure` signale des fichiers modifiés dès le clonage, sauvegarde d’abord tes vrais changements. Vérifie `git ls-files --eol` et `git diff` :

- `i/lf` et `w/crlf` : l’index utilise LF et la copie de travail CRLF. Ne fais pas de commit pour effacer cette alerte. Garde un clone par installation de Git, celui de WSL dans ton dossier personnel Linux.
- `i/crlf` malgré une règle `text` ou `eol` qui impose LF dans l’index : `git restore` ne corrige pas le commit. Si la règle est voulue, lance `git add --renormalize .` à la racine du dépôt, vérifie `git diff --cached` et ne valide que les conversions prévues.
- Seulement `old mode` et `new mode` : si le système de fichiers ne conserve pas le droit d’exécution de façon fiable, lance `git config --local core.fileMode false` dans ce clone. Pour un nouveau script exécutable, lance alors `git add -- run.sh` puis `git update-index --chmod=+x -- run.sh`. Vérifie `git diff --cached` avant le commit.

Dans `other_branches`, `without cached upstream` compte les branches sans copie connue sur un serveur, par exemple jamais envoyées : regarde-les d’abord. `whose cached upstream is gone` compte celles dont la branche distante a disparu, souvent après une fusion. Des commits ajoutés après la fusion donnent le même résultat. `whose upstream is not a branch on the server` compte celles qui suivent une pull request ou une merge request : [ne les envoie pas](../departure.md#branches-that-follow-a-pull-or-merge-request). Avant de supprimer une telle branche, lance `git fetch`, puis compare-la avec la branche principale : `git log origin/main..refs/heads/BRANCHE` et `git diff origin/main refs/heads/BRANCHE`. Le nom court montrerait un tag du même nom à la place. Le [guide du départ](../departure.md) explique comment lire ces résultats.

`j departure`, `j sweep` et `j receipt` laissent de côté les fichiers ignorés par Git et le contenu des sous-modules. Pour lister les fichiers ignorés, lance `git status --ignored`. `j sweep` ignore aussi les autres branches, les mises de côté (`git stash`) et les tags locaux, même pour un projet marqué `CLEAN`. Pour les examiner, lance `j departure` dans la copie de travail concernée.

| Résultat de `j sweep` | Signification |
| --- | --- |
| `CLEAN` | La branche et le commit correspondent à la session, la copie est propre et la référence distante en cache concorde. |
| `REVIEW` | Un changement local, une branche ou un commit différent, ou un écart avec le cache est à examiner. |
| `UNKNOWN` | Le dossier ou les données Git nécessaires sont indisponibles, ou l’inspection ne peut pas se faire en sécurité. |

Pour le détail, consulte le [guide de sweep](../sweep.md).

### Changer de machine

Ta pause ne te suit pas. Sur l’autre machine, `j resume 1` répond `No such saved project`. C’est Git qui transporte ton travail, avec un commit et un push.

Avant de partir, cherche dans les consignes sur quelle branche tu peux envoyer un travail non terminé. Remplace `brouillon` par son nom et `main.c` par tes fichiers. Si la branche existe déjà, enlève `-c`.

```sh
j departure
git switch -c brouillon
git add main.c
git commit -m "Travail en cours"
git push -u origin brouillon
j receipt --remote origin --branch brouillon
```

`j departure` montre ce qu’il te reste à enregistrer ou à envoyer. Dans le reçu, `revision` doit afficher `synchronized`. Si `staged`, `unstaged` ou `untracked` n’affiche pas `none`, des changements restent sur cette machine. Ce push n’envoie pas non plus ce que tu as mis de côté avec `git stash`.

Sur l’autre machine, clone le dépôt avec son adresse, puis crée une nouvelle pause. Réécris toi-même la note utile.

```sh
git clone "$ADRESSE_DU_DEPOT" projet
cd projet
git switch brouillon
j pause "Vérifier le cas du fichier vide"
```

Si le dépôt est déjà sur cette machine, entre dans son dossier et récupère la branche avant la pause.

```sh
git fetch origin
git switch brouillon
git pull --ff-only
j pause "Vérifier le cas du fichier vide"
```

Ce travail reste sur `brouillon`. Avant le rendu, [intègre `brouillon` dans la branche demandée](#intégrer-brouillon-avant-le-rendu).

## Vérifier un rendu

Confirme le dépôt et la branche ou le tag attendus dans les consignes. Depuis le dépôt concerné, choisis la commande qui correspond au mode de rendu.

```sh
j receipt --remote origin --branch main --require Makefile
j receipt --remote origin --tag rendu-final --require Makefile --json
```

Jalonne vérifie les fichiers demandés dans la révision annoncée par le serveur. Sans `--require` ni `--spec`, aucun fichier n’est vérifié. Un code de sortie 0 concerne alors les contrôles de la révision et de l’état local. Un fichier présent uniquement sur ta machine ne suffit pas. Si la révision manque localement, certains contrôles peuvent rester indéterminés. `j receipt --offline` évite la connexion au serveur et laisse la comparaison distante incomplète.

`j receipt` ne demande jamais de mot de passe, de phrase secrète ni de confirmation pour une nouvelle clé SSH. Si la ligne `remote_commit` indique `remote unavailable` alors que `git push` fonctionne, lance `git ls-remote origin` et réponds aux questions. Avant d’accepter une nouvelle clé de serveur, compare son empreinte avec celle publiée par ton école. Relance `git ls-remote origin` : quand la commande répond sans rien demander, relance le reçu. Fais cet essai avant le jour du rendu. Si elle demande encore un mot de passe ou une phrase secrète, la [préparation des identifiants](../privacy.md#credentials-for-a-live-receipt) (en anglais) explique l’assistant d’identification de Git (credential helper) et `ssh-add`. Un serveur injoignable donne le même message : si la commande échoue sans rien demander, vérifie le réseau, l’adresse et tes droits d’accès.

Si la ligne indique `http:// and git:// are not queried`, le serveur n’a pas été contacté : un reçu n’interroge que les dossiers locaux, SSH et `https://`. Si le serveur a aussi une adresse `https://` ou SSH, donne-la au remote avec `git remote set-url origin ADRESSE`, puis relance le reçu.

Si tu as cloné le dépôt du cours, puis ajouté le tien comme second remote, ta branche peut encore suivre celle du cours. Sans `--remote`, le reçu se compare alors au dépôt du cours et affiche `ahead`, et un simple `git push` peut y envoyer ton travail. Quand l’indication dit `another remote already has these commits`, ne pousse pas tout de suite : compare `git remote -v` avec les consignes, puis indique le remote du rendu, par exemple `j receipt --remote origin --branch main`. Jalonne ne sait pas lequel est le bon.

Pour retrouver un changement de cible, conserve en privé la destination vérifiée et l’identifiant complet affiché sur la ligne `remote_commit` du premier contrôle. Passe cet identifiant en minuscules à `j receipt --remote origin --tag rendu-final --expect "$COMMIT_ATTENDU"`. Une différence est signalée même si ta copie locale a suivi le changement. Le contrôle porte sur le commit visé, sans vérifier le texte d’un tag annoté.

Pour réutiliser des contraintes, affiche un modèle avec `j spec template`. Crée ton propre fichier hors du dépôt, par exemple `~/rendu.rules`, après avoir relu les consignes. Voici un exemple fictif.

```text
jarvis-spec 1
require Makefile
executable tests/run.sh
forbid *.o
```

```sh
j spec validate "$HOME/rendu.rules"
j receipt --remote origin --branch main --spec "$HOME/rendu.rules"
```

Essaie `j spec check "$HOME/rendu.rules"` avant de pousser. Chaque résultat indique la ligne de la règle. Seul le dernier commit local est examiné. Si tu viens de faire `git add Makefile`, le fichier peut donc encore manquer. Pour vérifier un ancien commit hors ligne, utilise `j spec check "$HOME/rendu.rules" --commit "$COMMIT_ATTENDU" --json` avec son identifiant complet. Cette commande ne confirme aucun envoi au serveur.

Si une règle `forbid` échoue sur un fichier déjà enregistré dans un commit, l’ajouter dans `.gitignore` ne suffit pas : Git continue de suivre les fichiers déjà suivis. Retire-le de l’index avec `git rm --cached -- CHEMIN` (ou `git rm -r --cached -- DOSSIER` pour un dossier), fais un commit, pousse, puis relance `j receipt --spec ~/handin.rules` avec le même fichier de règles. Le fichier reste dans ton dossier de travail et dans les anciens commits.

Dans `--require` et dans la liste de règles, les chemins partent de la racine du dépôt, même depuis un sous-dossier. Depuis `ex1/`, indique donc `ex1/Makefile` pour vérifier le Makefile de l’exercice. Écris des chemins littéraux, sans guillemets dans le fichier de règles. Après `forbid`, le seul motif accepté est `*.suffixe` (par exemple `forbid *.o`), à n’importe quelle profondeur. Les motifs comme `forbid *~`, les chemins terminés par une barre comme `forbid build/` et les jokers dans `require src/*.c` sont invalides.

Pour une consigne « rendre seulement ces fichiers », ajoute des règles `allow` :

```text
jarvis-spec 1
require Makefile
require src/main.c
allow src/*.c
allow src/*.h
```

Dès qu’il y a une règle `allow`, tout fichier du commit qui n’est cité par aucune règle `allow`, `require` ou `executable` fait échouer le contrôle `unlisted_files`, y compris `.gitignore`. `allow docs` accepte `docs` et tout son contenu, `allow *.c` ce suffixe à toute profondeur, et `allow src/*.c` seulement les fichiers placés directement dans `src`. `allow` n’exige aucun fichier : garde `require` pour ceux qui sont obligatoires. Pour voir les noms en trop, ajoute `--show-paths` à `j spec check`. Le [guide des règles](../rules.md#hand-in-only-these-files) (en anglais) donne les détails.

Certaines consignes ne peuvent pas s’écrire en règles, ou seulement en partie : une taille maximale, aucun programme compilé, un dossier interdit à toute profondeur ou un modèle de nom de tag. Le contrôle peut alors réussir même si la consigne n’est pas respectée. Le guide des règles donne pour chacune [une commande Git à lancer toi-même](../rules.md#what-a-checklist-cannot-check) (en anglais).

Une copie vers le système de fichiers Linux de WSL peut laisser un fichier séparé comme `src/main.c:Zone.Identifier`. Si le fichier est enregistré dans un commit, Git pour Windows peut refuser de l’extraire à cause du deux-points. Ajoute `forbid *.Identifier` pour repérer ce suffixe à toute profondeur. Pour les autres noms de fichiers ou de dossiers refusés par Windows, utilise la [vérification en lecture seule](../rules.md#windows-incompatible-names) (en anglais).

La validation contrôle la syntaxe. Le reçu vérifie les [règles](../rules.md) sans lancer la compilation ni les tests du projet. **Seule la plateforme d’évaluation peut confirmer l’acceptation du rendu.**

Pour `j receipt`, le code de sortie **0** indique qu’aucun contrôle effectué n’a signalé d’échec, d’avertissement ni d’information manquante. Lis quand même les lignes `SKIPPED` : elles peuvent signaler un point à vérifier toi-même. **1** signale un échec ou un avertissement. **2** indique un résultat incomplet et peut aussi accompagner un échec. **64** signale des arguments invalides. Lis chaque ligne, en particulier `UNKNOWN` (information manquante) et `SKIPPED` (contrôle ignoré ou simple signalement). Voir les [lignes à lire](#les-lignes-qui-demandent-une-action).

Depuis la version 0.6.0, `j forget --project api` efface la session et la note du projet sélectionné. Les fichiers restent en place. Si le nom est absent ou désigne plusieurs sessions, aucune entrée n’est supprimée.

### Lire les rapports en anglais

Les rapports de Jalonne sont en anglais. Voici les statuts que tu peux y lire.

| Statut | Signification |
| --- | --- |
| `PASS` | Le contrôle a réussi. |
| `WARNING` | Un point mérite ton attention, par exemple des modifications encore locales. |
| `FAIL` | Le résultat ne respecte pas le critère contrôlé. |
| `UNKNOWN` | Jalonne manque d’informations pour conclure. |
| `SKIPPED` | Jalonne n’a pas effectué ce contrôle ou n’affiche ici qu’un signalement. |

Pour examiner les changements locaux, lance `git diff --cached` pour les changements ajoutés à l’index (`staged`), `git diff` pour les modifications pas encore ajoutées (`unstaged`, ou `modified` dans `j departure`), et `git ls-files --others --exclude-standard :/` pour les fichiers non suivis (`untracked`).

### Les lignes qui demandent une action

La plupart de ces lignes n’apparaissent que s’il y a quelque chose à signaler. `ignored_files` est toujours présente dans un reçu. `current_branch`, `stash`, `operation`, `tags` et `worktrees` figurent normalement dans chaque `j departure`, avec `PASS` quand il n’y a rien à signaler. Plusieurs lignes datent de la version 0.6.0, et celles des commits de sous-modules de la 0.7.0. `push_addresses` et le détail sur les [branches absentes du cache](#branche-absente-du-cache) datent de la 0.8.0. Les lignes `SKIPPED` ne changent pas le code de sortie : il peut rester **0**. `WARNING` donne le code 1 et `UNKNOWN` le code 2.

| Ligne | Commande et résultat | Signification et prochaine étape |
| --- | --- | --- |
| `directory` | `receipt`, `departure` : `WARNING` ou `UNKNOWN` | Avec `WARNING`, un dépôt englobant ignore le dossier courant ou tous ses fichiers. Aucun de ces fichiers ne serait rendu. Avec `UNKNOWN`, Git n’a pas pu le vérifier. Vérifie quel dépôt contient ce dossier et suis le [guide du dossier ignoré](../departure.md#ignored-directory). |
| `current_branch` | `departure` : `WARNING` ou `UNKNOWN` | Ta branche n’a jamais été envoyée, diffère de sa branche distante en cache, ou aucune branche n’est active (`detached HEAD`). Lis le détail, puis suis [le tableau de la branche courante](#la-branche-courante). |
| `staged` avec l’indice `do not commit` | `receipt`, `departure` : `WARNING` ou `UNKNOWN` | Le checkout a échoué à la fin de `git clone`, et Git compte tous les fichiers comme supprimés. Ne fais pas de commit : il supprimerait tout le projet. Copie d’abord ailleurs les fichiers que tu as créés ou modifiés ici, puis lance `git restore --source=HEAD --staged --worktree :/`. [Plus de détails](../departure.md#when-a-clone-has-no-index). |
| `stash` | `departure` : `WARNING` ou `UNKNOWN` | Des modifications mises de côté restent sur cette machine, et `git push` ne les envoie pas. `git stash list` les liste. Pour voir le contenu de la plus récente, y compris les fichiers non suivis mis de côté avec `git stash -u`, lance `git stash show -p --include-untracked`. Pour l’emporter, lance `git stash branch NOM`, puis fais un commit et un push. Avec `UNKNOWN`, Git n’a pas pu lire les mises de côté : n’en supprime aucune. |
| `operation` | `receipt`, `departure` : `WARNING` ou `UNKNOWN` | Un merge, un rebase ou une opération semblable n’est pas terminé, ou des modifications attendent dans un autostash. Lance `git status` : il indique souvent comment continuer (`--continue`) ou abandonner (`--abort`). Abandonner peut effacer les conflits que tu as déjà résolus. |
| `ide_shelf` | `departure` : `SKIPPED` | Ton IDE JetBrains (CLion par exemple) a des modifications mises de côté que Git ne voit pas, ou le dossier n’a pas pu être entièrement parcouru. [Ouvre l’onglet Shelf](#les-modifications-mises-de-côté-par-clion) avant de partir. |
| `tags` | `departure` : `WARNING` ou `UNKNOWN` | Un tag désigne un commit absent des branches distantes en cache, ou un fichier ou un dossier au lieu d’un commit, ou la comparaison est impossible. `git tag` liste les tags et `git branch -r --contains NOM` n’affiche rien pour un commit absent. Vérifie un tag sur le serveur avec `j receipt --tag NOM`. Si tes tags y sont déjà, lance `git config --add remote.origin.fetch '+refs/tags/*:refs/remotes/origin/tags/*'`, puis `git fetch origin` : l’alerte cesse, sauf pour un tag dont le commit manque sur le serveur. Le [guide du départ](../departure.md#tags-that-are-already-on-the-server) décrit les autres effets de ce réglage. Pour garder un commit absent, lance `git switch -c BRANCHE NOM`, puis envoie cette branche. Ne supprime et ne déplace aucun tag sans avoir fait ces vérifications. |
| `worktrees` | `departure` : `WARNING` ou `UNKNOWN` | Ce dépôt a d’autres copies de travail, ou leur liste est incomplète. `git worktree list` les affiche : lance `j departure` dans chacune. Ne lance pas `git worktree prune` avant d’avoir vérifié qu’un dossier absent n’est pas seulement déplacé ou sur un disque débranché. Une copie créée par Git pour Windows se vérifie depuis Windows, pas depuis WSL. |
| `upstream_remote` | `departure` : `SKIPPED` ou `UNKNOWN` | La branche courante s’appuie sur un remote dont l’adresse de fetch ou de push est un dossier local (tes commits peuvent n’exister que sur cette machine, même avec le code de sortie **0**), ou l’adresse n’a pas pu être lue ni comparée. Vérifie où se trouve ce dossier avec `git remote -v` avant de partir ; voir le [guide du départ](../departure.md#before-switching-machines). |
| `push_addresses` | `departure` : `SKIPPED` | Le remote envoie vers plusieurs adresses, et l’une d’elles a pu refuser ton push. Le code de sortie **0** ne permet pas de conclure : [vérifie chaque adresse](#plusieurs-adresses-denvoi). |
| `ignored_files` | `receipt` : `SKIPPED` | Les fichiers ignorés par Git ne sont pas examinés. Lance `git status --ignored` et ajoute `--require` pour chaque fichier attendu. |
| `head_tag` | `receipt` sans `--tag` : `SKIPPED` | Un tag local désigne ton commit, mais il n’a pas été vérifié, ou les tags sont illisibles (`git fsck` montre les dégâts). Avec `not on HEAD`, aucun tag ne désigne ton commit, mais un tag désigne l’un des cinq commits précédents : il n’a pas suivi tes dernières corrections. Au-delà de cinq commits, la ligne disparaît, pour ne pas signaler les anciennes versions d’un projet. Si le rendu se fait par tag, lance `j receipt --tag NOM`. |
| `local_remote` | `receipt` : `SKIPPED` | L’adresse du remote est un dossier : ton travail est peut-être resté sur cette machine. Vérifie l’adresse avec `git remote -v` et compare-la avec les consignes. |
| `server_head` | `receipt` sur une branche : `SKIPPED` | Ton push est arrivé, mais un clone ordinaire donnera un dossier vide. Vérifie le nom de la branche dans les consignes et demande au responsable du serveur laquelle il relève. |
| `lfs_content` | `receipt` : `SKIPPED` | Un fichier demandé n’est qu’un pointeur Git LFS, ou ce point n’a pas pu être vérifié. [Vérifie le contenu dans un nouveau clone](../commands.md#git-lfs-and-other-filters). |
| `local_branch` | `receipt` sur une branche : `WARNING` ou `UNKNOWN` | Une autre branche locale liée à la cible a des commits absents du serveur, ou la comparaison est impossible, même si `revision` affiche `synchronized`. Cherche-la avec `git branch -vv`, puis intègre ou envoie son travail s’il fait partie du rendu. |
| `local_tag` | `receipt --tag` : `WARNING` ou `UNKNOWN` | Le tag local diffère de celui du serveur ou est illisible. [Compare les deux commits](#quand-ton-tag-local-diffère-de-celui-du-serveur) avant de toucher à un tag. Ne force pas le tag du serveur. |
| `https_identity` | `receipt` : `WARNING` ou `UNKNOWN` | La vérification du certificat HTTPS est désactivée ou son réglage est ambigu. [Fais confiance au certificat de ton école](../configuration.md#https-certificates) au lieu de désactiver la vérification. |
| `outside_links` | `receipt`, `departure` : `WARNING` ou `UNKNOWN` | Un lien symbolique enregistré sort du dépôt, y compris vers un chemin Windows comme `C:/Users/moi/data.txt`, ou les liens n’ont pas tous pu être vérifiés. [Remplace le lien par les fichiers](../departure.md#links-that-leave-the-repository), puis fais un commit et un push. |
| `embedded_repos` | `receipt`, `departure` : `WARNING` ou `UNKNOWN` | Un dépôt Git imbriqué est enregistré sans ses fichiers, ou ce point n’a pas pu être vérifié. Suis le [guide des dépôts imbriqués](../departure.md#embedded-git-repositories). |
| `local_submodules` | `receipt`, `departure` : `WARNING` (`UNKNOWN` possible avec `departure`) | L’adresse d’un sous-module ne fonctionne que sur ta machine ou dans ton dépôt. Publie ce dépôt, lance `git submodule set-url CHEMIN ADRESSE`, puis `git -C CHEMIN fetch --prune` pour oublier les branches de l’ancienne adresse. Fais ensuite un commit et un push. Voir [les sous-modules locaux](../departure.md#submodules-on-this-machine). |
| `submodule_files` | `receipt`, `departure` : `UNKNOWN` | Un dossier de sous-module contient des fichiers sans `.git` utilisable, ou les dossiers sont illisibles. Copie d’abord ce dossier ailleurs, car `git submodule update` peut [remplacer tes modifications](../departure.md#submodule-folders-without-a-usable-git). |
| `submodule_commit` | `receipt`, `departure` : `UNKNOWN` | Git ne peut lire aucun commit dans un dépôt de sous-module. Copie le dossier avant toute réparation, puis lance `git log -1` dans chaque sous-module pour [le trouver](../departure.md#submodule-repositories-without-a-commit). |
| `letter_case` | `receipt`, `departure` : `WARNING` ou `UNKNOWN` | Sur un Mac, un fichier ou un dossier a été renommé en changeant seulement des majuscules ou des minuscules, et Git garde l’ancien nom. Un clone sous Linux aura donc l’ancien. Lance `git mv ANCIEN NOUVEAU`, puis fais un commit et un push. Si le nom de Git est le bon, par exemple après un pull, renomme plutôt ta copie, sans `git mv`. Pour un dossier, [passe par un nom temporaire](../departure.md#names-that-differ-only-by-letter-case). `UNKNOWN` : la comparaison est impossible. |
| `submodule_uncached` | `receipt`, `departure` : `WARNING`, `UNKNOWN` ou `SKIPPED` | Ton projet enregistre un commit de sous-module absent des branches distantes en cache, ou la comparaison est impossible. `git submodule status --cached` liste les commits enregistrés : [pousse celui qui manque depuis son sous-module](#sous-modules). |
| `other_submodules` | `departure` : `WARNING` ou `UNKNOWN` | Une autre branche locale enregistre un commit de sous-module absent des branches distantes en cache, ou la comparaison est impossible. [Trouve ce commit](../departure.md#submodule-commits-that-other-branches-record), puis pousse-le depuis son sous-module. Si la branche ne sert plus, supprime-la plutôt, après avoir vérifié que le serveur du sous-module a bien ce travail. |
| `submodule_changes` | `receipt`, `departure` : `SKIPPED` | Une partie des fichiers modifiés sont des sous-modules, souvent restés en arrière après un pull. Lance `git diff HEAD --ignore-submodules=none --submodule` [avant de faire un commit](#sous-modules). |
| `history` | `departure` : `UNKNOWN` | L’historique est incomplet ou n’a pas pu être vérifié. C’est le cas de tout clone superficiel (shallow) : `git fetch --unshallow` récupère l’historique complet depuis le serveur. |
| `objects` | `departure` : `UNKNOWN` | Ce clone emprunte son historique à un dépôt d’objets devenu indisponible, si bien que des commits peuvent être illisibles. Lance `j doctor` et rétablis ce dépôt avant de copier ou supprimer le clone ; voir [l’historique emprunté](../departure.md#borrowed-history). |

La [référence du reçu](../specifications/receipt.md#check-reference) et la [référence du départ](../departure.md#check-reference) décrivent chaque ligne en anglais.

### Les modifications mises de côté par CLion

La fonction « Shelve » de CLion et des autres IDE JetBrains n’est pas un `git stash`. Les modifications quittent tes fichiers et deviennent des fichiers `.patch`, par défaut généralement dans `.idea/shelf`, un dossier que Git ignore. L’IDE peut aussi le faire de lui-même, par exemple pendant une mise à jour du projet ou un changement de branche. `git status` et `git stash list` n’affichent alors rien, et `git push` n’envoie rien de ces modifications.

Avant de partir, ouvre l’onglet **Shelf** de l’IDE (dans la fenêtre Commit ou Version Control, selon la version et les réglages). Pour ce que tu veux garder, choisis **Unshelve**, puis fais un commit et un push. Pour l’emporter sans commit, exporte-le en fichier patch et copie ce fichier.

`j departure` ajoute la ligne `ide_shelf` (`SKIPPED`, code de sortie inchangé) quand un fichier `.patch` se trouve sous `.idea/shelf`, à la racine du dépôt. L’IDE garde les modifications déjà restaurées tant que tu ne les supprimes pas : la ligne ne prouve donc pas qu’il manque quelque chose. Un shelf déplacé dans les réglages, ou le projet ouvert dans un sous-dossier, n’est pas vu. Voir le [guide du départ](../departure.md#changes-shelved-by-a-jetbrains-ide).

### La branche courante

La ligne `current_branch` compare avec le cache Git, sans contacter de serveur. Avant d’envoyer quoi que ce soit, vérifie l’adresse avec `git remote -v` et compare-la avec les consignes.

| Début du détail | Statut | Signification et prochaine étape |
| --- | --- | --- |
| `remote configured, but no cached remote branch` | `UNKNOWN` | D’après ce clone, la branche n’a jamais été envoyée. Si elle contient la [pull request de quelqu’un d’autre](../departure.md#branches-that-follow-a-pull-or-merge-request), ne l’envoie pas. Sinon, lance `git push -u origin BRANCHE`. |
| `this clone keeps no cached copy of this branch` | `UNKNOWN` | Ce clone ne récupère pas cette branche, donc un nouveau push ou `git fetch` ne change rien. [Complète ses réglages](#branche-absente-du-cache). |
| `upstream is not a branch on the server` | `UNKNOWN` | La branche suit sans doute une pull request ou une merge request que tu as récupérée pour la relire. Ne l’envoie pas : tu publierais le travail de son auteur. [Compare-la, puis supprime-la](../departure.md#branches-that-follow-a-pull-or-merge-request) après la relecture. |
| `no remote configured` | `UNKNOWN` | Git ne connaît aucune autre copie. Ajoute l’adresse avec `git remote add origin ADRESSE`, puis lance `git push -u origin BRANCHE`. |
| `ahead of cached upstream` | `WARNING` | Tu as des commits à envoyer : `git push`. Si Git refuse parce que les noms des branches diffèrent, lance `git push -u origin BRANCHE`. |
| `behind cached upstream` | `WARNING` | Le serveur avait des commits que tu n’as pas. Lance `git pull --ff-only`. |
| `diverged from cached upstream` | `WARNING` | Chaque côté a des commits que l’autre n’a pas. Lance `git fetch`, relis ceux du serveur avec `git log 'HEAD..@{upstream}'`, intègre-les avec `git merge '@{upstream}'`, puis envoie la branche. N’utilise ni `git pull --rebase` ni `git rebase` seul : ils [peuvent retirer tes commits](#des-commits-perdus-après-un-rebase) après un push forcé d’un camarade. Ne force pas le push. |
| `cached upstream is gone` | `UNKNOWN` | La branche distante a disparu, souvent après une fusion. Ne la renvoie pas tout de suite : compare d’abord avec la branche principale, par exemple avec `git diff origin/main`. |
| `detached HEAD, commits on no branch` ou `on a local tag but no branch` | `UNKNOWN` | Aucune branche ne contient ces commits. **Avant de changer de branche**, garde-les avec `git switch -c NOM`, puis envoie cette nouvelle branche si le travail doit quitter la machine. |
| `detached HEAD, commits on a local branch` | `UNKNOWN` | Les commits sont sur une branche qui reste à envoyer. `git branch --contains HEAD` donne son nom. |
| `detached HEAD, commits on a cached remote branch` | `UNKNOWN` | Au dernier échange avec le serveur, il avait ces commits. Reviens sur ta branche avec `git switch main`. |
| `detached HEAD`, sans précision | `UNKNOWN` | Jalonne ne sait pas où sont les commits. Termine ou abandonne l’opération en cours, ou garde-les avec `git switch -c NOM`. |

Les autres détails sont expliqués dans le [guide du départ](../departure.md), en anglais.

### Branche absente du cache

Un clone créé avec `--single-branch` ou `--depth 1` ne récupère qu’une branche. Si tu en envoies une autre avec `git push -u`, Git n’en garde aucune copie en cache. `j departure` et `j sweep` restent alors sur `UNKNOWN`, même si le push a réussi : ils ne peuvent pas le prouver. Envoie d’abord la branche si ce n’est pas fait, puis lance ces deux commandes, avec le nom de ton remote et celui de la branche sur le serveur :

```sh
git remote set-branches --add origin BRANCHE
git fetch origin
```

Un clone créé avec `git clone --bare`, souvent utilisé avec `git worktree`, n’a aucun réglage de ce type et la première commande y échoue. Lance plutôt :

```sh
git config remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'
git fetch origin
```

Dans un clone superficiel (shallow), la ligne `history` reste `UNKNOWN` tant que tu n’as pas lancé `git fetch --unshallow`.

### Sous-modules

Un commit fait dans un sous-module se pousse depuis ce sous-module. Si tu ne pousses que le projet principal, le rendu désigne un commit qui n’existe que sur ta machine et un clone récursif échoue. `submodule_uncached` le signale à partir des branches distantes en cache, sans contacter de serveur. Si un camarade a poussé ce commit, lance d’abord `git fetch` dans le sous-module. Dans un sous-module limité à une seule branche (`--single-branch` ou `--depth`), lance avant cela `git remote set-branches origin '*'` : l’indication affichée sous la ligne commence alors par ces deux commandes. Un sous-module superficiel (shallow) donne souvent `UNKNOWN` sans erreur de ta part : `git fetch --unshallow` récupère son historique. Si son adresse a changé, ajoute `--prune`. Une branche de ton propre fork suffit à ce contrôle : vérifie que l’adresse dans `.gitmodules` mène bien à un dépôt qui contient le commit.

Le commit enregistré peut être différent de celui que le sous-module a sous la main, par exemple après un `git checkout main`. Trouve-le depuis le projet principal, puis publie-le sous un nouveau nom de branche :

```sh
git submodule status --cached
git -C CHEMIN branch -r --contains ID
git -C CHEMIN push origin ID:refs/heads/NOM
```

La deuxième commande n’affiche rien pour le sous-module concerné. Si le commit vient d’un tag `v1` de la bibliothèque et d’aucune branche, lance plutôt `git -C CHEMIN fetch origin refs/tags/v1:refs/remotes/origin/v1` : l’avertissement disparaît si le serveur a ce tag.

Après un `git pull`, un sous-module mis à jour par un camarade reste sur son ancien commit. Il apparaît alors comme modifié, même si tu n’as rien changé. Compare les deux côtés avant tout commit :

```sh
git diff HEAD --ignore-submodules=none --submodule
```

- Les lignes `<` et la mention `(rewind)` indiquent que ton dossier est en retard sur le commit enregistré. C’est normal après un pull.
- Les lignes `>` sont des commits présents dans ton dossier seulement, en général les tiens. Pousse-les depuis le sous-module, puis enregistre-les avec `git add`.

**Ne lance pas `git commit -a` avec un dossier en retard** : tu enregistrerais l’ancien commit et annulerais la mise à jour de ton camarade. Lance d’abord `j departure` dans le sous-module. S’il n’a ni modification ni commit non publié, `git submodule update` le replace sur le commit enregistré. Si cette commande échoue avec `did not contain`, l’adresse a peut-être changé : lance `git submodule sync`, puis réessaie. Sinon, l’auteur du commit doit le pousser depuis son sous-module. Le [guide du départ](../departure.md#submodules-left-behind-by-a-pull) donne les détails en anglais.

### Quand la révision diffère

La ligne `revision` compare ton HEAD local au commit du serveur. Une ligne `hint` rappelle en anglais la prochaine étape.

| Détail | Signification | Pour une branche | Pour un tag |
| --- | --- | --- | --- |
| `ref not advertised` (ligne `remote_commit`) | Le serveur n’a aucune référence de ce nom. | Vérifie le nom, puis envoie la branche avec `git push origin main`. Si elle [n’existe pas dans ton clone](#quand-le-nom-demandé-nexiste-pas-dans-ton-clone), envoie ta branche sous ce nom. Si le serveur l’avait avant, elle a pu être [renommée ou supprimée](#une-branche-renommée-ou-supprimée-sur-le-serveur) : ne la renvoie pas tout de suite. | Vérifie le nom et [le commit du tag](#avant-le-premier-envoi-dun-tag), puis envoie le tag par son nom. Envoyer la branche ne suffit pas. |
| `ahead` | Tu as des commits que le serveur n’a pas. | S’ils font partie du rendu, envoie la branche et relance le reçu. N’envoie pas des commits que [quelqu’un a retirés du serveur](#des-commits-retirés-du-serveur). | Le tag ne suit pas tes nouveaux commits. Envoyer la branche ne le déplace pas. |
| `behind` | Le serveur a tous tes commits, et d’autres en plus. Tu n’as rien à envoyer. | Relis-les avec `git log HEAD..origin/main`, puis lance `git pull --ff-only`. | Le tag désigne un travail plus récent que ton HEAD. Relis-le avant de continuer. |
| `divergent` | Chaque côté a des commits que l’autre n’a pas. | Relis les commits du serveur, intègre-les avec `git merge origin/main` ou `git rebase origin/main`, puis envoie la branche. `git pull --rebase` et `git rebase` seul [peuvent retirer des commits](#des-commits-perdus-après-un-rebase) que tu avais envoyés avant un push forcé. Si Git répond `refusing to merge unrelated histories`, [repars d’un nouveau clone](#un-projet-sans-historique-commun-avec-le-serveur). | Compare les deux commits. Le tag ne contient pas ton HEAD. |
| `different` | Les commits diffèrent, mais ton clone n’a pas assez d’historique pour en dire plus. | Lance `git fetch origin main`, ou `git fetch --unshallow` dans un clone superficiel (shallow), puis relance le reçu. Indique bien la branche : `git fetch` seul peut [la laisser de côté](#branche-absente-du-cache). | Dans un clone superficiel, lance `git fetch --refmap= --unshallow origin refs/tags/rendu-final`. Sinon, lance `git fetch --refmap= origin refs/tags/rendu-final`. Relance ensuite le reçu. |

Lance `git fetch origin` avant de lire `origin/main`. Si un push est refusé, le serveur a des commits que tu n’as pas : récupère-les et relis-les. Ne force pas le push, car tu pourrais effacer le travail d’un camarade. Ne déplace pas non plus un tag déjà publié. S’il lui manque une correction, applique les règles de nouveau rendu des consignes.

`synchronized` compare les commits. Une fusion peut conserver ton commit dans l’historique tout en supprimant un fichier qu’il ajoutait. Vérifie les fichiers du rendu avec `j receipt --require CHEMIN` ou `j receipt --spec FICHIER`. Après une pause, `j resume --changes` affiche les chemins qui diffèrent entre le commit de la pause et le HEAD local. Avant de récupérer une branche `origin/main` déjà actualisée par `git fetch`, lance `git diff --no-renames --name-status --diff-filter=D HEAD origin/main` pour voir les fichiers supprimés entre les deux versions.

### Quand le nom demandé n’existe pas dans ton clone

Après `ref not advertised`, l’indice peut dire que ton clone n’a pas de branche ou de tag de ce nom. Un simple `git push origin main` échouerait alors avec `src refspec main does not match any`.

| Ton clone n’a pas | Que faire |
| --- | --- |
| La branche demandée, par exemple parce que `git init` a créé `master` et que les consignes demandent `main` | Vérifie les consignes, puis envoie ta branche actuelle sous le nom demandé : `git push origin master:main`, ou en général `git push origin LOCALE:DEMANDÉE`. Si un tag porte l’un de ces noms, écris les noms complets : `git push origin refs/heads/master:refs/heads/main`. Si HEAD n’est sur aucune branche, place-toi d’abord sur celle du rendu. |
| Le tag demandé | Vérifie le nom, crée le tag sur le commit à rendre, par exemple avec `git tag rendu-final`, puis envoie-le avec `git push origin rendu-final`. |

Si l’indice signale une branche dont seule la casse diffère, ou une copie venue d’un autre remote, place-toi d’abord sur cette branche avec `git switch`, sinon tu enverrais un autre travail. Si l’indice dit que la branche suit un autre endroit (`that branch follows another place`), c’est peut-être la [pull request ou la merge request](../departure.md#branches-that-follow-a-pull-or-merge-request) de quelqu’un d’autre : ne l’envoie que si ce travail est le tien. Donne aussi le nom seul, `--branch main` et non `--branch origin/main` : un push créerait une branche inutile sur le serveur.

### Une branche renommée ou supprimée sur le serveur

Après `ref not advertised`, l’indice peut dire `the branch may have been renamed, or merged and deleted`. Le serveur avait cette branche avant. Ne la renvoie pas tout de suite : si un camarade l’a renommée, le serveur aurait deux branches, et tu travaillerais sur l’ancienne avec des reçus sans erreur pendant que l’équipe rend l’autre. Mets d’abord à jour ton cache, puis cherche ton travail :

```sh
git fetch --prune origin
git branch -r --contains HEAD
```

`--prune` retire du cache les branches que le serveur n’a plus. Si `fetch.pruneTags` est actif, il supprime aussi les tags locaux absents du serveur. Si tes réglages de fetch écrivent sur des branches ou des tags locaux, il peut les supprimer aussi. Dans ces deux cas, l’indice ne propose pas cette commande : lance `git fetch origin` et demande à ton équipe quelles branches existent encore. Il ne la propose pas non plus quand la copie en cache de cette branche a des commits absents de tes branches et tags locaux, par exemple le travail d’un camarade récupéré mais jamais fusionné : `--prune` supprimerait leur seul nom ici. L’indice ne vérifie pas les autres branches en cache. Si tu as changé l’adresse du remote, `--prune` retire aussi du cache les branches que seul l’ancien serveur possède : garde d’abord celles dont tu as besoin avec `git branch NOM origin/NOM`.

- Si la seconde commande affiche une autre branche de ce remote, tes commits y sont, et l’indice le signale avec `the branch may have been renamed or merged`. Pour une nouvelle branche `rendu`, lance `git switch -c rendu --track origin/rendu`, ou `git switch rendu` si tu l’as déjà. Après une fusion, place-toi sur la branche qui a reçu le travail et lance `git pull --ff-only`.
- Si elle n’affiche rien, ton travail peut quand même y être sous d’autres commits, par exemple après un « squash merge », ou sans tes derniers commits. Compare avec `git log origin/rendu..HEAD` et `git diff origin/rendu HEAD`, et demande à ton équipe quel nom compte. Ne renvoie l’ancienne branche que si le travail manque et que l’équipe utilise encore ce nom.

Si la branche absente est celle du rendu, par exemple `main`, la branche par défaut du serveur a peut-être changé de nom, par exemple pour `master`. Vérifie le nom avec ton équipe, puis passe-le à `--branch`. Si tu avais envoyé la branche sans `-u`, rien ne montre après `--prune` que le serveur l’avait. Si une autre branche en cache contient HEAD, l’indice dit `another branch of this remote already has the commits of HEAD` : vérifie le nom avec ton équipe avant de l’envoyer. Une nouvelle branche sans commit à elle reçoit le même indice et peut être envoyée.

### Des commits retirés du serveur

Un camarade peut retirer exprès un commit déjà publié, par exemple s’il contient un fichier interdit, puis forcer le push. Ta branche contient encore ce commit : le reçu affiche `ahead`, ou `divergent` si le commit a été remplacé. Un simple `git push`, ou un merge suivi d’un push, remettrait le fichier sur le serveur sans aucun avertissement.

Si ton clone montre que ce remote avait déjà le commit de HEAD, l’indice commence par `this remote had the commits of HEAD before`. Il s’appuie sur la branche en cache et sur son historique, visible avec `git reflog show origin/main`. Jalonne ne sait ni qui a retiré ces commits, ni pourquoi. Si tu as changé l’adresse du remote, le cache peut décrire l’ancien serveur. Mets-toi d’accord avec ton équipe avant tout merge ou push.

Si ces commits doivent disparaître, sauvegarde d’abord ton travail : enregistre tes modifications dans un commit ou avec `git stash`, garde l’ancien état sur une branche, puis replace ta branche sur le commit du serveur.

```sh
git branch avant-reset
git fetch origin
git reset --keep origin/main
```

N’envoie pas `avant-reset` tant qu’elle contient ce qui a été retiré. `git log origin/main..avant-reset` liste ses commits : récupère ceux dont tu as besoin avec `git cherry-pick COMMIT`.

Si tu as ajouté un commit par-dessus, ou si l’historique du cache manque, l’indice habituel reste affiché. Relis `git log origin/main..HEAD` avant d’envoyer des commits que tu ne reconnais pas comme nouveaux.

### Un historique réécrit avec filter-branch

`git filter-branch ... -- --all` sert souvent à retirer un mot de passe ou un gros fichier. **Un secret déjà envoyé doit être changé, quoi que tu fasses de l’historique.** Avec `--all`, Git réécrit aussi `origin/main` dans ton clone, sans contacter le serveur, qui garde l’ancien historique. `j departure` affiche alors `cached upstream may be only a local rewrite by git filter-branch` avec UNKNOWN, et `j sweep` n’affiche pas CLEAN. L’indice de `j receipt` commence par `git filter-branch rewrote these commits here`.

Ne lance ni `git pull` ni `git merge`, et ne recopie pas de fichiers dans un nouveau clone : le fichier retiré pourrait revenir. Mets-toi d’accord avec ton équipe, puis suis les étapes de [Rewritten history](../departure.md#rewritten-history) (en anglais). Elles montrent comment ne pas écraser le travail des autres. Si tu as déjà fait le push et que `j receipt` affiche `synchronized`, ces commandes mettent fin à l’alerte. Supprimer `refs/original` ne suffit pas :

```sh
git update-ref -d refs/remotes/origin/main
git fetch origin
```

### Des commits perdus après un rebase

Si le push forcé d’un camarade a retiré un commit que tu avais déjà envoyé, `git pull --rebase` et `git rebase` seul le croient publié et le laissent de côté sans message. Ton travail n’est alors sur aucune branche, alors que `j receipt` et `j departure` peuvent sortir avec le code 0. `git merge origin/main` et `git rebase origin/main` gardent ce commit. S’il a été [retiré exprès](#des-commits-retirés-du-serveur), mets-toi d’abord d’accord avec ton équipe.

Pour le retrouver, cherche son identifiant dans le reflog de ton clone, puis donne-lui une branche :

```sh
git reflog
git branch recup COMMIT
```

`git log origin/main..recup` montre ce qui manque sur le serveur. Intègre-le à ta branche avec `git merge recup`, puis envoie-la. Fais-le vite et dans le même clone : Git oublie ces commits après quelques semaines, et aucun autre clone n’a ton reflog.

### Avant le premier envoi d’un tag

Un tag reste sur son commit quand tu ajoutes une dernière correction. L’envoyer peut donc publier l’ancien travail. Si le serveur n’a pas encore le tag et que ton tag local désigne un autre commit que HEAD, l’indice affiche `in this clone, that tag leads to another commit than HEAD`. Compare les deux commits :

```sh
git log -1 --oneline refs/tags/rendu-final
git log -1 --oneline HEAD
```

Si le commit du tag est bien celui à rendre, envoie le tag avec `git push origin refs/tags/rendu-final`. Ce nom complet marche aussi quand une branche porte le même nom. Si tu veux rendre HEAD et que tu n’as jamais envoyé ce tag à un serveur, supprime le tag local avec `git tag -d rendu-final`, recrée-le sur HEAD, puis envoie-le. Une fois le tag publié, n’y touche plus et applique les règles de nouveau rendu des consignes.

### Quand ton tag local diffère de celui du serveur

La ligne `local_tag` en `WARNING` signifie que ton clone et le serveur ont des commits différents sous le même nom de tag. Un camarade a pu déplacer le tag du serveur, ou ton tag est plus récent et n’a jamais été envoyé. Compare-les :

```sh
git fetch origin refs/tags/rendu-final
git log -1 --oneline FETCH_HEAD
git log -1 --oneline refs/tags/rendu-final
```

Décide avec ton équipe lequel est le rendu. Ne force pas le tag sur le serveur : tu remettrais l’ancien commit et retirerais la correction d’un camarade. Si le tag du serveur est le bon, remplace seulement ta copie locale. L’ancien tag local est perdu si tu ne le gardes pas avant, par exemple sur une branche :

```sh
git branch ancien-rendu refs/tags/rendu-final
git fetch origin '+refs/tags/rendu-final:refs/tags/rendu-final'
```

Relance ensuite le reçu. `git fetch --tags` refuse ce remplacement avec `would clobber existing tag`. La branche garde le commit, mais pas le texte d’un tag annoté : avant le remplacement, note aussi l’identifiant affiché par `git rev-parse refs/tags/rendu-final`. Si c’est ton tag local qui est le bon, applique les règles de nouveau rendu des consignes.

### Un projet sans historique commun avec le serveur

L’école crée parfois le dépôt avec un premier commit. Si tu as commencé avec `git init` dans un autre dossier, puis ajouté le remote, les deux historiques n’ont aucun commit commun. Le serveur refuse ton push et `git merge origin/main` s’arrête avec `refusing to merge unrelated histories`. Avec `divergent`, l’indice affiche alors `HEAD shares no history with the target`. Ne force pas le push : tu supprimerais les commits du serveur. Repars plutôt de son dépôt :

```sh
git clone "$ADRESSE_DU_DEPOT" projet-nouveau
```

Dans `projet-nouveau`, place-toi sur la branche du rendu si le clone en a choisi une autre, par exemple avec `git switch rendu`. Copie tes fichiers dans `projet-nouveau`, mais pas l’ancien dossier `.git`. Si un fichier existe des deux côtés, compare les deux versions avant de le remplacer. Ensuite, dans `projet-nouveau`, relis `git status`, fais un commit, envoie-le et relance le reçu. Garde l’ancien dossier jusque-là : il contient encore tes anciens commits.

Si tu es sur une autre branche, volontairement séparée, l’indice propose aussi de la vérifier avec `--branch`, ou de passer sur la branche du rendu si tu vérifies un tag. Si HEAD n’est sur aucune branche, termine d’abord un éventuel rebase. Dans un clone superficiel (shallow), ou si Git ne peut pas répondre, l’indice habituel reste affiché.

### Plusieurs adresses d’envoi

Avec plusieurs adresses, Git met son cache à jour dès qu’une seule accepte le push. `j departure` et `j sweep` peuvent donc ne signaler aucune alerte, même si le serveur de l’école n’a pas tes commits. Les commandes ci-dessous vérifient chaque adresse. Si la ligne `remote` indique `multiple or different fetch and push URLs`, tes push partent vers une autre adresse que celle de `git fetch`, ou vers plusieurs adresses. La première commande les affiche toutes.

```sh
git remote get-url --push --all origin
git remote add rendu "$(git remote get-url --push origin)"
j receipt --remote rendu --branch main
```

La deuxième commande n’ajoute que la première adresse affichée. S’il y en a plusieurs, ajoute un remote pour chacune et vérifie-les toutes, en particulier celle du rendu. Pour la deuxième adresse, utilise `git remote add rendu2 ADRESSE`, puis `j receipt --remote rendu2 --branch main`. Si la branche manque à une adresse, envoie-la avec `git push rendu2 main`, puis relance le reçu. Un remote ajouté ne change que la configuration de ton clone : `git remote remove rendu` annule l’ajout.

### Intégrer `brouillon` avant le rendu

Si tu as travaillé sur `brouillon`, ce travail n’est pas encore dans `main`. Vérifie d’abord que `brouillon` est bien envoyée, puis intègre-la avant de créer le tag. Sur la machine où tu as fait tes dernières modifications, place-toi sur `brouillon` :

```sh
git switch brouillon
j receipt --remote origin --branch brouillon
```

La ligne `revision` doit afficher `synchronized`, et les lignes `staged`, `unstaged` et `untracked` doivent afficher `none`. Ensuite, sur la machine où tu prépares le rendu, lance ces commandes une par une. Remplace `main` par la branche demandée dans les consignes.

```sh
git fetch origin
git switch main
git pull --ff-only
git merge origin/brouillon
git log --oneline main..origin/brouillon
```

Si Git ouvre un éditeur pendant le `git merge`, enregistre le message proposé et ferme-le. La dernière commande ne doit rien afficher. En cas de conflit, arrête-toi et règle-le avant de continuer. Jalonne ne peut pas savoir qu’une autre branche contient la bonne version : une fois le tag créé, relis son contenu avec `git show rendu-final:main.c`. Pour un rendu par branche, envoie `main` avec `git push origin main` après la fusion.

### Rendre avec un tag, étape par étape

Un tag désigne un commit précis. Crée-le en dernier, quand ta dernière correction est dans un commit. Suis les consignes pour la branche, le nom du tag et les règles en cas de nouveau rendu. Remplace aussi les noms de fichiers par les tiens. Place-toi d’abord sur la branche du rendu, ici `main`. Le tag s’appelle `rendu-final` et `~/rendu.rules` est le fichier créé plus haut. Lance les commandes une par une et arrête-toi si l’une d’elles signale un problème. Si tu as travaillé sur `brouillon`, [intègre-la d’abord](#intégrer-brouillon-avant-le-rendu).

Si `git commit` répond `nothing to commit`, c’est normal seulement si ta dernière correction est déjà dans un commit de cette branche, par exemple après la fusion de `brouillon`. Dans ce cas, continue. Sinon, arrête-toi et cherche où se trouve ta correction.

Avant de lancer les commandes, adapte `~/rendu.rules` aux consignes de ton rendu. Dans l’exemple ci-dessus, la règle `executable tests/run.sh` suppose que le script fait partie du projet. Si ton rendu ne demande que `Makefile` et `main.c`, remplace cette règle par `require main.c`. Si le contrôle affiche `FAIL`, lis le numéro de la ligne et son chemin, puis corrige la règle ou le fichier suivi selon les consignes avant de pousser.

```sh
git add Makefile main.c
git commit -m "Dernière correction"
j spec check "$HOME/rendu.rules"
git push origin main
j receipt --remote origin --branch main --require Makefile
```

Arrête-toi ici et lis ce reçu avant de créer le tag. `j spec check` ne regarde que le dernier commit : un fichier oublié par `git add` peut manquer sans qu’il le signale, si ta liste de règles ne l’exige pas. Continue seulement si les lignes `staged`, `unstaged` et `untracked` affichent `none` et si `revision` affiche `synchronized`.

Si tu as oublié un fichier, qu’il soit nouveau ou modifié, ajoute-le avec `git add`, fais un commit, envoie-le avec `git push origin main`, puis relance ce reçu. `git status` donne les noms des fichiers. Si un fichier nouveau ne doit pas faire partie du rendu, par exemple un programme compilé, inscris son nom dans `.git/info/exclude`, qui reste sur ta machine. Une modification que tu ne veux pas rendre peut être mise de côté avec `git stash`.

Quand le reçu convient, crée le tag et envoie-le.

```sh
git tag -a rendu-final -m "Rendu final"
git push origin tag rendu-final
j receipt --remote origin --tag rendu-final --require Makefile
```

Si Git affiche `src refspec NOM matches more than one` parce qu’une branche et un tag portent le même nom, utilise `git push origin tag NOM` pour le tag ou `git push origin refs/heads/NOM` pour la branche.

`git push origin main` envoie la branche, mais pas le tag. Il faut donc envoyer aussi le tag, par son nom. En équipe, lance aussi `j receipt` sur la branche après le dernier envoi en plus de `j receipt --tag NOM` : le reçu du tag ne compare que ton HEAD au tag et ne montre pas les commits qu’un camarade aurait poussés sur la branche entre-temps ; seul le reçu de la branche les détecte. Voici trois lignes d’un reçu réussi.

```text
PASS     remote_commit    970a2479298c822d187968606a1eb3b4e0713c72
PASS     revision         synchronized
PASS     required_file    Makefile
```

L’identifiant de la ligne `remote_commit` est celui du commit rendu. C’est lui qu’il faut garder pour `--expect`. Deux échecs sont fréquents.

- **`ref not advertised`** sur la ligne `remote_commit` signifie que le serveur n’a pas ce tag. Vérifie son nom et [son commit](#avant-le-premier-envoi-dun-tag), puis envoie-le avec `git push origin tag rendu-final`.
- **`ahead`** sur la ligne `revision` signifie que tu as fait de nouveaux commits après celui du tag. Le tag ne les suit pas.

Avec `ahead`, la ligne `unpushed` est aussi en `FAIL`, même si ta branche est déjà sur le serveur. C’est normal si tu as continué à travailler après le rendu. S’il manque une correction dans le tag, applique les règles de nouveau rendu des consignes.

## Noms, variables Git et codes de sortie

Cette partie décrit la version 0.9.0.

### Un nom qui commence par un tiret

Colle le nom à l’option avec `=`. Cette forme marche avec `resume`, `departure` et `forget`.

```sh
j resume --project=-lab
```

### Un refus à cause d’une variable Git

`j resume`, `j sweep` et `j departure --project` refusent d’inspecter un projet enregistré si une de ces variables d’environnement existe, même vide. Le code de sortie est 2. Dans `j -i`, les vues qui ouvrent un projet enregistré refusent aussi.

- `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`, `GIT_INDEX_FILE` et `GIT_IMPLICIT_WORK_TREE`
- `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_SHALLOW_FILE` et `GIT_GRAFT_FILE`
- `GIT_CONFIG`, `GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS`, et toutes les variables `GIT_CONFIG_KEY_*` et `GIT_CONFIG_VALUE_*`

Git donne souvent ces variables aux hooks. Elles peuvent désigner un autre dépôt que le tien. Relance la commande dans un terminal ordinaire, hors du hook. `j doctor` signale ces variables sur la ligne `environment`. `j recent` et `j forget` marchent toujours. `j pause` suit une [règle à part](../workspace.md#pause-from-a-git-hook). Voir aussi la [confidentialité](../privacy.md#saved-sessions).

### Codes de sortie

| Commande | 0 | 1 | 2 |
| --- | --- | --- | --- |
| `j resume` | La session est affichée, même si la branche ou le commit a changé. | La session n’existe pas, le nom est ambigu, ou le dossier est absent ou remplacé pendant la commande. | L’historique ou le projet est illisible, les changements ne peuvent pas être comptés, ou une variable Git est refusée. |
| `j resume --changes` | La comparaison est complète, même si des fichiers diffèrent. | La session n’existe pas ou le nom est ambigu. | La comparaison est impossible. |
| `j forget` | La session est effacée. | La session n’existe pas ou le nom est ambigu. Rien n’est effacé. | Erreur de stockage. Vérifie `j recent` avant de recommencer, car la session peut déjà être effacée. |
| `j departure` | Aucune alerte locale. | Quelque chose est à examiner, ou le nom du projet est absent ou ambigu. | Il manque des informations. D’autres alertes sont possibles. |
| `j sweep` | Aucune alerte, ou aucun projet en pause. | Au moins un projet est à examiner. | Au moins un contrôle est incomplet. |

Pour toutes ces commandes, **64** signale des arguments invalides. Si le résultat ne peut pas être écrit sur la sortie standard, le code est 2. Les détails sont dans la [référence des commandes](../commands.md).

## Protéger tes données

Utilise uniquement tes propres copies de confiance. La configuration de Git et ses outils d’authentification peuvent exécuter des programmes. Ne mets aucun secret dans une note. Elle peut aussi rester dans l’historique de ton shell. Relis les rapports avant de les partager, car ils peuvent révéler des chemins, des références et des identifiants de commit.

Les sessions et l’index sont enregistrés en clair dans `$XDG_STATE_HOME/jarvis` ou, par défaut, `~/.local/state/jarvis`. Garde ce dossier privé et hors de tes projets. Pour effacer une session, vérifie son numéro avec `j recent`, puis utilise par exemple `j forget 2`. Les numéros changent après chaque suppression ou nouvelle pause. Relance `j recent` avant chaque `j forget NUMÉRO`, ou, depuis la version 0.6.0, désigne le projet avec `j forget --project api`. Une note effacée ne peut pas être récupérée. Pour supprimer toutes les sessions, utilise `j forget --all`. Pour effacer uniquement l’index de recherche, utilise `j scan --clear`. Ces opérations ne suppriment aucun dépôt.

Si l’historique est endommagé, fais une copie privée de `sessions.v1` avant d’utiliser `j forget --all`. Remplace `COPIE` par le chemin de cette copie et lance `LC_ALL=C tr '\000' '\n' < "COPIE" | LC_ALL=C cat -v` pour lire le texte et rendre visibles les caractères de contrôle. Le texte près de la zone endommagée peut être incorrect ou incomplet. Garde la sortie privée et ne modifie pas l’original. Le [guide de récupération](../workspace.md#recover-damaged-history) détaille la suite.
