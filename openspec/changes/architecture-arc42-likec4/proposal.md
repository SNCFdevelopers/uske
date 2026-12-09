# Proposition — Le document d'architecture en douze sections, ses diagrammes de structure tirés d'un modèle LikeC4

Change jumeau de `oci/openspec/changes/architecture-arc42-likec4`. Celui-là porte le pourquoi à l'échelle du trio et le design (D1 à D6) ; celui-ci porte le delta de spec et l'ADR d'`uske`.

Détection : `.nanopm/wiki/docs/product.md` présent ; aucun SDR en `proposed` ; `docs/architecture/arc42.md` disparaît dans ce change même, remplacé par le dossier `docs/architecture/arc42/`. La détection de la méthode, qui cherche ce fichier, proposera désormais à tort le document d'architecture : c'est une limite de surdesrails, que remplace ontrack-engineering (change racine `adopt-ontrack-engineering`).

Objectif qualité : il ne sert aucun objectif de la section 1 ; il prépare la vérification d'ontrack-engineering (ADR-0010), qui exige les douze fichiers et un modèle.

## Why

Le change racine `adopt-ontrack-engineering` fait vérifier en CI l'ADR-0010 d'ontrack-engineering : douze fichiers `docs/architecture/arc42/NN-*.md` et un modèle LikeC4. La spec `repository-method` d'`uske` fixe le chemin `docs/architecture/arc42.md` et interdit de présenter comme décidée une technologie qu'aucun ADR statué ne décide : LikeC4 n'en a aucun.

## What Changes

- `docs/architecture/arc42.md` est éclaté en douze fichiers sous `docs/architecture/arc42/`, sans réécriture ; sa section 12 passe dans `docs/glossary.md`.
- Les quatre diagrammes de structure (sections 3, 5 et 7) deviennent des vues d'un modèle LikeC4 (`docs/architecture/model/`), écrites dans les sections en Mermaid par `make views` ; `make lint` échoue si elles dérivent du modèle.
- La CLI LikeC4 entre en devDependency verrouillée, dans `docs/architecture/package.json`, installée par `make ci-tools`.
- `SDR-0026` décide du modèle LikeC4 et des diagrammes Mermaid.
- La spec `repository-method` suit : le dossier au lieu du fichier, et le modèle décidé par un ADR.

## Alternatives écartées

- Garder le fichier unique : le check d'ADR-0010 exige un fichier par section.
- Garder les diagrammes Mermaid dessinés à la main : l'ADR-0010 demande que les vues de structure viennent d'un modèle, pour qu'un diagramme n'ait qu'une source.
- Attendre `adopt-ontrack-engineering` pour décider LikeC4 : le change racine place ce change avant le job bloquant ; sans `SDR-0026`, la spec serait violée entre les deux.

## Capabilities

### New Capabilities

Aucune.

### Modified Capabilities

- `repository-method` : le document d'architecture est le dossier `docs/architecture/arc42/` ; ses diagrammes de structure sont des vues d'un modèle qu'un ADR statué décide.

## Impact

- **Docs** : `docs/architecture/` (douze sections, `model/`, `embed_views.py`, `package.json` et son lock), `docs/glossary.md`, liens de `README.md`, `CONTRIBUTING.md`, `docs/explanation/how-it-works.md`.
- **Outillage** : `Makefile` (`ci-tools`, `lint`, `views`).
- **ADR** : `SDR-0026` créé ; `SDR-0003` et `SDR-0022` citent encore `docs/architecture/arc42.md` dans leur corps, qui est gelé : leur remplacement viendra avec `adopt-ontrack-engineering`.

Conception : aucune condition, pas de `design.md` (le design vit dans le change racine).

Revue : aucune, pas de `review.md` (aucune décision coûteuse ni irréversible, aucune surface d'attaque touchée).
