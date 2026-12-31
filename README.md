# BIM Schedule Diff

**Version 0.1.0.** A small, local command-line utility for comparing two tabular BIM schedule exports. It addresses a practical coordination problem: review what appeared, disappeared, or changed between exports without re-sorting spreadsheets by hand or treating different numeric formatting as a design change.

No runtime dependencies other than Python 3.10 or newer. It never edits input files, contacts a server, or opens Revit/IFC models. It is independent of commercial BIM applications.

## Quick start

Download or clone the repository, then from its folder in a terminal (Windows: use `py -3` in place of `python3` if needed):

```sh
python3 bim_schedule_diff.py examples/old.csv examples/new.csv --key ElementId --numeric Area 0.01
```

The checked-in data is **synthetic**, not from a real building or customer. The result contains one added key (005), one removed key (003), one changed key (002), and two unchanged rows. The 0.005 difference in row 001 is within the inclusive absolute tolerance, whereas the 0.125 change in 002 is reported.

Generate a machine-readable report for a review pipeline:

```sh
python3 bim_schedule_diff.py examples/old.csv examples/new.csv --key ElementId --numeric Area 0.01 --format json > report.json
```

This returns exit code 1 for the example: it found differences, not a crash.

### Preparing your export

- Both files must contain one row of unique, nonblank column names; headers must match exactly, including case.
- Export comparable schedules with stable **element identifiers**. A per-document ElementId can be reused or collide across models: export a persistent model identifier plus the element's unique identifier where possible. Do not use mutable fields (such as level or type name) for identity.
- Aggregated schedules sometimes omit IDs or contain totals/subheaders: export itemized instances and remove title/total lines first.
- Default format: comma-separated CSV, UTF-8 (with optional BOM). For a tab-delimited, UTF-16 schedule, pass both options:

```sh
python3 bim_schedule_diff.py previous.tsv current.tsv --delimiter tab --encoding utf-16 --key ModelID --key UniqueId --numeric Area 0.01 --numeric Length 0.001
```

Semicolon delimiters (`--delimiter semicolon`) and Windows Cyrillic encoding (`--encoding cp1251`) are supported. Both inputs must use the selected encoding and delimiter. Quoted cells and embedded newlines are supported.

### Comparison rules

- Keys are exact strings (not converted to numbers); leading zeroes, whitespace, and case matter. Missing or whitespace-only key components are invalid. Duplicate composite keys are reported, with the original and duplicate record-ending line numbers.
- Column and row ordering do not matter. Columns added/removed are reported separately. A common row is marked changed only if a value in a shared non-key column changes.
- Text values are compared exactly. If a field should be treated as a number, opt in with `--numeric "Column name" absolute_tolerance`. The tolerance is nonnegative, absolute (in the units of the exported column), inclusive, and decimal-point notation. Numeric cells are parsed and compared exactly; blank-to-blank is equal, blank-to-number is a change. Nonempty invalid numeric values fail input validation even on added/removed rows. Unit suffixes, thousands separators, decimal commas, NaN and Infinity are not supported. Normalize them first. A tolerance of 0 matches numeric equality, not string formatting.
- Invalid headers, malformed CSV, wrong row widths, duplicate/missing keys, or invalid numeric values produce an invalid report instead of guessing a match.
- Completely blank physical records are ignored. Whitespace-only rows with missing identifiers are invalid.
- Reports are sorted lexicographically by key (as strings), and by column name. There are no timestamps or absolute paths in the JSON report. Changed cells retain original exported strings; added/removed keys are listed, not their full row contents.

### Exit codes and JSON contract

| Code | Meaning |
|---|---|
| 0 | Same shared values and column set under the specified rules |
| 1 | Added/removed keys, changed shared cell values, or added/removed columns |
| 2 | Invalid input or command-line usage |

With valid command-line syntax, `--format json` emits a JSON document even for input validation failures. Malformed CLI options are reported by argparse on stderr instead. Report schema version 1 contains `status` (`same`, `different`, `invalid`), `key_columns`, `numeric_tolerances`, `errors`; for valid inputs it includes `summary`, `schema_changes`, `added`, `removed`, and `changed`. Invalid reports deliberately omit row-difference fields. The count `unchanged` means common rows with unchanged **shared** fields; a schema difference can still exist.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The test suite invokes the actual CLI in subprocesses, covering parsing, comparison, boundary conditions and exit codes. A GitHub Actions workflow runs the same command on Linux and Windows with multiple Python versions.

## Scope and safety

This is a schedule export comparison tool, not a Revit add-in, an IFC parser, clash detection, quantity takeoff verification, design approval, or geometric validation. It cannot detect changes absent from the exports, prove that identifiers remained stable, infer units, or verify a model's correctness. Comparing different key selections can be misleading. Large schedules are loaded into memory. Numeric tokens over 200 characters or decimal exponents over 1,000 are refused. Treat the JSON report as potentially private because key values and changed cell values may contain project data. Review before sharing, and don't open untrusted CSVs directly in a spreadsheet application.

## Contributing

Issues and pull requests with minimal synthetic fixtures, a reproduction command and expected result are welcome. Do not attach proprietary exports or personal/client data. Before opening a change, make the test suite pass and update examples or documentation for behavior changes. See `CONTRIBUTING.md`.

Licensed under the MIT License; see [LICENSE](LICENSE). This is a new project; external adoption has not yet been established.
