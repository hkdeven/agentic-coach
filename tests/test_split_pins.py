"""Tests for split pins: a session_projects pin that carries weights,
{"DMS": 1, "A360": 2}, divides every amount of that session across its projects,
lists the session once as "DMS 33%, A360 67%", and leaves plain-string pins alone.
Everything runs in temp folders on synthetic transcripts."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "coach"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_site as B  # noqa: E402
import common as C  # noqa: E402
import compare as CMP  # noqa: E402
import extract as E  # noqa: E402
import ledger as L  # noqa: E402
import live as LV  # noqa: E402
import pricing as P  # noqa: E402
import projects as PR  # noqa: E402
from test_filing import MODEL, TODAY, Home, asst, user  # noqa: E402

SID = "b097bcb2-1111-2222-3333-444455556666"
PIN = {"b097bcb2": {"DMS": 1, "A360": 2}}


class Shares(unittest.TestCase):
    def test_a_weighted_pin_is_listed_once_with_its_percents(self):
        self.assertEqual(PR.session_override(PIN, SID), "DMS 33%, A360 67%")
        self.assertEqual(PR.decide("/work/x", "t", [], session_id=SID, session_projects=PIN),
                         ("DMS 33%, A360 67%", PR.SPLIT))
        split = PR.pin_split(PIN, SID)
        self.assertEqual([n for n, _s in split], ["DMS", "A360"])
        self.assertAlmostEqual(sum(s for _n, s in split), 1.0)
        self.assertAlmostEqual(split[1][1], 2 / 3.0)

    def test_percents_always_add_up_to_100(self):
        for weights in ([1, 1, 1], [1, 2], [1, 1, 1, 1, 1, 1, 1], [3, 3, 1]):
            whole = float(sum(weights))
            self.assertEqual(sum(PR.percents([w / whole for w in weights])), 100, weights)

    def test_plain_string_pins_work_as_before(self):
        pins = {"b097bcb2": "Shop website"}
        self.assertEqual(PR.decide("/work/x", "t", [], session_id=SID, session_projects=pins),
                         ("Shop website", PR.PINNED))
        self.assertIsNone(PR.pin_split(pins, SID))

    def test_a_one_project_map_is_a_plain_pin(self):
        pins = {"b097bcb2": {"DMS": 5}}
        self.assertEqual(PR.decide("", "t", [], session_id=SID, session_projects=pins), ("DMS", PR.PINNED))
        self.assertIsNone(PR.pin_split(pins, SID))

    def test_an_unusable_map_is_no_pin(self):
        for bad in ({}, {"DMS": 0}, {"DMS": -1, "A360": 2}, {"DMS": "1", "A360": 2},
                    {"DMS": True, "A360": 2}, {"": 1, "A360": 2}):
            pins = {"b097bcb2": bad}
            self.assertIsNone(PR.session_override(pins, SID), bad)
            self.assertEqual(PR.decide("/work/A360", "t", [], session_id=SID, session_projects=pins)[1],
                             PR.BY_FOLDER, bad)

    def test_the_longest_key_wins_across_both_forms(self):
        pins = {"b097bcb2": "Shop website", "b097bcb2-1111": {"DMS": 1, "A360": 1}}
        self.assertEqual(PR.session_override(pins, SID), "DMS 50%, A360 50%")

    def test_divided_counts_add_up_exactly(self):
        for n in (0, 1, 2, 7, 1001, 999999):
            for parts in ([1 / 3.0, 2 / 3.0], [0.5, 0.5], [0.2, 0.3, 0.5]):
                got = PR.divide(n, parts)
                self.assertEqual(sum(got), n)
        pieces = PR.split_models({MODEL: [10, 1001, 7, 0, 3]}, [1 / 3.0, 2 / 3.0])
        self.assertEqual([a + b for a, b in zip(pieces[0][MODEL], pieces[1][MODEL])], [10, 1001, 7, 0, 3])

    def test_long_names_keep_every_percent_in_the_label(self):
        pins = {"b097bcb2": {"Allied Steel Buildings DMS": 1, "Allied Steel Buildings A360": 2}}
        name, why = PR.decide("", "t", [], session_id=SID, session_projects=pins)
        self.assertEqual(why, PR.SPLIT)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.endswith(" 67%"), name)
        self.assertIn(" 33%, ", name)
        self.assertIn(name, PR.rule_names([], pins))
        pins = {"b097bcb2": {"A" * 70: 1, "B": 1}}
        name = PR.decide("", "t", [], session_id=SID, session_projects=pins)[0]
        self.assertTrue(name.endswith(", B 50%"), name)

    def test_names_that_are_one_once_trimmed_are_one_project(self):
        pins = {"b097bcb2": {"X" * 61 + "a": 1, "X" * 61 + "b": 1, "Y": 2}}
        self.assertEqual([(n, round(s, 3)) for n, s in PR.pin_split(pins, SID)],
                         [("X" * 60, 0.5), ("Y", 0.5)])

    def test_the_settings_can_give_the_label_and_each_project(self):
        names = PR.rule_names([], PIN)
        self.assertTrue({"DMS", "A360", "DMS 33%, A360 67%"} <= names)

    def test_shares_falls_back_to_the_one_project(self):
        self.assertEqual(PR.shares("X", None), [("X", 1.0)])
        self.assertEqual(PR.shares("X", [["A", 0.5], ["B", 0.2]]), [("X", 1.0)])     # not adding to 1
        self.assertEqual(PR.shares("X", [["A", 0.5], "junk"]), [("X", 1.0)])


class Config(Home):
    def test_load_config_keeps_good_split_pins_and_drops_bad_ones(self):
        self.config(session_projects={
            "aaaaaaaa": {" DMS ": 1, "A360": 2.5},
            "bbbbbbbb": {"DMS": 0, "A360": 1},
            "cccccccc": {},
            "dddddddd": {"Solo": 3},
            "eeeeeeee": "Shop website",
            "ffffffff": {"DMS": "2"},
            "short": {"DMS": 1, "A360": 1}})
        pins = C.load_config()["session_projects"]
        self.assertEqual(pins, {"aaaaaaaa": {"DMS": 1, "A360": 2.5}, "dddddddd": "Solo",
                                "eeeeeeee": "Shop website"})
        self.assertFalse(C.load_config()["damaged"])


def _row(models, project="A360", split=None):
    out = {"project": project, "scheduled": False, "models": models}
    if split:
        out["split"] = split
    return out


class Ledger(Home):
    def test_totals_divide_a_split_session_and_still_add_up(self):
        split = [["DMS", 1 / 3.0], ["A360", 2 / 3.0]]
        led = {"days": {TODAY: {"total": 0, "sessions": {
            SID: _row({MODEL: [[100, 9001, 50, 7, 0], [11, 333, 0, 0, 0]]}, "DMS 33%, A360 67%", split),
            "other-1": _row({MODEL: [[10, 1000, 0, 0, 0], [0] * 5]}, "ACV")}}}}
        t = L.totals(led, TODAY, TODAY)
        by = dict((r["name"], r) for r in t["by_project"])
        self.assertEqual(sorted(by), ["A360", "ACV", "DMS"])
        self.assertNotIn("DMS 33%, A360 67%", by)
        self.assertAlmostEqual(sum(r["usd"] for r in t["by_project"]), t["usd"], places=9)
        self.assertEqual(sum(r["tokens"] for r in t["by_project"]), t["tokens"])
        whole = sum(sum(x) for pair in led["days"][TODAY]["sessions"][SID]["models"].values() for x in pair)
        self.assertEqual(by["DMS"]["tokens"] + by["A360"]["tokens"], whole)
        self.assertAlmostEqual(by["A360"]["usd"] / (by["DMS"]["usd"] + by["A360"]["usd"]), 2 / 3.0, places=3)
        self.assertEqual(by["DMS"]["sessions"], 1)

    def test_a_split_row_survives_a_save_and_a_load(self):
        led = L._clean({"days": {TODAY: {"sessions": {
            SID: _row({MODEL: [[1, 9, 0, 0, 0], [0] * 5]}, "DMS 33%, A360 67%",
                      [["DMS", 1 / 3.0], ["A360", 2 / 3.0]]),
            "bad-0001": _row({MODEL: [[1, 9, 0, 0, 0], [0] * 5]}, "X", [["A", 2], ["B", 2]])}}}})
        self.assertEqual([n for n, _s in led["days"][TODAY]["sessions"][SID]["split"]], ["DMS", "A360"])
        self.assertNotIn("split", led["days"][TODAY]["sessions"]["bad-0001"])

    def test_update_files_a_pinned_split_and_refiles_when_the_pin_changes(self):
        self.transcript(SID, [user("work on both"), asst("Done.", mid="m1", out=9000)])
        self.transcript("aaaaaaaa-0001", [user("acv thing", cwd="/work/allied-cost-value"),
                                          asst("Done.", mid="m2", out=3000, cwd="/work/allied-cost-value")],
                        pdir="-work-allied-cost-value")
        self.config(projects=[{"name": "ACV", "match": ["allied-cost-value"]}], session_projects=PIN)
        led, _r = L.update(TODAY, TODAY, self.projects)
        row = led["days"][TODAY]["sessions"][SID]
        self.assertEqual((row["project"], row["why"]), ("DMS 33%, A360 67%", PR.SPLIT))
        t = L.totals(led, TODAY, TODAY)
        self.assertEqual(sorted(r["name"] for r in t["by_project"]), ["A360", "ACV", "DMS"])
        self.assertAlmostEqual(sum(r["usd"] for r in t["by_project"]), t["usd"], places=9)
        self.config(projects=[{"name": "ACV", "match": ["allied-cost-value"]}],
                    session_projects={"b097bcb2": "DMS"})
        led, result = L.update(TODAY, TODAY, self.projects)
        row = led["days"][TODAY]["sessions"][SID]
        self.assertEqual((row["project"], row["why"]), ("DMS", PR.PINNED))
        self.assertNotIn("split", row)
        self.assertEqual(sorted(r["name"] for r in L.totals(led, TODAY, TODAY)["by_project"]), ["ACV", "DMS"])

    def test_a_split_pin_and_a_new_repository_share_one_scan(self):
        repo = os.path.join(os.path.realpath(self.tmp), "Code", "shop-site")
        os.makedirs(os.path.join(repo, ".git"))
        PR._cache.clear()
        try:
            self.transcript(SID, [user("work on both"), asst("Done.", mid="m1", out=9000)])
            self.transcript("cccccccc-0001", [user("tidy the shop", cwd=repo),
                                              asst("Done.", mid="m2", out=3000, cwd=repo)],
                            pdir="-Code-shop-site")
            self.config(projects=[{"name": "A360", "match": ["a360"]}],
                        catch_all_project="A360", session_projects=PIN)
            led, _r = L.update(TODAY, TODAY, self.projects)
            rows = led["days"][TODAY]["sessions"]
            self.assertEqual((rows[SID]["project"], rows[SID]["why"]), ("DMS 33%, A360 67%", PR.SPLIT))
            new = rows["cccccccc-0001"]
            self.assertEqual((new["project"], new["why"]), ("Shop Site", PR.NEW_BY_FOLDER))
            self.assertNotIn("split", new)
            t = L.totals(led, TODAY, TODAY)
            self.assertEqual(sorted(r["name"] for r in t["by_project"]), ["A360", "DMS", "Shop Site"])
            self.assertAlmostEqual(sum(r["usd"] for r in t["by_project"]), t["usd"], places=9)
        finally:
            PR._cache.clear()


class Feed(Home):
    def test_the_feed_divides_projects_and_lists_the_session_once(self):
        self.transcript(SID, [user("work on both"), asst("Done.", mid="m1", out=9000)])
        self.transcript("aaaaaaaa-0001", [user("fix the search bar"), asst("Done.", mid="m2", out=3000)])
        self.config(catch_all_project="A360", session_projects=PIN)
        rows = []
        feed = LV.snapshot(now=__import__("test_filing").NOW, projects_dir=self.projects, sessions=rows)
        projects = dict((r["name"], r) for r in feed["periods"]["today"]["projects"])
        self.assertEqual(sorted(projects), ["A360", "DMS"])
        self.assertEqual(projects["A360"]["sessions"], 2)
        self.assertEqual(projects["DMS"]["sessions"], 1)
        mine = [r for r in rows if r["id"].startswith("b097bcb2")]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["project"], "DMS 33%, A360 67%")
        self.assertEqual(mine[0]["reason"], PR.SPLIT)
        self.assertEqual([n for n, _s in mine[0]["split"]], ["DMS", "A360"])
        whole = sum(r["usd"] for r in rows)
        self.assertAlmostEqual(sum(r["usd"] for r in projects.values()), whole, places=1)

    def test_ledger_days_in_the_feed_carry_the_split(self):
        tot = LV.Totals()
        split = [["DMS", 0.25], ["A360", 0.75]]
        led = {"days": {"2026-09-01": {"total": 10, "sessions": {
            SID: _row({MODEL: [[0, 1000, 0, 0, 0], [0] * 5]}, "DMS 25%, A360 75%", split)}}}}
        LV.use_ledger(tot, led, TODAY, {}, set(["DMS", "A360", "DMS 25%, A360 75%"]), "Other")
        prices = P.load_prices()
        rows = dict((r["name"], r) for r in LV.project_rows(tot, ["2026-09-01"], prices))
        self.assertEqual(sorted(rows), ["A360", "DMS"])
        self.assertAlmostEqual(rows["DMS"]["share"], 0.25, places=2)
        # the feed's own filing wins over the ledger's, split included
        tot = LV.Totals()
        LV.use_ledger(tot, led, TODAY, {SID: ("DMS", PR.PINNED, "", None)}, set(), "Other")
        self.assertEqual([r["name"] for r in LV.project_rows(tot, ["2026-09-01"], prices)], ["DMS"])


class Digest(unittest.TestCase):
    def test_project_totals_divide_a_split_session(self):
        class Acc(object):
            pass
        a = Acc()
        a.project, a.kind, a.split = "DMS 33%, A360 67%", "interactive", [["DMS", 1 / 3.0], ["A360", 2 / 3.0]]
        a.by_model, a.sub = {MODEL: [30, 3000, 0, 0, 0]}, {"models_tokens": {MODEL: [0, 300, 0, 0, 0]}}
        b = Acc()
        b.project, b.kind, b.split = "ACV", "interactive", None
        b.by_model, b.sub = {MODEL: [1, 100, 0, 0, 0]}, None
        rows = dict((r["name"], r) for r in E.project_totals([(a, ""), (b, "")]))
        self.assertEqual(sorted(rows), ["A360", "ACV", "DMS"])
        self.assertEqual(rows["DMS"]["tokens"]["out"] + rows["A360"]["tokens"]["out"], 3300)
        whole = E.cost_totals([(a, ""), (b, "")])["usd"]
        self.assertAlmostEqual(sum(r["usd"] for r in rows.values()), whole, places=1)


class Page(unittest.TestCase):
    def test_session_view_passes_the_split_on(self):
        rows = [{"id": SID, "title": "Both", "project": "DMS 33%, A360 67%", "reason": PR.SPLIT,
                 "days": {TODAY: 3.0}, "split": [["DMS", 1 / 3.0], ["A360", 2 / 3.0]]},
                {"id": "aaaaaaaa-1", "title": "One", "project": "A360", "reason": PR.PINNED,
                 "days": {TODAY: 1.0}, "split": [["A", 0.9]]}]
        view = B.session_view(rows, TODAY)
        by = dict((r["id"], r) for r in view["rows"])
        self.assertEqual([n for n, _s in by["b097bcb2"]["split"]], ["DMS", "A360"])
        self.assertNotIn("split", by["aaaaaaaa"])


class Compare(unittest.TestCase):
    def test_project_amounts_are_divided(self):
        digest = {"sessions": [
            {"id": "b097bcb2", "kind": "interactive", "project_name": "DMS 25%, A360 75%",
             "project_split": [["DMS", 0.25], ["A360", 0.75]], "turns": 8, "active_min": 40,
             "tokens": {"in": 100, "out": 300}},
            {"id": "aaaaaaaa", "kind": "interactive", "project_name": "A360", "turns": 2,
             "active_min": 10, "tokens": {"in": 0, "out": 100}}]}
        m = CMP.period_metrics(digest)
        self.assertEqual(sorted(m["projects"]), ["A360", "DMS"])
        self.assertEqual(m["projects"]["DMS"]["turns"], 2)
        self.assertIsInstance(m["projects"]["DMS"]["turns"], int)
        self.assertAlmostEqual(m["projects"]["A360"]["turns"], 8)
        self.assertAlmostEqual(m["projects"]["DMS"]["active_min"], 10)
        self.assertAlmostEqual(m["projects"]["DMS"]["tokens_total"] + m["projects"]["A360"]["tokens_total"],
                               m["counts"]["tokens_total"])
        self.assertEqual(m["projects"]["A360"]["sessions"], 2)
        self.assertEqual(m["counts"]["tokens_total"], 500)


if __name__ == "__main__":
    unittest.main()
