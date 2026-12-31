import json
import struct
import tempfile
import unittest
from pathlib import Path

import market

LINK = "https://github.com/ann/game/releases/download/v1/game.apk"


def facts(**change):
    return {"package": "com.example.game", "version": "1.0", "versionCode": 5, "minSdk": 19, "abis": [],
            "permissions": [], "certificate": "c" * 64, **change}


class MarketTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "com.example.game"
        self.folder.mkdir()
        self.icon(192, 192)
        (self.folder / "game.apk").write_bytes(b"an apk")
        self.digest = market.sha256(self.folder / "game.apk")
        self.write()

    def icon(self, width, height):
        (self.folder / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", width, height) + b"\0" * 9)

    def write(self, **change):
        entry = {"name": "Game", "developer": "Ann", "description": "Fly.", "license": "MIT", "kind": "game", "vr": True,
                 "source": "https://github.com/ann/game", "apk": "game.apk", **change}
        (self.folder / "app.json").write_text(json.dumps({k: v for k, v in entry.items() if v is not None}))

    def examine(self, before=None, look=None, fetch=None):
        return market.examine(self.folder, before, "f" * 40, look or (lambda apk: facts()), fetch or self.fail)

    def wrong(self, text, **arguments):
        with self.assertRaises(market.Problem) as caught:
            self.examine(**arguments)
        self.assertIn(text, str(caught.exception))

    def test_file_in_the_repository(self):
        app = self.examine()
        self.assertEqual(app["apk"], f"{market.RAW}/{'f' * 40}/apps/com.example.game/game.apk")
        self.assertEqual((app["sha256"], app["size"], app["icon"]), (self.digest, 6, "icons/com.example.game.png"))

    def test_release(self):
        self.write(apk=LINK, sha256=self.digest)
        self.assertEqual(self.examine(fetch=lambda _, to: to.write_bytes(b"an apk"))["apk"], LINK)
        self.wrong("is not that of the APK", fetch=lambda _, to: to.write_bytes(b"another"))

    def test_published_file_is_not_read_again(self):
        self.write(apk=LINK, sha256=self.digest)
        before = self.examine(fetch=lambda _, to: to.write_bytes(b"an apk"))
        self.write(apk=LINK, sha256=self.digest, name="New name")
        after = self.examine(before, look=self.fail)
        self.assertEqual(after, {**before, "name": "New name"})

    def test_update(self):
        before = {**self.examine(), "sha256": "0" * 64}
        self.wrong("higher than 5", before=before)
        self.assertEqual(self.examine(before, lambda apk: facts(versionCode=6))["versionCode"], 6)
        self.wrong("another key", before=before, look=lambda apk: facts(versionCode=6, certificate="d" * 64))

    def test_wrong_package(self):
        self.wrong("apps/com.other", look=lambda apk: facts(package="com.other"))

    def test_wrong_fields(self):
        for change, text in [({"name": None}, '"name" is missing'), ({"description": "x" * 161}, "at most 160"),
                             ({"description": "two\nlines"}, "one line"), ({"kind": "toy"}, '"kind"'), ({"vr": "yes"}, '"vr"'),
                             ({"source": "http://a.example"}, '"source"'), ({"extra": 1}, '"extra" is not known'),
                             ({"apk": "../../x.apk"}, '"apk" must be'), ({"apk": "none.apk"}, "is not in the folder"),
                             ({"apk": "https://example.com/x.apk"}, '"apk" must be'), ({"apk": LINK}, '"sha256" must be'),
                             ({"sha256": "0" * 64}, "is not that of the APK")]:
            with self.subTest(change):
                self.write(**change)
                self.wrong(text)

    def test_icon(self):
        self.icon(192, 100)
        self.wrong("must be square")
        (self.folder / "icon.png").write_bytes(b"GIF89a")
        self.wrong("not a PNG")
        (self.folder / "icon.png").unlink()
        self.wrong("icon.png is missing")

    def test_badging(self):
        text = ("package: name='a.b' versionCode='7' versionName='1.2' platformBuildVersionName='13'\nminSdkVersion:'21'\n"
                "uses-permission: name='android.permission.CAMERA'\nuses-permission-sdk-23: name='x.Y'\n"
                "native-code: 'arm64-v8a' 'armeabi-v7a'\n")
        self.assertEqual(market.parse_badging(text), {
            "package": "a.b", "version": "1.2", "versionCode": 7, "minSdk": 21, "abis": ["arm64-v8a", "armeabi-v7a"],
            "permissions": ["android.permission.CAMERA", "x.Y"]})
        with self.assertRaises(market.Problem):
            market.parse_badging(text + "testOnly='-1'\n")


if __name__ == "__main__":
    unittest.main()
