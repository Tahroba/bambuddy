"""Minimal 3MF settings writer (fallback route; Studio's own route is qualified first).

Why it exists: loading system presets through the Studio CLI resets project-local overrides
(observed on a real H3C project: enable_support and several per-filament temperatures changed).
This writer changes ONLY named keys inside Metadata/project_settings.config of a COPY and
copies every other archive entry byte for byte (the mesh is never decompressed or touched).
Every write is verified by reopening the copy in Studio (see studio_cli.reopen_tracked).
"""

import json
import zipfile
from pathlib import Path

CFG = "Metadata/project_settings.config"


class WriterError(Exception):
    pass


def _expand(settings, key, value, filament_index):
    """Per-filament arrays hold `variants` entries per filament; write all variants of one filament."""
    cur = settings[key]
    n_fil = len(settings["filament_settings_id"])
    if not isinstance(cur, list):
        return str(value)
    if filament_index is None:
        raise WriterError(f"{key} is a list; pass it under 'filament' with an index or give the full list")
    if len(cur) % n_fil:
        raise WriterError(f"{key} has {len(cur)} entries for {n_fil} filaments")
    per = len(cur) // n_fil
    out = list(cur)
    for v in range(per):
        out[filament_index * per + v] = str(value)
    return out


def write_edits(src, dest, set_keys=None, filament=None):
    """set_keys: {key: scalar string}; filament: {index: {key: value}}. Returns the changed key names."""
    src, dest = Path(src), Path(dest)
    with zipfile.ZipFile(src) as zin:
        settings = json.loads(zin.read(CFG).decode("utf-8"))
        changed = []
        for k, v in (set_keys or {}).items():
            if k not in settings or isinstance(settings[k], list):
                raise WriterError(f"unknown or list-valued key {k!r}")
            settings[k] = str(v)
            changed.append(k)
        for idx, kv in (filament or {}).items():
            for k, v in kv.items():
                if k not in settings:
                    raise WriterError(f"unknown key {k!r}")
                settings[k] = _expand(settings, k, v, int(idx))
                changed.append(f"{k}[filament {idx}]")
        blob = (json.dumps(settings, indent=4, ensure_ascii=False).replace("\n", "\r\n") + "\r\n").encode("utf-8")
        with zipfile.ZipFile(dest, "w") as zout:
            for info in zin.infolist():
                data = blob if info.filename == CFG else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
    return changed
