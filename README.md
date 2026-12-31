# OpenCardboardLink marketplace

The games and apps that can be downloaded in VR with [OpenCardboardLink](https://github.com/OpenCardboardLink/OpenCardboardLink),
under **Apps > Marketplace**. Anyone can add an app with a pull request.

## Add your app

1. Fork this repository.
2. Make the folder `apps/<package name>/`, such as `apps/com.example.spacegame/`.
3. Put two files in it: `app.json`, described below, and `icon.png`, a square picture of 96 to 512 pixels and at most 200 kB.
4. Open a pull request. A check reads your APK and says what is wrong, if anything.
5. A maintainer looks at it and merges it. Some minutes later it is in the marketplace.

`app.json`:

```json
{
  "name": "Space Game",
  "developer": "Ann Example",
  "kind": "game",
  "vr": true,
  "description": "Fly through an asteroid field by looking around. Needs a controller with one button.",
  "license": "MIT",
  "source": "https://github.com/ann/spacegame",
  "apk": "https://github.com/ann/spacegame/releases/download/v1.0/spacegame.apk",
  "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
}
```

| Field | What goes in it |
| --- | --- |
| `name`, `developer` | At most 40 characters each |
| `kind` | `"game"` or `"app"` |
| `vr` | `true` if it draws its own VR for a phone viewer and needs the whole screen, `false` for an ordinary flat app |
| `description` | One line of at most 160 characters. Say what is needed to use it, such as a controller |
| `license` | Its license, or `"Proprietary"` if it is not open source |
| `source` | Where its code or its page is |
| `apk` | The address of an APK in a GitHub release. Or the name of an APK in the same folder, up to 50 MB |
| `sha256` | The checksum of the APK. Not needed for an APK in the folder |

To get the checksum, run `sha256sum app.apk` on Linux, `shasum -a 256 app.apk` on a Mac, or
`Get-FileHash app.apk` in PowerShell, and write its letters small.

The version, size, permissions, processors and Android version are read from the APK, so you do not write them down.

### Your APK

- One APK, not an app bundle or split APKs.
- Signed. Keep the key: an update signed with another key is refused, here and by phones.
- For a wide range of phones, support Android 6 (API 23) and 32-bit ARM (`armeabi-v7a`).
- New versions of Android refuse apps made for a very old one: Android 14 wants `targetSdkVersion` 23 or higher, Android 15 wants 24.

## Update or remove your app

Open a pull request that changes `apk` and `sha256` to the new version, which needs a higher `versionCode`. Phones then
show an update. Do not replace the file of a release that is listed here: phones refuse a file with another checksum.

To remove your app, delete its folder.

## What is accepted

- You made the app, or its license lets you share it.
- It does what it says. No malware, and nothing hidden that costs money or tracks people.
- No games or apps that were copied without permission, and nothing illegal.

The checks compare the file, its signature and its package. They do **not** search for malware, and a maintainer cannot
see everything either. Only install what you trust. Report a bad app in an [issue](https://github.com/OpenCardboardLink/marketplace/issues).

## How it works

`main` holds what people send. After each merge a workflow checks the apps again and writes `catalog.json` and the icons to
the branch `published`, which OpenCardboardLink reads. It downloads each APK from the address in the catalog and installs it
only if its checksum is the one that was merged.

To run the checks yourself, with the Android SDK's build tools and `ANDROID_HOME` set:

```bash
python3 tools/test_market.py
python3 tools/market.py check com.example.spacegame
```
