# screening-fan-out Specification

## Purpose
Ce que garantit le screening réparti dans le cluster : un Workflow enfant par politique, toutes
jugées sur le même commit, le même epoch et le même `run` ; aucun volume partagé, le travail passant
par artefacts ; une décision durable avant le placement qu'elle permet ; une fusion seule à écrire le
journal, rejouable, qui laisse le dernier mot à un verdict écrit à la main ; et une panne qui reste
dans sa politique et se voit.

## Requirements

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

### Requirement: Un screening, un commit, un epoch, un nom

Le parent SHALL fixer, une fois par screening, le commit du dépôt des politiques, l'epoch des
ordres de remédiation et l'identifiant `run` écrit sur les lignes du journal ; il SHALL passer ces
trois valeurs à chaque enfant. Chaque enfant MUST extraire le dépôt à ce commit, pas à la tête de
sa branche.

#### Scenario: Le dépôt avance pendant le screening

- **GIVEN** un screening dont le parent a fixé le commit C
- **WHEN** un commit D est poussé avant que le dernier enfant extraie le dépôt
- **THEN** cet enfant juge avec les politiques et les jeux de règles de C

#### Scenario: Les lignes d'un screening se reconnaissent

- **GIVEN** un screening de deux politiques
- **WHEN** leurs journaux sont lus
- **THEN** toutes les lignes écrites par ce screening portent le même `run`, le nom du parent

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

### Requirement: Deux plafonds, posés par l'overlay

Le nombre d'enfants actifs à la fois et le nombre de jugements à la fois dans un enfant SHALL être
deux réglages distincts, posés par l'overlay. La base MUST les poser à 1 et à 1, et l'overlay
`kind` aussi.

#### Scenario: La base et le banc

- **WHEN** `deploy/base` et `deploy/kind` sont rendus par kustomize
- **THEN** les deux plafonds valent 1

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
