# Building and releasing Selli

GitHub Actions (`.github/workflows/ci.yml`) tests every change, and builds, signs and publishes every release. There is no local signing key and no manual release step besides pushing a tag.

## Branches

- `main`: Selli. A ruleset makes changes arrive through pull requests and requires the `check` status before a merge; `main` cannot be force-pushed or deleted. Another ruleset keeps `v*` tags from being moved or deleted, and published releases are immutable (repository setting): their assets cannot change once they are public, which is why a release is completed as a draft first.
- `upstream-main`: Moshidon's `main` branch as it was when this repository was forked, kept for reference. Selli does not sync with Moshidon.
- `selli/initial-obtainium`: the branch of the first Selli release, kept as history.

Open pull requests against this repository only: `gh pr create --repo knightdave/selli --base main`.

## Checks

Every pull request, every push to `main` and every pushed `v*` tag runs the same jobs, with a read-only token and no secret:

- `scripts`: Gradle wrapper validation, shellcheck, the tests of the release scripts (`scripts/test/`) and the public audit (`scripts/public-audit.sh`: no home or Nix store paths, private, CGNAT or unique local addresses, private DNS suffixes, private keys or key files in the tree or in Selli's commit messages).
- `build`: the JVM unit tests (`testDebugUnitTest`, `mastodon/src/test`), `assembleDebug` and `assembleRelease`, the APK identity check (`scripts/check-apk.sh`: package, OAuth scheme, no install permission or upstream update feed) and the signing guards against the debug key and a throwaway key.
- `device`: every instrumented test except those marked `@LargeTest`, on an API 33 emulator. `StoreScreenshotsGenerator`, the only `@LargeTest` class, needs real accounts and is not run.
- `check`: passes only when all of the above pass. It is the required status for `main` and the gate of the release job.

The jobs run in parallel and are meant to finish within 10 minutes.

## Versions

- versionCode is `11001 + N`, where `N` is the run number of `ci.yml`. It stays above `11001`, the code of the first Selli release, and grows with every run. Never rename `ci.yml`: a renamed workflow starts counting again at 1.
- A push to `main` publishes a pre-release named `<next patch>-pre.N` with the tag `v<next patch>-pre.N`, where the next patch follows the highest `vX.Y.Z` tag reachable from the commit (`3.0.0-pre.N` before the first tag). Pre-releases are marked as such and never become the latest release, so Obtainium ignores them unless "Include prereleases" is turned on.
- A pushed tag `vX.Y.Z` (no leading zeros) on a commit of `main` publishes a normal release with versionName `X.Y.Z`, marked as the latest release. This is what Obtainium installs.
- Only Selli's tags count. The repository also carries Mastodon's, Megalodon's and Moshidon's own tags (`vX.Y.Z` up to `v2.13.1`), either on the history Selli started from or on upstream commits outside `main`. `version.sh` ignores every tag up to the commit Selli started from (`b6a4211`) and every tag outside the built commit's history; the release guard refuses a tag that is not on a Selli commit of `main`.
- Selli's own numbers start at 3.0.0. Obtainium orders a repository's releases by the `X.Y.Z` in their tags, and the first Selli release is tagged `2.3.0+fork.110.selli.1`, so a lower number such as `v1.0.0` would never be offered. The release job refuses a `vX.Y.Z` that is not above every published normal release.
- Tag and versionName carry the same version, so Obtainium's version detection matches the installed app. Obtainium compares only `X.Y.Z`: a pre-release `X.Y.Z-pre.N` and the later release `vX.Y.Z` look equal to it. Users who include pre-releases may be offered the older pre-release until the next push to `main`; the stable channel is not affected.

## Make a release

Pick a commit of `main` whose push run passed, then tag and push it:

```
git fetch origin main
git tag -a v3.0.0 -m "Selli 3.0.0" <commit>
git push origin v3.0.0
```

The tag needs no signature. Push one release tag at a time, not while a push run of `main` is still releasing, and merge nothing into `main` until the tag's release is published: a tag run is refused when a published release already records a versionCode as high as its own (a newer main run that published first), and then the next version tag is the way forward. A pushed release tag is never moved or deleted; a broken release is fixed by the next version.

## How a release is built

Releases run only for pushes to `main` and `v*` tags of `knightdave/selli`, only after `check` passed on the same commit, and in two jobs:

`release-build` (read-only token, no secret):

1. `scripts/check-release-ref.sh` accepts `main`, or a `vX.Y.Z` tag that points at the run's commit, which must be in the history of `origin/main`. Anything else stops the run.
2. `scripts/version.sh` sets the channel, tag, versionName and versionCode.
3. Gradle builds the unsigned release APK with that version (`-Pselli.versionCode`, `-Pselli.versionName`), `scripts/check-apk.sh` checks it, and the job uploads it as an artifact.

`release` (environment `release`, `contents: write`, on a fresh runner that never runs Gradle or other project build code):

4. The ref guard runs again on the same commit before any secret.
5. The `Sign APK` step is the only step that receives the signing secrets `SELLI_KEYSTORE_BASE64`, `SELLI_KEYSTORE_PASSWORD` and `SELLI_KEY_ALIAS`. It writes the keystore and the password under `umask 077` into a private directory of the runner, runs `scripts/sign-apk.sh` (zipalign, apksigner with the password as a file reference, v1 to v3 signatures) and removes both files when the step ends; a later `if: always()` step removes anything left.
6. `scripts/check-apk.sh` checks package and version of the signed APK, and `scripts/check-signing-cert.sh` requires exactly one signer with the certificate pinned in `release/signing-cert.sha256`.
7. `scripts/publish-release.py` publishes `selli.apk` (see below).

Building and signing are separate jobs because Gradle runs third-party build code (plugins and dependencies); nothing it might leave running can reach the signing secrets.

## Signing key

- The key never changes: PKCS12, alias `selli-release`, RSA 4096, valid until 2054-04-23, certificate SHA-256 `52a509a204ba4fb33821661a74336cee8ad71759085ecc89ce106b7dd3785cba` (`release/signing-cert.sha256`). Android and Obtainium refuse to upgrade an installed Selli signed by another key.
- The key lives in the three secrets above, stored in the GitHub environment `release`, whose deployment rules admit only `main` and `v*` tags. A workflow pushed on any other branch cannot use them. GitHub secrets are write-only: they can be replaced, not read back, and only a workflow run can use them.
- A certificate mismatch stops the release. It is a question for the owner, never a reason to change the pin.

## Publication

`scripts/publish-release.py` makes the release as a draft with the APK, checks the uploaded asset against the local file (name `selli.apk`, size and SHA-256) and only then publishes it, so a published Selli release always carries its complete APK. Its notes carry a `versionCode: N` line, the APK SHA-256 and the certificate fingerprint.

- A rerun of a run that already published verifies that release and changes nothing. A published release whose asset differs from the run's APK is left as it is and fails the run.
- A draft of the same tag, left by an interrupted attempt, is deleted and made again. Drafts are never public.
- A main run is skipped when a published release already records a versionCode as high as its own or higher, so an older build never follows a newer one; a draft left by its earlier attempt is removed. A tag run in that situation is refused instead (push the next version tag).
- A pre-release tag without a release or on another commit, two releases with one tag, or a release with two `versionCode` lines stop the run for inspection by hand.

## Local builds

`nix develop` provides JDK 17, SDK platform 33 and build-tools 35.0.0 (see `flake.nix`). Local builds get the placeholder version `0.0.0-local` (versionCode 1) and the release APK stays unsigned:

```
nix develop -c ./gradlew testDebugUnitTest assembleDebug assembleRelease
nix develop -c bash scripts/test/release-scripts-test.sh
nix develop -c python3 scripts/test/publish-release-test.py
```

## Launcher icon

The launcher icon is a mammoth painted in ochre on limestone. `branding/selli-mammoth-ochre.png` is the approved painting (SHA-256 `b2fe42ecdf403a9529b28c8bab11af984754b2feb7fdd2facb8d1f0a8fdd3055`). `scripts/make-launcher-icon.py` makes the icon's resources from it and refuses any other file:

```
nix develop .#icon -c python3 scripts/make-launcher-icon.py
```

The `icon` shell of `flake.nix` provides Python with Pillow, NumPy and SciPy, and potrace. The script uses only the painting's own pixels: it frames and scales the painting, extends the stone with blocks of its clean limestone and traces the themed icon, the notification icon and the welcome logo from the paint. Its docstring describes each step. With the pinned tools of the `icon` shell, it writes the same files on every machine. With `--preview DIR` (for example `--preview ../selli-previews`), it also renders the full, round, masked, small, themed and debug icons, the notification icon and the welcome logo into `DIR`. Do not edit the generated files: change the script and run it again.

- `mastodon/src/main/res/mipmap-anydpi-v26/ic_launcher.xml` and `ic_launcher_round.xml` (kept by hand): the adaptive icon for API 26+, with the background `@color/ic_launcher_background`, the foreground `@mipmap/ic_launcher_foreground` and the themed icon `@drawable/ic_launcher_monochrome`. The manifest uses them as `android:icon` and `android:roundIcon`.
- `mastodon/src/main/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher_foreground.webp`: the 108dp foreground layer, the painting on a full layer of stone. The mammoth lies within 31dp of the centre, inside the 66dp safe zone, so no launcher mask cuts the tusk, trunk or tail.
- `mipmap-*/ic_launcher.webp` and `ic_launcher_round.webp`: the square and round bitmap icons for Android 6 to 7.1.
- `drawable/ic_launcher_monochrome.xml`: the mammoth's silhouette for themed icons (Android 13+).
- `values/ic_launcher_background.xml`: the colour of the stone.
- `mastodon/src/debug/res/`: the same bitmaps and background colour in greyscale, so the debug build is easy to tell from the release build next to it.

The notification icon and the logo on the welcome screen are the mammoth's silhouette, made by the same script: `drawable-anydpi-v24/ic_ntf_logo.xml` with the `drawable-*dpi/ic_ntf_logo.png` fallbacks for Android 6, and `drawable/logo.xml`.

## Repository notes

- The Java namespace and packages stay `org.joinmastodon.android`; only the application ID differs.
