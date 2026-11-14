# journal-storage Specification

## Purpose
Ce que garantit le support du journal, dans un répertoire comme sous un préfixe S3 : les mêmes
lignes dans le même ordre ; sous S3, des segments immuables qu'aucune écriture ne réécrit, dans un
bucket versionné ; une ligne écrite par un autre `run` depuis le début de celui-ci qui l'emporte
avant tout placement, sauf sur une ligne de placement, qui constate un fait ; et les lignes écrites
à la main, qui n'entrent que par le dépôt des politiques.

## Requirements

### Requirement: Le journal vit dans un répertoire ou en segments sous un préfixe S3

Toute sous-commande qui prend `--results` SHALL accepter un répertoire ou un préfixe
`s3://<bucket>/<préfixe>`. Dans un répertoire, le journal d'une politique SHALL être le fichier
`<politique>.jsonl`. Sous un préfixe S3, il SHALL être l'ensemble des segments
`<politique>/<clé>.jsonl`, lus dans l'ordre de leur clé et mis bout à bout ; la clé SHALL commencer
par l'horodatage UTC de l'écriture, à la microseconde, puis porter le `run` et un aléa. Les
rapports SHALL vivre à `reports/<politique>/<empreinte>/<nom>.<ext>` sur les deux supports, et une
ligne SHALL citer son rapport par un chemin relatif à `--results`. Les identifiants et le point
d'accès S3 SHALL se lire dans les variables d'environnement standard du client S3
(`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL`). Les deux supports MUST rendre
les mêmes lignes dans le même ordre pour les mêmes écritures.

#### Scenario: Le même screening sur les deux supports

- **GIVEN** la même politique, les mêmes verdicts et le même `--epoch`
- **WHEN** `uske screen` tourne une fois avec `--results <répertoire>`, une fois avec
  `--results s3://uske/results`
- **THEN** les lignes du journal lues sur les deux supports sont les mêmes, dans le même ordre, et
  chaque `report` cité existe sous le support où il est cité

### Requirement: Une écriture ajoute un segment et n'en réécrit aucun

Une écriture au journal d'une politique SHALL lire le journal en entier, calculer les lignes à
ajouter par la règle d'ajout de toujours (ajout seul ; une ligne qui répète le dernier état d'une
empreinte, ou qui précède sa dernière ligne, n'est pas écrite), puis, sous S3, écrire ces lignes en
un **nouveau** segment avec `If-None-Match: *`, et dans un répertoire, les ajouter au fichier sous
un verrou de fichier. Une écriture qui ne garde aucune ligne MUST NOT créer de segment. `uske` MUST
NOT réécrire ni supprimer un segment existant. Un `PUT` refusé (segment déjà présent, ou stockage
injoignable) MUST faire sortir la commande avec le code 1, et MUST NOT laisser placer ce que ces
lignes approuvaient.

#### Scenario: Deux écritures, deux segments

- **GIVEN** un journal sous S3 qui porte un segment
- **WHEN** une étape `record` puis une étape `approve` du même enfant écrivent chacune une ligne
- **THEN** le préfixe de la politique porte trois segments, le premier inchangé, et le journal lu
  rend les trois lignes dans l'ordre des écritures

#### Scenario: Le stockage refuse l'écriture

- **GIVEN** un stockage injoignable
- **WHEN** `uske screen` consigne le verdict sain d'une empreinte
- **THEN** la commande sort avec le code 1, et le placeur ne reçoit aucun `--apply-plan`

#### Scenario: Rejouer une étape

- **GIVEN** une étape `record` qui a déjà écrit ses lignes
- **WHEN** elle est rejouée par `argo retry` sur les mêmes entrées
- **THEN** aucune ligne n'est gardée, et aucun segment n'est créé

### Requirement: Une ligne écrite par un autre run depuis son début l'emporte

Une commande qui écrit pour un `run` SHALL connaître l'heure de début de ce `run` : `--since`, que
le parent d'un screening fixe une fois et passe à chaque enfant, ou, pour `uske screen`, l'heure à
laquelle la commande démarre. Sans `--since`, une sous-commande d'étape qui écrit pour un `run` MUST
échouer plutôt que la deviner. Une ligne du journal dont le `ts` est postérieur à ce début, sans
`run` ou d'un autre `run`, SHALL l'emporter : l'écriture MUST NOT ajouter les lignes de ce `run` sur
cette empreinte ; elle SHALL nommer sur sa sortie d'erreur chacune d'elles avec la politique,
l'empreinte, l'état, la raison et la date de la ligne qui l'emporte ; elle SHALL écrire les autres
lignes, puis MUST sortir avec le code 1. Les lignes d'un même `run`, celles que `uske import` écrit
pour lui comprises, ne sont jamais un conflit entre elles. Une ligne de placement (qui porte
`placed`) constate un fait, le placeur ayant déjà placé l'image : elle MUST être écrite même quand
une autre ligne l'emporte sur son empreinte, pour que le journal reste fidèle au registre.

#### Scenario: Une quarantaine écrite pendant le jugement

- **GIVEN** un enfant du `run` R commencé à 05:00, puis une ligne `quarantine` sur l'empreinte D
  écrite sans `run` à 05:10
- **WHEN** l'enfant consigne à 05:20 un verdict sain sur D et un sur l'empreinte E
- **THEN** la ligne sur E est écrite, celle sur D ne l'est pas, la sortie d'erreur nomme D et la
  quarantaine, et la commande sort avec le code 1 avant tout placement

#### Scenario: Deux étapes du même run

- **GIVEN** une étape `record` du `run` R qui a écrit sur D
- **WHEN** une étape suivante du même `run` écrit une ligne de placement sur D
- **THEN** la ligne est écrite

#### Scenario: Un placement constaté après une ligne qui l'emporte

- **GIVEN** un enfant du `run` R commencé à 05:00, une ligne `quarantine` sur D écrite sans `run`
  à 05:10, et le placeur qui a déjà placé D
- **WHEN** l'étape `record-applied` écrit à 05:20 la ligne de placement de D
- **THEN** la ligne de placement est écrite, et aucune ligne n'est refusée pour elle

#### Scenario: Une étape sans début

- **GIVEN** une étape `record` lancée avec `--run R` et sans `--since`
- **WHEN** elle doit écrire une ligne
- **THEN** elle sort avec le code 1 sans rien écrire

### Requirement: Sur S3, le bucket est versionné

Avant sa première écriture sous un préfixe S3, une commande SHALL vérifier que le versionnement du
bucket est activé, et MUST échouer avec `error:` et le code 1, sans rien écrire, s'il ne l'est pas
ou si la vérification est refusée. `uske` ne réécrit aucun segment : une version de plus n'apparaît
que si un autre que `uske` a écrasé ou supprimé un segment, et elle le rend visible.

#### Scenario: Un bucket sans versionnement

- **GIVEN** un bucket dont le versionnement est suspendu
- **WHEN** `uske screen --results s3://<ce bucket>/results` doit consigner un verdict
- **THEN** la commande écrit `error:` en nommant le bucket et le versionnement, sort avec le
  code 1, et n'écrit ni rapport ni ligne

### Requirement: Les lignes écrites à la main entrent par le dépôt des politiques

`uske import --policies <dépôt> --results <support>` SHALL lire, pour chaque politique, les lignes
du fichier `<politique>.journal.jsonl` placé à côté d'elle dans le dépôt, et les verser au journal
de cette politique, en un seul segment. Chaque ligne importée SHALL recevoir comme `ts`
l'heure de l'import, le `run` passé à `uske import`, et garder son horodatage d'origine dans `ts_origin`. Une ligne dont l'empreinte,
l'état, la raison et le `ts_origin` sont déjà au journal MUST NOT être importée de nouveau.
`uske import` MUST NOT lire ni écrire autre chose que ces fichiers et le journal ; elle ne connaît
pas git, et lit le dépôt tel qu'il est extrait.

#### Scenario: Une clôture approuvée pendant un screening

- **GIVEN** une ligne d'abandon sur D, au `ts` de 09:00, fusionnée dans le dépôt à 09:30, et une
  ligne `quarantine` sur D écrite par un screening à 09:10
- **WHEN** le screening suivant importe à 10:00
- **THEN** la ligne d'abandon est au journal avec `ts` 10:00 et `ts_origin` 09:00, et c'est le
  dernier état de D

#### Scenario: Importer deux fois

- **GIVEN** un import déjà fait au même commit
- **WHEN** `uske import` est relancée
- **THEN** aucune ligne n'est ajoutée
