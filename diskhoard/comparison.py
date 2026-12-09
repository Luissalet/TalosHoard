"""Compare a completed scan with a saved summary of the same root."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .hoard_link.atomic import write_text_atomic


def reference_path(data_dir, root):
    key = hashlib.sha256(os.path.normcase(root).encode("utf-8")).hexdigest()
    return Path(data_dir) / ("scan-reference-" + key + ".json")


def scan_summary(scan):
    root = scan.root
    return {
        "root": scan.root_display,
        "finished": scan.finished,
        "bytes": root.size,
        "root_files_bytes": root.own,
        "folders": {node.name: node.size for node in (root.children or {}).values()},
        "extensions": {ext: size for ext, (_, size) in scan.ext_stats.items()},
    }


def _changes(reference, current):
    rows = []
    for name in reference.keys() | current.keys():
        before, after = reference.get(name, 0), current.get(name, 0)
        if before != after or (name in reference) != (name in current):
            rows.append({"name": name, "before": before, "after": after, "delta": after - before,
                         "present": name in current})
    return sorted(rows, key=lambda row: (-abs(row["delta"]), row["name"].casefold(), row["name"]))


def compare(data_dir, scan, *, save=False):
    if scan is None or not scan.done or scan.error:
        return {"state": "no_scan"}
    current = scan_summary(scan)
    path = reference_path(data_dir, current["root"])
    if save:
        write_text_atomic(path, json.dumps(current, ensure_ascii=False))
        reference = current
    else:
        try:
            reference = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"state": "no_reference", "current_finished": current["finished"]}
    folders = _changes(reference["folders"], current["folders"])
    for row in folders:
        row["path"] = os.path.join(current["root"], row["name"]) if row["present"] else None
    return {
        "state": "ready",
        "reference_finished": reference["finished"],
        "current_finished": current["finished"],
        "before": reference["bytes"],
        "after": current["bytes"],
        "delta": current["bytes"] - reference["bytes"],
        "root_files_delta": current["root_files_bytes"] - reference["root_files_bytes"],
        "folders": folders,
        "extensions": _changes(reference["extensions"], current["extensions"]),
    }
