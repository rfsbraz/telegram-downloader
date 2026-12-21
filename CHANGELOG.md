## [1.1.2](https://github.com/rfsbraz/telegram-downloader/compare/v1.1.1...v1.1.2) (2026-01-22)


### Bug Fixes

* add missing dependency ([4542021](https://github.com/rfsbraz/telegram-downloader/commit/454202198134f12a4e8561bde262b69cad10035b))

## [1.9.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.8.0...v1.9.0) (2026-12-18)


### Features

* **config:** publish a JSON Schema for the config ([#147](https://github.com/rfsbraz/telegram-downloader/issues/147)) ([6f3be56](https://github.com/rfsbraz/telegram-downloader/commit/6f3be563cde13daf7f5c7a87a7ab8cdaa61cdd3a))


### Bug Fixes

* **logging:** mask phone number and API hash in debug logs ([#154](https://github.com/rfsbraz/telegram-downloader/issues/154)) ([46ff526](https://github.com/rfsbraz/telegram-downloader/commit/46ff5260df838e1363e3208752247a92a396ab8d))

## [1.8.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.7.0...v1.8.0) (2026-11-26)


### Features

* **metrics:** add opt-in prometheus /metrics endpoint ([#132](https://github.com/rfsbraz/telegram-downloader/issues/132)) ([8557cd1](https://github.com/rfsbraz/telegram-downloader/commit/8557cd10bf0fafd903ba6a3418b126fef86d14d3))
* **unraid:** add a Community Applications XML template ([#131](https://github.com/rfsbraz/telegram-downloader/issues/131)) ([2e5b2fe](https://github.com/rfsbraz/telegram-downloader/commit/2e5b2feb3652d3895dbd5ba96efd5654794b7e16))

## [1.7.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.6.0...v1.7.0) (2026-11-16)


### Features

* **downloader:** add TDL_DRY_RUN to preview downloads without writing state ([#124](https://github.com/rfsbraz/telegram-downloader/issues/124)) ([1f85d80](https://github.com/rfsbraz/telegram-downloader/commit/1f85d80120cb1adf66485b32a0d41a69ccaa7260))
* **filters:** add opt-in downloads for Telegram photos ([#122](https://github.com/rfsbraz/telegram-downloader/issues/122)) ([1d98e30](https://github.com/rfsbraz/telegram-downloader/commit/1d98e306f4f5f8bf859ef5ecdabc671d5943d772))


### Bug Fixes

* **config:** return t.me/c chat ids as ints ([#128](https://github.com/rfsbraz/telegram-downloader/issues/128)) ([56c62ea](https://github.com/rfsbraz/telegram-downloader/commit/56c62eafbc2b7f5fad1954fd2f769adbf64d9998))
* **downloads:** reserve only the unwritten part of running downloads ([#117](https://github.com/rfsbraz/telegram-downloader/issues/117)) ([62bcd68](https://github.com/rfsbraz/telegram-downloader/commit/62bcd68e63f3820816539f199ec67d046d9bdd4d))
* **filters:** pass PatternFilter the include and exclude kwargs it expects ([#125](https://github.com/rfsbraz/telegram-downloader/issues/125)) ([120b25c](https://github.com/rfsbraz/telegram-downloader/commit/120b25c527e38148581a7287bebc7a24ac01dde2))

## [1.6.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.5.0...v1.6.0) (2026-11-09)


### Features

* **downloader:** keep a free space reserve and defer downloads when the disk is full ([#115](https://github.com/rfsbraz/telegram-downloader/issues/115)) ([29adcb3](https://github.com/rfsbraz/telegram-downloader/commit/29adcb350226883282d3e69aa7d160c7ba2f3a03))


### Bug Fixes

* **deps:** move from unmaintained Pyrogram to the kurigram fork ([#116](https://github.com/rfsbraz/telegram-downloader/issues/116)) ([b73d6f8](https://github.com/rfsbraz/telegram-downloader/commit/b73d6f8d9e46ca9768a1759dd1e55b305deb8f45))
* **health:** detect stalled checks independently of heartbeats ([#112](https://github.com/rfsbraz/telegram-downloader/issues/112)) ([14f2dd9](https://github.com/rfsbraz/telegram-downloader/commit/14f2dd907661b082c77eda1f7deb077faa8bebc2))

## [1.5.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.4.2...v1.5.0) (2026-10-20)


### Features

* **hooks:** run configurable command after each successful download ([#55](https://github.com/rfsbraz/telegram-downloader/issues/55)) ([01d422c](https://github.com/rfsbraz/telegram-downloader/commit/01d422ccb9b9788b481ddfd23e3e3e04ca2c7f41))


### Bug Fixes

* **config:** let env vars override the config file and read list filters from env ([#99](https://github.com/rfsbraz/telegram-downloader/issues/99)) ([5917eff](https://github.com/rfsbraz/telegram-downloader/commit/5917eff7536eca4a707f68bdb9f7dc6762af7214))
* **config:** validate retries and log level, fall back to global allow_archives ([#101](https://github.com/rfsbraz/telegram-downloader/issues/101)) ([d232ffe](https://github.com/rfsbraz/telegram-downloader/commit/d232ffe12681395c6d85da14d9391ffa5a54fcf6))
* **filters:** make source date filters load and compare ([#95](https://github.com/rfsbraz/telegram-downloader/issues/95)) ([f19310c](https://github.com/rfsbraz/telegram-downloader/commit/f19310c039b8722a9eaf4103996cccea3a359e59))

## [1.4.2](https://github.com/rfsbraz/telegram-downloader/compare/v1.4.1...v1.4.2) (2026-10-20)


### Bug Fixes

* **auth:** report expired Telegram session instead of crash-looping ([#88](https://github.com/rfsbraz/telegram-downloader/issues/88)) ([90a3159](https://github.com/rfsbraz/telegram-downloader/commit/90a31594301a7ba0284d44cd190b1d1ac88aef21))
* **check:** isolate per-source failures in run_check ([#89](https://github.com/rfsbraz/telegram-downloader/issues/89)) ([75a6af9](https://github.com/rfsbraz/telegram-downloader/commit/75a6af96ad1c1dde4249b87b16db77968cc98412))
* **downloads:** prevent concurrent same-name collisions and cursor regression ([#50](https://github.com/rfsbraz/telegram-downloader/issues/50)) ([0324056](https://github.com/rfsbraz/telegram-downloader/commit/03240566cb01d232303daf6e15d3b7665365bb77))
* **state:** cap retry attempts for pending downloads ([#49](https://github.com/rfsbraz/telegram-downloader/issues/49)) ([f7c8cf2](https://github.com/rfsbraz/telegram-downloader/commit/f7c8cf2c44627d9b98378643e4c7f650cc354465))

## [1.4.1](https://github.com/rfsbraz/telegram-downloader/compare/v1.4.0...v1.4.1) (2026-10-14)


### Bug Fixes

* **downloader:** respect FloodWait swallowed by pyrogram and keep retry budget ([#84](https://github.com/rfsbraz/telegram-downloader/issues/84)) ([0571294](https://github.com/rfsbraz/telegram-downloader/commit/0571294207ff2a5ec6fa7776e91f4eaf671f5f0d))

## [1.4.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.3.1...v1.4.0) (2026-10-12)


### Features

* **daemon:** download scheduling windows and bandwidth throttling ([#56](https://github.com/rfsbraz/telegram-downloader/issues/56)) ([03d0d59](https://github.com/rfsbraz/telegram-downloader/commit/03d0d59bb2a887ece92c6eba5fd9dee687c82361))

## [1.3.1](https://github.com/rfsbraz/telegram-downloader/compare/v1.3.0...v1.3.1) (2026-10-11)


### Bug Fixes

* **security:** preserve non-Latin characters in sanitized file names ([#79](https://github.com/rfsbraz/telegram-downloader/issues/79)) ([88d9849](https://github.com/rfsbraz/telegram-downloader/commit/88d9849fca74dfc8a6ee954a4fa83bd516674a68))

## [1.3.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.2.1...v1.3.0) (2026-07-12)


### Features

* **stats:** log run summary at end of each check ([#54](https://github.com/rfsbraz/telegram-downloader/issues/54)) ([91c582e](https://github.com/rfsbraz/telegram-downloader/commit/91c582eba179ad2584afcfa8b448a7899ca26b52))


### Bug Fixes

* **config:** tolerate gaps in TDL_SOURCES_N numbering ([#51](https://github.com/rfsbraz/telegram-downloader/issues/51)) ([10f78a0](https://github.com/rfsbraz/telegram-downloader/commit/10f78a070ba13ee10563c4591b92e4926af5aae4))
* **daemon:** timezone-aware health timestamps and heartbeat ([#48](https://github.com/rfsbraz/telegram-downloader/issues/48)) ([b50393d](https://github.com/rfsbraz/telegram-downloader/commit/b50393d0f2735a8293e3174b7f3e80f5fab16662))
* **sources:** skip unresolvable sources instead of crash-looping ([#52](https://github.com/rfsbraz/telegram-downloader/issues/52)) ([a163750](https://github.com/rfsbraz/telegram-downloader/commit/a163750cb943d56805560a636fc63344212441a8))
* **startup:** survive pyrogram dialog parsing crash during peer cache load ([#53](https://github.com/rfsbraz/telegram-downloader/issues/53)) ([94c2282](https://github.com/rfsbraz/telegram-downloader/commit/94c2282d74e4212e4770db0d8f2cb151297610c0))

## [1.2.1](https://github.com/rfsbraz/telegram-downloader/compare/v1.2.0...v1.2.1) (2026-03-04)


### Bug Fixes

* detect and retry zero-byte downloads ([#27](https://github.com/rfsbraz/telegram-downloader/issues/27)) ([6d191e9](https://github.com/rfsbraz/telegram-downloader/commit/6d191e9c3be355120628f2b3e449580572425366))

## [1.2.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.1.2...v1.2.0) (2026-02-17)


### Features

* add persistent download tracking via file_unique_id ([#23](https://github.com/rfsbraz/telegram-downloader/issues/23)) ([0b23ec7](https://github.com/rfsbraz/telegram-downloader/commit/0b23ec729d0137329341bfb467bc57525baeba8e))

## [1.1.2](https://github.com/rfsbraz/telegram-downloader/compare/v1.1.1...v1.1.2) (2026-01-27)


### Bug Fixes

* reduce default concurrent downloads to 1 ([#19](https://github.com/rfsbraz/telegram-downloader/issues/19)) ([02ae06b](https://github.com/rfsbraz/telegram-downloader/commit/02ae06b54ff95c012ddb722ad97d1ab9a44edfc0))

## [1.1.1](https://github.com/rfsbraz/telegram-downloader/compare/v1.1.0...v1.1.1) (2026-01-27)


### Bug Fixes

* handle bind-mount permissions with entrypoint ([#17](https://github.com/rfsbraz/telegram-downloader/issues/17)) ([5cf3c96](https://github.com/rfsbraz/telegram-downloader/commit/5cf3c96fe741c02ae5e8de49128d38696d1eb2d6))

## [1.1.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.0...v1.1.0) (2026-01-26)


### Features

* add flat storage option to skip channel subfolders ([#13](https://github.com/rfsbraz/telegram-downloader/issues/13)) ([707c356](https://github.com/rfsbraz/telegram-downloader/commit/707c356c6eecba352b6212d2d2c1384d4d49f4c2))


### Bug Fixes

* **ci:** docs workflow triggers on main branch ([#9](https://github.com/rfsbraz/telegram-downloader/issues/9)) ([1e2c683](https://github.com/rfsbraz/telegram-downloader/commit/1e2c68340b85e768ee1ed2c5b41139167d9ac2d9))

## 1.0.0 (2026-01-24)


### Features

* Add dynamic variable loading ([f19c4c7](https://github.com/rfsbraz/telegram-downloader/commit/f19c4c7da8df0e4f5c2b5c9375432f217abf6490))
* CI/CD fixes and flow improvement ([b81c0ea](https://github.com/rfsbraz/telegram-downloader/commit/b81c0ead6d5c0a4a34415791f35ccb906bc009ca))
* pre-launch cleanup and improvements ([1411914](https://github.com/rfsbraz/telegram-downloader/commit/141191483912b8cf856d605dab51d0ede3627184))


### Bug Fixes

* add missing dependency ([4542021](https://github.com/rfsbraz/telegram-downloader/commit/454202198134f12a4e8561bde262b69cad10035b))
* Broken links ([3ca305d](https://github.com/rfsbraz/telegram-downloader/commit/3ca305d7d2b5f8eab572b6f783d13e56787739ce))
* ci ([2668b4e](https://github.com/rfsbraz/telegram-downloader/commit/2668b4e883261035d3c42084fa3a65a7334adfc6))
* dockerfile build issue ([2db390f](https://github.com/rfsbraz/telegram-downloader/commit/2db390f213afecd669ea02b57993b1633e13e8bc))
* incorrect field mapping ([f168e72](https://github.com/rfsbraz/telegram-downloader/commit/f168e725419baafe1fd3f77a8360d0ba8cb96d2d))
* remove pyproject ([662652b](https://github.com/rfsbraz/telegram-downloader/commit/662652b7a351d31b4ebcb8553e7cc2a6f5857ca9))
* remove stray markdown fence from pyproject.toml ([14f0c2b](https://github.com/rfsbraz/telegram-downloader/commit/14f0c2bfbc1596ec3e555ff5fcbbdfac967f3863))
* remove uneeded line ([b091c25](https://github.com/rfsbraz/telegram-downloader/commit/b091c2522741844fb7c214cc31eb407286c4eb3e))

## [1.1.1](https://github.com/rfsbraz/telegram-downloader/compare/v1.1.0...v1.1.1) (2026-01-21)


### Bug Fixes

* incorrect field mapping ([f168e72](https://github.com/rfsbraz/telegram-downloader/commit/f168e725419baafe1fd3f77a8360d0ba8cb96d2d))

# [1.1.0](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.5...v1.1.0) (2026-01-21)


### Features

* Add dynamic variable loading ([f19c4c7](https://github.com/rfsbraz/telegram-downloader/commit/f19c4c7da8df0e4f5c2b5c9375432f217abf6490))

## [1.0.5](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.4...v1.0.5) (2026-01-21)


### Bug Fixes

* dockerfile build issue ([2db390f](https://github.com/rfsbraz/telegram-downloader/commit/2db390f213afecd669ea02b57993b1633e13e8bc))

## [1.0.4](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.3...v1.0.4) (2026-01-21)


### Bug Fixes

* Broken links ([3ca305d](https://github.com/rfsbraz/telegram-downloader/commit/3ca305d7d2b5f8eab572b6f783d13e56787739ce))

## [1.0.3](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.2...v1.0.3) (2026-01-21)


### Bug Fixes

* remove uneeded line ([b091c25](https://github.com/rfsbraz/telegram-downloader/commit/b091c2522741844fb7c214cc31eb407286c4eb3e))

## [1.0.2](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.1...v1.0.2) (2026-01-21)


### Bug Fixes

* ci ([2668b4e](https://github.com/rfsbraz/telegram-downloader/commit/2668b4e883261035d3c42084fa3a65a7334adfc6))

## [1.0.1](https://github.com/rfsbraz/telegram-downloader/compare/v1.0.0...v1.0.1) (2026-01-21)


### Bug Fixes

* remove pyproject ([662652b](https://github.com/rfsbraz/telegram-downloader/commit/662652b7a351d31b4ebcb8553e7cc2a6f5857ca9))

# 1.0.0 (2026-01-21)


### Bug Fixes

* remove stray markdown fence from pyproject.toml ([14f0c2b](https://github.com/rfsbraz/telegram-downloader/commit/14f0c2bfbc1596ec3e555ff5fcbbdfac967f3863))
