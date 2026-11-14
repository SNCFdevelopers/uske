# Plan — journal-stockage-objet

> **Pour un agent qui exécute ce plan** : skill requise, `superpowers:subagent-driven-development`
> (recommandée) ou `superpowers:executing-plans`, tâche par tâche. Les cases `- [ ]` suivent
> l'avancement.

**But** : le journal d'une politique vit, dans le cluster, en segments immuables sous un préfixe S3
que chaque enfant écrit lui-même ; l'instantané, la fusion et le PVC `uske-results` disparaissent.

**Architecture** : la règle d'ajout de `uske/results.py` devient pure (`keep`, `overridden`). Un
module `uske/journal.py` porte deux supports : un répertoire (`DirStore`, le fichier
`<politique>.jsonl` de toujours) et S3 (`S3Store`, des segments `<politique>/<clé>.jsonl` écrits en
`If-None-Match: *`). `open_store(results)` choisit selon le schéma de `--results`. Le design est dans
`oci/openspec/changes/journal-stockage-objet/design.md` (D1 à D6) ; les exigences dans `specs/`.

**Pile** : Python 3.12, `uv`, `boto3`, pytest (couverture de branches ≥ 90 %, par fichier aussi),
Argo Workflows, kustomize, RustFS sur le banc `kind`.

**Conventions** : un commit par groupe, au format Conventional Commits, message en français (comme
`git log`). Les pages de `docs/` et `README.md` sont en anglais (SDR-0022) ; les ADR en français.
Pendant le travail : `uv run python -m pytest --no-cov -q <fichier>` ; à la fin de chaque groupe :
`make test`, qui doit afficher `Required test coverage of 90% reached`.

**Ordre** : le PVC `uske-results` n'est retiré qu'au groupe 13, après la migration et un screening
vérifié sur le banc. Avec un déploiement qui élague (`kubectl apply --prune`, Argo CD), retirer le
PVC des manifestes supprime le volume et ses données.

## Plan de documentation

| Chemin | Quadrant | Destinataire | Geste |
| --- | --- | --- | --- |
| `docs/how-to/operate.md` | guide | la responsable plateforme qui exploite `uske` dans le cluster | modifiée : la section *The workflow* (étapes `import`, plus d'`export` ni de `merge`, ligne 13), le bucket versionné à la place du volume, `uske decisions --results s3://…` avec `AWS_*`, et une section *Migrate the journal from the volume* (suspendre le `CronWorkflow`, lancer le `Job`, vérifier, revenir en arrière) |
| `docs/explanation/how-it-works.md` | explication | qui découvre `uske` et veut comprendre où vit le journal et pourquoi | modifiée : la section *Decisions* (lignes 103-105, « The file lives on a volume… the merge drops that line ») : des segments immuables, et pourquoi une ligne d'un autre `run` l'emporte avant le placement |
| `docs/architecture/arc42.md` | — | les mainteneurs | modifiée : *Solution Strategy* (*Persistence*), *Deployment View*, `RISK-01`, `DEBT-08` (design.md de ce change) |
| `docs/adr/SDR-0024-repartition-sans-fusion.md` | — | les mainteneurs et les changes suivants | créée (section ADR) |
| `docs/adr/SDR-0025-journal-en-segments.md` | — | les mainteneurs et les changes suivants | créée (section ADR) |
| `CHANGELOG.md` | — | qui met à jour `uske` | aucun geste à la main : release-please l'écrit depuis le commit `feat!` du groupe 8 |

Classement relu avec la skill `diataxis` (variante `uske`) :

- `docs/reference/screen-workflow.md` **n'est pas touchée** : c'est la référence du workflow
  GitHub (`extra-screen.yml`), que ce change laisse tel quel (SDR-0023).
- La section *The workflow* de `operate.md` mêle déjà des étapes (guide) et la liste des étapes du
  `WorkflowTemplate` (référence). Ce change y ajoute une étape et en retire deux sans changer sa
  forme ; la scission en une page de référence du `WorkflowTemplate` reste hors périmètre.
- Les options de `uske import` vivent dans son `--help` ; aucune page de référence de la CLI
  n'existe, et ce change n'en crée pas.
- La migration est une suite d'étapes pour qui l'exécute : un guide, dans `operate.md`, pas une
  explication.

## ADR

- Relus au frontmatter : SDR-0001 à SDR-0011 (hérités de la méthode), SDR-0016 à SDR-0023. Aucun
  n'est remplacé aujourd'hui, hors les remplacements que SDR-0017, SDR-0019, SDR-0020 et SDR-0022
  déclarent entre eux. Numéro le plus haut : SDR-0023 ; SDR-0014 et SDR-0015 sont réservés.
- Relus au corps :
  - SDR-0016, parce qu'il fixe le vocabulaire du journal et la règle « on n'avance que vers
    l'avant », que `keep` garde telle quelle ;
  - SDR-0018, parce que `run` sur chaque ligne fonde la règle « une ligne d'un autre `run`
    l'emporte » ;
  - SDR-0021, parce que sa décision « une étape de fusion, seule à monter le journal, sur une copie
    du journal de sa politique » ne tient plus ;
  - SDR-0023, parce que le mode GitHub garde son répertoire et sa branche, sans changement.
- À créer, **deux** ADR (la skill `architectural-decision-records` demande une décision par ADR) :
  - `SDR-0024-repartition-sans-fusion.md`, `supersedes: [SDR-0021]` : il reprend les décisions de
    SDR-0021 qui tiennent (`uske screen` seul à lancer les outils, `uske` ne connaît pas git, un
    Workflow enfant par politique, aucun volume partagé entre enfants) et en retire la fusion ;
  - `SDR-0025-journal-en-segments.md`, `supersedes: []` : le stockage du journal dans le cluster
    (segments immuables sous un préfixe S3 versionné, lignes écrites à la main entrant par le dépôt
    des politiques). Il ferme `DEBT-08`. `boto3`, `--since` et la clé de segment sont des détails
    d'implémentation : ils figurent dans ses conséquences, pas comme décisions.
- Le schéma `docs/adr/.mdschema.yml` n'accepte que `accepted` ou `rejected` : les deux ADR
  s'écrivent au groupe 11, le code conforme, et leur verdict se demande à la tâche 11.4.
- Forme : celle des SDR existants (frontmatter, *Context and Problem Statement*, *Considered
  Options*, *Decision Outcome*, *Consequences*), que la méthode impose (MADR, *Architecture
  Constraints* d'`arc42.md`). `.claude/skills/architectural-decision-records/preferences.md` porte
  désormais `preferred-style: madr-minimal`, choisi par le mainteneur le 2026-11-14 (tâche 11.1).

## 1. Le client S3 et les primitives du stockage (review.md, findings 5 et 8)

- [x] 1.1 Lancer `uv add 'boto3>=1.35.36'` (la première version qui accepte `IfNoneMatch` sur
  `put_object`). Vérifier : `grep boto3 pyproject.toml` affiche
  `dependencies = ["pyyaml>=6.0.2", "boto3>=1.35.36"]` (ou l'ordre qu'`uv` choisit).
- [x] 1.2 Créer `deploy/kind/s3-primitives.py` avec ce contenu exact :

  ```python
  """Check the three S3 primitives the journal needs (design D1), against AWS_ENDPOINT_URL."""
  import sys, uuid
  import boto3
  from botocore.config import Config
  from botocore.exceptions import ClientError

  bucket = sys.argv[1]
  s3 = boto3.client("s3", config=Config(s3={"addressing_style": "path"}))
  key = f"primitives/{uuid.uuid4().hex}"
  s3.put_object(Bucket=bucket, Key=key, Body=b"1", IfNoneMatch="*")
  try:
      s3.put_object(Bucket=bucket, Key=key, Body=b"2", IfNoneMatch="*")
      print("If-None-Match: NOT honoured")
  except ClientError as exc:
      code = exc.response["Error"]["Code"]
      print("If-None-Match: refused overwrite" if code in ("PreconditionFailed", "412") else f"If-None-Match: {code}")
  status = s3.get_bucket_versioning(Bucket=bucket).get("Status", "absent")
  print(f"versioning: {status}")
  for name in ("b", "a", "c"):
      s3.put_object(Bucket=bucket, Key=f"{key}-order/{name}", Body=b"")
  keys = [o["Key"][-1] for o in s3.list_objects_v2(Bucket=bucket, Prefix=f"{key}-order/")["Contents"]]
  print("list order: ok" if keys == ["a", "b", "c"] else f"list order: {keys}")
  ```

- [x] 1.3 Lancer le banc : `deploy/kind/up.sh`. Attendu : il finit sans erreur.
- [x] 1.4 Dans un second terminal : `kubectl -n uske port-forward deploy/artifacts 9000:9000`.
- [x] 1.5 Exporter les clés du banc :
  `export AWS_ACCESS_KEY_ID=$(kubectl -n uske get secret uske-artifacts -o jsonpath='{.data.accesskey}' | base64 -d)`,
  `export AWS_SECRET_ACCESS_KEY=$(kubectl -n uske get secret uske-artifacts -o jsonpath='{.data.secretkey}' | base64 -d)`,
  `export AWS_ENDPOINT_URL=http://localhost:9000 AWS_DEFAULT_REGION=us-east-1`.
- [x] 1.6 Activer le versionnement : `uv run python -c "import boto3; from botocore.config import
  Config; boto3.client('s3', config=Config(s3={'addressing_style': 'path'})).put_bucket_versioning(Bucket='uske',
  VersioningConfiguration={'Status': 'Enabled'})"`. Attendu : aucune sortie.
- [x] 1.7 Lancer `uv run python deploy/kind/s3-primitives.py uske`. Attendu, trois lignes :
  `If-None-Match: refused overwrite`, `versioning: Enabled`, `list order: ok`. **Une autre sortie
  arrête le plan** et rouvre la revue (review.md, critère d'achèvement) : ne pas continuer.
- [x] 1.8 Commit : `build(deps): boto3, et un contrôle des primitives S3 du banc`.

## 2. La règle d'ajout, pure (spec `journal-storage`)

- [x] 2.1 Créer `tests/test_results.py` avec les tests de `results.keep` : copier les cas de
  `results.append` que couvre aujourd'hui `tests/test_orchestrator.py` (chercher
  `grep -n "append" tests/test_orchestrator.py`) en appelant `results.keep(existing, new)` au lieu
  d'`append`, et en comparant `kept` aux lignes qu'`append` écrivait.
- [x] 2.2 Ajouter à `tests/test_results.py` les trois tests de `results.overridden` :

  ```python
  from uske import results

  def line(digest, ts, state="sound", run=None, **kw):
      return {"ts": ts, "ref": "r", "digest": digest, "state": state, "ruleset": "x", **({"run": run} if run else {}), **kw}

  def test_a_line_from_another_run_since_the_start_wins():
      existing = [line("D", "2026-11-14T05:10:00Z", "quarantine")]
      new = [line("D", "2026-11-14T05:20:00Z", run="R"), line("E", "2026-11-14T05:20:00Z", run="R")]
      kept, refused = results.overridden(existing, new, run="R", since="2026-11-14T05:00:00Z")
      assert [l["digest"] for l in kept] == ["E"]
      assert "D" in refused[0] and "quarantine" in refused[0]

  def test_lines_of_the_same_run_never_conflict():
      existing = [line("D", "2026-11-14T05:10:00Z", run="R")]
      kept, refused = results.overridden(existing, [line("D", "2026-11-14T05:20:00Z", run="R", placed="sha256:p")], run="R", since="2026-11-14T05:00:00Z")
      assert len(kept) == 1 and refused == []

  def test_a_line_before_the_start_is_not_a_conflict():
      existing = [line("D", "2026-11-14T04:59:59Z", "quarantine")]
      kept, refused = results.overridden(existing, [line("D", "2026-11-14T05:20:00Z", run="R")], run="R", since="2026-11-14T05:00:00Z")
      assert len(kept) == 1 and refused == []
  ```

- [x] 2.3 Lancer `uv run python -m pytest --no-cov -q tests/test_results.py`. Attendu : des échecs
  `AttributeError: module 'uske.results' has no attribute 'keep'`.
- [x] 2.4 Dans `uske/results.py`, déplacer le corps de calcul d'`append` (de `last: dict[...] = {}`
  jusqu'à la fin de la boucle `for line in new_lines`) dans une fonction
  `keep(existing: list[dict], new_lines: list[dict]) -> tuple[list[dict], list[str]]` qui remplace
  `read(path)` par `existing` et rend `(kept, stale)`. `append` devient : `kept, stale =
  keep(read(path), new_lines)`, puis l'écriture inchangée.
- [x] 2.5 Ajouter à `uske/results.py` :

  ```python
  def overridden(existing: list[dict], new_lines: list[dict], run: str, since: str) -> tuple[list[dict], list[str]]:
      """New lines minus those on a digest that another run, or a hand, wrote on after `since` (spec journal-storage)."""
      winners = {
          l["digest"]: l for l in existing
          if (l.get("ts") or "") > since and l.get("run") != run
      }
      kept = [l for l in new_lines if l["digest"] not in winners]
      refused = [
          f"{l['digest']}: {w['state']}{' (' + w['reason'] + ')' if w.get('reason') else ''} of {w['ts']} "
          f"wins over this run's {l['state']}"
          for l in new_lines if (w := winners.get(l["digest"]))
      ]
      return kept, refused
  ```

- [x] 2.6 Lancer `uv run python -m pytest --no-cov -q tests/test_results.py tests/test_screen.py
  tests/test_orchestrator.py`. Attendu : `passed`, aucun `failed`.
- [x] 2.7 `make test`, puis commit : `refactor(results): la règle d'ajout et la règle de l'autre run, pures`.

## 3. Deux supports du journal (spec `journal-storage`)

- [x] 3.1 Créer `tests/fakes/s3.py`, un faux client S3 en mémoire (un `dict` clé → octets) avec ces
  méthodes, et seulement elles : `put_object(Bucket, Key, Body, IfNoneMatch=None)` lève
  `botocore.exceptions.ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")` si la
  clé existe et que `IfNoneMatch == "*"`, et `EndpointConnectionError(endpoint_url="fake")` si
  `self.fail_puts` ; `get_object(Bucket, Key)` rend `{"Body": io.BytesIO(data)}` ;
  `head_object(Bucket, Key)` lève `ClientError({"Error": {"Code": "404"}}, "HeadObject")` si la clé
  manque ; `get_bucket_versioning(Bucket)` rend `{"Status": self.versioning}` (`"Enabled"` par
  défaut) ; `get_paginator("list_objects_v2")` rend un objet dont `paginate(Bucket, Prefix,
  Delimiter=None)` produit des pages de deux objets au plus, `Contents` triés par clé, et
  `CommonPrefixes` quand `Delimiter` est passé.
- [x] 3.2 Créer `tests/test_journal.py` avec un `pytest.fixture(params=["dir", "s3"])` qui rend
  `DirStore(tmp_path)` ou `S3Store("s3://uske/results", client=FakeS3())`, et ces tests, un par
  scénario de `specs/journal-storage/spec.md` :
  - `test_same_lines_on_both_stores` : deux `append` successifs, puis `read("p")` rend les lignes
    gardées, dans l'ordre (paramétré sur les deux supports) ;
  - `test_two_writes_two_segments` (S3 seul) : deux `append` d'une ligne ; la `LIST` du préfixe
    `results/p/` rend deux clés, la première inchangée ;
  - `test_replay_writes_nothing` : un second `append` des mêmes lignes rend `(0, [])` et, sous S3,
    ne crée aucune clé ;
  - `test_refused_write` (S3 seul) : `fail_puts = True`, `append` lève `JournalError` ;
  - `test_unversioned_bucket` (S3 seul) : `versioning = "Suspended"`, `append` lève
    `JournalError` dont le message contient `uske` et `versioning`, et aucune clé n'est écrite ;
  - `test_report_never_rewritten` : un second `put_report` du même chemin lève `JournalError`
    (S3) ou `FileExistsError` (répertoire) ;
  - `test_names_skip_reports` : `names()` ignore `reports`, et la pagination sur deux pages rend
    tous les noms.
- [x] 3.3 Lancer `uv run python -m pytest --no-cov -q tests/test_journal.py`. Attendu :
  `ModuleNotFoundError: No module named 'uske.journal'`.
- [x] 3.4 Créer `uske/journal.py` avec l'en-tête, `JournalError` et `DirStore` :

  ```python
  """Where a policy's journal lives: a directory, or immutable segments under an S3 prefix (design D1, D2)."""
  from __future__ import annotations

  import json
  import re
  import secrets
  from datetime import UTC, datetime
  from pathlib import Path

  from uske import results
  from uske.outcomes import current_state


  class JournalError(Exception):
      """The journal cannot be read or written: the step stops before any placement."""


  class DirStore:
      def __init__(self, root: str | Path):
          self.root = Path(root)

      def names(self) -> list[str]:
          return sorted(p.stem for p in self.root.glob("*.jsonl") if p.is_file())

      def raw(self, policy: str) -> list[tuple[str, int, str]]:
          path = results.path_for(self.root, policy)
          if not path.exists():
              return []
          text = path.read_text("utf-8").split("\n")
          return [(path.name, n, t.removesuffix("\r")) for n, t in enumerate(text, 1) if t.strip()]

      def read(self, policy: str) -> list[dict]:
          return results.read(results.path_for(self.root, policy))

      def append(self, policy: str, lines: list[dict]) -> tuple[int, list[str]]:
          return results.append(results.path_for(self.root, policy), lines)

      def report_exists(self, relative: str) -> bool:
          return (self.root / relative).exists()

      def put_report(self, relative: str, source: Path) -> None:
          target = self.root / relative
          target.parent.mkdir(parents=True, exist_ok=True)
          with source.open("rb") as src, target.open("xb") as dst:
              dst.write(src.read())
  ```

  Lancer `uv run python -m pytest --no-cov -q tests/test_journal.py -k dir`. Attendu : les tests
  du répertoire passent.
- [x] 3.5 Ajouter à `uske/journal.py` la partie lecture de `S3Store` :

  ```python
  class S3Store:
      def __init__(self, url: str, client=None):
          bucket, _, prefix = url.removeprefix("s3://").partition("/")
          self.bucket, self.prefix = bucket, prefix.strip("/")
          if client is None:
              import boto3  # ponytail: imported here, so a directory screening never loads it
              from botocore.config import Config
              client = boto3.client("s3", config=Config(s3={"addressing_style": "path"}))
          self.s3 = client
          self._versioned = False

      def _key(self, *parts: str) -> str:
          return "/".join(p for p in (self.prefix, *parts) if p)

      def _list(self, prefix: str, delimiter: str | None = None) -> list[dict]:
          pages = self.s3.get_paginator("list_objects_v2").paginate(
              Bucket=self.bucket, Prefix=prefix, **({"Delimiter": delimiter} if delimiter else {})
          )
          out: list[dict] = []
          for page in pages:
              out += page.get("Contents", []) + page.get("CommonPrefixes", [])
          return out

      def names(self) -> list[str]:
          found = self._list(self._key("") + ("/" if self.prefix else ""), delimiter="/")
          names = [o["Prefix"].rstrip("/").rsplit("/", 1)[-1] for o in found if "Prefix" in o]
          return sorted(n for n in names if n != "reports")

      def raw(self, policy: str) -> list[tuple[str, int, str]]:
          out = []
          for obj in sorted(self._list(self._key(policy) + "/"), key=lambda o: o["Key"]):
              body = self.s3.get_object(Bucket=self.bucket, Key=obj["Key"])["Body"].read().decode("utf-8")
              name = obj["Key"].rsplit("/", 1)[-1]
              out += [(name, n, t.removesuffix("\r")) for n, t in enumerate(body.split("\n"), 1) if t.strip()]
          return out

      def read(self, policy: str) -> list[dict]:
          return [current_state(json.loads(t)) for _, _, t in self.raw(policy)]
  ```

  Lancer `uv run python -m pytest --no-cov -q tests/test_journal.py -k names`. Attendu : passe.
- [x] 3.6 Ajouter à `S3Store` l'écriture :

  ```python
      def _check_versioning(self) -> None:
          if self._versioned:
              return
          try:
              status = self.s3.get_bucket_versioning(Bucket=self.bucket).get("Status")
          except Exception as exc:  # refused or unreachable: never write blind
              raise JournalError(f"{self.bucket}: cannot read the bucket's versioning: {exc}") from exc
          if status != "Enabled":
              raise JournalError(f"{self.bucket}: versioning is {status or 'off'}, the journal needs it Enabled")
          self._versioned = True

      def _put(self, key: str, body: bytes) -> None:
          try:
              self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, IfNoneMatch="*")
          except Exception as exc:
              raise JournalError(f"s3://{self.bucket}/{key}: {exc}") from exc

      def append(self, policy: str, lines: list[dict]) -> tuple[int, list[str]]:
          kept, stale = results.keep(self.read(policy), lines)
          if not kept:
              return 0, stale
          self._check_versioning()
          run = re.sub(r"[^a-z0-9.-]", "-", (kept[0].get("run") or "none").lower())[:63]
          stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
          key = self._key(policy, f"{stamp}-{run}-{secrets.token_hex(4)}.jsonl")
          self._put(key, "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in kept).encode())
          return len(kept), stale
  ```

  Lancer `uv run python -m pytest --no-cov -q tests/test_journal.py -k "segments or replay or
  refused or unversioned"`. Attendu : passe.
- [x] 3.7 Ajouter à `S3Store` les rapports, et la fonction de choix :

  ```python
      def report_exists(self, relative: str) -> bool:
          try:
              self.s3.head_object(Bucket=self.bucket, Key=self._key(relative))
              return True
          except Exception:
              return False

      def put_report(self, relative: str, source: Path) -> None:
          self._check_versioning()
          self._put(self._key(relative), source.read_bytes())


  def open_store(results_arg: str | Path) -> DirStore | S3Store:
      text = str(results_arg)
      return S3Store(text) if text.startswith("s3://") else DirStore(text)
  ```

  Lancer `uv run python -m pytest --no-cov -q tests/test_journal.py`. Attendu : tout passe.
- [x] 3.8 `make test`. Attendu : la couverture de `uske/journal.py` à 90 % au moins ; sinon, un test
  de plus par branche que `--cov-report=term-missing` nomme. Commit :
  `feat(journal): un répertoire, ou des segments immuables sous un préfixe S3`.

## 4. Les sous-commandes écrivent par le support (specs `journal-storage`, `screening-fan-out`)

- [x] 4.1 Dans `tests/test_orchestrator.py`, ajouter les tests de `pending`, `record` et `approve`
  lancés avec `--results s3://uske/results`, le client remplacé par
  `monkeypatch.setattr(journal, "S3Store", lambda url: journal.S3Store(url, client=fake))` :
  `record` écrit un segment ; `pending` le lit ; `approve` voit le verdict que `record` vient
  d'écrire (scénario *Une décision de la première porte pèse sur l'approbation*).
- [x] 4.2 Ajouter le test *Une étape sans début* : `record --run R` sans `--since` sort avec le
  code 1, sans segment écrit.
- [x] 4.3 Ajouter le test *Une quarantaine écrite pendant le jugement* : un journal qui porte une
  `quarantine` sans `run` sur D à `2026-11-14T05:10:00Z` ; `record --run R --since
  20261114T050000Z` avec une ligne saine sur D et une sur E écrit E, pas D, nomme D sur la sortie
  d'erreur et sort avec le code 1.
- [x] 4.4 Lancer `uv run python -m pytest --no-cov -q tests/test_orchestrator.py`. Attendu : les
  tests de 4.1 à 4.3 échouent.
- [x] 4.5 Dans `uske/cli.py`, remplacer chaque `results.read(results.path_for(args.results,
  policy.name))` et `results.read(results.path_for(str(results_dir), policy.name))` (lignes 94, 298
  et 313 aujourd'hui) par `journal.open_store(<la même valeur>).read(policy.name)`. Lancer les tests
  de `pending` et `approve` : attendu, ils passent.
- [x] 4.6 Ajouter `--since` au parseur de `record` (ligne 704), avec l'aide `the run's start, as
  the epoch the parent sets (%Y%m%dT%H%M%SZ)`. Dans la fonction qu'appelle `cmd_record`
  (ligne 234), recevoir `since` et le convertir par
  `datetime.strptime(since, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")`.
- [x] 4.7 Dans la même fonction : si `run` est posé et `since` vide, lever
  `Failure("record --run needs --since: the run's start, set once by the parent")` avant toute
  lecture. Sinon, `store = journal.open_store(results_dir)`, `existing = store.read(policy.name)`
  une fois (le passer aussi à `gate.from_applied` et `gate.from_promoted` à la place de leurs
  `results.read(journal_path)`), `found, refused = results.overridden(existing, found, run,
  since)` si `run`, puis `written, stale = store.append(policy.name, found)`. Si `refused` :
  écrire chaque message sur la sortie d'erreur, puis lever `Failure` **après** l'écriture.
- [x] 4.8 Là où `cli.py` convertit `Failure` en `error:` et code 1, convertir aussi
  `journal.JournalError`. Lancer `uv run python -m pytest --no-cov -q tests/test_orchestrator.py`.
  Attendu : tout passe.
- [x] 4.9 Dans `uske/screen.py` : à la construction, `self.store = journal.open_store(results)` ;
  `journal()` (ligne 298) rend `self.store.read(self.policy.name)` ; le contrôle `inside(...)` de la
  ligne 190 ne s'applique que si `self.store` est un `DirStore`.
- [x] 4.10 Dans `uske/screen.py`, `keep_report` (ligne 350) : remplacer la copie par
  `self.store.put_report(str(relative / f"{stem}.{ext}"), out / f"report.{ext}")` et faire
  interroger `self.store.report_exists(str(relative / f"{candidate}.{ext}"))` par `_free_stem` au
  lieu du dossier.
- [x] 4.11 Dans `uske/cli.py`, `cmd_screen` (ligne 355) prend `since` une fois, au démarrage, au
  format `%Y-%m-%dT%H:%M:%SZ`, et le passe aux écritures de `screen.py`. Lancer
  `uv run python -m pytest --no-cov -q tests/test_screen.py tests/test_screen_workflow.py`. Attendu :
  tout passe.
- [x] 4.12 Dans `uske/journal.py`, `S3Store._put` et `_list` convertissent
  `botocore.exceptions.NoCredentialsError` en `JournalError("set AWS_ACCESS_KEY_ID,
  AWS_SECRET_ACCESS_KEY and AWS_ENDPOINT_URL for an s3:// --results")` (review.md, finding 7), avec
  un test dans `tests/test_journal.py`.
- [x] 4.13 `make test`, puis commit : `feat(cli): --results accepte un préfixe S3, et record exige --since avec --run`.

## 5. `uske import` (spec `journal-storage`, review.md finding 4)

- [x] 5.1 Dans `tests/test_orchestrator.py`, le test *Une clôture approuvée pendant un screening*
  sur la fixture `tests/fixtures/repo` (elle porte
  `policies/projets/a-4711/redis-7.journal.jsonl`) : `uske import --policies <fixture>/policies
  --results <tmp> --run R`, avec `uske.cli._now` figé par `monkeypatch` ; la ligne importée a `ts`
  égal à l'heure figée, `run` égal à `R`, `ts_origin` égal à son `ts` d'origine.
- [x] 5.2 Le test *Importer deux fois* : le second import écrit `{"imported": 0}` et n'ajoute rien.
- [x] 5.3 Le test d'une ligne invalide (JSON illisible, puis `ts` absent) : l'import sort avec le
  code 1, sans rien écrire, et la sortie d'erreur nomme le fichier et le numéro de ligne. Un état
  hors de `outcomes` n'est pas une erreur : les clôtures écrites à la main en portent (`abandoned`
  dans la fixture `redis-7`), et `decision-lookup` accepte tout état.
- [x] 5.4 Lancer `uv run python -m pytest --no-cov -q tests/test_orchestrator.py -k import`.
  Attendu : échec `invalid choice: 'import'`.
- [x] 5.5 Dans `uske/cli.py`, ajouter le parseur `import` (`--results` et `--run` requis ;
  `--policies` requis sauf avec `--from-results`, l'option du groupe 9) et `cmd_import`, qui liste les
  politiques comme `cmd_list` (ligne 70).
- [x] 5.6 Dans `cmd_import`, pour chaque politique : le chemin `<fichier de politique sans
  .yaml>.journal.jsonl` ; s'il existe, le lire par `decisions.read_journal`, qui lève
  `decisions.JournalError` avec le fichier et la ligne ; convertir cette erreur en `Failure`.
- [x] 5.7 Toujours dans `cmd_import` : écarter les lignes dont `(digest, state, reason, ts)` est
  déjà au journal comme `(digest, state, reason, ts_origin)` ; poser `ts_origin = ts`, `ts =
  _now()`, `run = args.run` ; écrire par `store.append` ; afficher `{"policy": <nom>, "imported":
  N}` par politique. Lancer `uv run python -m pytest --no-cov -q tests/test_orchestrator.py -k
  import`. Attendu : tout passe.
- [x] 5.8 `make test`, puis commit : `feat(cli): uske import verse au journal les lignes écrites à la main dans le dépôt`.

## 6. `uske decisions` sur S3 (spec `decision-lookup`)

- [x] 6.1 Dans `tests/test_decisions.py`, le test *Une lecture sous un préfixe S3* : deux
  politiques en segments dans un `FakeS3`, des rapports sous `reports/` ; `uske decisions
  --results s3://uske/results` rend les décisions des deux, et le `FakeS3` n'a reçu aucun
  `put_object`.
- [x] 6.2 Le test *Rien à lire* sous S3 : un préfixe vide sort avec `error:` et le code 1, et le
  message contient `the directory or S3 prefix where the journals live`.
- [x] 6.3 Dans `uske/decisions.py`, extraire de `read_journal` (lignes 46-84) la validation d'une
  ligne en `_parse(name: str, number: int, text: str) -> dict` ; `read_journal` l'appelle pour
  chaque ligne du fichier. Lancer `uv run python -m pytest --no-cov -q tests/test_decisions.py`.
  Attendu : les tests existants passent toujours.
- [x] 6.4 Dans `load` (ligne 85) : `store = journal.open_store(results_dir)`, les noms viennent de
  `store.names()`, les lignes de `[_parse(*t) for t in store.raw(name)]`. Le message de la ligne
  90 dit `the directory or S3 prefix where the journals live` au lieu de nommer `uske-results`.
  Lancer les tests de `tests/test_decisions.py`. Attendu : tout passe.
- [x] 6.5 `make test`, puis commit : `feat(decisions): lire un préfixe S3 comme un répertoire`.

## 7. Retirer l'instantané et la fusion (spec `screening-fan-out`, REMOVED)

- [x] 7.1 `git rm uske/merge.py tests/test_merge.py`.
- [x] 7.2 Dans `uske/cli.py`, supprimer `cmd_export`, `cmd_snapshot` et `cmd_merge` (lignes
  396-506 aujourd'hui), leurs trois parseurs, et `merge` dans l'import `from uske import …`.
- [x] 7.3 Vérifier : `grep -rn "merge\|snapshot\|pending-merge" uske/` ne rend aucune ligne. Puis
  `make test`. Attendu : `Required test coverage of 90% reached`. Commit :
  `refactor(cli): retirer snapshot, export et merge`.

## 8. Les manifestes (spec `screening-fan-out`, review.md finding 2)

- [x] 8.1 Dans `tests/test_manifests.py`, remplacer `test_only_the_merge_writes_the_journal`
  (ligne 86) par le scénario *Le rendu des manifestes* : aucun template ne monte `uske-results` ;
  aucun template de `uske-policy` ne déclare de volume persistant ; le seul volume persistant du
  parent est celui de son `volumeClaimTemplates`.
- [x] 8.2 Ajouter : le pas `import` du template `screening` vient avant la création des enfants ;
  chaque `record` de `uske-policy` porte `--since {{workflow.parameters.epoch}}` et
  `--results {{workflow.parameters.results}}` ; aucun template ne nomme `snapshot`,
  `snapshot-lines`, `merge` ni `uske export`.
- [x] 8.3 Lancer `uv run python -m pytest --no-cov -q tests/test_manifests.py`. Attendu : les tests
  de 8.1 et 8.2 échouent.
- [x] 8.4 Dans `deploy/base/workflowtemplate.yaml`, template `screening` : remplacer le pas
  `snapshot` (ligne 72) par un pas `import` qui lance
  `python -m uske import --policies /work/repo/{{workflow.parameters.policies}} --results {{workflow.parameters.results}} --run {{workflow.name}}`
  sur le volume de travail du parent, comme le template `list` (ligne 143).
- [x] 8.5 Même template : supprimer les pas `merge` (ligne 92) et `merge-failed` (ligne 105), le
  paramètre `merge` du `summary` (ligne 266), et l'argument `snapshot-lines` passé aux enfants
  (ligne 90) ; passer aux enfants le paramètre `results`.
- [x] 8.6 Supprimer les templates `snapshot` (ligne 164) et `merge` (ligne 237) du parent, et le
  mutex `uske-journal` qu'ils déclarent ; ajouter au parent un paramètre `results` (la valeur de
  base : `s3://uske/results`).
- [x] 8.7 Dans `uske-policy` : retirer les paramètres `snapshot-lines` et `merge` (lignes 342-345),
  ajouter `results` ; supprimer le pas `merge` de `main` (ligne 355) et le template `merge` de
  l'enfant (vers la ligne 960) ; retirer l'entrée `snapshot` de `checkout` (ligne 686) et la copie
  de `/tmp/snapshot` (lignes 708-710).
- [x] 8.8 Dans `uske-policy`, remplacer `--results /work/results` par
  `--results {{workflow.parameters.results}}` dans `pending`, `record` et `approve` (lignes 403,
  445, 455, 470, 518, 610, 636, 647, 670), et ajouter `--since {{workflow.parameters.epoch}}`
  après chaque `record`.
- [x] 8.9 Dans `uske-policy`, templates `record` (ligne 742) et `record-judged` (ligne 771) :
  retirer `&& python -m uske export …` (lignes 755 et 803) et la sortie d'artefact
  `runs/.../out/...` qui portait l'archive (ligne 767 et son équivalent).
- [x] 8.10 Dans les templates qui lancent `uske` avec `--results` (`uske` ligne 722, `uske-read`
  ligne 995, `record`, `record-judged`, et le pas `import` du parent), ajouter `env` :
  `AWS_ACCESS_KEY_ID` et `AWS_SECRET_ACCESS_KEY` par `secretKeyRef` sur le secret `uske-journal`
  (finding 2) ; `AWS_ENDPOINT_URL` et `AWS_DEFAULT_REGION` par `configMapKeyRef` sur une
  `ConfigMap` `uske-journal` que l'overlay fournit (une adresse n'est pas un secret).
- [x] 8.11 Dans `deploy/kind/up.sh` : créer le secret `uske-journal` avec les clés de
  `uske-artifacts` (RustFS n'a pas de politique par préfixe : l'écart se consigne à la tâche
  10.4), la `ConfigMap` `uske-journal` (`AWS_ENDPOINT_URL=http://artifacts:9000`,
  `AWS_DEFAULT_REGION=us-east-1`), et activer le versionnement du bucket `uske` par la commande de
  la tâche 1.6 lancée dans le pod `artifacts`.
- [x] 8.12 Lancer `uv run python -m pytest --no-cov -q tests/test_manifests.py`, puis `make lint`.
  Attendu : tout passe, et `argo lint` ne signale rien.
- [x] 8.13 Commit : `feat(deploy)!: le journal sous le préfixe S3, sans instantané ni fusion`, avec
  un pied `BREAKING CHANGE: uske snapshot, export et merge et le paramètre merge des enfants disparaissent ; migrer le journal avant de déployer (docs/how-to/operate.md)`.
  Le PVC `uske-results` reste déclaré : il part au groupe 13.
- [x] 8.14 Écarts constatés à l'implémentation : l'import vient juste après l'extraction (la spec dit « première étape … après avoir fixé le commit »), avant `list` ; les rapports HTML de `regis`, que le plan n'acheminait pas, partent par une option `uske record --reports <dir>` qui les dépose avant les lignes qui les citent (D5) ; chaque `record` du workflow porte `--run` et `--since`, pour que la règle de l'autre `run` couvre aussi les verdicts jugés.

## 9. La migration une fois depuis le PVC (design jumeau, Migration Plan)

- [x] 9.1 Dans `tests/test_orchestrator.py`, le test de `uske import --from-results <répertoire>
  --results s3://uske/results --run migrate` : chaque `<politique>.jsonl` devient **un** segment
  sous `<politique>/`, ses lignes inchangées hors `report`, dont le préfixe `/results/` est
  retiré ; chaque fichier sous `reports/` est copié à la même clé relative ; relancer la commande
  n'écrit rien.
- [x] 9.2 Le test du sens inverse, pour le retour arrière : `uske import --from-results
  s3://uske/results --results <répertoire> --run rollback` rend un `<politique>.jsonl` par
  politique, avec les mêmes lignes.
- [x] 9.3 Dans `cmd_import`, avec `--from-results` : `source = journal.open_store(args.from_results)`,
  et pour chaque nom de `source.names()`, les lignes de `source.read(nom)`, `report` réécrit par
  `removeprefix("/results/")`, écrites par `store.append` ; les rapports listés par la source
  (`reports/…`), copiés par `put_report` sauf si `report_exists`. Lancer
  `uv run python -m pytest --no-cov -q tests/test_orchestrator.py -k from_results`. Attendu : passe.
- [x] 9.4 Créer `deploy/kind/migrate-journal.yaml`, un `Job` (image `uske`, `restartPolicy: Never`,
  `backoffLimit: 0`, les `resources` et le `securityContext` du template `uske`) qui monte le PVC
  `uske-results` en lecture seule et lance
  `python -m uske import --from-results /results --results s3://uske/results`
  (image `uske:dev`, `imagePullPolicy: Never` sur le banc) avec le secret et la `ConfigMap` `uske-journal`. Le banc ne s'en sert pas : il sert de modèle à
  un overlay de production.
- [x] 9.5 `make test`, puis commit : `feat(cli): migrer le journal du volume vers le préfixe S3, et en revenir`.

## 10. La documentation (Plan de documentation)

- [x] 10.1 `docs/how-to/operate.md`, section *The workflow* : remplacer `then export and merge (a
  child's new lines, then the journal; …)` (ligne 13) par l'étape `import` du parent et l'écriture
  directe des enfants ; retirer ce qui parle d'`argo retry` d'une fusion en souffrance.
- [x] 10.2 `docs/how-to/operate.md` : ajouter une section *Migrate the journal from the volume*,
  en étapes : `argo cron suspend uske -n uske` ; attendre qu'aucun Workflow `uske` ne tourne
  (`argo list -n uske --running` vide) ; appliquer le `Job` de `deploy/kind/migrate-journal.yaml`
  adapté ; vérifier par `uske decisions --results s3://…` ; déployer le nouveau
  `WorkflowTemplate` ; `argo cron resume uske -n uske`. Et le retour arrière : le `WorkflowTemplate`
  précédent, et `uske import --from-results s3://… --results /results` dans le même `Job`.
- [x] 10.3 `docs/explanation/how-it-works.md`, section *Decisions* (lignes 103-105) : remplacer
  « The file lives on a volume… the merge drops that line » par les segments immuables et la règle
  « a line another run wrote since this one started wins », qui joue avant le placement. Vérifier :
  `grep -rn "uske-results\|uske merge\|pending-merge\|snapshot" docs/how-to docs/explanation README.md`
  ne rend rien.
- [x] 10.4 `docs/architecture/arc42.md` : la ligne *Persistence* de *Solution Strategy* (segments
  immuables sous un préfixe S3 versionné, renvoi à SDR-0025) ; *Deployment View* (plus de PVC, un
  bucket versionné, le secret et la `ConfigMap` `uske-journal`) ; `RISK-01` passe de **high** à
  **medium**, avec ce qui reste (un administrateur du bucket peut supprimer une version ; Object
  Lock le fermerait) et l'écart du banc (un seul jeu de clés pour les artefacts et le journal) ;
  `DEBT-08` est fermée par SDR-0025.
- [x] 10.5 Commit : `docs: le journal en segments sous un préfixe S3`.

## 11. Les ADR

- [x] 11.1 Demander au mainteneur le style d'ADR à mémoriser (`madr-full`, `madr-minimal`,
  `nygard`, `y-statement` ou `custom`), en rappelant que les SDR existants suivent MADR, et écrire
  la réponse dans `.claude/skills/architectural-decision-records/preferences.md`.
- [x] 11.2 Créer `docs/adr/SDR-0024-repartition-sans-fusion.md`, en français, à la forme de
  `docs/adr/SDR-0021-screen-et-repartition.md` : `adr: SDR-0024`, `slug: repartition-sans-fusion`,
  `supersedes: [SDR-0021]`, `authors: [Tristan Rivoallan]`. *Context* : pourquoi SDR-0021 est revu
  (la fusion, la marque en souffrance, le conflit vu après le placement). *Decision Outcome* :
  les décisions de SDR-0021 qui tiennent, recopiées, sans la fusion. *Consequences* : plus
  d'instantané ni de fusion ; chaque enfant écrit le journal.
- [x] 11.3 Créer `docs/adr/SDR-0025-journal-en-segments.md` : `adr: SDR-0025`,
  `slug: journal-en-segments`, `supersedes: []`. *Considered Options* : la fusion actuelle sur un
  volume ; Postgres dédié ; SQLite sur le PVC ; un objet réécrit sous `If-Match` ; des segments par
  mois ; des segments immuables (retenue). *Decision Outcome* : les segments immuables sous un
  préfixe S3 versionné, et les lignes écrites à la main entrant par le dépôt des politiques.
  *Consequences* : la lecture coûte une `LIST` et un `GET` par segment ; le versionnement est
  exigé ; `boto3` pour la sûreté avant la minceur ; `DEBT-08` fermée ; `RISK-01` réduit.
- [x] 11.4 Demander le verdict de chaque ADR au mainteneur, en nommant les deux fichiers. Accepté :
  `status: accepted`, `date` du jour, et la phrase de tête « Verdict `accepted` reçu de Tristan
  Rivoallan le … ». Refusé : `status: rejected`, et le change s'arrête avant l'archive.
- [x] 11.5 Vérifier : `cd docs/adr && npx @jackchuka/mdschema@0.15.1 check '*.md'` ne signale
  rien. Commit : `docs(adr): SDR-0024 et SDR-0025, la répartition sans fusion et le journal en segments`.

## 12. Vérification sur le banc

- [x] 12.1 `make test`, `make lint`, `make security`. Attendu : tous sortent avec le code 0.
- [x] 12.2 `deploy/kind/up.sh`, puis `argo submit --from cronworkflow/uske -n uske --wait`.
  Attendu : `Succeeded`.
- [x] 12.3 Avec les variables de la tâche 1.5 : `uv run python -c "import boto3; from
  botocore.config import Config; s3 = boto3.client('s3', config=Config(s3={'addressing_style':
  'path'})); print(sorted(o['Key'] for o in s3.list_objects_v2(Bucket='uske',
  Prefix='results/')['Contents']))"`. Attendu : des clés `results/<politique>/<horodatage>-….jsonl`.
- [x] 12.4 `uv run uske decisions --results s3://uske/results --format text`. Attendu : les
  décisions du screening.
- [x] 12.5 Un second `argo submit --from cronworkflow/uske -n uske --wait`, puis
  `list_object_versions(Bucket='uske', Prefix='results/')` : attendu, une seule version par clé.

## 13. Retirer le PVC, après la migration vérifiée

- [x] 13.1 Dans `deploy/base/storage-and-access.yaml`, supprimer le `PersistentVolumeClaim`
  `uske-results` ; dans `deploy/kind/kustomization.yaml`, retirer ce qui le nomme.
  `deploy/kind/migrate-journal.yaml` le garde : un overlay de production qui migre le déclare
  encore, et le retire après sa propre vérification.
- [x] 13.2 `make lint`, puis commit : `feat(deploy): retirer le volume uske-results, le journal est migré`.

## 14. Clôture

- [ ] 14.1 `openspec validate journal-stockage-objet --type change --strict`. Attendu :
  `Change 'journal-stockage-objet' is valid`.
- [ ] 14.2 Signaler au mainteneur que l'amendement à D-22 reste à faire dans `reference`
  (`arc42/09-decisions.md`), par un change du dossier, avec le change jumeau
  `oci/openspec/changes/journal-stockage-objet`.
