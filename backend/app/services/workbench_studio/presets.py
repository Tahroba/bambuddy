"""Resolve Bambu Studio system presets (inherits + include) into flat JSON for the CLI.

Read-only over the installed Studio's resources/profiles. Global Studio profiles are never written.
"""

import json
from pathlib import Path


class PresetError(Exception):
    pass


def _index(vendor_dir: Path) -> dict:
    idx = {}
    for p in vendor_dir.rglob("*.json"):
        try:
            name = json.loads(p.read_text(encoding="utf-8")).get("name")
        except (ValueError, OSError):
            continue
        if name:
            idx.setdefault(name, p)
    return idx


def resolve(vendor_dir, name, _idx=None, _seen=None) -> dict:
    vendor_dir = Path(vendor_dir)
    idx = _idx if _idx is not None else _index(vendor_dir)
    seen = _seen or set()
    if name in seen:
        raise PresetError(f"inheritance cycle at {name!r}")
    seen = seen | {name}
    if name not in idx:
        raise PresetError(f"preset {name!r} not found under {vendor_dir}")
    data = json.loads(idx[name].read_text(encoding="utf-8"))
    merged: dict = {}
    if data.get("inherits"):
        merged.update(resolve(vendor_dir, data["inherits"], idx, seen))
    for inc in data.get("include", []) or []:
        merged.update({k: v for k, v in resolve(vendor_dir, inc, idx, seen).items() if k not in ("name", "type")})
    merged.update({k: v for k, v in data.items() if k not in ("inherits", "include")})
    return merged


def write_flat(vendor_dir, name, dest) -> Path:
    data = resolve(vendor_dir, name)
    data["from"] = "system"
    dest = Path(dest)
    dest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return dest
