#!/usr/bin/env python3
"""Generate a review-only Qt TS catalogue from a native source template.

Exact-key reuse only; no automatic approval of new translations.
Inputs are trusted local project catalogues, never modified.
"""
import argparse
from collections import Counter
from copy import deepcopy
from pathlib import Path
import re
import xml.etree.ElementTree as ET

TOKEN = re.compile(r"%%|%L(?:n|[1-9][0-9]?)|%n|%[1-9][0-9]?(?![0-9$])|%(?:[0-9]+\$)?[-+#0 ']*(?:[0-9]+|\*)?(?:\.(?:[0-9]+|\*))?(?:hh|ll|[hljztL])?[diuoxXfFeEgGaAcsp]")


def text(element):
    return "" if element is None else "".join(element.itertext())


def tokens(value):
    return Counter(TOKEN.findall(value))


def signature(value):
    # Qt positional arguments may be reordered; unnumbered printf arguments
    # must retain their order. Ambiguous formats remain review-only.
    found = TOKEN.findall(value)
    positional = Counter(t for t in found if re.fullmatch(r"%L?(?:n|[1-9][0-9]?)", t))
    ordered = tuple(t for t in found if not re.fullmatch(r"%L?(?:n|[1-9][0-9]?)", t))
    return positional, ordered


def load(path):
    data = Path(path).read_bytes()
    # Native TS permits a bare <!DOCTYPE TS>, not custom entity definitions.
    if re.search(br"<!ENTITY|<!DOCTYPE\s+TS\s+[\[A-Za-z]", data, re.I):
        raise ValueError("Unsupported XML declaration")
    root = ET.fromstring(data)
    if root.tag != "TS":
        raise ValueError("Expected Qt TS document")
    return root


def index(root):
    entries = {}
    for ctx in root.findall("context"):
        name = text(ctx.find("name"))
        for msg in ctx.findall("message"):
            src = msg.find("source")
            if (not name or src is None or len(src) or msg.get("id")
                    or msg.get("numerus", "no") not in ("yes", "no")
                    or len(msg.findall("source")) != 1
                    or len(msg.findall("translation")) > 1
                    or len(msg.findall("comment")) > 1):
                raise ValueError("Unsupported or incomplete Qt message identity")
            key = (name, text(src), text(msg.find("comment")),
                   msg.get("numerus", "no"))
            if key in entries:
                raise ValueError(f"Duplicate translation key: {key!r}")
            entries[key] = msg
    return entries


def usable(key, msg, plural_count):
    tr = msg.find("translation")
    if tr is None or tr.get("type") is not None or tr.get("variants") is not None:
        return False
    forms = list(tr) if key[3] == "yes" else [tr]
    if key[3] == "yes":
        if plural_count is None or len(forms) != plural_count or tr.text and tr.text.strip():
            return False
        if any(f.tag != "numerusform" or len(f) or f.attrib for f in forms):
            return False
    elif len(tr):
        return False
    return all(text(f).strip() and signature(text(f)) == signature(key[1]) for f in forms)


def reconcile(template, native, common=None, plural_count=None):
    if not native.get("language"):
        raise ValueError("Native catalogue must declare target language")
    if common is not None and common.get("language") != native.get("language"):
        raise ValueError("Shared and native language must match exactly")
    if template.get("language", "").split("_")[0] != "en":
        raise ValueError("Template must be the reviewed English source catalogue")
    output = deepcopy(template)
    output.set("language", native.get("language"))
    old, shared = index(native), index(common) if common is not None else {}
    counts = Counter()
    for key, msg in index(output).items():
        # Historical entries are never resurrected from another catalogue.
        existing = msg.find("translation")
        if existing is not None and existing.get("type") in ("obsolete", "vanished"):
            counts["historical"] += 1
            continue
        if existing is not None:
            msg.remove(existing)
        local = old.get(key)
        if local is not None and usable(key, local, plural_count):
            msg.append(deepcopy(local.find("translation")))
            counts["native"] += 1
        else:
            # A shared match is a review candidate, not an approved translation.
            # Never overwrite an existing unfinished or rejected native translation.
            candidate = shared.get(key) if local is None else None
            if candidate is not None and usable(key, candidate, plural_count):
                tr = deepcopy(candidate.find("translation"))
                tr.set("type", "unfinished")
                msg.append(tr)
                counts["shared_review"] += 1
            else:
                ET.SubElement(msg, "translation", {"type": "unfinished"})
                counts["fallback"] += 1
    return output, counts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--template", required=True)
    p.add_argument("--native", required=True)
    p.add_argument("--common")
    p.add_argument("--plural-count", type=int)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    if args.plural_count is not None and args.plural_count < 1:
        p.error("plural count must be positive and independently reviewed")
    root, counts = reconcile(load(args.template), load(args.native),
                             load(args.common) if args.common else None,
                             args.plural_count)
    # Exclusive creation prevents replacing any existing source catalogue.
    ET.indent(root, space="    ")
    payload = b'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n' + ET.tostring(root, encoding="utf-8") + b"\n"
    with Path(args.output).open("xb") as f:
        f.write(payload)
    print(dict(sorted(counts.items())))
    print("REVIEW ONLY: compile with Qt lrelease -nounfinished; runtime qualification required")


if __name__ == "__main__":
    main()
