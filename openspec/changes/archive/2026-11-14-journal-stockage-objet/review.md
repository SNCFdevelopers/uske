# Review

Revue due (ligne « Revue » de `proposal.md`) : une surface d'attaque touchée et une CLI distribuée
qui change. Lus : `proposal.md`, les trois deltas de `specs/`, `design.md` et le design jumeau
(`oci/openspec/changes/journal-stockage-objet/design.md`).

## Grilles retenues

- **Ingénierie** : la migration et la suppression de la fusion font plus d'une MR, et le plan de
  migration (design jumeau) a quatre étapes. `/plan-eng-review` n'est pas installé dans cette
  session : la grille est passée à la main.
- **DevEx** : la CLI se consomme (`--results s3://`, `uske import`, trois sous-commandes
  retirées). `/plan-devex-review` n'a pas été lancé, faute d'accord demandé ; la grille est passée
  à la main.
- **Contrôle** : le livrable refuse (bucket non versionné, ligne d'un autre `run`, trois refus
  d'écriture).
- **Design** : sans objet, rien ne se regarde.

## Findings et traitement

| # | Grille · dimension | Finding | Sévérité | Traitement |
| --- | --- | --- | --- | --- |
| 1 | Ingénierie · coût de stockage | Réécrire l'objet entier dans un bucket versionné garde **une copie complète du journal par écriture** : le volume stocké croît comme le carré du nombre de lignes. Ordre de grandeur, avec des lignes de 370 octets (fixture `redis-7`) et 1 000 lignes écrites en 1 000 écritures par politique et par an : environ 185 Mo de versions par politique et par an, soit environ 1,8 To pour 10 000 politiques (SDR-0021). Une règle de cycle de vie qui expire les anciennes versions détruit la preuve que sert le versionnement (Contestabilité, `RISK-01`). | **Élevée** | **Tranché le 2026-11-14 : option (a), des segments immuables.** D1 du design jumeau et l'exigence « Une écriture ajoute un segment et n'en réécrit aucun » de `journal-storage` sont réécrites. Le volume devient linéaire, et la lecture coûte une `LIST` et un `GET` par segment (plafond consigné en D1). |
| 2 | Contrôle · droits | Les enfants écrivent avec le secret du dépôt d'artefacts (`uske-artifacts` dans `kind`), qui couvre tout le bucket : un enfant compromis peut réécrire le journal d'une autre politique, ou la base `grype-db/current.json`. Le versionnement garde la version précédente lisible, mais rien ne signale la réécriture. | Moyenne | Dans `tasks` : un secret distinct pour le journal, limité au préfixe du journal quand le stockage le permet (une politique IAM de bucket) ; sinon, consigner l'écart comme un risque dans `arc42.md`. `If-None-Match: *` (finding 1) empêche en plus `uske` d'écraser un segment, mais pas un enfant compromis qui écrit sans condition. |
| 3 | Ingénierie · état entre étapes | `journal-storage` demandait « le point du journal atteint à la première lecture de ce `run` ». Dans l'enfant, `pending`, `record`, `approve` et `place` sont des pods distincts, et rien ne disait comment ce point passait de l'un à l'autre. | Moyenne | **Traité dans la spec** : le repère devient l'heure de début du `run` (`--since`), que le parent fixe une fois et passe à chaque enfant en paramètre, comme `run` et `epoch`. Les verrous excluent tout autre `run` entre ce début et la première lecture, donc la fenêtre est la même. Sans `--since`, l'étape échoue. |
| 4 | Contrôle · entrée invalide | `uske import` lit des fichiers écrits à la main ; la spec ne dit pas ce que fait une ligne illisible, sans `ts`, ou d'un état inconnu. | Moyenne | Ajouter à `journal-storage`, dans `tasks` : une ligne invalide fait échouer l'import sans rien écrire, en nommant le fichier et la ligne (la même rigueur que `decision-lookup`). |
| 5 | Contrôle · vérification | La vérification du versionnement suppose le droit `s3:GetBucketVersioning` et sa prise en charge par RustFS et par le stockage de production. Même hypothèse pour `If-None-Match: *` sur `PUT` et pour l'ordre lexicographique de `ListObjectsV2` (risque du design jumeau). | Moyenne | Première tâche : un test contre RustFS des trois primitives, avant tout code de support. Un échec rouvre D1. |
| 6 | DevEx · rupture | `uske snapshot`, `uske export` et `uske merge` disparaissent. Elles ne servent que le `WorkflowTemplate`, qui ne fait pas partie de l'interface publique de SDR-0023 (`extra-screen.yml`). | Basse | Dans `tasks` : une entrée **BREAKING** au CHANGELOG, et le `WorkflowTemplate` livré dans la même version que la suppression. Pas de dépréciation. |
| 7 | DevEx · prise en main | `uske decisions --results s3://…` depuis un poste demande `AWS_*` et `AWS_ENDPOINT_URL`. L'erreur d'identifiants absents doit le dire, sinon c'est une trace du client S3. | Basse | Dans `tasks` : un message `error:` qui nomme les variables attendues, et une section dans `docs/how-to/operate.md`. |
| 8 | Ingénierie · Minceur | Le client S3 : `boto3` pèse lourd ; une signature SigV4 écrite à la main est mince, mais c'est du code de sécurité maison. | Basse | `boto3`, pour la sûreté (rang 1) avant la Minceur (rang 4). Décision consignée dans le nouvel ADR. |

## Critère d'achèvement

Le finding 1 est tranché et ses conséquences sont écrites : `tasks` peut s'écrire. Les findings 2
à 8 deviennent des tâches. Le finding 5 est la première tâche :
un échec rouvre la revue.
