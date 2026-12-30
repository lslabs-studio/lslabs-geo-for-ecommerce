"""Compare buyer questions against exact blocks of product evidence. Never score recommendation odds."""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import deque
from datetime import date
from pathlib import Path

from .capture_tree import _ld_types
from .common import CONTENT_ZONES, write_json, write_text
from .text import numeric_expressions


def checked(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 8000
        or any(not c.isprintable() and unicodedata.category(c) != "Zs" for c in value)
    ):
        raise ValueError("Expected one nonempty line of text")
    return value.strip()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _fields(item, keys):
    return {k: item[k] for k in keys if type(item.get(k)) in (str, int, float) and str(item[k]).strip()}


def _objects(value):
    return [item for item in (value if isinstance(value, list) else [value]) if isinstance(item, dict)]


def _products(nodes):
    """Surface inline metadata for review. Keep it out of the quotable text."""
    result = []
    products = deque(node for node in _objects(nodes) if _ld_types(node) & {"Product", "ProductGroup"})
    while products:
        node = products.popleft()
        product = _fields(node, ("sku", "name"))
        fields = ("sku", "price", "priceCurrency", "lowPrice", "highPrice", "availability")
        product["offers"] = [
            values
            for offer in _objects(node.get("offers"))
            if (values := _fields(offer, fields))
        ]
        result.append(product)
        products.extend(_objects(node.get("hasVariant")))
    return result


def _snapshot_lines(blocks):
    if not isinstance(blocks, list) or not all(isinstance(b, dict) for b in blocks):
        raise ValueError("Expected snapshot blocks")
    lines, positions, seen = [], [], set()
    for block in blocks:
        block_id = checked(block["id"])
        if block_id in seen:
            raise ValueError("Duplicate block ID")
        seen.add(block_id)
        if block.get("zone") not in CONTENT_ZONES:
            continue
        if not isinstance(block["text"], str):
            raise TypeError("Expected a text block")
        if block["text"].strip():
            lines.append(block["text"].strip())
            positions.append({"block_id": block_id, "zone": block["zone"]})
    if not lines:
        raise ValueError("No product evidence in this snapshot")
    return lines, positions


def snapshot(path):
    raw = path.read_bytes()
    snap = json.loads(raw)
    if snap["schema"] != "gpk.snapshot/1" or snap["diagnostics"]["verdict"] != "ok":
        raise ValueError("Insufficient page. Use a documented excerpt or omit this rival.")
    lines, positions = _snapshot_lines(snap["blocks"])
    return {
        "source": snap["final_url"],
        "method": snap["method"],
        "date": snap["fetched_at"][:10],
        "sha256": digest(raw),
        "lines": lines,
        "positions": positions,
        "products": _products(snap.get("jsonld", [])),
    }


def source(entry, base):
    if entry is None:
        return None
    sku = checked(entry["sku"])
    if "snapshot" in entry:
        record = snapshot(base / entry["snapshot"])
        if entry["sha256"] != record["sha256"]:
            raise ValueError("Snapshot changed. Re-read the source before reusing evidence.")
        declared = {
            str(item["sku"]).strip()
            for product in record["products"]
            for item in (product, *product["offers"])
            if "sku" in item
        }
        if declared and declared != {sku}:
            raise ValueError(
                "JSON-LD SKU is ambiguous or differs from the brief. Verify a single variant or use a dated excerpt."
            )
        record["origin"] = "file · not a live fetch" if record["method"] == "file" else "snapshot"
    else:
        lines = entry["lines"]
        if not isinstance(lines, list) or not lines:
            raise ValueError("Provide source lines or use null for the missing competitor")
        record = {
            "source": checked(entry["source"]),
            "date": checked(entry["date"]),
            "lines": [checked(s) for s in lines],
            "origin": "supplied excerpt",
        }
        record["sha256"] = digest(json.dumps(record, ensure_ascii=False).encode())
    date.fromisoformat(record["date"])
    record["sku"] = sku
    return record


def _anchor(phrase, ref, side, ask):
    block_id = checked(phrase["block_id"]) if isinstance(phrase, dict) else None
    quote = checked(phrase["text"] if block_id else phrase)
    positions = ref.get("positions")
    matches = [
        i
        for i, line in enumerate(ref["lines"])
        if line == quote and (not block_id or positions and positions[i]["block_id"] == block_id)
    ]
    if not matches:
        raise ValueError(f"{side}: full line not found for {ask}")
    if positions and len(matches) > 1:
        raise ValueError(f"{side}: quote appears in multiple blocks. Specify text and block_id.")
    index = matches[0]
    return {"line": index + 1, "text": quote, **(positions[index] if positions else {})}


def anchors(question, side, ref):
    if ref is None:
        return "unknown", []
    quotes = question.get(side, [])
    if not isinstance(quotes, list):
        raise TypeError("Provide an array of exact evidence lines")
    evidence = [_anchor(phrase, ref, side, question["ask"]) for phrase in quotes]
    flag = question.get(side + "_review")
    if flag:
        checked(flag)
        return "review", evidence
    return ("supported" if evidence else "missing"), evidence


def compare_kind(own, rival):
    if rival is None:
        return "single product"

    def identity(s):
        return re.sub(r"[\s._-]", "", unicodedata.normalize("NFKC", s).casefold())

    if identity(own["sku"]) == identity(rival["sku"]):
        return "same model · compare sellers only"
    if own["source"] == rival["source"]:
        return "same source · check variant"
    return "different models · evidence coverage only"


def _apply_reviews(matrix, side):
    """A disputed quote cannot support a different question on the same side."""
    lines, reason = f"{side}_lines", f"{side}_review"
    held = {line["text"]: row[reason] for row in matrix if row[side] == "review" for line in row[lines]}
    for row in matrix:
        if row[side] == "supported":
            for line in row[lines]:
                if line["text"] in held:
                    row[side] = "review"
                    row[reason] = held[line["text"]]
                    break


def build(spec, base):
    own = source(spec["own"], base)
    rival = source(spec.get("rival"), base)
    if own is None:
        raise ValueError("Own evidence is required")
    questions = spec["questions"]
    if not isinstance(questions, list) or not 2 <= len(questions) <= 40:
        raise ValueError("Use 2–40 distinct buyer questions")
    matrix, seen = [], set()
    for q in questions:
        ask = checked(q["ask"])
        if ask.casefold() in seen:
            raise ValueError("Duplicate question")
        seen.add(ask.casefold())
        left, lrefs = anchors(q, "own", own)
        right, rrefs = anchors(q, "rival", rival)
        matrix.append(
            {
                "ask": ask,
                "own": left,
                "rival": right,
                "own_lines": lrefs,
                "rival_lines": rrefs,
                "own_review": q.get("own_review"),
                "rival_review": q.get("rival_review") if rival else None,
            }
        )
    _apply_reviews(matrix, "own")
    _apply_reviews(matrix, "rival")
    copy = list(
        dict.fromkeys(line["text"] for r in matrix if r["own"] == "supported" for line in r["own_lines"])
    )
    sources = [{k: v for k, v in s.items() if k not in ("lines", "positions")} for s in (own, rival) if s]
    return {
        "scope": compare_kind(own, rival),
        "sources": sources,
        "matrix": matrix,
        "cause": None,
        "evidence_rule": "Supported means an exact line was linked. Relevance and truth require editorial review.",
        "review_first": [r["ask"] for r in matrix if r["own"] == "review"],
        "verify_next": [r["ask"] for r in matrix if r["own"] == "missing" and r["rival"] == "supported"],
        "copy": "\n".join(copy),
        "counts": {k: sum(r["own"] == k for r in matrix) for k in ("supported", "missing", "review")},
    }


def drift(data, path):
    def measures(text):
        return {
            (n.value, n.unit): n.raw
            for n in numeric_expressions(text)
            if n.kind in {"quantity", "count", "shorthand"}
        }

    raw = path.read_bytes()
    copy = raw.decode("utf-8-sig")
    if not copy.strip():
        raise ValueError("Draft is empty")
    source = measures(data["copy"])
    claims = measures(copy)
    added = [raw_text for key, raw_text in claims.items() if key not in source]
    missing = [raw_text for key, raw_text in source.items() if key not in claims]
    return {
        "draft_sha256": digest(raw),
        "unmatched": added,
        "omitted": missing,
        "scope": "Measured values and units only. Check negations, scope and swapped conditions separately.",
    }


def save(data, folder):
    folder.mkdir()
    write_json(folder / "matrix.json", data)
    write_text(folder / "source-copy.txt", data["copy"] + "\n")
    summary = data["counts"]
    card = f"""# Product-page evidence review

{len(data["matrix"])} buyer questions · {summary["supported"]} with linked source lines · {summary["missing"]} gaps · {summary["review"]} held for review.

Coverage on selected questions only. Evidence assignments need editorial review.
No AI recommendation rate or cause was measured.

GEO for Ecommerce · [LS-Labs](https://lslabs.tw/)
"""
    write_text(folder / "share.md", card)


def _example():
    """The wheel bundles the same brief next to this module."""
    bundled = Path(__file__).resolve().with_name("comparison.json")
    return bundled if bundled.is_file() else bundled.parents[2] / "examples/comparison.json"


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    source_input = parser.add_mutually_exclusive_group(required=True)
    source_input.add_argument(
        "input", nargs="?", help="Comparison JSON, - for stdin, or a snapshot for --inspect"
    )
    source_input.add_argument(
        "--example", action="store_true", help="Read the bundled fictional lamp comparison"
    )
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        path = _example() if args.example else Path(args.input)
        if args.inspect:
            if args.draft or args.out or args.example:
                parser.error("Inspect is separate from draft verification")
            result = snapshot(path)
        else:
            data = sys.stdin.buffer.read() if args.input == "-" else path.read_bytes()
            result = build(json.loads(data), path.parent)
            if args.draft:
                result["draft_check"] = drift(result, args.draft)
            if args.out:
                save(result, args.out)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        if result.get("draft_check", {}).get("unmatched"):
            raise SystemExit(1)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
