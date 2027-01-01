"""Build the Windows release from an explicit list of tracked files in a clean checkout."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "Folio-0.18.10-Windows-x64"
URL = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
DIGEST = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
FILES = (
    "Folio.exe",
    "README.txt",
    "LICENSE", "NOTICE", "licenses/GPL-3.0.txt",
    "app/desktop.py",
    "app/launch.py",
    "app/review.py", "app/assistant.py", "app/logos.py", "app/duedates.py", "app/reminders.py",
    "Start Folio Browser.cmd",
    "Start Folio Browser Test.cmd",
    "native/Microsoft.Web.WebView2.LICENSE.md",
    "native/WebView2Loader.dll",
    "native/build_launcher.py",
    "native/distlib-LICENSE.txt",
    "native/folio.ico",
    "native/folio.svg",
    "native/launcher-LICENSE.txt",
    "docs/samples/01-request.eml",
    "docs/samples/02-fyi.eml",

    "Start Folio.cmd", "Start Folio Test.cmd", "README.md", "CHANGELOG.md",
    "SECURITY.md", "CONTRIBUTING.md", "ROADMAP.md", "requirements.txt",
    "docs/windows-0.12.txt", "docs/preview-notes.md", "docs/architecture.md",
    "docs/inbox.png", "app/index.html", "app/ui.js", "app/folio.py",
    "app/askmail.py", "app/engine.py", "app/fast.py", "app/mail_sync.py",
    "app/people_search.py", "app/recovery.py", "app/services.py", "app/smart.py",
    "app/transfer.py", "app/watcher.py", "app/writing.py", "app/meaning.py",
    "app/update.py", "app/events.py",
)


def build():
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise SystemExit("Build on Windows x64")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise SystemExit("Build only from a clean checkout")
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        stage = Path(work) / NAME
        for rel in FILES:
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dest)
        archive = Path(work) / "runtime.zip"
        with urllib.request.urlopen(URL, timeout=90) as response:
            archive.write_bytes(response.read())
        if sha256(archive.read_bytes()).hexdigest() != DIGEST:
            raise SystemExit("Unexpected Python runtime checksum")
        with zipfile.ZipFile(archive) as z:
            z.extractall(stage / "runtime")
        (stage / "runtime/python314._pth").write_text(
            "python314.zip\n.\n..\\app\n..\\vendor\n", encoding="ascii")
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-compile",
                        "--only-binary=:all:", "--no-deps", "--target", "vendor",
                        "-r", "requirements.txt"], cwd=stage, check=True)
        subprocess.run([str(stage / "runtime/python.exe"), "-B", "app/folio.py", "--help"],
                       cwd=stage, check=True)
        package = Path(shutil.make_archive(str(out / NAME), "zip", work, NAME))
        with zipfile.ZipFile(package) as z:
            if z.testzip() is not None:
                raise SystemExit("Corrupt ZIP")
        package.with_suffix(".zip.sha256").write_text(
            f"{sha256(package.read_bytes()).hexdigest()}  {package.name}\n", encoding="ascii")


if __name__ == "__main__":
    build()
