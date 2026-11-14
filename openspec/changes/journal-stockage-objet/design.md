Sections arc42 touchées (`docs/architecture/arc42.md`, dans la même merge request) : *Solution
Strategy* (ligne *Persistence*), *Deployment View* (le PVC `uske-results` disparaît, le bucket
versionné apparaît), *Risks and Technical Debts* (`RISK-01`, `DEBT-08`).

## Context

Le design technique de ce change est dans le change jumeau,
`oci/openspec/changes/journal-stockage-objet/design.md`, décisions D1 à D6 : des segments
immuables, un par écriture ; deux supports dans `uske` (répertoire et S3) ; les
rapports dans le bucket avant la ligne ; l'import des lignes écrites à la main, daté de l'import ;
les identifiants S3 des enfants ; un bucket versionné. Ce document ne le recopie pas. Il ne porte
que ce qui est propre à `uske` : les ADR en vigueur, et ce que dit `arc42.md`.

État que `arc42.md` constate aujourd'hui :

- *Persistence* : « un fichier JSON Lines par politique, en ajout seul, sur un volume que seule la
  fusion écrit » ; pour le stockage lui-même, **aucun ADR** (`DEBT-08`).
- `RISK-01` (élevé) : le journal vit sur un volume sans historique. Une écriture directe réécrit une
  ligne sans que rien ne le voie, et l'objectif Contestabilité promet « aucune ligne modifiée »
  sans moyen de le prouver hors de `uske`.

ADR en vigueur (acceptés, non remplacés) qui contraignent ce change : SDR-0016 (vocabulaire du
journal, avance seule), SDR-0018 (`run` sur chaque ligne), SDR-0021 (`uske screen`, un Workflow
par politique, la fusion), SDR-0023 (le journal sur une branche hors du cluster).

## Goals / Non-Goals

**Goals:**

- Fermer `DEBT-08` par un ADR qui décide du stockage du journal dans le cluster, options écartées
  comprises.
- Réduire `RISK-01` : le versionnement du bucket rend « aucune ligne modifiée » vérifiable hors de
  `uske`, par l'historique des versions de l'objet.

**Non-Goals:**

- Toucher au mode GitHub (SDR-0023), ni à son stockage sur une branche.
- Changer le vocabulaire du journal (SDR-0016). Le seul ajout est la clé `ts_origin` sur une ligne
  importée.

## Decisions

Les décisions techniques sont celles du design jumeau. S'y ajoute leur cohérence avec les ADR en
vigueur :

- **SDR-0016** tient : la règle d'ajout est inchangée, et l'import date une ligne de son import
  pour qu'elle avance (D4 du jumeau) au lieu d'exempter les lignes manuelles de la règle.
- **SDR-0018** tient : `run` reste sur chaque ligne, et la règle « une ligne d'un autre `run`
  l'emporte » s'appuie dessus.
- **SDR-0021** est en partie remplacé : « une étape de fusion (`uske merge`), seule à monter le
  journal » et « sur une copie du journal de sa politique » ne tiennent plus. Le reste tient :
  `uske screen` seul à lancer les outils, `uske` ne connaît pas git, un Workflow par politique,
  aucun volume partagé (renforcé : plus aucun volume).
- **SDR-0023** tient sans changement.

## Risks / Trade-offs

Ceux du design jumeau. Un seul est propre à `uske` :

- [`RISK-01` n'est réduit que si l'exploitant garde le versionnement actif] -> `uske` refuse
  d'écrire dans un bucket non versionné (spec `journal-storage`). L'effacement d'une version reste
  possible pour qui administre le bucket : `RISK-01` passe d'élevé à moyen, il ne se ferme pas sans
  Object Lock.

## Migration Plan

Celui du design jumeau, en quatre étapes avec retour arrière. Côté `uske`, la bascule du
`WorkflowTemplate` et la suppression de `uske snapshot`, `uske export` et `uske merge` arrivent
dans la même version : un parent ancien qui appellerait une sous-commande retirée échoue avant de
créer un enfant.

## Open Questions

- **Deux ADR, une décision chacun** (section ADR de `tasks.md`) : SDR-0024 remplace SDR-0021
  (`supersedes: [SDR-0021]`) en reprenant ce qui tient sans la fusion ; SDR-0025 décide du stockage
  du journal dans le cluster et ferme `DEBT-08`, options écartées comprises (Postgres dédié,
  SQLite sur le PVC, un objet réécrit sous `If-Match`, des segments par mois, un support Git dans
  `uske`).
- **Object Lock ou le versionnement seul** : la réponse fixe le niveau final de `RISK-01` (moyen,
  ou fermé). Elle est sans effet sur les specs.
