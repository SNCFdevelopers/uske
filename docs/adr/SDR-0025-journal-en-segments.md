---
adr: SDR-0025
slug: journal-en-segments
title: Dans le cluster, le journal en segments immuables sous un préfixe S3 versionné
status: accepted
date: 2026-11-14
authors: [Tristan Rivoallan]
supersedes: []
---

# Dans le cluster, le journal en segments immuables sous un préfixe S3 versionné

> Verdict `accepted` reçu de Tristan Rivoallan le 2026-11-14. Le raisonnement complet vit dans `openspec/changes/journal-stockage-objet/` :
> design du change jumeau de la racine (D1 à D6), revue (`review.md`), specs `journal-storage`,
> `screening-fan-out` et `decision-lookup`. Ferme `DEBT-08`.

## Context and Problem Statement

SDR-0016 fixe le vocabulaire du journal, SDR-0023 son support hors du cluster (une branche du
dépôt appelant). Dans le cluster, rien ne décidait du support (`DEBT-08`) : un fichier JSON Lines
par politique, sur un volume `ReadWriteOnce` que seule la fusion écrivait (SDR-0021). Ce volume
n'a pas d'historique : une écriture directe réécrit une ligne sans que rien ne le voie, et
l'objectif Contestabilité promet « aucune ligne modifiée » sans moyen de le prouver (`RISK-01`).
Les enfants, qui ne partagent aucun volume, ne peuvent pas l'écrire eux-mêmes (SDR-0024).

## Considered Options

* **Le fichier sur un volume, écrit par une fusion** (l'existant) : écartée ; pas d'historique,
  et la fusion que SDR-0024 retire.
* **Postgres dédié** : écartée ; un composant de plus à exploiter, ce que la décision D-22 du
  dossier refuse, et une logique d'écriture distincte du mode GitHub.
* **SQLite sur le volume** : écartée ; les enfants n'ont pas accès au volume (pas de
  `ReadWriteMany`).
* **Un objet par politique, réécrit sous condition d'ETag** : écartée ; dans un bucket versionné,
  chaque écriture garde une copie complète, et le volume stocké croît comme le carré du nombre de
  lignes (environ 1,8 To par an pour 10 000 politiques, `review.md`, finding 1).
* **Un objet par mois** : écartée ; le même coût, divisé.
* **Des segments immuables, un par écriture** : retenue.

## Decision Outcome

* Dans le cluster, le journal d'une politique est l'ensemble des objets
  `<préfixe>/<politique>/<horodatage UTC à la microseconde>-<run>-<aléa>.jsonl`, lus dans l'ordre
  de leur clé. Chaque écriture ajoute un segment, seulement s'il n'existe pas
  (`If-None-Match: *`). `uske` ne réécrit ni ne supprime jamais un segment.
* Le préfixe vit dans le stockage objet que SDR-0021 demandait déjà pour les artefacts : aucun
  composant de plus. Les rapports y vivent aussi, sous `reports/`, déposés avant la ligne qui les
  cite.
* Le bucket doit être versionné : `uske` refuse d'y écrire sinon. Comme rien n'y est réécrit, une
  version de plus ne paraît que si un autre que `uske` a écrasé ou supprimé un segment.
* Les lignes écrites à la main (clôtures, réouvertures) entrent par le dépôt des politiques
  (`<politique>.journal.jsonl`, par une demande de fusion approuvée, D-29 du dossier) : la
  première étape du parent les importe, datées de l'import, l'heure d'origine gardée dans
  `ts_origin`, une fois chacune.
* Hors du cluster, rien ne change (SDR-0023) : un répertoire, un fichier par politique.

### Consequences

* Bon : `DEBT-08` est fermée ; `RISK-01` passe de élevé à moyen, puisqu'un écrasement ou une
  suppression laisse une version visible.
* Bon : le volume stocké croît comme le journal, pas comme son carré.
* Coût : un administrateur du bucket peut encore supprimer des versions ; Object Lock fermerait
  `RISK-01`, s'il est offert par le stockage de production.
* Coût : lire le journal coûte une liste et une lecture par segment ; à quelques milliers de
  segments par politique, un compactage s'écrira.
* Coût : `uske` dépend de `boto3`. La sûreté (rang 1) passe avant la minceur (rang 4) : une
  signature S3 écrite à la main serait du code de sécurité maison.
* Coût : l'ordre des segments suit l'horloge de chaque pod ; les étapes sont espacées de
  secondes, et la règle d'ajout garde par l'horodatage.
* Coût : en production, un bucket durable et versionné à obtenir de l'exploitant ; sur le banc,
  un seul jeu de clés pour les artefacts et le journal, RustFS n'ayant pas de politique par
  préfixe.
