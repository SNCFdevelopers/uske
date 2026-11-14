# Proposition — Le journal dans le stockage objet, écrit directement par chaque enfant

Change jumeau de `oci/openspec/changes/journal-stockage-objet`. Celui-là porte le pourquoi à
l'échelle du dossier, le design technique et l'amendement à D-22 dans `reference`. Celui-ci porte
les specs et les tâches de `uske`.

Cadrage : conduit en session d'exploration le 2026-11-14, en cinq passes (la douleur : écriture et
lecture ; la porte des lignes écrites à la main : Git ; le stockage : Postgres dédié, puis stockage
objet ; le mode GitHub : inchangé ; le lieu des specs : ce change). Le budget du cadrage est épuisé,
donc `superpowers:brainstorming` n'est pas relancé. Détection : `product.md` et
`docs/architecture/arc42.md` présents ; la proposition des verdicts a été refusée le 2026-10-17 et
n'est pas reposée.

Objectif qualité : il sert **Contestabilité** (rang 2), car le versionnement du stockage montre
qu'aucune ligne n'a été modifiée ni supprimée, et **Exploitabilité** (rang 3), car il n'y a plus de
fusion en souffrance qui bloque le screening suivant. Il coûte à **Minceur** (rang 4) : `uske`
gagne un client S3.

## Why

Dans le cluster, aucun pod enfant ne partage de volume, si bien que le journal ne s'écrit que par
une fusion finale : instantané, copie par enfant, archive de lignes, puis fusion sous verrou et
marque `.pending-merge`. Une fusion qui échoue bloque le screening suivant jusqu'à un `argo retry`
à la main, et un conflit ne se voit qu'après le placement. Le stockage objet S3, déjà requis par
SDR-0021 pour les artefacts, sait écrire sous condition de version : chaque enfant peut écrire son
journal lui-même, avant de placer. Cela répond aussi à `DEBT-08` (le support du journal dans le
cluster), que SDR-0023 laissait ouverte.

## What Changes

- `--results` accepte un préfixe S3 (`s3://<bucket>/<préfixe>`) en plus d'un répertoire, avec la
  mêmes lignes : un fichier `<politique>.jsonl` dans un répertoire, des segments
  `<politique>/<clé>.jsonl` sous S3, et les rapports à `reports/<politique>/<empreinte>/<nom>.<ext>`.
- Sous S3, chaque écriture ajoute un segment immuable (`If-None-Match: *`) ; `uske` ne réécrit ni
  ne supprime jamais un segment.
- Une ligne écrite par un autre `run` depuis la première lecture d'un enfant l'emporte. Les lignes
  de l'enfant sur cette empreinte sont refusées et nommées, avant tout placement.
- Sur S3, `uske` refuse d'écrire dans un bucket dont le versionnement n'est pas activé.
- Nouvelle sous-commande `uske import` : elle verse au journal les lignes écrites à la main dans le
  dépôt des politiques (clôtures, réouvertures), datées de l'import, avec l'horodatage d'origine
  dans `ts_origin`. L'import est idempotent.
- Le `WorkflowTemplate` : l'import en première étape du parent, et chaque enfant écrit dans le
  préfixe S3. **BREAKING** (déploiement) : `uske snapshot`, `uske export`, `uske merge`, la marque
  `.pending-merge`, le paramètre `merge` des enfants et le PVC `uske-results` disparaissent.
- `uske decisions` lit un préfixe S3 comme un répertoire.

## Alternatives écartées

- `ne rien faire` : la fusion en souffrance continue de bloquer les screenings, et un conflit ne se
  voit qu'après le placement.
- `Postgres dédié` : un composant de plus à exploiter, ce que D-22 refuse, et une logique
  d'écriture distincte de celle du mode GitHub.
- `SQLite sur le PVC` : les enfants n'y ont pas accès (pas de `ReadWriteMany`, SDR-0021).
- `projection en lecture seule sur les JSONL` : elle règle la lecture, pas l'écriture.
- `un objet par ligne` : il n'y a plus de réécriture, mais `pending` et la règle d'ajout
  deviennent une liste suivie de N lectures, et l'ordre dépend des clés.
- `un backend Git dans uske` : SDR-0021 veut que `uske` ne connaisse pas git ; le mode GitHub garde
  son répertoire et `USKE_AFTER_RECORD`.

## Conception

`design` est dû : le changement est transverse (uske, manifestes, dossier), apporte une dépendance
externe nouvelle (un client S3) et une migration de données. Il vit dans le change jumeau,
`oci/openspec/changes/journal-stockage-objet/design.md`. Le `design.md` d'ici y renvoie, et ne
porte que ce qui est propre à `uske` : les ADR en vigueur et les sections arc42 touchées.

## Revue

Revue due : la surface d'attaque change (chaque enfant reçoit un droit d'écriture sur le journal,
qu'avait seul le pod de fusion), et la CLI distribuée change (`--results`, `uske import`, trois
sous-commandes retirées).

## Capabilities

### New Capabilities

- `journal-storage` : où vit le journal (répertoire ou préfixe S3), l'écriture sous condition de
  version, la ligne écrite par un autre `run` qui l'emporte, l'exigence d'un bucket versionné, et
  l'import des lignes écrites à la main.

### Modified Capabilities

- `screening-fan-out` : plus d'instantané, de fusion ni de volume ; chaque enfant écrit son journal
  dans le préfixe S3 avant de placer, et le parent importe d'abord les lignes écrites à la main.
- `decision-lookup` : `--results` peut être un préfixe S3 ; le message d'erreur ne renvoie plus au
  volume `uske-results`.

`screen-command` ne change pas d'exigence : ses règles sur `--results` restent vraies pour un
préfixe. `github-screening-workflow` non plus.

## Impact

- **Code** : `uske/results.py` (deux supports, segments immuables sous S3), `uske/cli.py` (`import`
  ajouté ; `snapshot`, `export` et `merge` retirés), `uske/merge.py` (supprimé, sa règle « l'autre
  `run` l'emporte » passe dans `results.py`), `uske/decisions.py`, `uske/screen.py` (copie des
  rapports).
- **Dépendance** : un client S3 (`boto3`, ou un client signé minimal ; à trancher dans les tâches).
- **Manifestes** : `deploy/base/workflowtemplate.yaml`, `deploy/base/storage-and-access.yaml`,
  `deploy/kind/artifacts.yaml` (versionnement du bucket), `deploy/kind/up.sh`.
- **ADR** : SDR-0024 remplace SDR-0021 sans sa fusion ; SDR-0025 décide du stockage du journal et
  ferme `DEBT-08`.
- **Tests** : `tests/test_merge.py` disparaît ; les tests de stockage tournent contre un faux S3
  qui honore `If-None-Match`, et un test de banc contre RustFS.
