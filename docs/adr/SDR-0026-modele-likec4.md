---
adr: SDR-0026
slug: modele-likec4
title: Les diagrammes de structure, vues d'un modèle LikeC4 ; le reste en Mermaid
status: accepted
date: 2026-12-09
authors: [Tristan Rivoallan]
supersedes: []
---

# Les diagrammes de structure, vues d'un modèle LikeC4 ; le reste en Mermaid

> Verdict `accepted` reçu de Tristan Rivoallan le 2026-12-09. Le raisonnement complet vit dans le change racine `oci/openspec/changes/architecture-arc42-likec4` (D1 à D6) et dans son jumeau `openspec/changes/architecture-arc42-likec4`.

## Context and Problem Statement

Le document d'architecture portait quatre diagrammes de structure (contexte, briques, deux déploiements) dessinés à la main en Mermaid. Rien ne les liait entre eux : un bloc renommé dans l'un restait dans l'autre. Le change racine `adopt-ontrack-engineering` fait vérifier l'ADR-0010 d'ontrack-engineering, qui recommande un modèle LikeC4 et Mermaid pour le reste, et la spec `repository-method` interdit de présenter comme décidée une technologie qu'aucun ADR statué ne décide.

## Considered Options

* **Mermaid à la main** (l'existant) : écartée ; une source par diagramme, qui dérive.
* **Structurizr** : écartée ; le dossier `reference/` et les deux autres dépôts du trio passent à LikeC4.
* **LikeC4, vues écrites en Mermaid dans les sections** : retenue.

## Decision Outcome

* Les diagrammes de structure (sections 3, 5 et 7) sont des vues du modèle LikeC4 de `docs/architecture/model/`. `make views` les écrit dans les sections, en Mermaid, entre des marqueurs `likec4:<vue>` ; `make lint` échoue si elles dérivent du modèle. Un bloc généré ne se modifie pas à la main.
* Les séquences et les flux (sections 6 et 8) restent en Mermaid, dessinés à la main : ils ne sont pas de la structure.
* La CLI LikeC4 est une devDependency verrouillée de `docs/architecture/package.json`, installée sans scripts d'installation.

### Consequences

* Bon : un élément renommé dans le modèle l'est dans toutes les vues ; GitHub affiche toujours les diagrammes, sans outil.
* Mauvais : Node entre dans l'outillage de lint ; l'export n'affiche que les titres des éléments, si bien que la technologie d'un bloc s'écrit dans son titre.
* Neutre : quand `adopt-ontrack-engineering` importe l'ADR-0010 d'ontrack-engineering, celui-ci reprend cette décision ; cet ADR passera alors en `superseded`.
