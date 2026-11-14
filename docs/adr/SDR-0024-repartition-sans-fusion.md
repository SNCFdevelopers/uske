---
adr: SDR-0024
slug: repartition-sans-fusion
title: Un verbe qui lance les deux outils, et un Workflow par politique qui écrit lui-même son journal
status: accepted
date: 2026-11-14
authors: [Tristan Rivoallan]
supersedes: [SDR-0021]
---

# Un verbe qui lance les deux outils, et un Workflow par politique qui écrit lui-même son journal

> Verdict `accepted` reçu de Tristan Rivoallan le 2026-11-14. Le raisonnement complet vit dans `openspec/changes/journal-stockage-objet/` (le
> change jumeau de la racine porte le design, D1 à D6 ; celui-ci la revue et les specs). Cet ADR
> reprend les décisions de SDR-0021 qui tiennent, et en retire la fusion.

## Context and Problem Statement

SDR-0021 a fait du screening dans le cluster un Workflow enfant par politique, sans volume
partagé. Le journal, sur un volume `ReadWriteOnce`, ne s'écrivait que par une étape de fusion :
un instantané des journaux pour les enfants, une archive de lignes par enfant, puis une fusion
sous verrou, qui laissait une marque `.pending-merge`. Trois coûts sont apparus. Une fusion en
échec bloquait le screening suivant jusqu'à un `argo retry` à la main. Une ligne écrite à la main
pendant le screening ne se voyait qu'à la fusion, donc après le placement que l'enfant avait
décidé sans elle. Et le journal du volume retardait sur le placement jusqu'à la fin.

Le stockage objet que SDR-0021 demandait déjà pour les artefacts sait écrire un objet seulement
s'il n'existe pas. Chaque enfant peut donc écrire lui-même le journal de sa politique
(SDR-0025). La fusion n'a plus d'objet.

## Considered Options

* **Garder la fusion** : écartée, pour les trois coûts ci-dessus.
* **Chaque enfant écrit son journal, avant de placer** : retenue.

## Decision Outcome

Reprises de SDR-0021, inchangées :

* `uske screen` est le seul verbe qui lance `regis` et `knock`. Il les lance par leur nom sur le
  `PATH`, ou par le préfixe de `USKE_REGIS_CMD` et `USKE_KNOCK_CMD`. Il ne lit d'eux que leurs
  fichiers et leur code de retour. Les sous-commandes d'étape restent sans outil.
* `uske` ne connaît pas git : ce qui doit suivre une écriture au journal passe par
  `USKE_AFTER_RECORD`.
* Dans le cluster, l'unité de travail est la politique : un `Workflow` enfant `uske-policy` par
  politique, chaque outil dans son image, et deux plafonds posés par l'overlay. Aucun volume
  n'est partagé entre les pods ; l'enfant passe son travail d'étape en étape par artefacts Argo.

Ce qui change :

* Chaque enfant lit et écrit le journal de sa seule politique, là où il vit (SDR-0025), à chaque
  étape `record`, avant tout placement qu'elle permet. Il n'y a plus d'instantané, d'archive de
  lignes, d'étape de fusion, de marque `.pending-merge` ni de verrou `uske-journal` : `uske
  snapshot`, `uske export` et `uske merge` disparaissent.
* Le verrou par politique, à travers tous les screenings, et l'interdiction de deux screenings
  simultanés sont la seule garantie qu'un journal n'a qu'un écrivain.
* Chaque écriture connaît le début de son `run` (`--since`, l'epoch du parent). Une ligne écrite
  depuis par un autre `run`, ou sans `run`, l'emporte : les lignes du `run` sur cette empreinte ne
  sont pas écrites, la commande le dit et sort en échec, avant le placement. Une ligne de
  placement, elle, s'écrit toujours : elle constate ce que le placeur a déjà fait.

### Consequences

* Bon : plus de fusion en souffrance ; une panne d'écriture reste dans sa politique.
* Bon : un conflit avec une ligne écrite pendant le screening se voit avant le placement, et non
  plus après.
* Bon : le journal ne retarde plus sur le placement.
* Coût : chaque enfant reçoit un droit d'écriture sur le journal, qu'avait seul le pod de fusion.
* Coût : sans compare-and-swap, deux écrivains sur une même politique écriraient chacun leur
  segment ; seuls les verrous l'empêchent.
* Ne décide ni le planificateur (`DEBT-07`), ni le support du journal, qui est SDR-0025.
