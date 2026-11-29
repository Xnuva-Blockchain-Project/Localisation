#!/usr/bin/env python3
"""Review-only batch reconciliation; never modify native catalogues."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from reconcile_catalogue import load, index, reconcile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(native_dir, common_dir, template_path, output, plural_counts):
    native_dir, common_dir, template_path, output = map(
        Path, (native_dir, common_dir, template_path, output))
    files = sorted(native_dir.glob("*.ts"))
    if not files:
        raise ValueError("No native TS catalogues found")
    template = load(template_path)
    template_keys = set(index(template))
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for native in files:
        common = common_dir / native.name
        row = {"file": native.name, "native_sha256": digest(native)}
        try:
            root = load(native)
            language = root.get("language")
            keys = set(index(root))
            row.update(language=language, native_keys=len(keys),
                       template_keys=len(template_keys),
                       native_only=len(keys - template_keys),
                       template_only=len(template_keys - keys))
            shared = load(common) if common.is_file() else None
            if shared is not None:
                row["common_sha256"] = digest(common)
            generated, counts = reconcile(template, root, shared,
                                          plural_counts.get(language))
            # No pretty-printing: avoid modifying meaningful XML whitespace.
            target = output / native.name
            payload = (b'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n'
                       + ET.tostring(generated, encoding="utf-8") + b"\n")
            with target.open("xb") as handle:
                handle.write(payload)
            row.update(status="REVIEW", counts=dict(counts),
                       output_sha256=digest(target))
        except (ValueError, ET.ParseError, OSError) as exc:
            row.update(status="BLOCKED", reason=str(exc))
        rows.append(row)
    report = {"template_sha256": digest(template_path), "catalogues": rows,
              "scope": "review only; no Qt runtime qualification"}
    (output / "inventory.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native-dir", "common-dir", "template", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--plural-counts", help="Reviewed language/count JSON mapping")
    args = parser.parse_args()
    counts = json.loads(Path(args.plural_counts).read_text()) if args.plural_counts else {}
    if not isinstance(counts, dict) or any(type(v) is not int or v < 1 for v in counts.values()):
        parser.error("Invalid reviewed plural-count mapping")
    report = run(args.native_dir, args.common_dir, args.template, args.output, counts)
    blocked = sum(r["status"] == "BLOCKED" for r in report["catalogues"])
    print(f"Catalogues: {len(report['catalogues'])}; blocked: {blocked}; review only")
    return int(bool(blocked))


if __name__ == "__main__":
    raise SystemExit(main())
