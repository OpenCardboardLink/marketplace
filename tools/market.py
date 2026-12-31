#!/usr/bin/env python3
"""Checks the apps in apps/ and builds the catalog that OpenCardboardLink reads.

  market.py check [PACKAGE ...] [--since COMMIT] [--previous catalog.json]
  market.py build --out FOLDER --commit SHA [--previous catalog.json]

Needs Python 3.9 or later, and aapt2 and apksigner from the Android SDK's build tools (ANDROID_HOME).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = "https://raw.githubusercontent.com/OpenCardboardLink/marketplace"
FORMAT = 1
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+")
RELEASE = re.compile(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+/releases/download/[A-Za-z0-9._+-]+/[A-Za-z0-9._+-]+\.apk")
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.apk")
MAX_FILE = 50_000_000  # in this repository
MAX_DOWNLOAD = 1_000_000_000
MAX_ICON = 200_000
TEXTS = {"name": 40, "developer": 40, "description": 160, "license": 60}
KEYS = {*TEXTS, "kind", "vr", "source", "apk", "sha256"}


class Problem(Exception):
    """Something the person who sent the app can fix."""


def read_entry(folder):
    """Reads apps/PACKAGE/app.json, or raises a Problem that lists everything wrong with it."""
    wrong = []
    package = folder.name
    if not PACKAGE.fullmatch(package) or len(package) > 200:
        wrong.append("the folder must have the app's package name, such as com.example.game")
    if package == "org.opencardboardlink":
        wrong.append("OpenCardboardLink itself cannot be in its marketplace")
    try:
        entry = json.loads((folder / "app.json").read_text("utf-8"))
    except (OSError, ValueError) as e:
        raise Problem(f"app.json cannot be read: {e}")
    if not isinstance(entry, dict):
        raise Problem("app.json must hold one object, in { }")
    for key in sorted(set(entry) - KEYS):
        wrong.append(f'"{key}" is not known')
    for key, longest in TEXTS.items():
        value = entry.get(key)
        if not isinstance(value, str) or not value.strip():
            wrong.append(f'"{key}" is missing')
        elif len(value) > longest or not value.isprintable():
            wrong.append(f'"{key}" must be one line of at most {longest} characters')
    if entry.get("kind") not in ("game", "app"):
        wrong.append('"kind" must be "game" or "app"')
    if not isinstance(entry.get("vr"), bool):
        wrong.append('"vr" must be true or false')
    if not isinstance(entry.get("source"), str) or not re.fullmatch(r"https://[^\s]{4,300}", entry["source"]):
        wrong.append('"source" must be a web address that starts with https://')
    apk = entry.get("apk")
    if not isinstance(apk, str):
        wrong.append('"apk" is missing')
    elif FILE.fullmatch(apk):
        file = folder / apk
        if file.is_symlink() or not file.is_file():
            wrong.append(f"{apk} is not in the folder")
        elif file.stat().st_size > MAX_FILE:
            wrong.append(f"{apk} is over {MAX_FILE // 1_000_000} MB: put it in a GitHub release and use its address")
    elif not RELEASE.fullmatch(apk):
        wrong.append('"apk" must be a file in this folder, or an address like https://github.com/you/app/releases/download/v1/app.apk')
    elif not isinstance(entry.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
        wrong.append('"sha256" must be the SHA-256 of the APK, in 64 small letters and digits')
    wrong += check_icon(folder / "icon.png")
    if wrong:
        raise Problem("\n".join(wrong))
    return entry


def check_icon(file):
    if file.is_symlink() or not file.is_file():
        return ["icon.png is missing"]
    data = file.read_bytes()
    if len(data) > MAX_ICON:
        return [f"icon.png is over {MAX_ICON // 1000} kB"]
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return ["icon.png is not a PNG picture"]
    width, height = struct.unpack(">II", data[16:24])
    if width != height or not 96 <= width <= 512:
        return [f"icon.png is {width} x {height}: it must be square, from 96 to 512 pixels"]
    return []


def sha256(file):
    digest = hashlib.sha256()
    with open(file, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def download(address, to):
    size = 0
    try:
        with urllib.request.urlopen(address, timeout=60) as source, open(to, "wb") as out:
            if not source.url.startswith("https://"):
                raise Problem("the APK's address leads away from https")
            while block := source.read(1 << 20):
                size += len(block)
                if size > MAX_DOWNLOAD:
                    raise Problem(f"the APK is over {MAX_DOWNLOAD // 1_000_000} MB")
                out.write(block)
    except OSError as e:
        raise Problem(f"the APK cannot be downloaded: {e}")


def tool(name):
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    found = [f for f in Path(home).glob(f"build-tools/*/{name}") if re.fullmatch(r"[\d.]+", f.parent.name)] if home else []
    if not found:
        sys.exit(f"{name} was not found: set ANDROID_HOME to an Android SDK with build tools")
    return str(max(found, key=lambda f: [int(n) for n in f.parent.name.split(".") if n]))


def run(name, *arguments):
    done = subprocess.run([tool(name), *arguments], capture_output=True, text=True, errors="replace", timeout=600)
    if done.returncode != 0:
        raise Problem(f"{name} refuses the APK: {(done.stderr or done.stdout).strip()[-500:]}")
    return done.stdout


def parse_badging(text):
    """What aapt2 says about an APK, as the catalog has it."""
    def first(pattern):
        found = re.search(pattern, text, re.MULTILINE)
        return found.group(1) if found else None
    if re.search(r"^testOnly='-1'", text, re.MULTILINE):
        raise Problem("the APK is a test build, which phones refuse: build it with Build > Generate Signed APK")
    code = first(r"^package:.*? versionCode='(\d+)'")
    if code is None:
        raise Problem("the APK has no versionCode")
    abis = []
    for line in re.findall(r"^(?:alt-)?native-code: (.*)$", text, re.MULTILINE):
        abis += re.findall(r"'([^']+)'", line)
    return {
        "package": first(r"^package: name='([^']*)'"),
        "version": (first(r"^package:.*? versionName='([^']*)'") or "")[:30],
        "versionCode": int(code),
        "minSdk": int(first(r"^(?:sdkVersion|minSdkVersion):'(\d+)'") or 1),
        "abis": sorted(set(abis)),
        "permissions": sorted(set(re.findall(r"^uses-permission(?:-sdk-23)?: name='([^']+)'", text, re.MULTILINE))),
    }


def parse_certificate(text):
    found = re.findall(r"certificate SHA-256 digest: ([0-9a-f]{64})", text)
    if not found:
        raise Problem("the APK is not signed")
    return found[0]


def inspect(apk):
    facts = parse_badging(run("aapt2", "dump", "badging", str(apk)))
    facts["certificate"] = parse_certificate(run("apksigner", "verify", "--print-certs", str(apk)))
    return facts


def examine(folder, before, commit, look=inspect, fetch=download):
    """Checks one app and returns its entry in the catalog. [before] is its entry in the published one, or None."""
    entry = read_entry(folder)
    package = folder.name
    own = FILE.fullmatch(entry["apk"]) is not None
    known = None
    if own:
        apk = folder / entry["apk"]
        digest = sha256(apk)
        if entry.get("sha256") not in (None, digest):
            raise Problem(f'"sha256" is not that of the APK, which is {digest}')
        address = f"{RAW}/{commit}/apps/{package}/{entry['apk']}"
        if before and before["sha256"] == digest and before["apk"].startswith(RAW + "/"):
            known = before
    else:
        digest, address = entry["sha256"], entry["apk"]
        if before and before["sha256"] == digest and before["apk"] == address:
            known = before  # nothing about the file can be new, so it is not downloaded again
    if known:
        facts = {key: known[key] for key in
                 ("package", "version", "versionCode", "minSdk", "abis", "permissions", "certificate", "size", "apk")}
    else:
        with tempfile.TemporaryDirectory() as temporary:
            if not own:
                apk = Path(temporary) / "app.apk"
                fetch(address, apk)
                got = sha256(apk)
                if got != digest:
                    raise Problem(f'"sha256" is not that of the APK, which is {got}')
            facts = {**look(apk), "size": apk.stat().st_size, "apk": address}
        if facts["package"] != package:
            raise Problem(f"the APK is {facts['package']}, so its folder must be apps/{facts['package']}")
        if before and facts["certificate"] != before["certificate"]:
            raise Problem("the APK is signed with another key than the one before, so phones cannot update to it")
        if before and facts["versionCode"] <= before["versionCode"]:
            raise Problem(f"the versionCode must be higher than {before['versionCode']}, which is published")
    return {**facts, "sha256": digest, "icon": f"icons/{package}.png",
            **{key: entry[key] for key in ("name", "developer", "description", "license", "kind", "vr", "source")}}


def folders():
    return sorted(f for f in (ROOT / "apps").iterdir() if f.is_dir())


def changed_since(commit):
    names = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only", "-z", commit, "HEAD", "--", "apps"],
                           check=True, capture_output=True, text=True).stdout.split("\0")
    return {name.split("/")[1] for name in names if name.count("/") >= 2}


def examine_all(chosen, previous, commit):
    published = {}
    if previous and Path(previous).is_file():
        published = {app["package"]: app for app in json.loads(Path(previous).read_text("utf-8"))["apps"]}
    apps, failed = [], False
    for folder in chosen:
        try:
            apps.append(examine(folder, published.get(folder.name), commit))
            print(f"OK      {folder.name} {apps[-1]['version']}")
        except Problem as e:
            failed = True
            print(f"WRONG   {folder.name}")
            for line in str(e).splitlines():
                print(f"        {line}")
    return apps, failed


def main():
    parser = argparse.ArgumentParser(description="Checks the apps and builds the catalog.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check")
    check.add_argument("package", nargs="*")
    check.add_argument("--since", help="only the apps that changed since this commit")
    build = commands.add_parser("build")
    build.add_argument("--out", required=True)
    build.add_argument("--commit", required=True, help="this repository's commit, which the addresses of its files name")
    for command in (check, build):
        command.add_argument("--previous", help="the published catalog.json")
    options = parser.parse_args()

    chosen = folders()
    if options.command == "check":
        if options.since:
            changed = changed_since(options.since)
            chosen = [f for f in chosen if f.name in changed]
        elif options.package:
            chosen = [ROOT / "apps" / name for name in options.package]
        if not chosen:
            print("No app to check")
        return 1 if examine_all(chosen, options.previous, "0" * 40)[1] else 0

    apps, failed = examine_all(chosen, options.previous, options.commit)
    if failed:
        return 1  # what was published stays as it is
    out = Path(options.out)
    shutil.rmtree(out / "icons", ignore_errors=True)
    (out / "icons").mkdir(parents=True)
    for app in apps:
        shutil.copyfile(ROOT / "apps" / app["package"] / "icon.png", out / app["icon"])
    text = json.dumps({"format": FORMAT, "apps": apps}, indent=1, ensure_ascii=False, sort_keys=True)
    (out / "catalog.json").write_text(text + "\n", "utf-8")
    print(f"{len(apps)} apps in the catalog")
    return 0


if __name__ == "__main__":
    sys.exit(main())
