# Changelog

## [0.7.0](https://github.com/syedsadiquh/tartib/compare/v0.6.0...v0.7.0) (2026-12-14)


### Features

* **api:** add the per-feature query hooks ([cf467a5](https://github.com/syedsadiquh/tartib/commit/cf467a566cefc234e54f8cb4ae3b86adf3630f8f))
* **api:** add the typed client, query keys and client defaults ([de9d483](https://github.com/syedsadiquh/tartib/commit/de9d48321ff9f414e68bddb7f90cd6dd23f45054))
* **api:** add the undoable mutation hooks ([92f1d0c](https://github.com/syedsadiquh/tartib/commit/92f1d0ced39e375334b4074e2228c1d0bbe72caf))
* **api:** poll the data version and invalidate what it changes ([d1b138f](https://github.com/syedsadiquh/tartib/commit/d1b138fd305c89862168519343d9246913d2822e))
* **api:** report the app version and commit from /health ([9e3b209](https://github.com/syedsadiquh/tartib/commit/9e3b2091ee3369c13df393f5354561c152e6c7d5))
* **api:** report the version and commit, and show them in the web app ([#281](https://github.com/syedsadiquh/tartib/issues/281)) ([da2f665](https://github.com/syedsadiquh/tartib/commit/da2f6655e6fee86ecf0ed2dec506789088a9b617))
* **web:** add design tokens, fonts and the theme runtime ([162d5a4](https://github.com/syedsadiquh/tartib/commit/162d5a48885dcec7825341944d6ec8237585a231))
* **web:** add duration, surfaces and the empty, loading and error states ([9e35094](https://github.com/syedsadiquh/tartib/commit/9e35094dc56c3d1bfde667341ed7a59f43f1afe8))
* **web:** add the combobox and the number stepper ([04cbb5d](https://github.com/syedsadiquh/tartib/commit/04cbb5d88d374ad7f3484473eac1cbb8c4bf57f6))
* **web:** add the command palette ([2772c3b](https://github.com/syedsadiquh/tartib/commit/2772c3bfe162cf80cb57a99a90ffc427e4045c7b)), closes [#91](https://github.com/syedsadiquh/tartib/issues/91)
* **web:** add the component library primitives ([da0cbf3](https://github.com/syedsadiquh/tartib/commit/da0cbf35d630fed6284b1a5ea5d6aff3a0fb5ab7))
* **web:** add the desktop and mobile shells with global shortcuts ([d110ef8](https://github.com/syedsadiquh/tartib/commit/d110ef827fe21b8c5827f1cbe55fcf4a9032fdce))
* **web:** add the error boundaries, offline banner and 404 ([3c91188](https://github.com/syedsadiquh/tartib/commit/3c91188a8ead2c021a2866908da119c4594fa060))
* **web:** add the interaction primitives and undo ([8534ecc](https://github.com/syedsadiquh/tartib/commit/8534ecca8158579f5c999a20c49ba47ceaf5faab))
* **web:** add the login screen and the passkey flows ([c36dd3f](https://github.com/syedsadiquh/tartib/commit/c36dd3f4a99862913aeb3d5a57eedc0999926dd2)), closes [#90](https://github.com/syedsadiquh/tartib/issues/90)
* **web:** add the M6 web foundation ([#283](https://github.com/syedsadiquh/tartib/issues/283)) ([3088761](https://github.com/syedsadiquh/tartib/commit/30887615a3351d3b2b0b7bcb43a2c53a3b09a058))
* **web:** add the popover and the two menus ([97f7a55](https://github.com/syedsadiquh/tartib/commit/97f7a55e02d2fa7a51fa7752ce8c08f8bc6bd283))
* **web:** add the sheet, drawer and confirm dialog ([d2be567](https://github.com/syedsadiquh/tartib/commit/d2be5673c811246cc86952c9deb90bdc9542f224))
* **web:** add the switch, checkbox and select ([61c6379](https://github.com/syedsadiquh/tartib/commit/61c637904e84e96d935560a2b65858bac07245cf))
* **web:** add the time and date inputs ([2fa9bc7](https://github.com/syedsadiquh/tartib/commit/2fa9bc79366bffc03d1bf567893ba7eb484ef066))
* **web:** read every date in the settings timezone ([2dab221](https://github.com/syedsadiquh/tartib/commit/2dab2210366d5cacb6f7deea798d75f197cbc9cd))
* **web:** show every component in the design preview ([c809098](https://github.com/syedsadiquh/tartib/commit/c8090984c0ecb324828c559b8b5ab0b64ac9353c))
* **web:** show the combobox and the stepper in the preview ([647abce](https://github.com/syedsadiquh/tartib/commit/647abceaadfca4bd8f1a9d70ecb3e5f6872914a6))
* **web:** show the form controls in the preview ([e460e45](https://github.com/syedsadiquh/tartib/commit/e460e458f2dba38aa6df22e9dc1ad669da0572fa))
* **web:** show the popover and the menus in the preview ([d75c84c](https://github.com/syedsadiquh/tartib/commit/d75c84c150c7c89e0839053da28819e7ab58e7da))
* **web:** show the primitives and the undo toast in the preview ([e7165d0](https://github.com/syedsadiquh/tartib/commit/e7165d06d429c0ed9799f67c70debda19db5c2d6))
* **web:** show the sheet, drawer and confirm dialog in the preview ([c4251c0](https://github.com/syedsadiquh/tartib/commit/c4251c05a2fcf1c9501b9276617e32b301c2ff25))
* **web:** show the time and date inputs in the preview ([7b7f7e4](https://github.com/syedsadiquh/tartib/commit/7b7f7e49b9ec565185231a75a2d7ba7b53e18f18))
* **web:** show the versions and warn on a mismatch ([0b72cd6](https://github.com/syedsadiquh/tartib/commit/0b72cd6a4b06b60a313aa7a35b953656561364d3))


### Bug Fixes

* **api:** expect the version surfaces in the health smoke test ([a77fa14](https://github.com/syedsadiquh/tartib/commit/a77fa14601cc7c68e7558ddbc88a3e9545e367c7))
* **api:** expect the version surfaces in the health smoke test ([#284](https://github.com/syedsadiquh/tartib/issues/284)) ([2c178ab](https://github.com/syedsadiquh/tartib/commit/2c178abf90bf62be4c15a1f410e392205d5fcb1b))
* **web:** give each theme a color-scheme ([e5c4383](https://github.com/syedsadiquh/tartib/commit/e5c4383406e25506ca3b0f6228ec0466dec6a64e))


### Chores

* **release:** M6 complete ([3a1d614](https://github.com/syedsadiquh/tartib/commit/3a1d614f948531d9a95cf11ea99dfa1888700194))

## [0.6.0](https://github.com/syedsadiquh/tartib/compare/v0.5.0...v0.6.0) (2026-12-13)


### Features

* **api:** agent tokens hold actions until the owner approves ([#244](https://github.com/syedsadiquh/tartib/issues/244)) ([3836717](https://github.com/syedsadiquh/tartib/commit/3836717c1f4a5e342bd432790621e8fac0b636d2))
* **api:** agent tokens hold actions until the owner approves them ([6b85ab3](https://github.com/syedsadiquh/tartib/commit/6b85ab3f19cf8d7950beff90610b1768e57cf118))
* **api:** an agent bulk commit, held only until the owner approves ([#251](https://github.com/syedsadiquh/tartib/issues/251)) ([c590dc0](https://github.com/syedsadiquh/tartib/commit/c590dc0b66c6c1eabb3fa809555ea4cb2d84770a))
* **api:** an agent bulk commit, held only until the owner approves it ([e2aab87](https://github.com/syedsadiquh/tartib/commit/e2aab87dbf0835708eb14a15b746c17bce8511a9))
* **api:** connect, report and disconnect the Google account ([f8d09ff](https://github.com/syedsadiquh/tartib/commit/f8d09fff0260b9dbf0b72b3a7159a5c4cd091930))
* **api:** discover calendars and resolve their routing names ([016f889](https://github.com/syedsadiquh/tartib/commit/016f889ca9b456bd3a7c787c251b4247a067d7f2))
* **api:** first-run onboarding turns recurring calendar series into habits ([59dc902](https://github.com/syedsadiquh/tartib/commit/59dc902f2a604eb382dd9aafb1537ee51c3c31be))
* **api:** parse captured lines into draft rows deterministically ([0363d0e](https://github.com/syedsadiquh/tartib/commit/0363d0edd9e2563e497f27f57beb4eeab3f7f76f))
* **api:** review and commit a captured paste row by row ([e9bb5a0](https://github.com/syedsadiquh/tartib/commit/e9bb5a06571911fc615b7ddb03a91ca0f6720f4f))
* **api:** sync the calendar inbound and pin what the owner moves ([26cc2cb](https://github.com/syedsadiquh/tartib/commit/26cc2cbb40c0c14104b30f37020a61fe8c04a70b))
* **integrations:** an OpenAI-compatible JSON client for capturing tasks ([a381c2b](https://github.com/syedsadiquh/tartib/commit/a381c2bb17980b99337a7c6e9f64c74294452a3e))
* **integrations:** push channels make Google changes land in seconds ([147ee42](https://github.com/syedsadiquh/tartib/commit/147ee426351b6e7acfed54be013f6fe948c62bcf))
* **release:** ship the M5 real-Google milestone ([#246](https://github.com/syedsadiquh/tartib/issues/246)) ([0eeda04](https://github.com/syedsadiquh/tartib/commit/0eeda04a380f35fb1469489147724c8464cfa4c1))


### Bug Fixes

* **api:** make the dev owner address sign-in-able and name the missing secret ([d90527d](https://github.com/syedsadiquh/tartib/commit/d90527d08a721546af123e2b8e009b42045ca75a))
* **api:** make the dev owner address sign-in-able and name the missing secret ([#255](https://github.com/syedsadiquh/tartib/issues/255)) ([27e0cb8](https://github.com/syedsadiquh/tartib/commit/27e0cb87e37ac0e989254c328c8f1108e206a4c1))
* **api:** refuse an overlapping change set before writing to Google ([c915b77](https://github.com/syedsadiquh/tartib/commit/c915b77e3d0a3f03c194ec748cb5c36af7761a49))
* **api:** refuse an overlapping change set before writing to Google ([#256](https://github.com/syedsadiquh/tartib/issues/256)) ([12959a6](https://github.com/syedsadiquh/tartib/commit/12959a639d55b0859d458efca1c99862047eefa9))
* **api:** report a freed skip block in the owner's timezone ([cc3483a](https://github.com/syedsadiquh/tartib/commit/cc3483abe51f28d1e0ce9cb4f0fcb2375c36c1e3))
* **api:** report a freed skip block in the owner's timezone ([#247](https://github.com/syedsadiquh/tartib/issues/247)) ([2d21c4d](https://github.com/syedsadiquh/tartib/commit/2d21c4d15221aa37fd3abdc923a952d0d7594c50))
* **api:** run calendar discovery from the documented endpoint ([9521eb4](https://github.com/syedsadiquh/tartib/commit/9521eb4407fece8111ee028e286de29d68a271e6))
* **api:** run calendar discovery from the documented endpoint ([#253](https://github.com/syedsadiquh/tartib/issues/253)) ([5a891da](https://github.com/syedsadiquh/tartib/commit/5a891dae1db3f63dd53813bd9fb4abc774ce86be))
* **worker:** run the replan job every mutation has been queueing ([6542774](https://github.com/syedsadiquh/tartib/commit/654277422c95dc64d9af0b490c25accc9d04347f))
* **worker:** run the replan job every mutation has been queueing ([#254](https://github.com/syedsadiquh/tartib/issues/254)) ([2a691eb](https://github.com/syedsadiquh/tartib/commit/2a691eba41f98b4ed73d57f349db4590d2482193))


### Chores

* **release:** M5 complete ([5289360](https://github.com/syedsadiquh/tartib/commit/52893604db3e65967c52eca08b2f1e0c943484d8))

## [0.5.0](https://github.com/syedsadiquh/tartib/compare/v0.4.0...v0.5.0) (2026-12-12)


### Features

* **worker:** mark yesterday's undecided habits missed at midnight ([7620a86](https://github.com/syedsadiquh/tartib/commit/7620a863176214abcfbdfc3bcd91be8d66c82162))
* **worker:** mark yesterday's undecided habits missed at midnight ([03d1670](https://github.com/syedsadiquh/tartib/commit/03d1670a547eec9efdee2313aa8580512f85f498))
* **worker:** register the timed jobs whose handlers exist ([70224a4](https://github.com/syedsadiquh/tartib/commit/70224a4c9164ab6b76c03f7806a46c18fff7f14e))


### Miscellaneous Chores

* **release:** M4 complete ([e47fb5b](https://github.com/syedsadiquh/tartib/commit/e47fb5b477056054fb4b71b1c094b2928b55ec30))

## [0.4.0](https://github.com/syedsadiquh/tartib/compare/v0.3.0...v0.4.0) (2026-12-12)


### Features

* **api:** add actor attribution writers ([5842086](https://github.com/syedsadiquh/tartib/commit/58420867b0d32c738192a138bcc026ec9f0e8c2d))
* **api:** add batched Today and Week read models ([c44b16a](https://github.com/syedsadiquh/tartib/commit/c44b16ab3fd16f4c0c8c003ff9167b6b0e862172))
* **api:** add decision levers and day overrides ([862fcf4](https://github.com/syedsadiquh/tartib/commit/862fcf45e137c22cc7203c00b9f41afb6780e75c))
* **api:** add deterministic snapshots and serialized plan runs ([8398170](https://github.com/syedsadiquh/tartib/commit/8398170436b1759317b34b6d0517f771228733db))
* **api:** add Fernet encryption for stored secrets ([8930177](https://github.com/syedsadiquh/tartib/commit/893017770e77360672b61bad758556e8cf10763d))
* **api:** add habit create, edit, list and archive services ([e6ea7e4](https://github.com/syedsadiquh/tartib/commit/e6ea7e4821fac040443c48d6c48daf8469b89d25))
* **api:** add habit streak rules, logging, skipping and reactivation ([0ca8184](https://github.com/syedsadiquh/tartib/commit/0ca818429d40bf34a4b2a2760441df3ac5a79b6e))
* **api:** add HMAC-hashed sessions and single-use magic links ([ce15f88](https://github.com/syedsadiquh/tartib/commit/ce15f8894ae1b802e9abc5cb582191ee823820bb))
* **api:** add log and activity endpoints with keyset pagination ([53171e6](https://github.com/syedsadiquh/tartib/commit/53171e64b52940c98d162f1d0e2405dfecbc665e))
* **api:** add magic-link sign-in and session management endpoints ([0a7b1c1](https://github.com/syedsadiquh/tartib/commit/0a7b1c1d28772bbe103ebbdd37889178e37f64c5))
* **api:** add placement create, move, unpin and progress actions ([084ffbb](https://github.com/syedsadiquh/tartib/commit/084ffbb5559c0d957df7fe4ef83a3f9d6caf338c))
* **api:** add prayer instances, day/week reads and prayed/qada actions ([0bc504d](https://github.com/syedsadiquh/tartib/commit/0bc504d17a206e2f57fb1d429279fa9d97ddaff3))
* **api:** add progress, defer and state task actions ([1c0d846](https://github.com/syedsadiquh/tartib/commit/1c0d8462c22500f8c027fc99af5c07d3c6015f6e))
* **api:** add settings writes, backup import and precedence preview ([7e065eb](https://github.com/syedsadiquh/tartib/commit/7e065eb0567ccc09ff16ccb14c8c3b0b02b735d3))
* **api:** add startup checks and API documentation ([a9291b8](https://github.com/syedsadiquh/tartib/commit/a9291b8bcb28a4eb28759270e17f507fc0f5a480))
* **api:** add task capture with validation, gates and counters ([9c9626c](https://github.com/syedsadiquh/tartib/commit/9c9626cf105f99185f9a2c73802d0b6bbd2b3a8f))
* **api:** add the encrypted secret store and its user-only API ([1f604cc](https://github.com/syedsadiquh/tartib/commit/1f604cc7e0ec9c15a56bb763a99670f64551de34))
* **api:** add the NOAA solar cross-check and prayer method tables ([2dc1e1e](https://github.com/syedsadiquh/tartib/commit/2dc1e1ee2dff60b37af51b0631ab21d3ddb9de85))
* **api:** add the test-only seed and clock routes ([5bfc04c](https://github.com/syedsadiquh/tartib/commit/5bfc04ca557f39b72a05acb79f025cbe4b4f2b38))
* **api:** add the typed calendar port, Google adapter and process fake ([de4a508](https://github.com/syedsadiquh/tartib/commit/de4a508e2e2993faec06816432403056fdb381af))
* **api:** add undo and idempotent mutations ([3684093](https://github.com/syedsadiquh/tartib/commit/368409308b74960c0501990f802edacc80b84559))
* **api:** add validated settings service ([14047aa](https://github.com/syedsadiquh/tartib/commit/14047aacf63b5f358dcd58c4086af08c9b00c51d))
* **api:** add vocabulary CRUD with reference protection ([f11d8fe](https://github.com/syedsadiquh/tartib/commit/f11d8feca3b1e9f55233e27ac3ba759d7e6d71fc))
* **api:** add WebAuthn passkey registration and sign-in ([d11714b](https://github.com/syedsadiquh/tartib/commit/d11714b42c318b2fb4af2f89d9e1a36069de197e))
* **api:** apply plan runs transactionally with rollback ([a3aa74a](https://github.com/syedsadiquh/tartib/commit/a3aa74a2f477a6721a12e70b085eac55f75cf26b))
* **api:** apply validated task edits and soft deletes ([93a7abb](https://github.com/syedsadiquh/tartib/commit/93a7abbb5ce94e0251bf740d2b4fcac10ee4f510))
* **api:** deliver the M3 backend stack ([9cadd5e](https://github.com/syedsadiquh/tartib/commit/9cadd5efe17476e2f8a830a28fa33f697617b818))
* **api:** expose habit endpoints with confirm-guarded delete ([512e49f](https://github.com/syedsadiquh/tartib/commit/512e49f45215e23d52b415dc07919db45142853d))
* **api:** expose habit log, skip, preview and reactivate endpoints ([c6cf291](https://github.com/syedsadiquh/tartib/commit/c6cf291c725f5e8914a153eaad3fee0221b18ea7))
* **api:** expose passkey options, verification and profile routes ([a12145e](https://github.com/syedsadiquh/tartib/commit/a12145e2d15fe64e6aaf9074949d4d9a8fc92a54))
* **api:** expose task create, list and read endpoints ([8f693da](https://github.com/syedsadiquh/tartib/commit/8f693dae83c3f6acbeeb79a00e148fe13ab9f275))
* **api:** expose task edit and delete endpoints ([22d18e2](https://github.com/syedsadiquh/tartib/commit/22d18e29d4df97ec39ef12f20053d125b51fb1aa))
* **api:** fetch prayer times from AlAdhan with a drift guard ([4a64324](https://github.com/syedsadiquh/tartib/commit/4a6432402c8603a2d948d72b45e5c807b153c658))
* **api:** refuse RSA passkey enrolment ([3977f94](https://github.com/syedsadiquh/tartib/commit/3977f94d8a23e6f2e2379c46d48e2b3b826324d1))
* **api:** route calendar writes through a retrying writer with rollback ([11fa7ae](https://github.com/syedsadiquh/tartib/commit/11fa7aec008ace6e6746b99ebb0c29a5afdf2013))
* **api:** seal secrets with AES-256-GCM and refuse RSA passkeys ([73cedcd](https://github.com/syedsadiquh/tartib/commit/73cedcdfe0ea6cd090ba484f2417e54cfc7bdaf6))
* **api:** seal stored secrets with AES-256-GCM ([4b5ad7a](https://github.com/syedsadiquh/tartib/commit/4b5ad7a10da3a3b912c76e152f4a73d6a71ced0f))
* **api:** serve the live version and bump it from triggers ([5feb92f](https://github.com/syedsadiquh/tartib/commit/5feb92f6ff66e8f0c8ff5e357159f5eddf312642))
* **api:** toggle subtasks and shrink the estimate on scope drops ([8e0b652](https://github.com/syedsadiquh/tartib/commit/8e0b652787b2c19301d10cf8740ec93b9d705638))
* **integrations:** send magic-link mail over SMTP ([37a89b7](https://github.com/syedsadiquh/tartib/commit/37a89b7470881d0a9000ec4c109fca4167efd55c))
* **worker:** add PostgreSQL-backed job queue ([943784a](https://github.com/syedsadiquh/tartib/commit/943784ac9413c99461bab2dafabf4e59da8f440c))


### Bug Fixes

* **api:** keep the calendar port and writer in this slice ([6991307](https://github.com/syedsadiquh/tartib/commit/69913077c4d4f6246bda65a78e3db55a7f976978))
* **api:** keep the calendar port and writer in this slice ([48cad71](https://github.com/syedsadiquh/tartib/commit/48cad71e4dd9c3bec5e1d86222b18d536071161e))
* **api:** keep the calendar port and writer in this slice ([56f83c0](https://github.com/syedsadiquh/tartib/commit/56f83c032ea316fe8ea108d7c858648af4e680cd))
* **api:** keep the calendar port and writer in this slice ([2e6633d](https://github.com/syedsadiquh/tartib/commit/2e6633dfb753eda92a722b72f6ea056cb0764bd6))
* **api:** keep the calendar port and writer in this slice ([1df2222](https://github.com/syedsadiquh/tartib/commit/1df2222aa74bc7ff3ef13b05a6b32988b2d06bcb))
* **api:** keep the calendar port and writer in this slice ([c4e2f78](https://github.com/syedsadiquh/tartib/commit/c4e2f789e1a3d87c8f9f4420ad072fb3cd0d94c8))
* **api:** keep the calendar port and writer in this slice ([d784d23](https://github.com/syedsadiquh/tartib/commit/d784d23704fc9e654edc0bd6c82308286bc6dc0d))
* **api:** keep the calendar port and writer in this slice ([be2b173](https://github.com/syedsadiquh/tartib/commit/be2b1737e3863ea6fc5c6aef126422292ad8a79c))
* **api:** keep the calendar port and writer in this slice ([fc29fb2](https://github.com/syedsadiquh/tartib/commit/fc29fb29ac092f686bacb948eebcfa3f66adcfb2))
* **api:** keep the calendar port and writer in this slice ([d46ce6c](https://github.com/syedsadiquh/tartib/commit/d46ce6ccc1baece5e7ae5eb540e6f79ee007bc61))
* **api:** keep the calendar port and writer in this slice ([7f205b8](https://github.com/syedsadiquh/tartib/commit/7f205b89a2d0e463d471bed3fc76e9fe2dac20d7))
* **worker:** keep the dedupe ON CONFLICT predicate literal ([ee62679](https://github.com/syedsadiquh/tartib/commit/ee626790bf971fabdadb7c04f9e0f9f619109519))


### Performance Improvements

* **engine:** cache the occupancy union and memoise the UTC conversion ([41e9d0b](https://github.com/syedsadiquh/tartib/commit/41e9d0be086cf71bb8f75b29a6a4ed4ac527f59d))
* **engine:** cache the occupancy union so the 60-task gate has headroom ([b0d5b8f](https://github.com/syedsadiquh/tartib/commit/b0d5b8f6e66177c8e816dbd418c60de4145366d0))


### Miscellaneous Chores

* **release:** M3 complete ([8aad649](https://github.com/syedsadiquh/tartib/commit/8aad6492505e7042a658af1974fdb9ecd412b166))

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
