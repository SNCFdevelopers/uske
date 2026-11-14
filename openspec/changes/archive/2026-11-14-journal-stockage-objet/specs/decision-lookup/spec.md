## MODIFIED Requirements

### Requirement: Lire le journal ne le modifie jamais, et dit ce qu'il a lu

`uske decisions` MUST NOT écrire, réécrire ni créer aucun fichier ni objet sous `--results`, qui
est un répertoire ou un préfixe S3 (`journal-storage`). Dans un répertoire, elle lit les `*.jsonl` du premier niveau, sans
descendre dans les sous-répertoires ; le nom d'un fichier, sans `.jsonl`, est le nom de sa
politique (son `metadata.name`). Sous un préfixe S3, elle lit les segments de chaque
`<politique>/`, hors `reports/`, dans l'ordre de leur clé. `--policy-name` restreint la
lecture au journal de ce nom : la commande tourne là où le dépôt de politiques n'est pas, et ne
demande donc aucun fichier de politique. La commande SHALL écrire sur la sortie d'erreur chaque
journal lu et son nombre de lignes. Un `--results` absent ou sans aucun `*.jsonl` MUST faire
échouer la commande avec `error:`, le code 1 et un rappel que `--results` est le répertoire ou le
préfixe S3 où vivent les journaux ; un nom de politique inconnu MUST la faire échouer en listant
les noms présents. « Aucune décision » et « rien n'a été lu » ne se confondent pas.

#### Scenario: Une lecture laisse le journal intact

- **GIVEN** un répertoire de résultats qui contient deux journaux et un sous-répertoire `reports/`
- **WHEN** `uske decisions --results <dir>` est lancée
- **THEN** le contenu et la date de modification des deux journaux sont inchangés
- **AND** les décisions des deux politiques figurent dans la sortie
- **AND** la sortie d'erreur nomme les deux journaux et leur nombre de lignes, et rien sous `reports/`

#### Scenario: Une lecture sous un préfixe S3

- **GIVEN** un préfixe S3 qui porte les segments de deux politiques et des rapports sous `reports/`
- **WHEN** `uske decisions --results s3://uske/results` est lancée
- **THEN** aucun segment n'est créé, réécrit ni supprimé, et les décisions des deux politiques figurent
  dans la sortie

#### Scenario: Une seule politique, par son nom

- **GIVEN** la fixture `redis-7` et un second journal dans le même répertoire
- **WHEN** `uske decisions --policy-name a-4711-redis-7` est lancée
- **THEN** seules les décisions de `a-4711-redis-7` figurent dans la sortie

#### Scenario: Un nom de politique inconnu

- **GIVEN** la fixture `redis-7`
- **WHEN** `uske decisions --policy-name redis-7` est lancée
- **THEN** la commande sort avec le code 1 et la sortie d'erreur nomme `a-4711-redis-7` parmi les
  noms présents

#### Scenario: Rien à lire

- **GIVEN** un répertoire de résultats sans aucun `*.jsonl`
- **WHEN** `uske decisions --results <dir>` est lancée
- **THEN** la commande écrit `error:` sur la sortie d'erreur et sort avec le code 1
