## MODIFIED Requirements

### Requirement: L'ADR d'architecture désigne le document d'architecture

Le dépôt MUST porter un document d'architecture dans le dossier `docs/architecture/arc42/`, un fichier par section arc42 (`01-…` à `12-…`), et le trait `architecture.document` de l'ADR hérité d'architecture MUST le désigner. Le document MUST contenir une introduction dont les objectifs qualité sont ceux de `openspec/discovery.md`, dans le même ordre, et une section des décisions qui renvoie à chaque ADR portant un verdict.
Il MUST NOT présenter comme décidée une technologie qu'aucun ADR statué ne décide. Ses diagrammes de structure (contexte, briques, déploiement) MUST être des vues du modèle que décide un ADR statué, générées dans les sections ; un diagramme de structure dessiné à la main MUST NOT y figurer.

#### Scenario: Les objectifs du document et de la découverte divergent

- **GIVEN** un document d'architecture dont les objectifs qualité diffèrent de ceux de la découverte, par leur contenu ou leur ordre
- **WHEN** le document est relu
- **THEN** l'écart est relevé comme un constat critique et corrigé avant la fin du change

#### Scenario: Un ADR resté sans réponse

- **GIVEN** un ADR hérité resté `proposed`
- **WHEN** la section des décisions est rédigée
- **THEN** elle ne le présente pas comme une décision prise

#### Scenario: Une vue de structure dérive du modèle

- **GIVEN** un modèle modifié sans que ses vues soient réécrites dans les sections
- **WHEN** `make lint` s'exécute
- **THEN** il échoue en nommant chaque section en retard sur le modèle
