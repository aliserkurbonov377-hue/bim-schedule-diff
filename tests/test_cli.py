"""End-to-end checks using the actual command-line entry point."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bim_schedule_diff.py"


class TestCLI(unittest.TestCase):
    def run_files(self, old, new, *args, encoding="utf-8", cli_encoding=None):
        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.csv"
            new_path = Path(tmp) / "new.csv"
            old_path.write_bytes(old.encode(encoding))
            new_path.write_bytes(new.encode(encoding))
            cmd = [
                sys.executable, str(SCRIPT), str(old_path), str(new_path),
                "--format", "json", *args,
            ]
            if cli_encoding:
                cmd += ["--encoding", cli_encoding]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
            self.assertIn(proc.returncode, (0, 1, 2), proc.stderr)
            self.assertEqual(old_path.read_bytes(), old.encode(encoding))
            self.assertEqual(new_path.read_bytes(), new.encode(encoding))
            return proc.returncode, json.loads(proc.stdout)

    def test_examples(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(ROOT/"examples/old.csv"), str(ROOT/"examples/new.csv"),
             "--key", "ElementId", "--numeric", "Area", "0.01", "--format", "json"],
            capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"], {"old_rows": 4, "new_rows": 4, "added": 1,
                                               "removed": 1, "changed": 1, "unchanged": 2})
        self.assertEqual(report["added"], [{"key": ["005"]}])
        self.assertEqual(report["removed"], [{"key": ["003"]}])
        self.assertEqual([x["column"] for x in report["changed"][0]["fields"]], ["Area", "Mark"])

    def test_order_does_not_matter_and_exact_numeric(self):
        rc, report = self.run_files(
            "ID,Value\n01,2.500\n02,3.01\n", "Value,ID\n3.00,02\n2.5,01\n",
            "--key", "ID", "--numeric", "Value", "0.01")
        self.assertEqual(rc, 0)
        self.assertEqual(report["status"], "same")
        self.assertEqual(report["summary"]["unchanged"], 2)

    def test_composite_key_and_schema(self):
        rc, report = self.run_files(
            "Project,ID,X,Z\nA,10,x,z\nB,10,b,z\n",
            "ID,Project,X,Y\n10,A,x,y\n10,B,B,y\n",
            "--key", "Project", "--key", "ID")
        self.assertEqual(rc, 1)
        self.assertEqual(report["changed"][0]["key"], ["B", "10"])
        self.assertEqual(report["schema_changes"], {"added_columns": ["Y"], "removed_columns": ["Z"]})
        self.assertEqual(report["summary"]["unchanged"], 1)

    def test_duplicate_and_missing_keys_fail_closed(self):
        rc, report = self.run_files("ID,V\n001,a\n001,b\n ,c\n", "ID,V\n001,b\n",
                                    "--key", "ID")
        self.assertEqual(rc, 2)
        self.assertEqual([e["code"] for e in report["errors"]], ["duplicate_key", "missing_key"])
        self.assertEqual(report["errors"][0]["first_line"], 2)
        self.assertNotIn("changed", report)

    def test_bad_rows_and_columns(self):
        cases = [
            ("ID,V\na\n", "ID,V\na,b\n", "row_width"),
            ("ID,ID\na,b\n", "ID,V\na,b\n", "duplicate_header"),
            ("Other,V\na,b\n", "ID,V\na,b\n", "missing_required_columns"),
            ("", "ID,V\na,b\n", "empty_header"),
            ('ID,V\na,"unclosed\n', "ID,V\na,b\n", "input_error"),
        ]
        for old, new, expected in cases:
            with self.subTest(expected=expected):
                rc, report = self.run_files(old, new, "--key", "ID")
                self.assertEqual(rc, 2)
                self.assertEqual(report["errors"][0]["code"], expected)
                self.assertNotIn("summary", report)

    def test_numeric_tolerance_boundary_and_missing(self):
        rc, report = self.run_files(
            "ID,V\na,0.1\nb,\nc,\nd,1000000000000000000000000000000000.1\n",
            "ID,V\na,0.1001\nb, \nc,0\nd,1000000000000000000000000000000000.2\n",
            "--key", "ID", "--numeric", "V", "0.0001")
        self.assertEqual(rc, 1)
        self.assertEqual([row["key"] for row in report["changed"]], [["c"], ["d"]])

    def test_numeric_invalid_in_added_row(self):
        rc, report = self.run_files("ID,V\na,1\n", "ID,V\na,1\nb,NaN\n",
                                    "--key", "ID", "--numeric", "V", "0")
        self.assertEqual(rc, 2)
        self.assertEqual(report["errors"][0]["code"], "invalid_numeric")

    def test_key_is_exact_not_number(self):
        rc, report = self.run_files("ID,V\n001,x\n", "ID,V\n1,x\n", "--key", "ID")
        self.assertEqual(rc, 1)
        self.assertEqual(report["removed"][0]["key"], ["001"])
        self.assertEqual(report["added"][0]["key"], ["1"])

    def test_utf16_tsv_and_quoted_newline(self):
        rc, report = self.run_files(
            'ID\tValue\n1\t"Значение\nМосква"\n',
            'ID\tValue\n1\t"Значение\nМосква"\n',
            "--key", "ID", "--delimiter", "tab", encoding="utf-16", cli_encoding="utf-16")
        self.assertEqual(rc, 0)
        self.assertEqual(report["summary"]["old_rows"], 1)

    def test_semicolon_csv_and_bom(self):
        rc, report = self.run_files("ID;Имя\n1;\"A;B\"\n", "ID;Имя\n1;\"A;C\"\n",
                                    "--key", "ID", "--delimiter", "semicolon", encoding="utf-8-sig")
        self.assertEqual(rc, 1)
        self.assertEqual(report["changed"][0]["fields"][0]["column"], "Имя")

    def test_schema_only_difference(self):
        rc, report = self.run_files("ID,V\na,b\n", "ID,V,New\na,b,c\n", "--key", "ID")
        self.assertEqual(rc, 1)
        self.assertEqual(report["summary"]["changed"], 0)
        self.assertEqual(report["schema_changes"]["added_columns"], ["New"])

    def test_report_sorted_independently_of_row_order(self):
        rc1, report1 = self.run_files("ID,V\n3,a\n2,b\n1,c\n", "ID,V\n4,d\n1,C\n3,A\n",
                                      "--key", "ID")
        rc2, report2 = self.run_files("V,ID\nc,1\nb,2\na,3\n", "V,ID\nA,3\nC,1\nd,4\n",
                                      "--key", "ID")
        self.assertEqual((rc1, rc2), (1, 1))
        self.assertEqual(report1, report2)
        self.assertEqual([row["key"] for row in report1["changed"]], [["1"], ["3"]])

    def test_blank_line_ignored(self):
        rc, report = self.run_files("ID,V\na,b\n\n", "ID,V\na,b\n", "--key", "ID")
        self.assertEqual(rc, 0)
        self.assertEqual(report["summary"]["unchanged"], 1)

    def test_missing_file(self):
        proc = subprocess.run([sys.executable, str(SCRIPT), "no-such-input-file-1.csv",
                               "no-such-input-file-2.csv", "--key", "ID", "--format", "json"],
                              capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(len(json.loads(proc.stdout)["errors"]), 2)

    def test_invalid_cli_numeric_tolerance(self):
        for number in ("-0.1", "nan", "1e1001", "not-a-number"):
            with self.subTest(number=number):
                proc = subprocess.run(
                    [sys.executable, str(SCRIPT), "a", "b", "--key", "ID",
                     "--numeric", "V", number],
                    capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(proc.returncode, 2)
                self.assertIn("error:", proc.stderr)


if __name__ == "__main__":
    unittest.main()
