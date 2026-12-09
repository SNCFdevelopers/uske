# Plan — architecture-arc42-likec4

## Plan de documentation

| Chemin | Quadrant | Destinataire | Geste |
| --- | --- | --- | --- |
| `docs/architecture/arc42.md` | — | qui change `uske`, souvent un agent | supprimée |
| `docs/architecture/arc42/01-…` à `12-…` | — | qui change `uske`, souvent un agent | créées, par déplacement |
| `docs/architecture/model/*.c4` | — | qui change `uske`, souvent un agent | créées |
| `docs/glossary.md` | référence | lecteur public de la documentation | créée, depuis la section 12 |
| `docs/adr/SDR-0026-modele-likec4.md` | — | qui change `uske` | créée |
| `README.md`, `CONTRIBUTING.md`, `docs/explanation/how-it-works.md` | — / — / explication | lecteur public, contributeur | modifiées (liens) |

## ADR

- Relus au corps : `SDR-0003` (porte `architecture.document: arc42`, dont le corps cite le fichier unique, gelé) ; `SDR-0019` (`docs.tool: aucun`, qui n'interdit pas un outil de lint) ; `SDR-0022` (cite le fichier unique, gelé).
- Créés : `SDR-0026`, le modèle LikeC4 et Mermaid pour le reste.

## 1. Le document en douze sections

- [x] 1.1 Éclater `docs/architecture/arc42.md` en `docs/architecture/arc42/01-…` à `12-…` ; vérifier que la somme des mots est inchangée (11 515) et que chaque lien relatif résout
- [x] 1.2 Verser la section 12 dans `docs/glossary.md` et la remplacer par un lien ; vérifier que les 33 lignes du tableau y sont et que ses liens résolvent

## 2. Le modèle et ses vues

- [x] 2.1 Écrire `docs/architecture/model/` (`specification.c4`, `model.c4`, `deployment.c4`, `views.c4`) ; vérifier que `npm exec --prefix docs/architecture -- likec4 validate docs/architecture/model` affiche `Valid`
- [x] 2.2 Remplacer les quatre diagrammes des sections 3, 5 et 7 par les marqueurs `likec4:context`, `blocks`, `cluster`, `runner`, et brancher `make views` et le contrôle de dérive dans `make lint` ; vérifier que `python3 docs/architecture/embed_views.py --check` sort en 1 après une modification du modèle, en 0 après `make views`
- [x] 2.3 Rendre les quatre vues avec Mermaid 11 ; vérifier qu'aucune n'échoue

## 3. Décision et liens

- [x] 3.1 Écrire `SDR-0026` et l'inscrire au journal de la section 9 ; vérifier que le décompte de la section (vingt-deux ADR) est juste
- [x] 3.2 Mettre à jour les liens de `README.md`, `CONTRIBUTING.md` et `docs/explanation/how-it-works.md` ; vérifier que `grep -rn "arc42\.md"` ne trouve plus que les corps gelés de `SDR-0003` et `SDR-0022`, le `CHANGELOG`, les changes archivés et ce change
- [x] 3.3 Lancer `make lint` et `make test` ; attendu : les deux passent
- [x] 3.4 Lancer `openspec validate architecture-arc42-likec4 --type change --strict` ; attendu : `Change 'architecture-arc42-likec4' is valid`
