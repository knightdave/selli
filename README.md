# Selli

Selli is a Material You client for Mastodon and other fediverse servers on Android. It is a personal project, distributed only through GitHub Releases.

The app has, among others, the federated timeline and the local timelines of other servers, unlisted posting, local-only posting on servers that support it, drafts and scheduled posts, bookmarks, lists, filtered posts shown with a warning, translation, personal notes on profiles, and reply and bookmark actions in notifications. Selli is for Android only; there is no iOS version.

## Installation (Obtainium only)

Selli is distributed only as `selli.apk` on the [GitHub Releases](https://github.com/knightdave/selli/releases) of this repository, and the supported way to install and update it is [Obtainium](https://github.com/ImranR98/Obtainium).

1. Install Obtainium.
2. In Obtainium choose **Add App** and enter the source URL `https://github.com/knightdave/selli`.
3. Obtainium picks the `selli.apk` asset of the latest release. Install it and confirm the Android installer prompt.
4. Updates arrive through Obtainium. Selli has no built-in updater and never downloads APKs on its own.

Every push to `main` also publishes a pre-release (`vX.Y.Z-pre.N`). Obtainium ignores those unless you turn on "Include prereleases" for Selli.

Selli is not published in Google Play, F-Droid, IzzyOnDroid or any other store.

Every release is built and signed by GitHub Actions with the same Selli key. Its certificate SHA-256 fingerprint is:

```
52:A5:09:A2:04:BA:4F:B3:38:21:66:1A:74:33:6C:EE:8A:D7:17:59:08:5E:CC:89:CE:10:6B:7D:D3:78:5C:BA
```

Android refuses an update signed with a different key, so a release that does not match this fingerprint is not a Selli release.

## About this app

- Application ID `pl.rycerz.selli`. Selli installs as its own app next to Moshidon and other Mastodon clients, and replaces none of them.
- Selli registers itself on your server as its own OAuth app, "Selli", with the callback `selli-android-auth://callback`. You sign in to your accounts in Selli; nothing is shared with an installed Moshidon.
- The launcher icon is Selli's own, a mammoth painted in ochre on limestone. The notification icon and the logo on the welcome screen are the mammoth's silhouette.

To report a problem, open an [issue](https://github.com/knightdave/selli/issues) with the Selli version (Settings > About), your Android version and device.

## Building and releasing

See [RELEASING.md](RELEASING.md) for the CI checks, version numbering, how a release is built, signed and published, local builds and the launcher icon.

## License

This project is released under the [GPL-3.0 License](./LICENSE), like the projects it is based on.

## Origin and credits

Selli is a fork of [Moshidon](https://github.com/LucasGGamerM/moshidon), based on Moshidon `2.3.0+fork.110.moshinda` (upstream commit `b6a4211af93e3ae0b5b4baca6acce30cec601f5c`). The full upstream history is kept in this repository. Selli does not sync with Moshidon.

Selli is built on the work of:

- [Moshidon](https://github.com/LucasGGamerM/moshidon) by LucasGGamerM and contributors,
- [Megalodon](https://github.com/sk22/megalodon) by sk22 and contributors, which Moshidon forks,
- [Mastodon for Android](https://github.com/mastodon/mastodon-android), the official app both are based on.

Differences from Moshidon:

- Name, application ID, OAuth callback, OAuth client name and HTTP user agent are Selli's own.
- The in-app GitHub updater and the Google Play, F-Droid and nightly build variants are removed; Obtainium is the only update channel.
- The launcher icon, the notification icon and the logo on the welcome screen are Selli's own mammoth.

Problems found in Selli should not be reported to the Moshidon project unless they are reproduced in Moshidon itself.
