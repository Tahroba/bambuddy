"""Studio discovery (part of Studio story 1): locate a Bambu Studio build and record its version.

Read-only: runs `<binary> --help` and parses the banner line
(e.g. "BambuStudio-02.09.02.65:"). Never opens a project, never touches profiles.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .hashing import sha256_file

BANNER = re.compile(r"BambuStudio-(\d+)\.(\d+)\.(\d+)\.(\d+)")
CANDIDATES = ["/home/box/apps/slicers/bin/bambu-studio", "/usr/bin/bambu-studio", "/opt/bambu-studio/bambu-studio"]


def parse_version(text: str):
    m = BANNER.search(text)
    if not m:
        return None
    return ".".join(str(int(x)) for x in m.groups())


def _windows_file_version(path, timeout):
    # The installed GUI-subsystem executable can return successful help with no stdout.
    command = "(Get-Item -LiteralPath $env:WORKBENCH_STUDIO_DISCOVERY_PATH).VersionInfo.FileVersion"
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, timeout=timeout,
        env={**os.environ, "WORKBENCH_STUDIO_DISCOVERY_PATH": str(Path(path).resolve())},
    )
    return parse_version(f"BambuStudio-{result.stdout.strip()}") if result.returncode == 0 else None


def discover(explicit=None, timeout=60):
    paths = [explicit] if explicit else [os.environ.get("WORKBENCH_STUDIO_BIN")] + CANDIDATES + [shutil.which("bambu-studio")]
    for p in paths:
        if not p or not Path(p).is_file():
            continue
        try:
            env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
            if os.name == "nt":
                with tempfile.TemporaryDirectory(prefix="workbench-studio-help-") as scratch:
                    out = subprocess.run([p, "--datadir", scratch, "--outputdir", scratch, "--help"],
                                         capture_output=True, text=True, timeout=timeout, env=env)
            else:
                out = subprocess.run([p, "--help"], capture_output=True, text=True, timeout=timeout, env=env)
            version = parse_version(out.stdout + out.stderr)
            version_source = "cli-help" if version else None
            if os.name == "nt" and out.returncode == 0 and not version:
                version = _windows_file_version(p, timeout)
                version_source = "windows-file-version" if version else None
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"found": True, "path": p, "version": None, "error": str(exc)}
        real = Path(p).resolve()
        return {"found": True, "path": p, "resolved": str(real), "version": version,
                "binary_sha256": sha256_file(real) if real.is_file() else "", "version_source": version_source,
                "error": None if version else "version banner not found: " + (out.stderr or out.stdout).strip()[-300:]}
    return {"found": False, "path": None, "version": None,
            "error": "Bambu Studio not found; set WORKBENCH_STUDIO_BIN to its executable"}
