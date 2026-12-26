"""Build the Android app and put it where the server offers it to phones.

Usage:
  python scripts/build_app.py

Needs JDK 21 and the Android SDK (platform 36, build-tools 36). They are taken from JAVA_HOME and ANDROID_HOME,
or from the folders ``android/jdk`` and ``android/sdk`` in SENTINEL_RUNTIME_DIR.

The app is signed with a key that the first run creates in ``android/signing``. Keep that folder: a phone only
accepts an update that carries the same signature. Everything else can be deleted and built again.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.phone import android_file  # noqa: E402
from shared.config import get_settings  # noqa: E402

FRONTEND = ROOT / "frontend"
WINDOWS = os.name == "nt"
ALIAS = "sentinel"


def tool_folder(variable: str, name: str, proof: str) -> Path:
    candidates = [Path(os.environ[variable])] if os.environ.get(variable) else []
    candidates.append(get_settings().runtime_dir / "android" / name)
    for folder in candidates:
        if (folder / proof).exists():
            return folder
    raise SystemExit(f"{proof} was not found in {' or '.join(map(str, candidates))}. Install it or set {variable}. "
                     "docs/MOBILE.md names the downloads.")


def signing_file(jdk: Path) -> Path:
    """Name of a file with the key and its password, made once for this computer."""
    folder = get_settings().runtime_dir / "android" / "signing"
    properties, store = folder / "signing.properties", folder / "sentinel.p12"
    if properties.exists() and store.exists():
        return properties
    if store.exists():
        raise SystemExit(f"{store} exists, but its password file {properties} is missing. Nothing was changed.")
    folder.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(24)
    subprocess.run([jdk / "bin" / "keytool", "-genkeypair", "-storetype", "PKCS12", "-keystore", store, "-alias", ALIAS,
                    "-keyalg", "RSA", "-keysize", "3072", "-validity", "10950", "-dname", "CN=Sentinel AI",
                    "-storepass:env", "SIGNING_PASSWORD"],
                   env={**os.environ, "SIGNING_PASSWORD": password}, check=True, capture_output=True)
    properties.write_text(f"storeFile={store.as_posix()}\nstorePassword={password}\nkeyAlias={ALIAS}\nkeyPassword={password}\n",
                          encoding="utf-8")
    print(f"New signing key in {folder}. Keep it for later versions.")
    return properties


def copy_project(target: Path) -> Path:
    """Copy what Gradle reads into a folder of its own.

    OneDrive marks every file it syncs, and Java then no longer takes it for a regular file: a build inside such a
    folder fails as soon as the sync has caught up.
    """
    if target.exists():
        shutil.rmtree(target)
    parts = ["android", *(f"node_modules/@capacitor/{name}" for name in ("android", "app"))]
    for part in parts:
        shutil.copytree(FRONTEND / part, target / part, copy_function=shutil.copyfile)
    shutil.copyfile(FRONTEND / "package.json", target / "package.json")
    # The copied settings name the folder of the pages on this computer, user name included. The app never reads it.
    settings = target / "android" / "app" / "src" / "main" / "assets" / "capacitor.config.json"
    content = json.loads(settings.read_text(encoding="utf-8"))
    content.pop("webDir", None)
    settings.write_text(json.dumps(content, indent=2), encoding="utf-8")
    return target / "android"


def run(name: str, command: list[str | Path], folder: Path, env: dict[str, str]) -> None:
    print(f"Building: {name}", flush=True)
    if subprocess.run(command, cwd=folder, env=env).returncode:
        raise SystemExit(f"This step failed: {name}")


def main() -> int:
    npm = shutil.which("npm")
    if npm is None or not (FRONTEND / "node_modules").exists():
        raise SystemExit("Install Node.js 22, then run: npm --prefix frontend ci")
    jdk = tool_folder("JAVA_HOME", "jdk", "lib/jrt-fs.jar")
    sdk = tool_folder("ANDROID_HOME", "sdk", "platforms/android-36")
    work = get_settings().runtime_dir / "android"
    pages, build = work / "web", work / "build"
    env = {
        **os.environ, "JAVA_HOME": str(jdk), "ANDROID_HOME": str(sdk), "GRADLE_USER_HOME": str(work / "gradle"),
        "SENTINEL_WEB_DIR": pages.as_posix(), "SENTINEL_ANDROID_BUILD": str(build),
        "SENTINEL_ANDROID_SIGNING": str(signing_file(jdk)),
        # Minutes since 1970: every build counts as newer than the one before.
        "SENTINEL_ANDROID_VERSION_CODE": str(int(time.time() // 60)),
    }
    run("pages", [npm, "run", "build", "--", "--outDir", pages, "--emptyOutDir", "--logLevel", "warn"], FRONTEND, env)
    run("Android project", [npm, "exec", "--", "cap", "sync", "android"], FRONTEND, env)
    project = copy_project(work / "project")
    gradle: list[str | Path] = [project / "gradlew.bat"] if WINDOWS else ["sh", project / "gradlew"]
    run("app", [*gradle, "--project-cache-dir", work / "project-cache", "--no-daemon", "--console=plain", "--quiet", "assembleRelease"],
        project, env)
    target = android_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(build / "app" / "outputs" / "apk" / "release" / "app-release.apk", target)
    print(f"Done: {target} ({target.stat().st_size / 1024**2:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
