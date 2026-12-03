"""Tests for filing sessions under projects by what they discussed: coach/filing.py, the
order of precedence and the catch-all in coach/projects.py, and what the live feed, the
ledger and the page make of them. Transcripts are synthetic and everything runs in temp
folders: no real transcript or setting is touched."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "coach"))

import build_site as B  # noqa: E402
import common as C  # noqa: E402
import filing as F  # noqa: E402
import ledger as L  # noqa: E402
import live as LV  # noqa: E402
import projects as PR  # noqa: E402

MODEL = "claude-fable-5-2"
TODAY = "2026-11-23"
NOW = time.mktime((2026, 11, 23, 12, 30, 0, 0, 0, -1))

# Deven's order: the manufacturing tool, then the DMS, then the weight tracker, then the
# documentation hub, then rules that look at the folder and title only, then the catch-all.
RULES = [
    {"name": "Manufacturing tool", "match": ["manufacturing-tool"],
     "content": ["manufacturing-tool", "manufacturing tool", "mfg-", "mt-dms"]},
    {"name": "DMS", "match": ["iq-allied-dms"], "content": ["iq-allied-dms", "dms", "incquet"]},
    {"name": "Weight Tracker", "match": ["weight tracker", "weight-tracker"],
     "content": ["weight tracker", "weight-tracker"]},
    {"name": "Documentation Hub", "match": ["a360-docs-"], "content": ["documentation hub", "docs page"]},
    {"name": "ACV", "match": ["acv", "allied-cost-value"]},
    {"name": "Other one-offs", "match": ["mars steel"]},
]
TERMS = F.content_terms(RULES)


def at(day, hh, mm=0):
    return time.mktime((int(day[0:4]), int(day[5:7]), int(day[8:10]), hh, mm, 0, 0, 0, -1))


def utc(ep):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ep)) + ".000Z"


def user(text, ep=None, cwd="/work/A360", **extra):
    d = {"type": "user", "isSidechain": False, "cwd": cwd, "origin": {"kind": "human"},
         "message": {"role": "user", "content": text}, "timestamp": utc(ep or at(TODAY, 9))}
    d.update(extra)
    return d


def asst(text=None, tools=(), ep=None, mid="msg_1", cwd="/work/A360", out=1000):
    content = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "id": "tu_%d" % i, "name": t[0], "input": t[1]}
                for i, t in enumerate(tools)]
    return {"type": "assistant", "isSidechain": False, "cwd": cwd, "timestamp": utc(ep or at(TODAY, 9, 1)),
            "message": {"id": mid, "model": MODEL, "role": "assistant", "content": content,
                        "usage": {"input_tokens": 10, "output_tokens": out,
                                  "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}}


def hits(*records):
    return F.scan_records(records, TERMS)


def file_it(*records, **kw):
    """(project, reason) for a session made of these records, in the A360 folder."""
    return PR.decide(kw.get("folder", "/work/A360"), kw.get("title", "Home page"), RULES,
                     session_id=kw.get("sid", "11111111-aaaa"), session_projects=kw.get("pins"),
                     content=hits(*records), catch_all="A360")


class WhatCounts(unittest.TestCase):
    def test_the_four_places_a_word_counts(self):
        got = hits(user("is the DMS upload done?"),
                   asst("The DMS upload is done."),
                   asst(tools=[("Agent", {"prompt": "Fix the upload in IQ-Allied-DMS.", "description": "DMS fix"})]),
                   asst(tools=[("Read", {"file_path": "/work/IQ-Allied-DMS/src/a.vue"}),
                               ("Bash", {"command": "cd /work/IQ-Allied-DMS && git status"})]))
        self.assertEqual(got["dms"], [1, 1, 2, 2])
        self.assertEqual(got["iq-allied-dms"], [0, 0, 1, 2])

    def test_whole_words_only_and_any_case(self):
        got = hits(user("the roadmaps and admsx are fine"), user("Open the Dms now, then IQ-ALLIED-DMS"))
        self.assertEqual(got.get("dms"), [2, 0, 0, 0])
        self.assertEqual(hits(user("see mfg-feed and mt-dmsc-11"))["mfg-"], [1, 0, 0, 0])

    def test_a_folder_the_session_worked_in_counts_once(self):
        got = hits(user("go", cwd="/x/manufacturing-tool"), asst("ok", cwd="/x/manufacturing-tool"),
                   asst("ok", cwd="/x/manufacturing-tool"))
        self.assertEqual(got["manufacturing-tool"], [0, 0, 0, 1])


class BoilerplateGuard(unittest.TestCase):
    """Every A360 session carries injected text that names the DMS, the manufacturing tool and
    the weight tracker. None of it may file a session."""

    REMINDER = ("<system-reminder>\nContents of CLAUDE.md: Never push, deploy or touch the DMS code. "
                "Coach DMS filing: DMS work for the manufacturing tool goes under Manufacturing tool. "
                "ACV zones: weight tracker.\n</system-reminder>")

    def test_system_reminders_are_ignored(self):
        self.assertEqual(hits(user(self.REMINDER + "\nfix the home page search bar")), {})
        self.assertEqual(hits(user(self.REMINDER)), {})

    def test_injected_and_wrapped_records_are_ignored(self):
        self.assertEqual(hits(
            user("Skill text: the DMS and the manufacturing tool", isMeta=True),
            user("This session is being continued from a previous one. The DMS was discussed.",
                 isCompactSummary=True),
            user("<scheduled-task name=\"x\">check the DMS</scheduled-task>", origin={"kind": "task"}),
            user("<command-name>/dms</command-name>"),
            user("<task-notification>agent finished the DMS work</task-notification>", origin=None),
            user("typed in a subagent about the DMS", isSidechain=True)), {})

    def test_tool_results_and_thinking_are_ignored(self):
        result = {"type": "user", "isSidechain": False, "cwd": "/work/A360",
                  "message": {"role": "user", "content": [
                      {"type": "tool_result", "tool_use_id": "tu_0",
                       "content": "# CLAUDE.md\nNever touch the DMS. manufacturing tool. weight tracker."}]}}
        think = asst("ok")
        think["message"]["content"].insert(0, {"type": "thinking", "thinking": "the DMS rule applies"})
        self.assertEqual(hits(result, think), {})

    def test_a_prohibition_claude_repeats_is_not_the_topic(self):
        brief = ("Fix the search bar. Do not push, do not open a pull request, do not deploy, "
                 "do not touch the DMS. Never touch DMS code; no DMS code in the diff.")
        self.assertEqual(hits(asst("Done. I did not touch the DMS.",
                                   tools=[("Agent", {"prompt": brief})])), {})
        # the same words typed by the person are theirs, and a plain sentence still counts
        self.assertEqual(hits(user("i don't see the dms connection in the list"))["dms"], [1, 0, 0, 0])
        self.assertEqual(hits(asst("Nothing pushed. The DMS upload endpoint returns 500."))["dms"], [0, 1, 0, 0])

    def test_a_session_with_only_boilerplate_is_the_catch_all(self):
        name, why = file_it(user(self.REMINDER + "\nfix the home page"),
                            asst("Fixed.", tools=[("Agent", {"prompt": "Fix it. Never touch DMS code."})]))
        self.assertEqual((name, why), ("A360", PR.CATCH_ALL))

    def test_a_few_words_from_claude_alone_do_not_file_a_session(self):
        # a to-do list that names the DMS credential twice is not DMS work
        name, _why = file_it(user("what is left?"), asst("Blocked: the DMS credential. Also the DMS key."))
        self.assertEqual(name, "A360")
        many = [asst("The DMS connector step %d is done." % i) for i in range(PR.CONTENT_MIN)]
        self.assertEqual(file_it(user("carry on"), *many)[0], "DMS")

    def test_claude_side_mentions_need_density_in_a_long_session(self):
        counts = {"dms": [0, 12, 0, 0]}
        short = dict(counts, **{PR.LINES_KEY: 400})
        long_ = dict(counts, **{PR.LINES_KEY: 5000})
        self.assertEqual(PR.decide("/x/A360", "t", RULES, content=short, catch_all="A360")[0], "DMS")
        self.assertEqual(PR.decide("/x/A360", "t", RULES, content=long_, catch_all="A360")[0], "A360")
        typed = dict({"dms": [1, 0, 0, 0]}, **{PR.LINES_KEY: 50000})
        self.assertEqual(PR.decide("/x/A360", "t", RULES, content=typed, catch_all="A360")[0], "DMS")


class Precedence(unittest.TestCase):
    def test_manufacturing_tool_wins_even_when_the_dms_was_discussed_too(self):
        name, why = file_it(user("the manufacturing tool needs its DMS connector fixed"),
                            asst("Looking at the DMS connector in the DMS repo for the DMS team."))
        self.assertEqual(name, "Manufacturing tool")
        self.assertIn('mentions "manufacturing tool" in a prompt', why)

    def test_dms_work_in_an_a360_folder_session_is_dms(self):
        name, why = file_it(user("check how IQ-Allied-DMS stores the folder JSON"))
        self.assertEqual(name, "DMS")
        self.assertEqual(why, 'mentions "IQ-Allied-DMS" in a prompt, 2 mentions in all'.replace(
            "IQ-Allied-DMS", "iq-allied-dms"))

    def test_weight_tracker_is_never_acv(self):
        name, why = file_it(user("move the weight tracker tab"), title="ACV re-write",
                            folder="/work/allied-cost-value-wt-tab")
        self.assertEqual(name, "Weight Tracker")
        self.assertIn("weight tracker", why)
        # with no weight tracker in it, the same folder and title are ACV
        self.assertEqual(file_it(user("fix the budget rows"), title="ACV re-write",
                                 folder="/work/allied-cost-value-wt-tab")[0], "ACV")

    def test_documentation_hub_then_the_folder_and_title_rules(self):
        self.assertEqual(file_it(user("build the docs page tabs"))[0], "Documentation Hub")
        self.assertEqual(file_it(user("go"), folder="/work/A360-docs-gate")[0], "Documentation Hub")
        self.assertEqual(file_it(user("go"), title="Mars steel building demo")[0], "Other one-offs")
        name, why = file_it(user("go"), title="ACV performance")
        self.assertEqual((name, why), ("ACV", 'title contains "acv"'))

    def test_the_order_of_the_list_is_the_precedence(self):
        both = hits(user("the manufacturing tool and the dms"))
        self.assertEqual(PR.decide("/x/A360", "t", RULES, content=both)[0], "Manufacturing tool")
        self.assertEqual(PR.decide("/x/A360", "t", list(reversed(RULES)), content=both)[0], "DMS")

    def test_a_passing_mention_does_not_take_a_session_from_its_topic(self):
        # one typed word about the manufacturing tool in a session that is all DMS
        recs = [user("is this like the manufacturing tool?")] + [
            user("now the dms upload, the dms folders and the dms search %d" % i) for i in range(4)]
        name, why = file_it(*recs)
        self.assertEqual(name, "DMS")
        self.assertIn("only in passing: Manufacturing tool 1", why)
        # at a fifth of the top topic's mentions or more, the higher rule takes it
        recs = [user("the manufacturing tool, the manufacturing tool sync")] + [user("the dms %d" % i) for i in range(5)]
        self.assertEqual(file_it(*recs)[0], "Manufacturing tool")

    def test_a_rule_marked_any_mention_is_never_passing(self):
        # Deven, 3 Dec 2026: any mention of the manufacturing tool takes a DMS session
        rules = [dict(r, any_mention=True) if r["name"] == "Manufacturing tool" else r for r in RULES]
        content = {"manufacturing tool": [1, 0, 0, 0], "dms": [40, 60, 0, 0], PR.LINES_KEY: 900}
        self.assertEqual(PR.decide("/x/A360", "t", RULES, content=content, catch_all="A360")[0], "DMS")
        name, why = PR.decide("/x/A360", "t", rules, content=content, catch_all="A360")
        self.assertEqual(name, "Manufacturing tool")
        self.assertNotIn("only in passing", why)

    def test_only_a_discussed_rule_can_make_another_passing(self):
        # the manufacturing tool typed once; the DMS named 100 times by Claude in a very long
        # session, which is not "discussed": the typed word stands, it is not skipped
        content = {"manufacturing tool": [1, 0, 0, 0], "dms": [0, 100, 0, 0], PR.LINES_KEY: 50000}
        self.assertEqual(PR.decide("/x/A360", "t", RULES, content=content, catch_all="A360")[0],
                         "Manufacturing tool")

    def test_a_word_written_twice_in_a_rule_counts_once(self):
        rules = [{"name": "DMS", "match": [], "content": ["dms", "DMS", " Dms "]}]
        content = {"dms": [0, 5, 0, 0], PR.LINES_KEY: 100}
        self.assertEqual(PR.decide("/x/A360", "t", rules, content=content, catch_all="A360")[0], "A360")

    def test_a_prohibition_on_one_line_does_not_hide_the_next_lines(self):
        text = "Rules:\n- never push\n- close your tabs\nThe DMS upload fails with a 500\nno doubt the DMS is down"
        self.assertEqual(hits(asst(text))["dms"], [0, 1, 0, 0])
        # a plain line wrap is not a sentence end: a two-word name still matches
        self.assertEqual(hits(asst("the manufacturing\ntool sync"))["manufacturing tool"], [0, 1, 0, 0])

    def test_a_pin_always_wins(self):
        name, why = file_it(user("the manufacturing tool and the DMS"), sid="9a70aa95-9dfa",
                            pins={"9a70aa95": "ACV"})
        self.assertEqual((name, why), ("ACV", PR.PINNED))


class CatchAll(unittest.TestCase):
    def test_no_match_goes_to_the_catch_all(self):
        self.assertEqual(file_it(user("make the search bar wider")), ("A360", PR.CATCH_ALL))
        # whatever the folder: a stray folder name is not a project any more
        for folder in ("/old/klein-welgeluk", "/private/tmp/x/scratchpad/live", ""):
            self.assertEqual(PR.decide(folder, "Milou", RULES, catch_all="A360"), ("A360", PR.CATCH_ALL))
        self.assertEqual(PR.decide("", "x", RULES, no_folder=True, other="Other one-offs",
                                   catch_all="A360")[0], "A360")

    def test_without_a_catch_all_the_old_order_stands(self):
        self.assertEqual(PR.resolve("/tmp/demo/alpha", "t", RULES), "alpha")
        self.assertEqual(PR.resolve("", "t", RULES, no_folder=True, other="One-off chats"), "One-off chats")

    def test_a_named_project_still_takes_what_its_rule_fits(self):
        self.assertEqual(PR.decide("", "Mars steel demo", RULES, catch_all="A360")[0], "Other one-offs")


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="coach-filing-test-")
        self.home = os.path.join(self.tmp, "coach")
        self.projects = os.path.join(self.tmp, "projects")
        os.makedirs(self.home)
        os.makedirs(self.projects)
        self._env = os.environ.get("COACH_HOME")
        os.environ["COACH_HOME"] = self.home
        self._projects_dir = C.PROJECTS_DIR
        C.PROJECTS_DIR = self.projects                 # nothing here reads a real transcript
        self.config(projects=RULES, catch_all_project="A360")

    def tearDown(self):
        C.PROJECTS_DIR = self._projects_dir
        if self._env is None:
            os.environ.pop("COACH_HOME", None)
        else:
            os.environ["COACH_HOME"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def config(self, **keys):
        with open(os.path.join(self.home, "config.json"), "w") as fh:
            json.dump(keys, fh)

    def transcript(self, sid, records, pdir="-work-A360", append=False, mtime=None):
        folder = os.path.join(self.projects, pdir)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = os.path.join(folder, sid + ".jsonl")
        with open(path, "a" if append else "w") as fh:
            for r in records:
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")     # as Claude Code writes them
        mtime = NOW - 3600 if mtime is None else mtime
        os.utime(path, (mtime, mtime))
        return path

    def feed(self, rows=None, stats=None, now=NOW):
        return LV.snapshot(now=now, projects_dir=self.projects, stats=stats, sessions=rows)

    def seed(self):
        self.transcript("aaaaaaaa-0001", [user("fix the search bar"), asst("Fixed.", mid="m1", out=4000)])
        self.transcript("bbbbbbbb-0002", [user("check the IQ-Allied-DMS upload"), asst("Done.", mid="m2", out=3000)])
        self.transcript("cccccccc-0003", [user("the manufacturing tool sync and its dms connector"),
                                          asst("Done.", mid="m3", out=2000)])
        self.transcript("dddddddd-0004", [user("weight tracker tab", cwd="/work/allied-cost-value"),
                                          asst("Done.", mid="m4", out=1000, cwd="/work/allied-cost-value")],
                        pdir="-work-allied-cost-value")


class Feed(Home):
    def test_sessions_started_in_the_a360_folder_are_filed_by_what_they_discussed(self):
        self.seed()
        rows = []
        feed = self.feed(rows)
        for key in ("today", "week", "month", "all"):
            self.assertEqual(sorted(r["name"] for r in feed["periods"][key]["projects"]),
                             ["A360", "DMS", "Manufacturing tool", "Weight Tracker"], key)
        by = dict((r["id"][:8], r) for r in rows)
        self.assertEqual(by["aaaaaaaa"]["project"], "A360")
        self.assertEqual(by["aaaaaaaa"]["reason"], PR.CATCH_ALL)
        self.assertEqual(by["bbbbbbbb"]["project"], "DMS")
        self.assertIn('in a prompt', by["bbbbbbbb"]["reason"])
        self.assertEqual(by["cccccccc"]["project"], "Manufacturing tool")
        self.assertEqual(by["dddddddd"]["project"], "Weight Tracker")
        self.assertEqual(sorted(by["aaaaaaaa"]), ["days", "first", "id", "last", "project", "reason", "title", "usd"])
        self.assertEqual(list(by["aaaaaaaa"]["days"]), [TODAY])
        self.assertEqual([r["usd"] for r in rows], sorted((r["usd"] for r in rows), reverse=True))
        self.assertNotIn("sessions", feed)             # live.json stays small

    def test_a_session_is_read_again_only_when_its_transcript_changed(self):
        self.seed()
        self.feed()
        topics = F.Topics()
        path = os.path.join(self.projects, "-work-A360", "aaaaaaaa-0001.jsonl")
        self.assertEqual(topics.hits(path), {})
        self.assertEqual(topics.read, 0)               # the feed's run left it in the cache
        # the session moves on to the DMS: only that transcript is opened, from where it stopped
        self.transcript("aaaaaaaa-0001", [user("now wire it to the dms", ep=at(TODAY, 10)),
                                          asst("Done.", mid="m9", ep=at(TODAY, 10, 1))],
                        append=True, mtime=NOW - 60)
        rows, stats = [], {}
        self.feed(rows, stats)
        self.assertEqual(stats["read"], 1)
        self.assertEqual(dict((r["id"][:8], r["project"]) for r in rows)["aaaaaaaa"], "DMS")
        again = F.Topics()
        self.assertEqual(again.hits(path)["dms"], [1, 0, 0, 0])
        self.assertEqual(again.read, 0)
        with open(F.cache_file()) as fh:
            kept = json.load(fh)["files"][path]
        self.assertEqual(kept["off"], os.path.getsize(path))
        self.assertNotIn("wire it", json.dumps(kept))  # counts only, never transcript text

    def test_new_rules_refile_every_session(self):
        self.seed()
        self.feed()
        self.config(projects=[r for r in RULES if r["name"] != "DMS"], catch_all_project="A360")
        rows = []
        self.feed(rows)
        self.assertEqual(dict((r["id"][:8], r["project"]) for r in rows)["bbbbbbbb"], "A360")
        self.config(projects=RULES, catch_all_project="A360", session_projects={"bbbbbbbb": "ACV"})
        rows = []
        self.feed(rows)
        got = dict((r["id"][:8], r) for r in rows)["bbbbbbbb"]
        self.assertEqual((got["project"], got["reason"]), ("ACV", PR.PINNED))

    def test_write_keeps_the_audit_file(self):
        self.seed()
        LV.write(force=True, now=NOW, projects_dir=self.projects)
        with open(F.export_file()) as fh:
            kept = json.load(fh)
        self.assertEqual(kept["version"], 1)
        self.assertEqual(len(kept["sessions"]), 4)
        self.assertEqual(set(r["project"] for r in kept["sessions"]),
                         set(["A360", "DMS", "Manufacturing tool", "Weight Tracker"]))
        stamp = os.stat(F.export_file()).st_mtime_ns
        LV.write(force=True, now=NOW + 60, projects_dir=self.projects)
        self.assertEqual(os.stat(F.export_file()).st_mtime_ns, stamp)      # no row changed: not rewritten


class Ledger(Home):
    def test_history_is_refiled(self):
        self.seed()
        # a ledger written before: everything under the folder's name, plus a session whose
        # transcript is gone and one that is gone but was under a project that still exists
        self.config(projects=[])
        L.backfill(self.projects)
        led, _ = L.load()
        day = led["days"][TODAY]
        self.assertEqual(set(s["project"] for s in day["sessions"].values()), set(["A360", "allied-cost-value"]))
        gone = dict(day["sessions"]["aaaaaaaa-0001"], project="klein-welgeluk")
        kept = dict(day["sessions"]["aaaaaaaa-0001"], project="ACV")
        led["days"]["2026-09-01"] = {"sessions": {"eeeeeeee-0005": gone, "ffffffff-0006": kept}, "closed": True}
        L.save(led)
        self.config(projects=RULES, catch_all_project="A360")
        out = L.backfill(self.projects, rebuild=True)
        self.assertEqual(out["refiled"], 4)
        led, _ = L.load()
        now = dict((sid[:8], s) for d in led["days"].values() for sid, s in d["sessions"].items())
        self.assertEqual(now["bbbbbbbb"]["project"], "DMS")
        self.assertEqual(now["cccccccc"]["project"], "Manufacturing tool")
        self.assertEqual(now["dddddddd"]["project"], "Weight Tracker")
        self.assertEqual(now["eeeeeeee"]["project"], "A360")
        self.assertIn("transcript gone", now["eeeeeeee"]["why"])
        self.assertEqual(now["ffffffff"]["project"], "ACV")
        self.assertEqual(led["naming"], L.naming_sig())

    def test_the_next_recap_refiles_by_itself_when_the_rules_changed(self):
        self.seed()
        self.config(projects=[])
        L.update(TODAY, TODAY, self.projects)
        self.config(projects=RULES, catch_all_project="A360")
        led, result = L.update(TODAY, TODAY, self.projects)
        self.assertEqual(result["refiled"], 3)
        self.assertEqual(sorted(set(s["project"] for s in led["days"][TODAY]["sessions"].values())),
                         ["A360", "DMS", "Manufacturing tool", "Weight Tracker"])
        _led, result = L.update(TODAY, TODAY, self.projects)
        self.assertNotIn("refiled", result)

    def test_the_feed_refiles_ledger_days_at_once(self):
        tot = LV.Totals()
        led = {"days": {"2026-09-01": {"total": 10, "sessions": {
            "s-old": {"project": "klein-welgeluk", "scheduled": False, "models": {MODEL: [[1, 9, 0, 0, 0], [0] * 5]}},
            "s-now": {"project": "A360", "scheduled": False, "models": {MODEL: [[1, 9, 0, 0, 0], [0] * 5]}},
            "s-acv": {"project": "ACV", "scheduled": False, "models": {MODEL: [[1, 9, 0, 0, 0], [0] * 5]}}}}}}
        LV.use_ledger(tot, led, TODAY, {"s-now": ("DMS", "pinned", "Upload")}, set(["ACV", "DMS", "A360"]), "A360")
        rows = tot.days["2026-09-01"]
        self.assertEqual(rows["s-old"]["project"], "A360")
        self.assertEqual((rows["s-now"]["project"], rows["s-now"]["title"]), ("DMS", "Upload"))
        self.assertEqual(rows["s-acv"]["project"], "ACV")

    def test_a_ledger_row_of_a_session_hidden_now_is_not_shown(self):
        tot = LV.Totals()
        led = {"days": {"2026-09-01": {"total": 10, "sessions": {
            "s-hid": {"project": "A360", "scheduled": False, "models": {MODEL: [[1, 9, 0, 0, 0], [0] * 5]}},
            "s-ok": {"project": "A360", "scheduled": False, "models": {MODEL: [[1, 9, 0, 0, 0], [0] * 5]}}}}}}
        LV.use_ledger(tot, led, TODAY, {"s-hid": None}, set(["A360"]), "A360")
        self.assertEqual(list(tot.days["2026-09-01"]), ["s-ok"])

    def test_a_session_excluded_by_its_content_project_stays_out_and_comes_back_right(self):
        self.seed()
        self.config(projects=RULES, catch_all_project="A360", exclude=[{"match": ["DMS"]}])
        for _run in range(2):                           # also on a run that reads nothing new
            rows = []
            self.feed(rows)
            self.assertNotIn("bbbbbbbb", [r["id"][:8] for r in rows])
        led, _ = L.update(TODAY, TODAY, self.projects)  # the ledger agrees: no row for it
        self.assertNotIn("bbbbbbbb-0002", led["days"][TODAY]["sessions"])
        with open(F.cache_file()) as fh:
            self.assertNotIn("/work/A360", fh.read().replace(self.projects, ""))   # counts, no folder
        self.config(projects=RULES, catch_all_project="A360")
        rows = []
        self.feed(rows)
        self.assertEqual(dict((r["id"][:8], r["project"]) for r in rows)["bbbbbbbb"], "DMS")

    def test_a_gone_transcript_keeps_its_content_project_unless_pinned(self):
        self.seed()
        self.feed()
        os.remove(os.path.join(self.projects, "-work-A360", "bbbbbbbb-0002.jsonl"))
        more = RULES + [{"name": "Zones", "match": ["zzz"], "content": ["zones module"]}]
        self.config(projects=more, catch_all_project="A360")       # new words: the counts start over
        rows = []
        self.feed(rows)
        self.assertEqual(dict((r["id"][:8], r["project"]) for r in rows)["bbbbbbbb"], "DMS")
        self.config(projects=more, catch_all_project="A360", session_projects={"bbbbbbbb": "ACV"})
        rows = []
        self.feed(rows)
        self.assertEqual(dict((r["id"][:8], r["project"]) for r in rows)["bbbbbbbb"], "ACV")

    def test_a_session_that_moves_takes_its_earlier_days_along(self):
        day1 = "2026-11-22"
        self.transcript("aaaaaaaa-0001", [user("fix the search bar", ep=at(day1, 9)),
                                          asst("Fixed.", mid="m1", ep=at(day1, 9, 1))])
        L.update(day1, day1, self.projects)
        self.transcript("aaaaaaaa-0001", [user("now the dms upload", ep=at(TODAY, 9)),
                                          asst("Done.", mid="m2", ep=at(TODAY, 9, 1))], append=True)
        led, _result = L.update(TODAY, TODAY, self.projects)
        self.assertEqual([led["days"][d]["sessions"]["aaaaaaaa-0001"]["project"] for d in (day1, TODAY)],
                         ["DMS", "DMS"])


class Page(Home):
    def test_the_sessions_table_and_every_project_reach_the_page(self):
        self.seed()
        for i in range(6):          # more projects than the old top-three fold kept
            self.transcript("9999999%d-000%d" % (i, i), [user("go", cwd="/x/proj%d" % i),
                                                         asst("ok", mid="mx%d" % i, cwd="/x/proj%d" % i)],
                            pdir="-x-proj%d" % i)
        self.config(projects=RULES + [{"name": "P%d" % i, "match": ["/x/proj%d" % i]} for i in range(6)],
                    catch_all_project="A360")
        rows = []
        live = B.live_view(self.feed(rows))
        for key in ("today", "week", "month", "all"):
            self.assertEqual(len(live["periods"][key]["projects"]), 10, key)
        view = B.session_view(rows, TODAY)
        self.assertEqual(len(view["rows"]), 10)
        self.assertEqual(view["cut"], {"today": TODAY, "week": "2026-11-17", "month": "2026-10-25", "all": ""})
        first = view["rows"][0]
        self.assertEqual(sorted(first), ["days", "id", "project", "reason", "title"])
        self.assertEqual(len(first["id"]), 8)
        self.assertIn("catch-all", B.json_for_script({"sessions": view}))
        # the page draws the table from that data: the project menu, the sortable headings
        # with their tooltips, and the reason column
        for word in ("function ovSessions()", "os-project", "aria-sort", "STIPS.reason", "D.sessions"):
            self.assertIn(word, B.PAGE)

    def test_many_projects_are_all_kept_by_the_page(self):
        feed = {"version": 1, "updated": "2026-11-23T12:30:00+02:00", "periods": {"today": {
            "label": "Today", "projects": [{"name": "p%02d" % i, "sessions": 1, "usd": 1.0, "share": 0.05}
                                           for i in range(20)]}}}
        view = B.live_view(feed)
        self.assertEqual(len(view["periods"]["today"]["projects"]), 20)

    def test_left_out_work_is_not_in_the_table(self):
        rows = [{"id": "aaaaaaaa-1", "title": "Council du vin", "project": "A360", "reason": "x", "days": {TODAY: 1.0}},
                {"id": "bbbbbbbb-2", "title": "Search bar", "project": "A360", "reason": "x", "days": {TODAY: 2.0}}]
        hide = B.Hide([{"match": ["council du vin"]}])
        view = B.session_view(rows, TODAY, hide)
        self.assertEqual([r["title"] for r in view["rows"]], ["Search bar"])


if __name__ == "__main__":
    unittest.main()
