import csv
import dataclasses
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES, persona_home  # noqa: E402

import discover  # noqa: E402
import pack  # noqa: E402
import paths  # noqa: E402

A = pack.load(FIXTURES / "persona" / "me" / "pack.yaml")
B = pack.load(FIXTURES / "persona_b" / "me" / "pack.yaml")


def row(**kw):
    r = {"CASE_STATUS": "Certified", "VISA_CLASS": "H-1B", "JOB_TITLE": "Data Analyst", "SOC_CODE": "15-2051.00",
         "EMPLOYER_NAME": "Acme Analytics Inc.", "NAICS_CODE": "541511", "NEW_EMPLOYMENT": "1",
         "CHANGE_EMPLOYER": "0", "SECONDARY_ENTITY": "No", "H_1B_DEPENDENT": "No", "WORKSITE_CITY": "Springfield",
         "WORKSITE_STATE": "IL", "PW_WAGE_LEVEL": "II", "WAGE_RATE_OF_PAY_FROM": "95000",
         "WAGE_UNIT_OF_PAY": "Year"}
    r.update(kw)
    return r


def rule(accept, floor):
    return pack.LevelRule(tuple(accept), floor)


class KeepTest(unittest.TestCase):
    def test_keep_uses_the_pack(self):
        self.assertTrue(discover.keep(row(), A))
        for kw in ({"JOB_TITLE": "Registered Nurse", "SOC_CODE": "29-1141.00"}, {"CASE_STATUS": "Denied"},
                   {"VISA_CLASS": "E-3 Australian"}, {"SECONDARY_ENTITY": "Yes"}, {"H_1B_DEPENDENT": "Yes"},
                   {"JOB_TITLE": "Data Analyst Intern"}):
            self.assertFalse(discover.keep(row(**kw), A), kw)
        nurse = row(JOB_TITLE="Registered Nurse", SOC_CODE="29-1141.00")
        self.assertTrue(discover.keep(nurse, B))
        self.assertFalse(discover.keep(row(), B))

    def test_keep_has_no_level_test(self):
        self.assertTrue(discover.keep(row(PW_WAGE_LEVEL="I"), A))

    def test_level_rule(self):
        r = A.level_rule
        self.assertTrue(discover.level_ok(row(PW_WAGE_LEVEL="II"), r))
        self.assertFalse(discover.level_ok(row(PW_WAGE_LEVEL="I"), r))
        self.assertTrue(discover.level_ok(row(PW_WAGE_LEVEL="", WAGE_RATE_OF_PAY_FROM="90000"), r))
        self.assertFalse(discover.level_ok(row(PW_WAGE_LEVEL=None, WAGE_RATE_OF_PAY_FROM="80000"), r))
        none = rule(["II"], None)
        self.assertFalse(discover.level_ok(row(PW_WAGE_LEVEL="", WAGE_RATE_OF_PAY_FROM="900000"), none))

    def test_helpers(self):
        self.assertEqual(discover.norm("Acme Analytics, Inc."), discover.norm("Acme Analytics Inc"))
        self.assertEqual(discover.annual(50, "Hour"), 104000)

    def test_rank_min_filings_and_relevant(self):
        rows = [row(JOB_TITLE="Data Analyst, Demand Forecasting")] * 3 + [row(EMPLOYER_NAME="Solo Co")]
        ranked = discover.rank(rows, A, min_filings=2)
        self.assertEqual([e["employer"] for e in ranked], ["Acme Analytics Inc."])
        self.assertEqual(ranked[0]["relevant"], 3)
        self.assertNotIn("security_relevant", ranked[0])
        self.assertEqual(len(discover.rank(rows, A)), 2)


class SignalTest(unittest.TestCase):
    def test_signal(self):
        self.assertEqual(discover.cap_exempt_signal("Some Institute", "611310"),
                         ("likely: NAICS 6113 (colleges and universities)", True))
        weak = ("possibly: name says university or college; confirm", False)
        self.assertEqual(discover.cap_exempt_signal("Example State University", "541511"), weak)
        self.assertEqual(discover.cap_exempt_signal("Springfield College, Inc.", ""), weak)
        self.assertEqual(discover.cap_exempt_signal("Acme Analytics Inc.", "541511"), ("", False))
        self.assertEqual(discover.cap_exempt_signal("Collegeville Foods", "311"), ("", False))


def three(name, level, naics="541511"):
    return [row(EMPLOYER_NAME=name, PW_WAGE_LEVEL=level, NAICS_CODE=naics)] * 3


def four(name, level, naics="541511"):
    return [row(EMPLOYER_NAME=name, PW_WAGE_LEVEL=level, NAICS_CODE=naics)] * 4


class RunTest(unittest.TestCase):
    rows = (three("Example State University", "I", "611310") + three("Acme Analytics Inc.", "I")
            + three("Beta Data LLC", "III"))

    def names(self, lst):
        return [e["employer"] for e in lst]

    def test_cap_exempt_lists(self):
        res = discover.run(self.rows, A, "cap_subject", {})
        self.assertEqual(self.names(res.cap_exempt), ["Example State University"])
        self.assertTrue(res.cap_exempt[0]["cap_exempt"].startswith("likely:"))
        self.assertEqual(self.names(res.cap_subject), ["Beta Data LLC"])
        self.assertEqual(res.cap_subject[0]["cap_exempt"], "")
        self.assertEqual(res.omitted, 0)

    def test_name_only_signal_stays_cap_subject(self):
        rows = (four("Example College of Business LLC", "II", "541611")
                + four("Example State University", "II", "611310"))
        res = discover.run(rows, A, "both", {})
        college = "Example College of Business LLC"
        self.assertEqual(sorted(self.names(res.cap_exempt)), [college, "Example State University"])
        self.assertEqual(self.names(res.cap_subject), [college])
        labels = {e["employer"]: e["cap_exempt"] for e in res.cap_exempt}
        self.assertTrue(labels[college].startswith("possibly:"))
        self.assertTrue(labels["Example State University"].startswith("likely: NAICS 6113"))
        self.assertEqual(res.cap_subject[0]["cap_exempt"], labels[college])

    def test_name_only_signal_level_rule_applies_in_subject_list(self):
        res = discover.run(four("Example College of Business LLC", "I", "541611"), A, "both", {})
        self.assertEqual(len(res.cap_exempt), 1)
        self.assertEqual(res.cap_subject, [])

    def test_route_cap_exempt_omits_cap_subject(self):
        res = discover.run(self.rows, A, "cap_exempt", {})
        self.assertEqual(res.cap_subject, [])
        self.assertEqual(res.omitted, 1)
        self.assertEqual(self.names(res.cap_exempt), ["Example State University"])

    def test_route_both(self):
        res = discover.run(self.rows, A, "both", {})
        self.assertEqual(len(res.cap_exempt), 1)
        self.assertEqual(len(res.cap_subject), 1)

    def test_tracker_overrides(self):
        res = discover.run(self.rows, A, "cap_subject", {"beta data": ("SPONSORS", "likely")})
        self.assertEqual(sorted(self.names(res.cap_exempt)), ["Beta Data LLC", "Example State University"])
        beta = next(e for e in res.cap_exempt if e["employer"] == "Beta Data LLC")
        self.assertEqual(beta["cap_exempt"], "tracker: likely")
        self.assertEqual(beta["in_tracker"], "SPONSORS")
        res = discover.run(self.rows, A, "cap_subject", {"example state university": ("SPONSORS", "no")})
        self.assertEqual(self.names(res.cap_exempt), [])
        self.assertEqual(self.names(res.cap_subject), ["Beta Data LLC"])

    def test_tracker_yes_is_labelled_tracker(self):
        res = discover.run(self.rows, A, "cap_subject", {"acme analytics": ("", "yes")})
        acme = next(e for e in res.cap_exempt if e["employer"] == "Acme Analytics Inc.")
        self.assertEqual(acme["cap_exempt"], "tracker: yes")

    def test_prefix_tracker_row_never_labels(self):
        rows = three("Columbia Sportswear Company", "III")
        res = discover.run(rows, A, "cap_subject", {"columbia": ("SPONSORS", "yes")})
        self.assertEqual(res.cap_exempt, [])
        self.assertEqual(res.cap_subject[0]["cap_exempt"], "")
        self.assertEqual(res.cap_subject[0]["in_tracker"], "SPONSORS")

    def test_prefix_tracker_no_does_not_override(self):
        res = discover.run(three("Example State University Press", "I", "611310"), A, "cap_subject",
                           {"example state university": ("X", "no")})
        self.assertEqual(self.names(res.cap_exempt), ["Example State University Press"])

    def test_longest_tracker_match_regardless_of_order(self):
        rows = three("Acme Analytics Inc.", "III")
        a, b = ("ACME_V", ""), ("ANALYTICS_V", "")
        for tracked in ({"acme": a, "acme analytics": b}, {"acme analytics": b, "acme": a}):
            res = discover.run(rows, A, "cap_subject", tracked)
            self.assertEqual(res.cap_subject[0]["in_tracker"], "ANALYTICS_V")

    def test_no_label_is_yes(self):
        res = discover.run(self.rows, A, "both", {})
        for e in res.cap_exempt + res.cap_subject:
            self.assertFalse(e["cap_exempt"].startswith("yes"))

    def test_min_filings(self):
        res = discover.run(self.rows[:2] + three("Beta Data LLC", "III"), A, "both", {}, min_filings=3)
        self.assertEqual(self.names(res.cap_exempt), [])


class CacheTest(unittest.TestCase):
    def test_cache_follows_the_pack(self):
        d = Path("x")
        other = dataclasses.replace(A, titles_include=("data analyst", "bi analyst"))
        self.assertNotEqual(discover.cache_path(d, A).name, discover.cache_path(d, other).name)
        self.assertEqual(discover.cache_path(d, A), discover.cache_path(d, A))
        self.assertRegex(discover.cache_path(d, A).name, r"^lca_rows-[0-9a-f]{12}\.csv$")
        self.assertNotIn("pm_rows", discover.cache_path(d, A).name)


class MainTest(unittest.TestCase):
    def setUp(self):
        self.home = persona_home()
        self.addCleanup(shutil.rmtree, self.home.parent, True)
        p = mock.patch.dict(os.environ, {"KIT_HOME": str(self.home)})
        p.start()
        self.addCleanup(p.stop)
        self.lca = paths.data() / "lca"

    def test_main_help_reads_nothing(self):
        (self.home / "pack.yaml").unlink()
        (self.home / "settings.yaml").unlink()
        text = discover.main(["--help"])
        self.assertIn("--min", text)
        self.assertIn("--states", text)
        self.assertFalse(self.lca.exists())
        self.assertFalse(paths.out().exists())

    def make_xlsx(self):
        import openpyxl
        self.lca.mkdir(parents=True)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(discover.COLS)
        for r in (three("Example State University", "I", "611310") + three("Beta Data LLC", "III")
                  + three("Beta Data LLC", "III")[:1] + [row(EMPLOYER_NAME="Far Away Inc", WORKSITE_STATE="TX")] * 3):
            ws.append([r[c] for c in discover.COLS])
        wb.save(self.lca / "LCA_test.xlsx")

    def test_main_writes_outputs(self):
        self.make_xlsx()
        msg = discover.main([])
        self.assertIn("employers", msg)
        csv_path, md_path = paths.out() / "sponsor-discovery.csv", paths.out() / "sponsor-discovery.md"
        with csv_path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual({r["employer"]: r["list"] for r in rows},
                         {"Example State University": "cap_exempt", "Beta Data LLC": "cap_subject",
                          "Far Away Inc": "cap_subject"})
        md = md_path.read_text(encoding="utf-8")
        self.assertTrue(md.startswith("# Sponsor discovery: Data analyst"))
        self.assertIn("LCA_test.xlsx", md)
        self.assertIn("15-2051", md)
        self.assertIn("## Cap-exempt employers (signals only; confirm with the employer)", md)
        self.assertIn("cap-exempt (signals only; confirm with the employer)", msg)
        self.assertNotIn("(likely", md + msg)
        self.assertIn("## Cap-subject employers (lottery)", md)
        self.assertIn("| # | Employer | Filings | New hires | L4 | Relevant | Median wage | Top sites | In tracker | "
                      "Cap-exempt | Sample titles |", md)
        self.assertTrue(any(paths.data().joinpath("lca").glob("lca_rows-*.csv")))
        self.assertFalse((self.lca / "pm_rows.csv").exists())

    def test_missing_lca_folder_exits_with_message(self):
        with self.assertRaises(SystemExit) as cm:
            discover.main([])
        msg = str(cm.exception)
        self.assertIn("me/data/lca", msg)
        self.assertIn("by hand", msg)
        self.assertIn("does not exist", msg)

    def test_empty_lca_folder_exits_and_writes_no_cache(self):
        self.lca.mkdir(parents=True)
        with self.assertRaises(SystemExit) as cm:
            discover.main([])
        self.assertIn("me/data/lca", str(cm.exception))
        self.assertEqual(list(self.lca.glob("lca_rows-*.csv")), [])
        self.assertFalse(paths.out().exists())

    def test_cache_hit_reuses_rows_and_says_so(self):
        self.make_xlsx()
        discover.main([])
        with mock.patch.object(discover, "read_xlsx", side_effect=AssertionError("xlsx read")):
            discover.main([])
        md = (paths.out() / "sponsor-discovery.md").read_text(encoding="utf-8")
        self.assertIn("came from the cache lca_rows-", md)
        self.assertNotIn("LCA files read", md)

    def test_first_read_lists_files(self):
        self.make_xlsx()
        discover.main([])
        md = (paths.out() / "sponsor-discovery.md").read_text(encoding="utf-8")
        self.assertIn("LCA files read: LCA_test.xlsx.", md)

    def test_adding_or_changing_an_xlsx_changes_the_cache_path(self):
        self.make_xlsx()
        before = discover.cache_path(self.lca, A)
        (self.lca / "LCA_more.xlsx").write_bytes(b"x")
        added = discover.cache_path(self.lca, A)
        self.assertNotEqual(before, added)
        (self.lca / "LCA_more.xlsx").write_bytes(b"xyz")
        self.assertNotEqual(added, discover.cache_path(self.lca, A))

    def test_main_states_filter(self):
        self.make_xlsx()
        discover.main(["--states", "tx"])
        with (paths.out() / "sponsor-discovery.csv").open(newline="", encoding="utf-8") as f:
            self.assertEqual([r["employer"] for r in csv.DictReader(f)], ["Far Away Inc"])

    def test_main_cap_exempt_route_omits(self):
        self.make_xlsx()
        s = (self.home / "settings.yaml").read_text(encoding="utf-8")
        import re
        (self.home / "settings.yaml").write_text(re.sub(r"(?m)^route:.*$", "route: cap_exempt", s), encoding="utf-8")
        discover.main([])
        md = (paths.out() / "sponsor-discovery.md").read_text(encoding="utf-8")
        self.assertIn("cap-subject employers omitted: your route is cap-exempt.", md)
        self.assertNotIn("## Cap-subject employers (lottery)", md)

    def test_missing_pack_exits_with_message(self):
        (self.home / "pack.yaml").unlink()
        with self.assertRaises(SystemExit) as cm:
            discover.main([])
        self.assertIn("pack.yaml", str(cm.exception))


class PackPatternTest(unittest.TestCase):
    def test_patterns_compiled_once(self):
        with mock.patch.object(pack, "terms_pattern", wraps=pack.terms_pattern) as tp:
            p = pack.load(FIXTURES / "persona" / "me" / "pack.yaml")
            n = tp.call_count
            for _ in range(50):
                p.title_ok("Data Analyst")
                p.relevance("Data Analyst, demand forecasting")
            self.assertEqual(tp.call_count, n)


if __name__ == "__main__":
    unittest.main()
