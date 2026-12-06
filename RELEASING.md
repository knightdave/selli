# Building and releasing Selli

Selli releases are built locally, signed outside Gradle with the dedicated Selli release key and published as a single `selli.apk` asset on the GitHub Releases of `knightdave/selli`, where Obtainium picks them up. No CI workflow builds, signs or publishes releases, and no upstream secrets or workflows are used.

## Requirements

- On a Nix host: `nix develop` in the repository root provides JDK 17, Android SDK platform 33 and build-tools 35.0.0 (with `aapt2`, `zipalign` and `apksigner`) from `flake.nix`.
- Elsewhere: JDK 17, an Android SDK with platform 33 and build-tools 35.0.0, and `zipalign` and `apksigner` from build-tools on `PATH`.

The Gradle, AGP, SDK and library versions are the upstream ones; do not bump them as part of a release.

## Signing key

- Every release must be signed with the same key: PKCS12 keystore `selli-release.p12`, alias `selli-release`, RSA 4096, valid until 2054-04-23.
- Certificate SHA-256: `52a509a204ba4fb33821661a74336cee8ad71759085ecc89ce106b7dd3785cba`. `tools/sign-selli-apk.sh` pins this value and refuses to produce an APK signed by any other certificate.
- The keystore and its password file `keystore.pass` live in a private directory outside this repository and outside any worktree. They are never committed, printed, logged or attached to a release. Never generate a replacement key or overwrite the existing one: Android and Obtainium refuse to upgrade an installed Selli signed by a different key.
- A copy is stored as GitHub Actions secrets of `knightdave/selli`: `SELLI_KEYSTORE_BASE64` (the base64-encoded `selli-release.p12`), `SELLI_KEYSTORE_PASSWORD` (keystore and key password) and `SELLI_KEY_ALIAS`. GitHub secrets are write-only: they cannot be read back through the web UI or API, only used by a workflow run. No workflow uses them yet, and Actions is disabled on the fork.

## Version numbers

Both values live in `mastodon/build.gradle`:

- `versionName` is `<upstream version>+fork.<upstream fork number>.selli.<N>`, for example `2.3.0+fork.110.selli.1`. `N` starts at 1 for each upstream base and goes up by one for every Selli release on that base.
- `versionCode` is `<upstream fork number> * 100 + N`, for example `11001` for `2.3.0+fork.110.selli.1` and `11002` for the next release. Moving to a newer upstream base (say fork 111) starts again at `11101`, which stays above every code of the previous base. The code must go up with every release; Android refuses to install a lower one over a higher one.
- The release tag is exactly the `versionName`, without a `v` prefix, so Obtainium's version detection matches the installed app.

## Release steps

1. Bump `versionName` and `versionCode`, commit (signed) and push the branch to `origin`.
2. Build from the committed tree:

   ```
   nix develop -c ./gradlew --no-daemon assembleRelease
   ```

   This writes `mastodon/build/outputs/apk/release/selli-release-unsigned.apk`.
3. Sign it with the Selli key:

   ```
   SELLI_SIGNING_DIR=/path/to/private/selli-signing nix develop -c tools/sign-selli-apk.sh
   ```

   This zipaligns, signs (v1, v2 and v3 schemes), verifies the certificate against the pinned fingerprint and writes `mastodon/build/outputs/apk/release/selli.apk`. The password is handed to `apksigner` as `file:` reference only.
4. Check the result:

   ```
   nix develop -c bash -c '$SELLI_BUILD_TOOLS/aapt2 dump badging mastodon/build/outputs/apk/release/selli.apk | head -1'
   nix develop -c bash -c '$SELLI_BUILD_TOOLS/apksigner verify --verbose --print-certs mastodon/build/outputs/apk/release/selli.apk'
   ```

   Expect `package: name='pl.rycerz.selli'` with the new `versionCode` and `versionName`, and `Signer #1 certificate SHA-256 digest` equal to the fingerprint above.
5. Create a signed annotated tag named after the `versionName` on the built commit and push it to `origin` (never to `upstream`):

   ```
   git tag -s 2.3.0+fork.110.selli.N -m "Selli 2.3.0+fork.110.selli.N"
   git push origin 2.3.0+fork.110.selli.N
   ```
6. Publish a stable release (not a draft, not a prerelease) with exactly one asset named `selli.apk`:

   ```
   gh release create 2.3.0+fork.110.selli.N mastodon/build/outputs/apk/release/selli.apk \
     --repo knightdave/selli --verify-tag --latest \
     --title "Selli 2.3.0+fork.110.selli.N" --notes-file <notes>
   ```

   Put the APK SHA-256 and the certificate fingerprint in the notes.
7. Download the asset anonymously from `https://github.com/knightdave/selli/releases/download/<tag>/selli.apk` (the `+` in the tag is encoded as `%2B`), compare its SHA-256 with the local file and run `apksigner verify --print-certs` on the downloaded copy.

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
