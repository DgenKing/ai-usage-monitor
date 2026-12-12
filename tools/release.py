"""Build a local source distribution from an explicit list of reviewed files."""
import gzip
import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from usage_monitor import __version__

FILES = """
.github/workflows/tests.yml .github/ISSUE_TEMPLATE/bug_report.yml
.github/ISSUE_TEMPLATE/desktop_report.yml .github/ISSUE_TEMPLATE/config.yml .gitignore CHANGELOG.md LICENSE README.md
docs/offline.png docs/preferences.png docs/screenshot.png install.sh uninstall.sh packaging/setup_user.py
pyproject.toml tests/test_core.py tests/test_providers.py
tools/desktop_test.py tools/install_test.sh tools/release.py
usage_monitor/__init__.py usage_monitor/__main__.py usage_monitor/core.py
usage_monitor/meter.svg usage_monitor/providers.py usage_monitor/style.css
usage_monitor/tray.py usage_monitor/ui.py
""".split()


def build():
    stem = "ai-usage-monitor-" + __version__
    destination = ROOT / "dist"
    destination.mkdir(exist_ok=True)
    artifact = destination / (stem + ".tar.gz")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for relative in sorted(FILES):
            path = ROOT / relative
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                raise ValueError(f"Unexpected path: {relative}")
            data = path.read_bytes()
            if path.suffix != ".png":
                # Basic release guard. Manual review remains essential.
                if re.search(rb"/(?:home|Users)/[^/\s]+/|sk-[A-Za-z0-9_-]{20,}|"
                             rb"-----BEGIN [A-Z ]*PRIVATE KEY|[\w.+-]+@[\w.-]+\.[a-z]{2,}",
                             data):
                    raise ValueError(f"Review potentially sensitive data in {relative}")
            info = tarfile.TarInfo(stem + "/" + relative)
            info.size = len(data)
            info.mode = 0o755 if relative.endswith(".sh") else 0o644
            archive.addfile(info, io.BytesIO(data))
    compressed = gzip.compress(buffer.getvalue(), mtime=0)
    artifact.write_bytes(compressed)
    checksum = hashlib.sha256(compressed).hexdigest()
    artifact.with_suffix(".gz.sha256").write_text(f"{checksum}  {artifact.name}\n")
    print(f"Built {artifact.name} with {len(FILES)} files")


if __name__ == "__main__":
    build()
