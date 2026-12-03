#!/usr/bin/env python3
"""Unit tests for web/campaign.py: the runway, the Tonight queue, the pace line and the greeting. Pure functions,
no database and no Flask.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import datetime as dt
import pathlib
import sqlite3
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _persona import plan  # noqa: E402
PLAN = plan()
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
from web import campaign, wagelens  # noqa: E402

FRI = dt.date(2030, 11, 22)          # a Friday; its week starts Monday 18 Nov


class RunwayTest(unittest.TestCase):
    def test_runway_weeks_and_markers(self):
        rw = campaign.runway(FRI, [], [], PLAN.milestones, PLAN.pace_start)
        weeks, markers = rw["weeks"], rw["markers"]
        self.assertEqual(weeks[0]["start"], dt.date(2030, 11, 18))
        self.assertTrue(weeks[0]["current"])
        self.assertFalse(weeks[0]["past"])
        self.assertTrue(all(w["start"].weekday() == 0 for w in weeks))
        self.assertEqual(weeks[-1]["start"], dt.date(2031, 2, 24))           # the registration week
        self.assertEqual(sum(w["current"] for w in weeks), 1)
        kinds = [m["kind"] for m in markers]
        self.assertEqual(kinds, ["start", "gate", "registration", "later"])
        gate = markers[kinds.index("gate")]
        self.assertTrue(0 < gate["x"] < 100)
        self.assertEqual(gate["date"], dt.date(2031, 2, 10))
        reg = markers[kinds.index("registration")]
        self.assertEqual(markers[-1]["x"], 100)
        if markers[-1]["kind"] == "later":
            self.assertLess(reg["x"], 100)                                   # the fallback year runs on beyond
        else:
            self.assertEqual(reg["x"], 100)
        xs = [m["x"] for m in markers]
        self.assertEqual(xs, sorted(xs))
        self.assertTrue(all(0 <= x <= 100 for x in xs))

    def test_runway_keeps_past_wave_weeks(self):
        rw = campaign.runway(dt.date(2031, 1, 15), [], [], PLAN.milestones, PLAN.pace_start)
        self.assertEqual(rw["weeks"][0]["start"], dt.date(2030, 12, 9))     # weeks since the search started stay visible
        self.assertTrue(rw["weeks"][0]["past"])

    def test_runway_counts_pace(self):
        apps = [{"applied": "2030-11-19"}, {"applied": "2030-11-22"}, {"applied": "2030-11-15"}, {"applied": None}]
        inter = [
            {"date": "2030-11-18", "kind": "message", "contact_id": 1},
            {"date": "2030-11-20", "kind": "email", "contact_id": 2},
            {"date": "2030-11-22", "kind": "follow_up", "contact_id": 1},
            {"date": "2030-11-21", "kind": "interview", "contact_id": 1},       # not outreach
            {"date": "2030-11-21", "kind": "message", "contact_id": None},      # no contact
        ]
        week = campaign.runway(FRI, apps, inter, PLAN.milestones, PLAN.pace_start)["weeks"][0]
        self.assertEqual((week["apps"], week["outreach"]), (2, 3))
        pace = campaign.pace(campaign.runway(FRI, apps, inter, PLAN.milestones, PLAN.pace_start), FRI, PLAN.weekly_target, PLAN.pace_start)
        self.assertEqual((pace["apps"], pace["outreach"]), (2, 3))
        self.assertEqual(pace["targets"], PLAN.weekly_target)
        self.assertEqual(pace["starts"], PLAN.pace_start)                # before the pace start the pace has not begun
        self.assertIsNone(campaign.pace(campaign.runway(dt.date(2030, 12, 31), [], [], PLAN.milestones, PLAN.pace_start), dt.date(2030, 12, 31), PLAN.weekly_target, PLAN.pace_start)["starts"])


class TonightTest(unittest.TestCase):
    def due(self, kind, row_id, days, item):
        return {"kind": kind, "id": row_id, "date": (FRI + dt.timedelta(days=days)).isoformat(), "item": item,
                "owner": "Jordan Example"}

    def posting(self, pid, fit, wage_level=None, status="found"):
        return {"id": pid, "title": f"PM {pid}", "employer": "Acme", "location": "Boston, MA", "fit": fit,
                "wage_level": wage_level, "status": status}

    def test_tonight_order_and_limit(self):
        due_rows = [self.due("task", 2, 0, "Book attorney"), self.due("task", 3, 3, "Later this week"),
                    self.due("task", 1, -2, "Overdue thing")]
        postings = [self.posting(10, 4), self.posting(11, 3), self.posting(12, 4, "III"), self.posting(13, 4),
                    self.posting(14, 5, status="applied")]
        items = campaign.tonight(due_rows, postings, today=FRI)
        self.assertEqual(len(items), 5)
        self.assertEqual([i["kind"] for i in items], ["task", "task", "posting", "posting", "posting"])
        self.assertEqual(items[0]["title"], "Overdue thing")
        self.assertTrue(items[0]["overdue"])
        self.assertIn("2 days overdue", items[0]["detail"])
        self.assertEqual(items[1]["title"], "Book attorney")
        self.assertFalse(items[1]["overdue"])
        self.assertEqual([i["href"] for i in items[2:]], ["/postings/12", "/postings/10", "/postings/13"])
        self.assertNotIn("/postings/11", [i["href"] for i in items])        # fit 3 is left out
        self.assertEqual(items[0]["href"], "/plan#task-1")
        self.assertEqual(set(items[0]), {"kind", "id", "title", "detail", "href", "overdue"})
        # Room left over goes to the other due items, after the postings.
        more = campaign.tonight(due_rows, postings, limit=10, today=FRI)
        self.assertEqual(more[-1]["title"], "Later this week")

    def test_tonight_caps_postings_at_three(self):
        due_rows = [self.due("task", 1, -1, "Overdue thing"), self.due("task", 2, 2, "Attorney consult"),
                    self.due("task", 3, 3, "OPT/EAD check")]
        postings = [self.posting(pid, 4) for pid in range(10, 15)]
        items = campaign.tonight(due_rows, postings, today=FRI)
        self.assertEqual([i["kind"] for i in items], ["task", "posting", "posting", "posting", "task"])
        self.assertEqual(items[0]["title"], "Overdue thing")
        self.assertEqual([i["href"] for i in items[1:4]], ["/postings/10", "/postings/11", "/postings/12"])
        self.assertEqual(items[4]["title"], "Attorney consult")
        # Fewer than three postings: due items fill the gap.
        items = campaign.tonight(due_rows, postings[:1], today=FRI)
        self.assertEqual([i["kind"] for i in items], ["task", "posting", "task", "task"])

    def test_tonight_kinds_and_links(self):
        rows = [self.due("application", 5, -1, "Zeta: Chase recruiter"), self.due("contact", 6, 0, "Dana")]
        items = campaign.tonight(rows, [], today=FRI)
        self.assertEqual([i["href"] for i in items], ["/pipeline#app-5", "/people"])
        self.assertEqual(items[0]["title"], "Zeta: Chase recruiter")
        self.assertIn("1 day overdue", items[0]["detail"])
        self.assertIn("Dana", items[1]["title"])

    def test_tonight_empty(self):
        self.assertEqual(campaign.tonight([], []), [])


class GreetingTest(unittest.TestCase):
    def test_greeting_by_hour(self):
        day = dt.datetime(2026, 11, 27)
        self.assertEqual(campaign.greeting(day.replace(hour=8)), "Morning")
        self.assertEqual(campaign.greeting(day.replace(hour=13)), "Afternoon")
        self.assertEqual(campaign.greeting(day.replace(hour=20)), "Evening")
        self.assertEqual(campaign.greeting(day.replace(hour=11, minute=59)), "Morning")
        self.assertEqual(campaign.greeting(day.replace(hour=17)), "Evening")


WAGES = (
    ("42660", "Seattle-Tacoma-Bellevue, WA", 83325, 108326, 133349, 158350),
    ("47900", "Washington-Arlington-Alexandria, DC-VA-MD-WV", 80038, 104416, 128814, 153192),
    ("19100", "Dallas-Fort Worth-Arlington, TX", 64314, 84573, 104832, 125091),
)


def seed_wages(db_path):
    con = sqlite3.connect(db_path)
    with con:
        con.executemany("INSERT INTO wages (area, area_name, soc, level1, level2, level3, level4) "
                        "VALUES (?, ?, '15-2051', ?, ?, ?, ?)", WAGES)
    con.close()


class WageLineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = pathlib.Path(self.tmp.name)
        self.repo = repo.Repo(d / "t.db", sent_dir=d / "sent")
        init_repo(self.repo)
        seed_wages(self.repo.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_wage_line_alias_herndon(self):
        w = wagelens.wage_line(self.repo, "Herndon, Virginia, USA", PLAN.default_soc)
        self.assertIn("Washington-Arlington", w["area"])
        self.assertEqual((w["soc"], w["l3"], w["l4"]), ("15-2051", 128814, 153192))

    def test_wage_line_direct_city_match(self):
        w = wagelens.wage_line(self.repo, "Seattle, Washington, USA", "15-2051")
        self.assertEqual(w["l4"], 158350)

    def test_wage_line_arlington_state_disambiguation(self):
        self.assertIn("Washington-Arlington", wagelens.wage_line(self.repo, "Arlington, Virginia, USA", PLAN.default_soc)["area"])
        self.assertIn("Dallas-Fort Worth", wagelens.wage_line(self.repo, "Arlington, Texas, USA", PLAN.default_soc)["area"])

    def test_wage_line_unknown_and_remote(self):
        for loc in ("Remote", "", None, "Nowhere, Kansas, USA", "Seattle, Texas, USA"):
            self.assertIsNone(wagelens.wage_line(self.repo, loc, None), loc)

    def test_money_format(self):
        self.assertEqual(wagelens.money(158350), "$158.4K")
        self.assertEqual(wagelens.money(153192), "$153.2K")


class GateTest(unittest.TestCase):
    def test_gate_values(self):
        self.assertEqual(wagelens.gate({"notes": "SKIP (gate): US citizens only"}, "SPONSORS"), "gate_fail")
        self.assertEqual(wagelens.gate({"notes": ""}, "AVOID"), "avoid")
        self.assertEqual(wagelens.gate({"notes": None}, "SPONSORS"), "sponsors")
        self.assertEqual(wagelens.gate({"notes": "x"}, "LIKELY"), "sponsors")
        self.assertEqual(wagelens.gate({"notes": "x"}, "UNKNOWN"), "unscreened")
        self.assertEqual(wagelens.gate({}, None), "unscreened")

    def test_gate_labels_follow_the_spec(self):
        self.assertEqual(wagelens.GATE_LABELS, {"sponsors": "Sponsors", "gate_fail": "Gate fail",
                                                "unscreened": "Unscreened", "avoid": "Avoid"})


if __name__ == "__main__":
    unittest.main()
