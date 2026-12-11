# Changelog

## [0.3.0](https://github.com/syedsadiquh/tartib/compare/v0.2.0...v0.3.0) (2026-12-11)


### Features

* **api:** version API routes under /api/v1 ([f0cd855](https://github.com/syedsadiquh/tartib/commit/f0cd855c849b0dec6b9bbff01fd8d87a9f65fabe))
* **api:** version API routes under /api/v1 ([5868ec6](https://github.com/syedsadiquh/tartib/commit/5868ec686314b580bdf7be1caa599a2404228127))
* **engine:** add planning frames and office gate ([6673c11](https://github.com/syedsadiquh/tartib/commit/6673c1117ffcba6d68964cc771aaf7c5514ebfe4))
* **engine:** add planning frames and office gate ([b6c22dc](https://github.com/syedsadiquh/tartib/commit/b6c22dc95c6d7f02e72c61f49c45e1ddbbfd7caf))
* **engine:** add time primitives and test builders ([90485d8](https://github.com/syedsadiquh/tartib/commit/90485d8a33975ba61efb5addefb2acfaf9de6ee9))
* **engine:** add time primitives and test builders ([9f6637e](https://github.com/syedsadiquh/tartib/commit/9f6637e91d73e8f2c5980fbd6eda5a3e7db8158c))
* **engine:** deliver pure scheduling engine stack ([70b1659](https://github.com/syedsadiquh/tartib/commit/70b16593f4b7b9c8d32c857274c73bd6d3b5b07c))
* **engine:** diff plans and classify changes ([707cf27](https://github.com/syedsadiquh/tartib/commit/707cf278266b989ca8c9da8753ef6866ff672241))
* **engine:** enforce planning invariants ([642b4de](https://github.com/syedsadiquh/tartib/commit/642b4de27e6c4b740b853eb8d7c65e38f29074b1))
* **engine:** orchestrate planning by configured precedence ([4a0a9e0](https://github.com/syedsadiquh/tartib/commit/4a0a9e099ac5f1cfa1884ee9f493c5dd45a2c122))
* **engine:** order tasks by eligibility and dependencies ([5c830b1](https://github.com/syedsadiquh/tartib/commit/5c830b16e8c41d55d97d3a2034256957a64c110e))
* **engine:** place habit occurrences ([174aa09](https://github.com/syedsadiquh/tartib/commit/174aa09d2f00521b375a355dfb7598c9b4e1ba4f))
* **engine:** place meetings, pinned and frozen blocks ([e1dcbc4](https://github.com/syedsadiquh/tartib/commit/e1dcbc48263aba64f145cafb8388c256d4f54afd))
* **engine:** plan data types, interval and the invariant error ([e14490c](https://github.com/syedsadiquh/tartib/commit/e14490ccd03d3f7b5bb691881a1a6f90fe649bb7))
* **engine:** preview task gains with what-if plans ([4dde24b](https://github.com/syedsadiquh/tartib/commit/4dde24b85ee8b9c29bc34f5ec181a2a2857879a7))
* **engine:** rule codes, categories and title templates ([953b84a](https://github.com/syedsadiquh/tartib/commit/953b84aa7300d74694b779c840156142a8d39fa0))
* **engine:** schedule prayers and qada ([84cdbb0](https://github.com/syedsadiquh/tartib/commit/84cdbb08c6fb49c7728aaedd48a16d8aa7c3d460))
* **engine:** search free slots for task chunks ([2c73a12](https://github.com/syedsadiquh/tartib/commit/2c73a12620e0f70a68834d05f059a5358420b1f6))
* **engine:** shrink habits minimally for deadline tasks ([c984400](https://github.com/syedsadiquh/tartib/commit/c984400e9ce862e7ebbc93727f8621a5e503c1a2))
* **engine:** split task work into chunks ([45d9589](https://github.com/syedsadiquh/tartib/commit/45d95898b7c80389884c3e7f16d3e791fd33ab56))
* **engine:** types and rule codes for the planner ([52ded9a](https://github.com/syedsadiquh/tartib/commit/52ded9ae3343ddbb03400f960903699c5b970f59))


### Performance Improvements

* **engine:** batch occupancy interval merging ([43f0ca7](https://github.com/syedsadiquh/tartib/commit/43f0ca7d32a527f18d3fa7f548d1b514f498f92d))


### Miscellaneous Chores

* **release:** M2 complete ([02e1bf2](https://github.com/syedsadiquh/tartib/commit/02e1bf20620438b4d420e8a94b622d42f3bf67ee))

## [0.2.0](https://github.com/syedsadiquh/tartib/compare/v0.1.0...v0.2.0) (2026-12-02)


### Features

* **db:** declarative base, mixins and alembic scaffold ([65a5340](https://github.com/syedsadiquh/tartib/commit/65a53402651d22eae36962c257d25a46eb2545c9))
* **db:** declarative base, mixins and alembic scaffold ([61163b3](https://github.com/syedsadiquh/tartib/commit/61163b3ff42f8a14d9b8d2b87fd7b4bad75f0f16))
* **db:** default settings values for every section and vocabulary ([e4d3d25](https://github.com/syedsadiquh/tartib/commit/e4d3d25fbd807394b2a0feb94eb065b60a2b0cd4))
* **db:** default settings values for every section and vocabulary ([e6239eb](https://github.com/syedsadiquh/tartib/commit/e6239ebe59a0be954bfea1a7026db7bf490e2bf4))
* **db:** idempotent seeder, seed CLI and startup wiring ([445ae23](https://github.com/syedsadiquh/tartib/commit/445ae23c260fc833d600f41e48bfb8315f39da9c))
* **db:** idempotent seeder, seed CLI and startup wiring ([0b2391f](https://github.com/syedsadiquh/tartib/commit/0b2391fccc9bc86c836acb8fcf58153cffc71b72))
* **db:** identity, agent, google and calendar models ([a17a7b3](https://github.com/syedsadiquh/tartib/commit/a17a7b3675e29d99c017177e0514ed5f94344f9d))
* **db:** identity, agent, google and calendar models ([aef19d3](https://github.com/syedsadiquh/tartib/commit/aef19d3cee7f901cb7a1b71faa123446eb750c90))
* **db:** migration 0001 and the schema guarantees ([18d13e0](https://github.com/syedsadiquh/tartib/commit/18d13e06711a5ba132fb640cae064467d5b6b610))
* **db:** migration 0001 and the schema guarantees ([caa6ca0](https://github.com/syedsadiquh/tartib/commit/caa6ca0270ff09daffc6e1be8d61447a3de62ff6))
* **db:** placement, plan, log and infra models ([da0fcab](https://github.com/syedsadiquh/tartib/commit/da0fcabd186619a09884a35b1b5837366a676390))
* **db:** placement, plan, log and infra models ([c82fd69](https://github.com/syedsadiquh/tartib/commit/c82fd690ee24506f7e1021930b4ba172b52c2487))
* **db:** pydantic models for the settings sections ([d44c34c](https://github.com/syedsadiquh/tartib/commit/d44c34c3c99ce112cca3fd0c55b7667e03a9f45e))
* **db:** pydantic models for the settings sections ([88e5fd9](https://github.com/syedsadiquh/tartib/commit/88e5fd905c987c8f00cb59d166b544ee9408a4b9))
* **db:** settings models, seeder and startup wiring ([e5577dd](https://github.com/syedsadiquh/tartib/commit/e5577dda4dc02e86972cda15d3a9291ad08616ec))
* **db:** task, habit and prayer models ([9050841](https://github.com/syedsadiquh/tartib/commit/905084177bec9b0d5c92100fae04a983aea9f872))
* **db:** task, habit and prayer models ([6a1ea80](https://github.com/syedsadiquh/tartib/commit/6a1ea806bc326ccd41e417458b0bceba464795b3))
* **db:** tenant key on user-owned tables so multi-user stays additive ([94914ef](https://github.com/syedsadiquh/tartib/commit/94914ef4696abf6da9f8998922228d89a9e3c9c5))
* **db:** tenant key on user-owned tables so multi-user stays additive ([d2d9b7e](https://github.com/syedsadiquh/tartib/commit/d2d9b7e4e384710f45f331474cc81e23c666ea6b))
* **db:** the data model and migration 0001 ([21eb42e](https://github.com/syedsadiquh/tartib/commit/21eb42e995a83cb80c2a41587d75620a3c125f6f))


### Bug Fixes

* **repo:** give the tracker workflow a repo and re-run on labels ([54ab98b](https://github.com/syedsadiquh/tartib/commit/54ab98b09d692a38362e127eaaafa716fc284fb8))
* **repo:** give the tracker workflow a repo and re-run on labels ([8ffff00](https://github.com/syedsadiquh/tartib/commit/8ffff0000ed2b2a343f21018a72e8c33b87f6fda))


### Miscellaneous Chores

* **release:** M1 complete ([bc012ba](https://github.com/syedsadiquh/tartib/commit/bc012ba25a7ea4322cf18ccd6cec48d7680d0914))

## [0.1.0](https://github.com/syedsadiquh/Tartib/compare/v0.1.0...v0.1.0) (2026-11-23)


### Features

* **api:** add database sessions, the CLI entry point and a health route ([8fbfac7](https://github.com/syedsadiquh/Tartib/commit/8fbfac75f251dd33191780107c27747bcdd7298e))
* **api:** add database sessions, the CLI entry point and a health route ([5334281](https://github.com/syedsadiquh/Tartib/commit/5334281af4e7c29b7149d4b2ed4c994d737e3246))
* backend skeleton with package, config, clock, health API and architecture guards ([4cd71f4](https://github.com/syedsadiquh/Tartib/commit/4cd71f4023443d7ecd31cb61257985d36379e69d))
* **config:** add environment settings, technical constants and a frozen clock ([741a559](https://github.com/syedsadiquh/Tartib/commit/741a55941a5efafa03934204528b514793564095))
* **config:** add environment settings, technical constants and a frozen clock ([173807b](https://github.com/syedsadiquh/Tartib/commit/173807b978c012faba0538dbe0e0745ac77e2b33))
* **package:** scaffold the backend package on Python 3.15 ([6ada0bb](https://github.com/syedsadiquh/Tartib/commit/6ada0bb4854a8b69b2cf9dffa5b4a8c3576e0896))
* **package:** scaffold the backend package on Python 3.15 ([6f82111](https://github.com/syedsadiquh/Tartib/commit/6f8211111f4622f825e58a17ce10045acf3fd81c))
* scaffold the web app with API rewrite and test rig ([500f37b](https://github.com/syedsadiquh/Tartib/commit/500f37b6f203d3ea76c70d3ba889728cbca48712))


### Bug Fixes

* **release:** github actions node20 depricated warning ([b1a5bb2](https://github.com/syedsadiquh/Tartib/commit/b1a5bb2a52a86b04a3ad154d419e9eccbe7cb304))


### Miscellaneous Chores

* **release:** M0 complete ([5a1e737](https://github.com/syedsadiquh/Tartib/commit/5a1e7374a5d1c99b7fb0bc8a2cb30ffd59d43bb2))

## 0.1.0 (2026-11-23)


### Features

* **api:** add database sessions, the CLI entry point and a health route ([8fbfac7](https://github.com/syedsadiquh/Tartib/commit/8fbfac75f251dd33191780107c27747bcdd7298e))
* **api:** add database sessions, the CLI entry point and a health route ([5334281](https://github.com/syedsadiquh/Tartib/commit/5334281af4e7c29b7149d4b2ed4c994d737e3246))
* backend skeleton with package, config, clock, health API and architecture guards ([4cd71f4](https://github.com/syedsadiquh/Tartib/commit/4cd71f4023443d7ecd31cb61257985d36379e69d))
* **config:** add environment settings, technical constants and a frozen clock ([741a559](https://github.com/syedsadiquh/Tartib/commit/741a55941a5efafa03934204528b514793564095))
* **config:** add environment settings, technical constants and a frozen clock ([173807b](https://github.com/syedsadiquh/Tartib/commit/173807b978c012faba0538dbe0e0745ac77e2b33))
* **package:** scaffold the backend package on Python 3.15 ([6ada0bb](https://github.com/syedsadiquh/Tartib/commit/6ada0bb4854a8b69b2cf9dffa5b4a8c3576e0896))
* **package:** scaffold the backend package on Python 3.15 ([6f82111](https://github.com/syedsadiquh/Tartib/commit/6f8211111f4622f825e58a17ce10045acf3fd81c))
* scaffold the web app with API rewrite and test rig ([500f37b](https://github.com/syedsadiquh/Tartib/commit/500f37b6f203d3ea76c70d3ba889728cbca48712))


### Miscellaneous Chores

* **release:** M0 complete ([5a1e737](https://github.com/syedsadiquh/Tartib/commit/5a1e7374a5d1c99b7fb0bc8a2cb30ffd59d43bb2))
