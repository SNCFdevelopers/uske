# Changelog

## [0.16.1](https://github.com/SNCFdevelopers/uske/compare/v0.16.0...v0.16.1) (2027-01-01)


### Documentation

* point the GitHub screening guide at [@v0](https://github.com/v0).16 ([#199](https://github.com/SNCFdevelopers/uske/issues/199)) ([e5c2042](https://github.com/SNCFdevelopers/uske/commit/e5c20423f05c9939cede24606df9c108790c2997))

## [0.16.0](https://github.com/SNCFdevelopers/uske/compare/v0.15.1...v0.16.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* **gate:** follow the conclusion of regis and sign re-judgments with a separate key ([#192](https://github.com/SNCFdevelopers/uske/issues/192))

### Features

* **gate:** follow the conclusion of regis and sign re-judgments with a separate key ([#192](https://github.com/SNCFdevelopers/uske/issues/192)) ([12793da](https://github.com/SNCFdevelopers/uske/commit/12793da89d0a0530489c6d61fa7f92c0885e4eb3))
* refuse an image copied under another name ([#198](https://github.com/SNCFdevelopers/uske/issues/198)) ([6d3eaf4](https://github.com/SNCFdevelopers/uske/commit/6d3eaf43774954d16947509908d784069eeffd05))
* show a cluster refusing an image without proof ([#195](https://github.com/SNCFdevelopers/uske/issues/195)) ([1eac9f9](https://github.com/SNCFdevelopers/uske/commit/1eac9f9ac07d796adce6f11d383a7dd74b70ceb4))


### Bug Fixes

* **deps:** Bump sigstore/cosign/cosign from v3.1.6 to v3.1.7 in the docker-patch group across 1 directory ([#160](https://github.com/SNCFdevelopers/uske/issues/160)) ([329ac19](https://github.com/SNCFdevelopers/uske/commit/329ac19caa478fa055e8fc1511da55c2117d686c))
* **deps:** Bump the python-patch group across 1 directory with 2 updates ([#165](https://github.com/SNCFdevelopers/uske/issues/165)) ([16fcf47](https://github.com/SNCFdevelopers/uske/commit/16fcf472000ddd324f0d9d4a353591ca2720eadf))
* **gate:** check a kept report against its sha256 before handing it to knock ([#197](https://github.com/SNCFdevelopers/uske/issues/197)) ([afd0e09](https://github.com/SNCFdevelopers/uske/commit/afd0e09dd8fbc7cc433e32edcadd4c8cea81fda7))


### Documentation

* link the threat model and correct what the keys protect ([#194](https://github.com/SNCFdevelopers/uske/issues/194)) ([506e603](https://github.com/SNCFdevelopers/uske/commit/506e603aa3b315bfa6a10ec692b49004085f0026))

## [0.15.1](https://github.com/SNCFdevelopers/uske/compare/v0.15.0...v0.15.1) (2027-01-01)


### Bug Fixes

* **renewal:** fail the pass when a policy could not be renewed ([#188](https://github.com/SNCFdevelopers/uske/issues/188)) ([fbf24d6](https://github.com/SNCFdevelopers/uske/commit/fbf24d6e8a3b1f56a5966a1638d9d0eb695a48c6))

## [0.15.0](https://github.com/SNCFdevelopers/uske/compare/v0.14.0...v0.15.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* **gate:** replay a changed playbook on the images already placed ([#184](https://github.com/SNCFdevelopers/uske/issues/184))
* **gate:** judge an image again when its playbook or track changes ([#182](https://github.com/SNCFdevelopers/uske/issues/182))

### Features

* count the images knock placed without uske ([#180](https://github.com/SNCFdevelopers/uske/issues/180)) ([5b0ac99](https://github.com/SNCFdevelopers/uske/commit/5b0ac997063eb937075dc8482aa484b9e077dc12))
* **gate:** hand knock an exception recorded in the journal ([#185](https://github.com/SNCFdevelopers/uske/issues/185)) ([c8732bf](https://github.com/SNCFdevelopers/uske/commit/c8732bf5899226b889b6a23b3ca94b1ec88f6bbc))
* **gate:** judge an image again when its playbook or track changes ([#182](https://github.com/SNCFdevelopers/uske/issues/182)) ([c61587b](https://github.com/SNCFdevelopers/uske/commit/c61587b4cd2df21440426d8b96196672474ae76f))
* **gate:** renew a verdict before readers refuse it for its age ([#187](https://github.com/SNCFdevelopers/uske/issues/187)) ([969a4fa](https://github.com/SNCFdevelopers/uske/commit/969a4fabe47223ac566fe47d4a77ddb16d6cf177))
* **gate:** replay a changed playbook on the images already placed ([#184](https://github.com/SNCFdevelopers/uske/issues/184)) ([6eba3ca](https://github.com/SNCFdevelopers/uske/commit/6eba3ca3c75c1689c66f6ffdad221e319f1ccd5d))
* **journal:** refuse an exception without a person or a rationale ([#181](https://github.com/SNCFdevelopers/uske/issues/181)) ([32d001c](https://github.com/SNCFdevelopers/uske/commit/32d001c5c64ede6fc9b4606708d2f040b1ade7bf))
* move to knock 0.23.0 ([#186](https://github.com/SNCFdevelopers/uske/issues/186)) ([f181100](https://github.com/SNCFdevelopers/uske/commit/f1811001cddfc378f890d96771194b188fc52757))


### Bug Fixes

* **bench:** tell knock's image signature from an attestation ([#172](https://github.com/SNCFdevelopers/uske/issues/172)) ([aa64497](https://github.com/SNCFdevelopers/uske/commit/aa64497288fb1eb2d445c942fd01ec5efc75df06))
* **gate:** record every refused transform version ([#183](https://github.com/SNCFdevelopers/uske/issues/183)) ([839ac65](https://github.com/SNCFdevelopers/uske/commit/839ac653f6e7d3839f8e2fdefbe758dd49766e7e))
* **gate:** write the journal lines of one step by time ([#186](https://github.com/SNCFdevelopers/uske/issues/186)) ([f181100](https://github.com/SNCFdevelopers/uske/commit/f1811001cddfc378f890d96771194b188fc52757))

## [0.14.0](https://github.com/SNCFdevelopers/uske/compare/v0.13.0...v0.14.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* **journal:** name a judged report after its content ([#170](https://github.com/SNCFdevelopers/uske/issues/170))
* **outcomes:** name the refused outcome rejected, one term per concept ([#167](https://github.com/SNCFdevelopers/uske/issues/167))

### Features

* **journal:** name a judged report after its content ([#170](https://github.com/SNCFdevelopers/uske/issues/170)) ([7393e3f](https://github.com/SNCFdevelopers/uske/commit/7393e3f64c93715a82a748bf43fd5cd6a53bfcad))
* move to regis 0.47.0 and knock 0.22.0 ([#171](https://github.com/SNCFdevelopers/uske/issues/171)) ([0632884](https://github.com/SNCFdevelopers/uske/commit/0632884f3580f08d673bf9b655833850e7cd362a))
* **outcomes:** name the refused outcome rejected, one term per concept ([#167](https://github.com/SNCFdevelopers/uske/issues/167)) ([db4cec3](https://github.com/SNCFdevelopers/uske/commit/db4cec36514a17eed67fab214ff00ff1b995da64))


### Bug Fixes

* **gate:** hand knock the report of the last judgment ([#169](https://github.com/SNCFdevelopers/uske/issues/169)) ([e20798e](https://github.com/SNCFdevelopers/uske/commit/e20798e7401778ca5bf5c417f02cf64b5581ac9c))


### Documentation

* point the GitHub screening guide at [@v0](https://github.com/v0).13 ([#161](https://github.com/SNCFdevelopers/uske/issues/161)) ([8f154a4](https://github.com/SNCFdevelopers/uske/commit/8f154a44824a674ea9ce2d793768a76d17ddf8e3))

## [0.13.0](https://github.com/SNCFdevelopers/uske/compare/v0.12.0...v0.13.0) (2026-12-21)


### ⚠ BREAKING CHANGES

* **gate:** move to regis 0.46.0 and knock 0.21.0, and hand knock the judged report ([#155](https://github.com/SNCFdevelopers/uske/issues/155))
* **journal:** read journal lines, policies and oracle answers through models ([#142](https://github.com/SNCFdevelopers/uske/issues/142))
* **gate:** read knock's and regis's documents through pydantic models ([#141](https://github.com/SNCFdevelopers/uske/issues/141))

### Features

* **gate:** move to regis 0.46.0 and knock 0.21.0, and hand knock the judged report ([#155](https://github.com/SNCFdevelopers/uske/issues/155)) ([56c8edd](https://github.com/SNCFdevelopers/uske/commit/56c8edd897004b8ee714bbc9e138558247f7ec08))
* **gate:** read knock's and regis's documents through pydantic models ([#141](https://github.com/SNCFdevelopers/uske/issues/141)) ([fefbe42](https://github.com/SNCFdevelopers/uske/commit/fefbe421b0ce3c5bcf517b6a35acf1b035f35510))
* **journal:** read journal lines, policies and oracle answers through models ([#142](https://github.com/SNCFdevelopers/uske/issues/142)) ([dfb524d](https://github.com/SNCFdevelopers/uske/commit/dfb524d1c2ad8a4a121b58f402a3be284877fe88))
* **journal:** send decisions to their owners, GitHub Issues first ([#144](https://github.com/SNCFdevelopers/uske/issues/144)) ([ccc5854](https://github.com/SNCFdevelopers/uske/commit/ccc5854103db7c1c83dc21dc915e360905012846))
* **journal:** write each journal line as a CloudEvent ([#140](https://github.com/SNCFdevelopers/uske/issues/140)) ([f49fe4e](https://github.com/SNCFdevelopers/uske/commit/f49fe4ec571f53c2685c212f04a090f8eba5e4c5))


### Bug Fixes

* count every Harbor project in the census, and a Harbor on the kind bench ([#147](https://github.com/SNCFdevelopers/uske/issues/147)) ([0179d53](https://github.com/SNCFdevelopers/uske/commit/0179d53628fea7ea5cf4ff7deab03e4404896554))
* **deps:** Bump boto3 from 1.44.21 to 1.44.22 in the python-patch group ([#130](https://github.com/SNCFdevelopers/uske/issues/130)) ([bae5081](https://github.com/SNCFdevelopers/uske/commit/bae508127643a6bf30adda496842beae7b2b5d87))
* make the repair demonstrations repair something again ([#157](https://github.com/SNCFdevelopers/uske/issues/157)) ([f3b25b2](https://github.com/SNCFdevelopers/uske/commit/f3b25b2db6c6581ed0661d8fe90104f8dd77179d))
* run the bench census and install Harbor's pinned chart ([#152](https://github.com/SNCFdevelopers/uske/issues/152)) ([f93339e](https://github.com/SNCFdevelopers/uske/commit/f93339e0421f97cc6d29b256e363b54b4f6d13c3))


### Documentation

* keep the grype database cache of the screen job (local ADR 0032) ([#134](https://github.com/SNCFdevelopers/uske/issues/134)) ([bcc5be7](https://github.com/SNCFdevelopers/uske/commit/bcc5be7baf45522632b5bc60c4cc723cd910aeaf))

## [0.12.0](https://github.com/SNCFdevelopers/uske/compare/v0.11.1...v0.12.0) (2026-12-16)


### ⚠ BREAKING CHANGES

* **journal:** `uske snapshot`, `uske export` and `uske merge`, the children's `merge` parameter and the `uske-results` PVC are gone, and `record --run` requires `--since`. Migrate the journal before you deploy (`docs/how-to/operate.md`).

### Features

* **ci:** release carries per-platform SBOMs and provenance ([#76](https://github.com/SNCFdevelopers/uske/issues/76)) ([2b67af8](https://github.com/SNCFdevelopers/uske/commit/2b67af8273080b1eccfb869d25e7af284c17e6a9))
* **gate:** judge the transformed image that changes behaviour ([2e41d54](https://github.com/SNCFdevelopers/uske/commit/2e41d54d70bf2d5fbbd0d1a18862092f6ab9bdcd))
* **journal:** keep the journal in immutable segments under an S3 prefix ([be8bd46](https://github.com/SNCFdevelopers/uske/commit/be8bd462c2c4e06445896b8108994a5c0e1aee18))
* **outcomes:** the tier to repair is now called remediation-required ([4597c11](https://github.com/SNCFdevelopers/uske/commit/4597c111113d333465d137ce8cd02caa0bac139d))
* send unsigned CycloneDX SBOMs from a named registry ([#98](https://github.com/SNCFdevelopers/uske/issues/98)) ([f7e0602](https://github.com/SNCFdevelopers/uske/commit/f7e060218e23da078b7fdb6d998e37667d1ba242))


### Bug Fixes

* **deps:** Bump sigstore/cosign/cosign from v3.1.1 to v3.1.6 in the docker-patch group ([#115](https://github.com/SNCFdevelopers/uske/issues/115)) ([13b325e](https://github.com/SNCFdevelopers/uske/commit/13b325ef9fe986041fb60a3d747211c17b6dbaf4))
* **deps:** Bump the python-patch group with 3 updates ([#107](https://github.com/SNCFdevelopers/uske/issues/107)) ([7d5f60c](https://github.com/SNCFdevelopers/uske/commit/7d5f60c72acaa8e532ef791e844b543cc5541915))
* keep cited reports when the screen job is re-run ([#65](https://github.com/SNCFdevelopers/uske/issues/65)) ([bf3d661](https://github.com/SNCFdevelopers/uske/commit/bf3d6618149f55e0d30fa82e0eaa6eeb6ded2122))


### Documentation

* add the glossary and the reading-time checks ([#92](https://github.com/SNCFdevelopers/uske/issues/92)) ([8fc0ffb](https://github.com/SNCFdevelopers/uske/commit/8fc0ffb4195b73972200df3c3152811caff16bcc))
* **adr:** rule the ADRs ontrack review lists after the 0.15.0 track update ([#119](https://github.com/SNCFdevelopers/uske/issues/119)) ([1a56ed8](https://github.com/SNCFdevelopers/uske/commit/1a56ed8696abbf124c6f278520ddfb5b188020a0))
* archive the done OpenSpec changes and point the guide at v0.12 ([#126](https://github.com/SNCFdevelopers/uske/issues/126)) ([3f04f27](https://github.com/SNCFdevelopers/uske/commit/3f04f27b0db0f9b4f006100fe25a1cfb02b281dd))
* split arc42 into sections and add a LikeC4 model ([#93](https://github.com/SNCFdevelopers/uske/issues/93)) ([89db831](https://github.com/SNCFdevelopers/uske/commit/89db83173c7bf83c7964c221a06964eabf5fecc7))
* translate the remaining French to English ([#117](https://github.com/SNCFdevelopers/uske/issues/117)) ([5908294](https://github.com/SNCFdevelopers/uske/commit/5908294c4b846a56ecd942b3d5952a50dbb6461c))
* write highlights at the head of each release ([#101](https://github.com/SNCFdevelopers/uske/issues/101)) ([4141d3f](https://github.com/SNCFdevelopers/uske/commit/4141d3f1c3480cba468a2e64346034441884bde4))

## [0.11.1](https://github.com/SNCFdevelopers/uske/compare/v0.11.0...v0.11.1) (2026-10-22)


### Bug Fixes

* **ci:** vérifier les attestations du screening sous l'identité SNCFdevelopers ([#67](https://github.com/SNCFdevelopers/uske/issues/67)) ([8f3a319](https://github.com/SNCFdevelopers/uske/commit/8f3a319dcbd116d7e85939c359a8b52ae61189b2))

## [0.11.0](https://github.com/trivoallan/uske/compare/v0.10.0...v0.11.0) (2026-10-17)


### Features

* cribler une politique depuis GitHub Actions par un workflow réutilisable ([#59](https://github.com/trivoallan/uske/issues/59)) ([731c9e5](https://github.com/trivoallan/uske/commit/731c9e519f9cd732c7a078cf877fdaab137e24ea))


### Bug Fixes

* tenir le workflow réutilisable aux suites de sa revue finale ([#64](https://github.com/trivoallan/uske/issues/64)) ([7e01369](https://github.com/trivoallan/uske/commit/7e01369af42612dd2f97692737040a60c0b23fba))


### Documentation

* archiver report-per-judgment ([#63](https://github.com/trivoallan/uske/issues/63)) ([dfd81d2](https://github.com/trivoallan/uske/commit/dfd81d272a53ba3abdd12fe01012590376ea2e4e))
* cocher la suite de report-per-judgment, faite après la 0.9.1 ([#61](https://github.com/trivoallan/uske/issues/61)) ([ad3a90f](https://github.com/trivoallan/uske/commit/ad3a90f5b54408a7157b35548e989240caef976a))

## [0.10.0](https://github.com/trivoallan/uske/compare/v0.9.1...v0.10.0) (2026-10-17)


### Features

* distribuer une base grype rafraîchie hors des screenings ([#57](https://github.com/trivoallan/uske/issues/57)) ([cf8f81a](https://github.com/trivoallan/uske/commit/cf8f81ac72f4f0b9a978011082d8bbfe38181fe8))
* faire tourner les playbooks d'un autre dépôt sans modifier uske ([#60](https://github.com/trivoallan/uske/issues/60)) ([ee418dc](https://github.com/trivoallan/uske/commit/ee418dc7c5aa71eab627617fe46290aa53657b55))

## [0.9.1](https://github.com/trivoallan/uske/compare/v0.9.0...v0.9.1) (2026-10-17)


### Bug Fixes

* un rapport rejugé par uske screen n'écrase plus celui d'une décision antérieure ([#56](https://github.com/trivoallan/uske/issues/56)) ([c4bf159](https://github.com/trivoallan/uske/commit/c4bf159baefaa28f703b042b8218ffeaccbf50a9))


### Documentation

* proposer un rapport par jugement, jamais réécrit, et l'étape nommée au crochet ([#54](https://github.com/trivoallan/uske/issues/54)) ([5c77de6](https://github.com/trivoallan/uske/commit/5c77de68f14548e9f952586a84245d9a50a029e8))

## [0.9.0](https://github.com/trivoallan/uske/compare/v0.8.0...v0.9.0) (2026-10-17)


### Features

* un screening en une commande, et un Workflow par politique sans volume partagé ([#53](https://github.com/trivoallan/uske/issues/53)) ([a94a51b](https://github.com/trivoallan/uske/commit/a94a51b2f890c410142f2a80f48c928aea1ff611))


### Bug Fixes

* un rapport rejugé n'écrase plus celui d'une décision antérieure ([#44](https://github.com/trivoallan/uske/issues/44)) ([fe956bb](https://github.com/trivoallan/uske/commit/fe956bbd9c195568fd437ba886b4e63fa48faa49))


### Documentation

* aligner le README et l'arc42 sur ce que le code fait ([#46](https://github.com/trivoallan/uske/issues/46)) ([bd86b1c](https://github.com/trivoallan/uske/commit/bd86b1caa7454b27f5d64bd0625486821fe7c2c3))
* déclarer la documentation publique (SDR-0019) ([#47](https://github.com/trivoallan/uske/issues/47)) ([5c78c35](https://github.com/trivoallan/uske/commit/5c78c3506e5c0b58b547ee79ec6f7d5436ae523a))
* dire screening, pas criblage, comme le glossaire de référence ([#48](https://github.com/trivoallan/uske/issues/48)) ([8ff4d24](https://github.com/trivoallan/uske/commit/8ff4d240c1f3d103d338ed538d2fd50871ee261d))
* lever les imprécisions de fond relevées à la lecture à froid ([#52](https://github.com/trivoallan/uske/issues/52)) ([0578bb2](https://github.com/trivoallan/uske/commit/0578bb2d2639e145eee6b5b7402376ad77859454))
* passer la documentation en anglais, les décisions restent en français ([#51](https://github.com/trivoallan/uske/issues/51)) ([5959588](https://github.com/trivoallan/uske/commit/59595880f4f67f8a54ef1a63576de52e80bc615b))
* rédiger les douze sections du document d'architecture ([#42](https://github.com/trivoallan/uske/issues/42)) ([d13c480](https://github.com/trivoallan/uske/commit/d13c480727bfbd737f9acfbac4098c70d03d2ea6))
* réécrire le README en page produit commune à regis et knock (SDR-0020) ([#49](https://github.com/trivoallan/uske/issues/49)) ([5de2add](https://github.com/trivoallan/uske/commit/5de2add7599d5127fc2232c97654e6d9aba5b464))

## [0.8.0](https://github.com/trivoallan/uske/compare/v0.7.0...v0.8.0) (2026-10-16)


### Features

* lier la source au digest promu dans le journal ([#40](https://github.com/trivoallan/uske/issues/40)) ([2970b30](https://github.com/trivoallan/uske/commit/2970b30843711e12f74fe2ef18e36124e8adbd87))

## [0.7.0](https://github.com/trivoallan/uske/compare/v0.6.0...v0.7.0) (2026-10-16)


### Features

* distinguer le meilleur tier manqué et expliquer chaque raison du journal ([#36](https://github.com/trivoallan/uske/issues/36)) ([d437470](https://github.com/trivoallan/uske/commit/d437470ad7752e90d7c369d6c8f85a5d5bfe1192))
* ordonner la réparation d'une source refusée sur une règle réparable ([#38](https://github.com/trivoallan/uske/issues/38)) ([02faeba](https://github.com/trivoallan/uske/commit/02faeba67c0507ef70c4f57212c0f35a5c6c6f7c))

## [0.6.0](https://github.com/trivoallan/uske/compare/v0.5.0...v0.6.0) (2026-10-16)


### Features

* colorer la chronologie avec la palette SNCF Holding ([#34](https://github.com/trivoallan/uske/issues/34)) ([7a7ad15](https://github.com/trivoallan/uske/commit/7a7ad158839179e6e6d019fb19c81af5b880f62f))

## [0.5.0](https://github.com/trivoallan/uske/compare/v0.4.0...v0.5.0) (2026-10-16)


### Features

* colorer la chronologie selon l'état de chaque décision ([#33](https://github.com/trivoallan/uske/issues/33)) ([1b19f0f](https://github.com/trivoallan/uske/commit/1b19f0f90bb92c36dec81d6600247e535f51e7be))


### Bug Fixes

* le rapport d'une reconstruction ne montre plus ses sœurs ([#31](https://github.com/trivoallan/uske/issues/31)) ([7cb8af3](https://github.com/trivoallan/uske/commit/7cb8af3b78b212a8c4c87bd8c1e5a4456f892c94))

## [0.4.0](https://github.com/trivoallan/uske/compare/v0.3.0...v0.4.0) (2026-10-16)


### Features

* une ligne du journal nomme son criblage, une colonne par criblage ([#29](https://github.com/trivoallan/uske/issues/29)) ([2b938d0](https://github.com/trivoallan/uske/commit/2b938d0010a88ecaa3b14673fe35195ae0593d94))

## [0.3.0](https://github.com/trivoallan/uske/compare/v0.2.1...v0.3.0) (2026-10-16)


### Features

* une image reconstruite montre aussi sa source et ses sœurs ([#27](https://github.com/trivoallan/uske/issues/27)) ([8b7773b](https://github.com/trivoallan/uske/commit/8b7773bdd87c2dd31029c958ebbdfae19f0490d0))

## [0.2.1](https://github.com/trivoallan/uske/compare/v0.2.0...v0.2.1) (2026-10-16)


### Bug Fixes

* ne nommer le volume que pour un rapport qui y est rangé ([#25](https://github.com/trivoallan/uske/issues/25)) ([f211478](https://github.com/trivoallan/uske/commit/f211478f8d6174f58df167daea64885191e247a9))

## [0.2.0](https://github.com/trivoallan/uske/compare/v0.1.0...v0.2.0) (2026-10-16)


### Features

* uske decisions lit le journal pour l'équipe applicative et l'auditeur ([#22](https://github.com/trivoallan/uske/issues/22)) ([625513b](https://github.com/trivoallan/uske/commit/625513b85c65a412e3c3fa443ffcfe1c9da6ec67))


### Bug Fixes

* relire le journal même quand une valeur contient un U+2028 ([#23](https://github.com/trivoallan/uske/issues/23)) ([b301d29](https://github.com/trivoallan/uske/commit/b301d29fce99a72328a0ee8afc149245fb49479a))

## 0.1.0 (2026-10-16)


### Features

* adopter le socle commun ([#17](https://github.com/trivoallan/uske/issues/17)) ([09649d6](https://github.com/trivoallan/uske/commit/09649d6318f2d291b4ce3895a8ed4abda083c361))
* le screening fait juger ce que knock reconstruit avant de le promouvoir ([#13](https://github.com/trivoallan/uske/issues/13)) ([9488526](https://github.com/trivoallan/uske/commit/9488526f23053403b1d113635e4f0df76699f31a))
* une source à réparer passe par le transit, sa sortie est jugée avant d'être promue ([#11](https://github.com/trivoallan/uske/issues/11)) ([1531d8b](https://github.com/trivoallan/uske/commit/1531d8b621842aed057a79e0a9a7cdaa5c09b27e))
* uske beats time between regis and knock, and records ([bb28090](https://github.com/trivoallan/uske/commit/bb28090d3db29d648b1746fb43d6cb5364c90338))


### Bug Fixes

* aligner le playbook figé sur la lecture corrigée de cve-fixable ([#10](https://github.com/trivoallan/uske/issues/10)) ([5723d6a](https://github.com/trivoallan/uske/commit/5723d6a871464ad4684815902599b1e6e0226ecb))
* aligner les playbooks figés sur la liste de licences du dossier ([#8](https://github.com/trivoallan/uske/issues/8)) ([dc18bf1](https://github.com/trivoallan/uske/commit/dc18bf14644434d3e8ec30f788faa23077c80ffa))


### Documentation

* archiver issue-transformation ([#14](https://github.com/trivoallan/uske/issues/14)) ([27d2020](https://github.com/trivoallan/uske/commit/27d20200d7f1383a8e3e1bfeaf3294de9e22b1bd))
* écrire les contraintes et nommer les écarts ouverts ([#4](https://github.com/trivoallan/uske/issues/4)) ([35529a6](https://github.com/trivoallan/uske/commit/35529a61b7fc98fd8875a2f0eb2af003fad3b289))
* faire entrer le dépôt dans la méthode ([#3](https://github.com/trivoallan/uske/issues/3)) ([073e771](https://github.com/trivoallan/uske/commit/073e7714878cbe5912f19ba96f66d6c74a0ca333))
* proposer l'issue « transformation requise », par le transit de knock ([#9](https://github.com/trivoallan/uske/issues/9)) ([4dd1cb9](https://github.com/trivoallan/uske/commit/4dd1cb94ba348ada912989d8e590dfe128b5a24f))
