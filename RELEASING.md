# Building and releasing Selli

GitHub Actions (`.github/workflows/ci.yml`) tests every change, and builds, signs and publishes every release. There is no local signing key and no manual release step besides pushing a tag.

## Branches

- `main`: Selli. Changes arrive through pull requests; the `check` status must pass before a merge.
- `upstream-main`: Moshidon's `main` branch as it was when this repository was forked, kept for reference. Selli does not sync with Moshidon.
- `selli/initial-obtainium`: the branch of the first Selli release, kept as history.

Open pull requests against this repository only: `gh pr create --repo knightdave/selli --base main`.

## Checks

Every pull request, every push to `main` and every pushed tag runs the same jobs, with a read-only token and no secret:

- `scripts`: Gradle wrapper validation, shellcheck, the tests of the release scripts (`scripts/test/`) and the public audit (`scripts/public-audit.sh`: no home or Nix store paths, private IP addresses, private keys or key files in the tree or in Selli's commit messages).
- `build`: `assembleDebug` and `assembleRelease`, the APK identity check (`scripts/check-apk.sh`: package, OAuth scheme, no install permission or upstream update feed) and the signing guards against the debug key and a throwaway key.
- `device`: `ThreadFragmentTest` on an API 33 emulator. `StoreScreenshotsGenerator` needs real accounts and is not run.
- `check`: passes only when all of the above pass. It is the required status for `main` and the gate of the release job.

The jobs run in parallel and are meant to finish within 10 minutes.

## Versions

- versionCode is `11001 + N`, where `N` is the run number of `ci.yml`. It stays above `11001`, the code of the first Selli release, and grows with every run. Never rename `ci.yml`: a renamed workflow starts counting again at 1.
- A push to `main` publishes a pre-release: tag `pre-N`, versionName `<next patch>-pre.N`, where the next patch follows the highest `vX.Y.Z` tag reachable from the commit (`1.0.0-pre.N` before the first tag). Pre-releases are marked as such and never become the latest release, so Obtainium ignores them unless "Include prereleases" is turned on.
- A pushed tag `vX.Y.Z` (no leading zeros) on a commit of `main` publishes a normal release with versionName `X.Y.Z`, marked as the latest release. This is what Obtainium installs.

## Make a release

Pick a commit of `main` whose push run passed, then tag and push it:

```
git fetch origin main
git tag -a v1.0.0 -m "Selli 1.0.0" <commit>
git push origin v1.0.0
```

The tag needs no signature. Push one release tag at a time and wait for its release job. A pushed release tag is never moved or deleted; a broken release is fixed by the next version.

## How a release is built

The release job runs only for pushes to `main` and `v*` tags of `knightdave/selli`, and only after `check` passed on the same commit:

1. `scripts/check-release-ref.sh` accepts `main`, or a `vX.Y.Z` tag that points at the run's commit, which must be in the history of `origin/main`. Anything else stops the job before any secret is used.
2. `scripts/version.sh` sets the channel, tag, versionName and versionCode.
3. Gradle builds the unsigned release APK with that version (`-Pselli.versionCode`, `-Pselli.versionName`).
4. The `Sign APK` step is the only step that receives the signing secrets `SELLI_KEYSTORE_BASE64`, `SELLI_KEYSTORE_PASSWORD` and `SELLI_KEY_ALIAS`. It writes the keystore and the password under `umask 077` into a private directory of the runner, runs `scripts/sign-apk.sh` (zipalign, apksigner with the password as a file reference, v1 to v3 signatures) and removes both files when the step ends; a later `if: always()` step removes anything left.
5. `scripts/check-apk.sh` checks package and version of the signed APK, and `scripts/check-signing-cert.sh` requires exactly one signer with the certificate pinned in `release/signing-cert.sha256`.
6. `scripts/publish-release.py` publishes `selli.apk` (see below).

## Signing key

- The key never changes: PKCS12, alias `selli-release`, RSA 4096, valid until 2054-04-23, certificate SHA-256 `52a509a204ba4fb33821661a74336cee8ad71759085ecc89ce106b7dd3785cba` (`release/signing-cert.sha256`). Android and Obtainium refuse to upgrade an installed Selli signed by another key.
- The key lives in the three repository secrets above. GitHub secrets are write-only: they can be replaced, not read back, and only a workflow run can use them.
- A certificate mismatch stops the release. It is a question for the owner, never a reason to change the pin.

## Publication

`scripts/publish-release.py` makes the release as a draft with the APK, checks the uploaded asset against the local file (name `selli.apk`, size and SHA-256) and only then publishes it, so a published Selli release always carries its complete APK. Its notes carry a `versionCode: N` line, the APK SHA-256 and the certificate fingerprint.

- A rerun of a run that already published verifies that release and changes nothing. A published release whose asset differs from the run's APK is left as it is and fails the run.
- A draft of the same tag, left by an interrupted attempt, is deleted and made again. Drafts are never public.
- A main run is skipped when a newer `pre-N` release is already published, so an older build never follows a newer one.
- A `pre-N` tag without a release, or two releases with one tag, stop the run for inspection by hand.

## Local builds

`nix develop` provides JDK 17, SDK platform 33 and build-tools 35.0.0 (see `flake.nix`). Local builds get the placeholder version `0.0.0-local` (versionCode 1) and the release APK stays unsigned:

```
nix develop -c ./gradlew assembleDebug assembleRelease
nix develop -c bash scripts/test/release-scripts-test.sh
nix develop -c python3 scripts/test/publish-release-test.py
```

## Launcher icon

Selli still ships Moshidon's launcher icon. To replace it with the Selli icon, swap these resources and keep their names:

- `mastodon/src/main/res/mipmap-anydpi-v26/ic_launcher.xml` and `ic_launcher_round.xml`: adaptive icon definitions (API 26+). They point to `@drawable/ic_launcher_foreground`, `@drawable/ic_launcher_monochrome` (themed icon) and the background color `@color/shortcut_icon_background`.
- `mastodon/src/main/res/drawable/ic_launcher_foreground.xml` and `ic_launcher_monochrome.xml`: the vector layers of the adaptive icon.
- `mastodon/src/main/res/mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}/ic_launcher.png` and `ic_launcher_round.png`: bitmap icons for Android 6 and 7.
- `mastodon/src/debug/res/` holds the debug build's own icon variants (`mipmap-*`, `drawable/ic_launcher_foreground_debug.xml`, `ic_launcher_foreground_monochrome_debug.xml`, `values/ic_launcher_background.xml`).
- Optional, same branding family: `mastodon/src/main/res/drawable/logo.xml` (logo on the welcome screen) and `drawable*/ic_ntf_logo.*` (notification icon).

## Repository notes

- `metadata/`, `img/`, `_config.yml` and `_layouts/` are upstream's store listing texts, badges and GitHub Pages files. They are kept as history and are not used to distribute Selli.
- The Java namespace and packages stay `org.joinmastodon.android`; only the application ID differs.
