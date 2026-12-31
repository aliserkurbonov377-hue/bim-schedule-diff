"""Compare two delimited BIM schedule exports without modifying the source files."""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
from pathlib import Path
import re
import sys
from typing import Any

__version__ = "0.1.0"
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}
SCHEMA_VERSION = 1


def numeric_value(raw: str) -> Fraction | None:
    """Parse decimal notation exactly, avoiding floating-point comparison drift.

    Empty/whitespace-only cells are treated as missing numeric values; malformed
    or unreasonably large representations are refused instead of coerced.
    """
    value = raw.strip()
    if not value:
        return None
    if len(value) > 200 or NUMBER.fullmatch(value) is None:
        raise ValueError("expected a finite decimal number using a decimal point")
    try:
        dec = Decimal(value)
        if not dec.is_finite() or abs(dec.as_tuple().exponent) > 1000:
            raise ValueError("decimal exponent is out of supported range")
        return Fraction(dec)
    except (InvalidOperation, OverflowError) as exc:
        raise ValueError("invalid decimal number") from exc


def error(side: str, code: str, **details: Any) -> dict[str, Any]:
    return {"side": side, "code": code, **details}


def read_table(
    source: Path,
    side: str,
    keys: tuple[str, ...],
    tolerances: dict[str, Fraction],
    delimiter: str,
    encoding: str,
) -> tuple[list[str], dict[tuple[str, ...], dict[str, str]], list[dict[str, Any]]]:
    errors = []
    rows: dict[tuple[str, ...], dict[str, str]] = {}
    first_seen: dict[tuple[str, ...], int] = {}
    header: list[str] = []
    try:
        with source.open("r", newline="", encoding=encoding) as handle:
            reader = csv.reader(handle, delimiter=delimiter, strict=True)
            header = next(reader, [])
            if not header or any(not name.strip() for name in header):
                return header, rows, [error(side, "empty_header", line=reader.line_num)]
            if len(set(header)) != len(header):
                return header, rows, [error(side, "duplicate_header", line=reader.line_num)]
            missing = sorted((set(keys) | set(tolerances)) - set(header))
            if missing:
                return header, rows, [error(side, "missing_required_columns", columns=missing)]
            for cells in reader:
                line = reader.line_num
                if not cells:
                    continue
                if len(cells) != len(header):
                    errors.append(error(side, "row_width", line=line,
                                        expected=len(header), actual=len(cells)))
                    continue
                row = dict(zip(header, cells))
                key = tuple(row[name] for name in keys)
                if any(not component.strip() for component in key):
                    errors.append(error(side, "missing_key", line=line,
                                        columns=[name for name in keys if not row[name].strip()]))
                    continue
                if key in first_seen:
                    errors.append(error(side, "duplicate_key", line=line,
                                        first_line=first_seen[key], key=list(key)))
                else:
                    first_seen[key] = line
                    rows[key] = row
                for column in sorted(tolerances):
                    try:
                        numeric_value(row[column])
                    except ValueError as exc:
                        errors.append(error(side, "invalid_numeric", line=line,
                                            column=column, key=list(key), detail=str(exc)))
    except (OSError, UnicodeError, csv.Error) as exc:
        # Avoid including OS-specific absolute paths in reports.
        errors.append(error(side, "input_error", detail=type(exc).__name__))
    return header, rows, errors


def compare(
    old_path: Path,
    new_path: Path,
    keys: tuple[str, ...],
    tolerances: dict[str, Fraction],
    tolerance_labels: dict[str, str],
    delimiter: str,
    encoding: str,
) -> dict[str, Any]:
    old_header, old_rows, old_errors = read_table(old_path, "old", keys, tolerances, delimiter, encoding)
    new_header, new_rows, new_errors = read_table(new_path, "new", keys, tolerances, delimiter, encoding)
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "key_columns": list(keys),
        "numeric_tolerances": tolerance_labels,
        "errors": old_errors + new_errors,
    }
    if report["errors"]:
        report["status"] = "invalid"
        return report
    old_keyset, new_keyset = set(old_rows), set(new_rows)
    common_columns = sorted((set(old_header) & set(new_header)) - set(keys))
    schema = {
        "added_columns": sorted(set(new_header) - set(old_header)),
        "removed_columns": sorted(set(old_header) - set(new_header)),
    }
    added = [{"key": list(key)} for key in sorted(new_keyset - old_keyset)]
    removed = [{"key": list(key)} for key in sorted(old_keyset - new_keyset)]
    changed = []
    unchanged = 0
    for key in sorted(old_keyset & new_keyset):
        fields = []
        for column in common_columns:
            old = old_rows[key][column]
            new = new_rows[key][column]
            if column in tolerances:
                a, b = numeric_value(old), numeric_value(new)
                same = a is None and b is None
                if a is not None and b is not None:
                    same = abs(a - b) <= tolerances[column]
            else:
                same = old == new
            if not same:
                fields.append({"column": column, "old": old, "new": new})
        if fields:
            changed.append({"key": list(key), "fields": fields})
        else:
            unchanged += 1
    summary = {
        "old_rows": len(old_rows),
        "new_rows": len(new_rows),
        "added": len(added),
        "removed": len(removed),
        "changed": len(changed),
        "unchanged": unchanged,
    }
    report.update({
        "status": "different" if added or removed or changed or any(schema.values()) else "same",
        "schema_changes": schema,
        "summary": summary,
        "added": added,
        "removed": removed,
        "changed": changed,
    })
    return report


def text_report(report: dict[str, Any]) -> str:
    if report["status"] == "invalid":
        lines = ["Input invalid; comparison not performed."]
        for item in report["errors"]:
            details = {k: v for k, v in item.items() if k not in ("side", "code")}
            lines.append(f"- {item['side']}: {item['code']}: {json.dumps(details, ensure_ascii=False)}")
        return "\n".join(lines)
    summary = report["summary"]
    schema = report["schema_changes"]
    lines = [
        f"Status: {report['status']}",
        f"Rows: {summary['old_rows']} -> {summary['new_rows']}",
        f"Added: {summary['added']} | Removed: {summary['removed']} | "
        f"Changed: {summary['changed']} | Unchanged common fields: {summary['unchanged']}",
        f"Added columns: {json.dumps(schema['added_columns'], ensure_ascii=False)}",
        f"Removed columns: {json.dumps(schema['removed_columns'], ensure_ascii=False)}",
    ]
    for kind in ("added", "removed", "changed"):
        for row in report[kind]:
            lines.append(f"{kind.upper()} {json.dumps(row, ensure_ascii=False)}")
    return "\n".join(lines)


def parse_tolerances(parser: argparse.ArgumentParser, options: list[list[str]],
                     keys: tuple[str, ...]) -> tuple[dict[str, Fraction], dict[str, str]]:
    parsed: dict[str, Fraction] = {}
    labels: dict[str, str] = {}
    for column, value in options:
        if not column.strip() or column in parsed:
            parser.error("numeric columns must be nonempty and unique")
        if column in keys:
            parser.error("numeric tolerance cannot be applied to a stable key column")
        try:
            tolerance = numeric_value(value)
            if tolerance is None or tolerance < 0:
                raise ValueError("tolerance must be a nonnegative decimal")
        except ValueError as exc:
            parser.error(str(exc))
        parsed[column] = tolerance
        labels[column] = value.strip()
    return parsed, labels


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("old", type=Path, help="previous schedule export")
    parser.add_argument("new", type=Path, help="current schedule export")
    parser.add_argument("--key", action="append", required=True, metavar="COLUMN",
                        help="stable identifier column; repeat for composite keys")
    parser.add_argument("--numeric", nargs=2, action="append", default=[],
                        metavar=("COLUMN", "TOLERANCE"),
                        help="compare decimal values within an absolute tolerance (inclusive); repeat")
    parser.add_argument("--delimiter", choices=tuple(DELIMITERS), default="comma")
    parser.add_argument("--encoding", choices=("utf-8-sig", "utf-16", "cp1251"), default="utf-8-sig")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    ns = parser.parse_args(argv)
    if any(not k.strip() for k in ns.key) or len(ns.key) != len(set(ns.key)):
        parser.error("stable key columns must be nonempty and unique")
    keys = tuple(ns.key)
    tolerances, labels = parse_tolerances(parser, ns.numeric, keys)
    report = compare(ns.old, ns.new, keys, tolerances, labels,
                     DELIMITERS[ns.delimiter], ns.encoding)
    if ns.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True))
    else:
        # Keep the text report readable on terminals that cannot encode all
        # characters; represent unencodable characters instead of crashing.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="backslashreplace")
        print(text_report(report))
    return {"same": 0, "different": 1, "invalid": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
