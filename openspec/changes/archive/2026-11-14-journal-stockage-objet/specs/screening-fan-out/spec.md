## ADDED Requirements

### Requirement: Un enfant lit et écrit le journal de sa politique sous le préfixe S3

Chaque enfant SHALL lire et écrire le journal de sa seule politique sous le préfixe S3 que l'overlay
déclare, par l'écriture en segments de `journal-storage`, et y copier les rapports qu'il cite.
Ses étapes (`pending`, `record`, `approve`) SHALL lire ce journal tel qu'il est au moment de la
lecture. Aucune archive de lignes n'est produite.

#### Scenario: Une décision de la première porte pèse sur l'approbation

- **GIVEN** une source due, jugée saine dans l'enfant
- **WHEN** l'étape `approve` de l'enfant lit le journal de sa politique
- **THEN** elle voit le verdict que `record` vient d'y écrire, et rend l'opération au placeur

### Requirement: Le parent importe les lignes écrites à la main avant de créer les enfants

La première étape du parent, après avoir fixé le commit, SHALL lancer `uske import` sur le dépôt
extrait à ce commit. Un import qui échoue MUST faire échouer le parent avant qu'il crée un enfant :
aucun enfant ne juge sans les clôtures approuvées.

#### Scenario: Un import en échec

- **GIVEN** un stockage injoignable au moment de l'import
- **WHEN** le `CronWorkflow` lance un screening
- **THEN** le parent échoue avant de créer un enfant, et sa sortie nomme l'import

### Requirement: Une décision est au journal avant le placement qu'elle permet

Le placeur MUST NOT recevoir `--apply-plan` ni `promote` avant que les lignes de verdict qui
approuvent cette opération soient écrites au journal, sous le préfixe S3. Un stockage injoignable,
ou une écriture refusée, MUST faire échouer l'enfant avant tout placement.

#### Scenario: Le stockage refuse l'écriture

- **GIVEN** un enfant dont l'étape `record` ne peut pas écrire le journal de sa politique
- **WHEN** l'enfant se poursuit
- **THEN** l'étape `place` ne démarre pas, et l'enfant finit en échec

### Requirement: Un seul Workflow par politique à la fois

Deux Workflows MUST NOT travailler en même temps sur une même politique : le verrou par politique
de l'enfant SHALL s'appliquer à travers tous les screenings du namespace, et le `CronWorkflow`
SHALL interdire deux screenings simultanés. Ces verrous sont la seule garantie qu'un journal n'a
qu'un écrivain : l'écriture en segments de `journal-storage` ne refuse pas un second écrivain.

#### Scenario: Une politique rejouée à la main pendant un screening

- **GIVEN** un enfant de la politique P en cours dans un screening
- **WHEN** la responsable plateforme resoumet un enfant de P
- **THEN** le second attend la fin du premier avant sa première étape

## MODIFIED Requirements

### Requirement: Une politique, un Workflow enfant

Le Workflow d'un screening SHALL lister les politiques, puis créer, pour chacune, un Workflow
enfant tiré du `WorkflowTemplate` `uske-policy`, qui porte les étapes d'une politique telles
qu'avant ce change, chacune dans l'image de son outil, avec la répartition des jugements par
empreinte. L'enfant SHALL porter le nom de sa politique dans un label et le parent comme
propriétaire : supprimer le parent supprime ses enfants. Un enfant SHALL pouvoir être relancé seul,
avec les paramètres que le parent lui a passés.

#### Scenario: Trois politiques

- **GIVEN** un dépôt de trois politiques actives
- **WHEN** un screening tourne
- **THEN** trois Workflows enfants existent, chacun avec le label de sa politique et le parent pour
  propriétaire

#### Scenario: Rejouer une politique

- **GIVEN** un enfant en échec
- **WHEN** la responsable plateforme le resoumet avec les mêmes paramètres
- **THEN** seule cette politique est rejouée, ses lignes rejoignent son journal, et le journal des
  autres est inchangé

### Requirement: Aucun volume partagé entre les pods d'un screening

Aucun pod d'un Workflow enfant MUST NOT monter un volume persistant ni un volume que monte un
autre pod. Ce qui passe d'une étape de l'enfant à la suivante SHALL passer par les artefacts Argo,
dans le dépôt d'artefacts que l'overlay déclare. Le parent ne SHALL monter que son volume de travail
éphémère (`volumeClaimTemplates`), pour l'extraction du dépôt, la liste des politiques et l'import.
Aucun template MUST NOT monter `uske-results` : le journal et les rapports SHALL vivre sous le
préfixe S3 que l'overlay déclare.

#### Scenario: Le rendu des manifestes

- **WHEN** `deploy/base` est rendu par kustomize
- **THEN** aucun template ne monte `uske-results`, aucun template de `uske-policy` ne déclare de
  volume persistant, et le seul volume persistant du parent est celui de son
  `volumeClaimTemplates`
- **AND** aucun template n'écrit le jeton du dépôt dans une URL

### Requirement: Une panne reste dans sa politique, et se voit

L'échec d'un enfant MUST NOT empêcher le parent de créer ni d'attendre les autres enfants. Le parent
SHALL finir en échec si au moins un enfant a fini en échec ou en erreur, et SHALL nommer ces
politiques dans sa sortie. Un enfant SHALL garder la conduite d'aujourd'hui : un verdict non
concluant est une issue métier, une application qui échoue laisse juger et promouvoir ce qui a été
retenu, puis fait échouer l'enfant.

#### Scenario: Une politique sur trois échoue

- **GIVEN** trois politiques, dont l'application de la deuxième échoue
- **WHEN** le screening tourne
- **THEN** la première et la troisième sont conduites jusqu'à leur placement, et leurs lignes sont
  au journal
- **AND** le parent finit en échec et sa sortie nomme la deuxième politique

## REMOVED Requirements

### Requirement: Un enfant juge sur un instantané du journal de sa politique

**Reason**: Chaque enfant lit et écrit désormais le journal de sa politique sous le préfixe S3 ;
l'instantané n'existait que parce qu'aucun pod enfant n'avait accès au journal.

**Migration**: Remplacée par « Un enfant lit et écrit le journal de sa politique sous le préfixe
S3 ». `uske snapshot` est retirée ; le paramètre `snapshot` des enfants disparaît du
`WorkflowTemplate`.

### Requirement: Une fusion verse les lignes au journal, une politique à la fois

**Reason**: Les enfants écrivent leurs lignes au journal avant de placer. La règle « une ligne d'un
autre `run` l'emporte » passe dans `journal-storage`, où elle joue avant le placement au lieu
d'après.

**Migration**: `uske export` et `uske merge`, l'étape de fusion du parent, le verrou
`uske-journal`, la marque `.pending-merge` et le paramètre `merge` des enfants sont retirés. Un
screening en cours au moment de la bascule finit sa fusion sur l'ancien `WorkflowTemplate` avant la
migration du PVC vers le bucket.

### Requirement: Une décision est durable avant le placement qu'elle permet

**Reason**: La durabilité ne tient plus à l'artefact de lignes, qui disparaît, mais à l'écriture au
journal elle-même.

**Migration**: Remplacée par « Une décision est au journal avant le placement qu'elle permet ».

### Requirement: Un journal n'a qu'un écrivain à la fois

**Reason**: Il n'y a plus de fusion, ni de marque de fusion en souffrance, qui bloque le screening
suivant ; chaque enfant écrit son journal sous condition de version.

**Migration**: Remplacée par « Un seul Workflow par politique à la fois », qui garde les verrous
et le `CronWorkflow`. Une marque `.pending-merge` restée sur le PVC est abandonnée avec lui.
