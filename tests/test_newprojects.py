"""Tests for new project detection: sessions in another repository get a project named
after it (coach/projects.py), and the coach's own project rules and New projects line
(coach/newprojects.py). Everything runs in temp folders: no real setting is touched."""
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
import ledger as L  # noqa: E402
import newprojects as N  # noqa: E402
import projects as PR  # noqa: E402

MODEL = "claude-fable-5-2"
RULES = [
    {"name": "DMS", "match": ["iq-allied-dms"]},
    {"name": "Weight Tracker", "match": ["weight-tracker", "weight tracker"]},
    {"name": "A360", "match": ["a360"]},
]


def utc(ep):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ep)) + ".000Z"


def user(text, cwd, ep):
    return {"type": "user", "isSidechain": False, "cwd": cwd, "origin": {"kind": "human"},
            "message": {"role": "user", "content": text}, "timestamp": utc(ep)}


def asst(text, cwd, ep, mid):
    return {"type": "assistant", "isSidechain": False, "cwd": cwd, "timestamp": utc(ep),
            "message": {"id": mid, "model": MODEL, "role": "assistant",
                        "content": [{"type": "text", "text": text}],
                        "usage": {"input_tokens": 10, "output_tokens": 100,
                                  "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}}


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="coach-newprojects-test-"))
        self.home = os.path.join(self.tmp, "coach")
        os.makedirs(self.home)
        self._env = os.environ.get("COACH_HOME")
        os.environ["COACH_HOME"] = self.home
        PR._cache.clear()

    def tearDown(self):
        PR._cache.clear()
        if self._env is None:
            os.environ.pop("COACH_HOME", None)
        else:
            os.environ["COACH_HOME"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def repo(self, *parts):
        path = os.path.join(self.tmp, *parts)
        os.makedirs(os.path.join(path, ".git"))
        return path

    def config(self, **keys):
        with open(os.path.join(self.home, "config.json"), "w") as fh:
            json.dump(keys, fh, indent=1)

    def read_config(self):
        with open(os.path.join(self.home, "config.json")) as fh:
            return json.load(fh)


class FolderNamed(Temp):
    def decide(self, folder, title="Some work", rules=RULES):
        return PR.decide(folder, title, rules, catch_all="A360")

    def test_another_repository_gets_its_own_project(self):
        path = self.repo("Code", "agentic-coach")
        self.assertEqual(self.decide(path), ("Agentic Coach", PR.NEW_BY_FOLDER))
        self.assertEqual(self.decide(os.path.join(path)), ("Agentic Coach", PR.NEW_BY_FOLDER))
        sub = os.path.join(path, "coach", "deep")
        os.makedirs(sub)
        self.assertEqual(self.decide(sub)[0], "Agentic Coach")     # a folder inside it

    def test_names_are_tidied_to_title_case_words(self):
        self.assertEqual(PR.tidy_name("my_new-tool.app"), "My New Tool App")
        self.assertEqual(PR.tidy_name("A360-portal"), "A360 Portal")
        self.assertEqual(PR.tidy_name("iOS-client"), "iOS Client")

    def test_a_worktree_resolves_to_its_repository(self):
        main = self.repo("Code", "master-builder")
        gitdir = os.path.join(main, ".git", "worktrees", "feat-x")
        os.makedirs(gitdir)
        with open(os.path.join(gitdir, "commondir"), "w") as fh:
            fh.write("../..\n")
        wt = os.path.join(self.tmp, "Code", "master-builder-wt", "feat-x")
        os.makedirs(wt)
        with open(os.path.join(wt, ".git"), "w") as fh:
            fh.write("gitdir: %s\n" % gitdir)
        self.assertEqual(self.decide(wt), ("Master Builder", PR.NEW_BY_FOLDER))

    def test_a_gone_worktree_resolves_by_its_path(self):
        for path in ("/gone/Code/shop-site/.claude/worktrees/x", "/gone/Code/shop-site/.worktrees/y/src",
                     "/gone/Code/shop-site-wt/feat-z"):
            self.assertEqual(self.decide(path), ("Shop Site", PR.NEW_BY_FOLDER), path)

    def test_the_catch_alls_own_repository_stays_in_the_catch_all(self):
        for i, name in enumerate(("A360", "a360")):     # one folder per spelling: macOS ignores case
            path = self.repo("home%d" % i, name)
            self.assertEqual(self.decide(path, rules=[]), ("A360", PR.CATCH_ALL), path)
        self.assertEqual(self.decide("/gone/A360/.claude/worktrees/x", rules=[]), ("A360", PR.CATCH_ALL))

    def test_a_folder_that_is_no_checkout_stays_in_the_catch_all(self):
        plain = os.path.join(self.tmp, "Desktop", "notes")
        os.makedirs(plain)
        for folder in (plain, "/old/klein-welgeluk", "", os.path.join(self.tmp, "nothing")):
            self.assertEqual(self.decide(folder), ("A360", PR.CATCH_ALL), folder)

    def test_a_home_folder_kept_under_git_is_no_project(self):
        old = os.environ.get("HOME")
        home = self.repo("home-dir")
        os.environ["HOME"] = home
        try:
            self.assertEqual(self.decide(home), ("A360", PR.CATCH_ALL))
        finally:
            os.environ["HOME"] = old

    def test_rules_and_pins_still_win(self):
        path = self.repo("Code", "iq-allied-dms")
        self.assertEqual(self.decide(path)[0], "DMS")
        other = self.repo("Code", "side-thing")
        self.assertEqual(PR.decide(other, "t", RULES, session_id="12345678-aaaa",
                                   session_projects={"12345678": "DMS"}, catch_all="A360"),
                         ("DMS", PR.PINNED))

    def test_an_existing_project_keeps_its_spelling(self):
        path = self.repo("Code", "agentic-coach")
        rules = RULES + [{"name": "Agentic coach", "match": ["zzz-none"]}]
        self.assertEqual(self.decide(path, rules=rules), ("Agentic coach", PR.NEW_BY_FOLDER))

    def test_a_folder_that_only_looks_like_a_worktree_is_no_repository(self):
        there = os.path.join(self.tmp, "Downloads", "some-wt", "x")
        os.makedirs(there)
        self.assertEqual(self.decide(there), ("A360", PR.CATCH_ALL))

    def test_without_a_catch_all_nothing_changes(self):
        path = self.repo("Code", "agentic-coach")
        self.assertEqual(PR.decide(path, "t", RULES), ("agentic-coach", PR.BY_FOLDER))

    def test_a_gone_transcript_keeps_its_repository_project(self):
        led = {"days": {"2026-12-01": {"sessions": {
            "s1": {"project": "Agentic Coach", "why": PR.NEW_BY_FOLDER},
            "s2": {"project": "Old Name", "why": PR.BY_FOLDER}}}}}
        L.refile(led, {}, names={"A360", "DMS"}, catch_all="A360")
        rows = led["days"]["2026-12-01"]["sessions"]
        self.assertEqual((rows["s1"]["project"], rows["s2"]["project"]), ("Agentic Coach", "A360"))


class AddRule(Temp):
    def test_the_rule_goes_above_the_catch_alls_rule_with_a_backup_first(self):
        self.config(catch_all_project="A360", projects=RULES, page_url=None)
        with open(os.path.join(self.home, "config.json")) as fh:
            before = fh.read()
        out = N.add_rule("Shop Admin", ["shop admin", "admin panel", "Shop Admin"], label="2026-12-03")
        self.assertEqual(out["rule"], "added")
        names = [r["name"] for r in self.read_config()["projects"]]
        self.assertEqual(names, ["DMS", "Weight Tracker", "Shop Admin", "A360"])
        rule = self.read_config()["projects"][2]
        self.assertEqual(rule, {"name": "Shop Admin", "match": ["shop admin", "admin panel"]})
        with open(out["backup"]) as fh:
            self.assertEqual(fh.read(), before)
        self.assertTrue(out["backup"].startswith(os.path.join(self.home, "backups")))
        # the coach reads it and files a matching session there
        cfg = C.load_config()
        self.assertEqual(PR.decide("", "Fix the admin panel", cfg["projects"], catch_all="A360")[0],
                         "Shop Admin")
        self.assertEqual(N.line("2026-12-03"), "New projects: Shop Admin.")
        self.assertEqual(N.line("2026-12-04"), "")

    def test_without_a_catch_all_rule_it_goes_last(self):
        self.config(catch_all_project="A360", projects=RULES[:2])
        N.add_rule("Shop Admin", ["shop admin"])
        self.assertEqual([r["name"] for r in self.read_config()["projects"]],
                         ["DMS", "Weight Tracker", "Shop Admin"])

    def test_a_missing_config_is_created(self):
        N.add_rule("Shop Admin", ["shop admin"], content=["admin api"])
        self.assertEqual(self.read_config()["projects"],
                         [{"name": "Shop Admin", "match": ["shop admin"], "content": ["admin api"]}])

    def test_the_same_name_extends_the_rule(self):
        self.config(catch_all_project="A360", projects=RULES)
        N.add_rule("DMS", ["dms upload", "iq-allied-dms"])
        rules = self.read_config()["projects"]
        self.assertEqual(len(rules), 3)
        self.assertEqual(rules[0]["match"], ["iq-allied-dms", "dms upload"])
        self.assertEqual(N.line(time.strftime("%Y-%m-%d")), "")   # not a project the coach made

    def test_the_same_name_in_another_case_extends_the_rule(self):
        self.config(catch_all_project="A360", projects=RULES)
        out = N.add_rule("weight  TRACKER", ["tracker export"])
        self.assertEqual((out["rule"], out["name"]), ("extended", "Weight Tracker"))
        self.assertEqual(len(self.read_config()["projects"]), 3)

    def test_refusals_leave_the_file_alone(self):
        self.config(catch_all_project="A360", projects=RULES)
        with open(os.path.join(self.home, "config.json")) as fh:
            before = fh.read()
        for args in (("X", ["qc"]), ("A360", ["shop admin"]), ("Shop", ["a360"]), ("", ["shop admin"]),
                     ("Shop", []), ("Shop", ["*a*"]), ("Shop", ["shop?"])):
            with self.assertRaises(N.AddError, msg=args):
                N.add_rule(*args)
        # a text found in a catch-all folder or the home folder would take every session there
        digest = {"sessions": [{"id": "a", "project_name": "A360", "project": "/work/Allied/A360"},
                               {"id": "b", "project_name": "DMS", "project": "/work/dms-repo"}]}
        folders = N.catch_all_folders(digest, "A360")
        self.assertEqual(folders, ["/work/Allied/A360"])
        with self.assertRaises(N.AddError):
            N.add_rule("Allied Stuff", ["allied"], folders=folders)
        with self.assertRaises(N.AddError):
            N.add_rule("Home", [os.path.basename(C.HOME)])
        N.add_rule("Dms Repo Talk", ["dms-repo"], folders=folders)   # another project's folder: fine
        os.remove(os.path.join(self.home, "config.json"))
        shutil.rmtree(os.path.join(self.home, "backups"))
        self.config(catch_all_project="A360", projects=RULES)
        with open(os.path.join(self.home, "config.json")) as fh:
            self.assertEqual(fh.read(), before)
        self.assertFalse(os.path.isdir(os.path.join(self.home, "backups")))

    def test_a_damaged_config_is_not_rewritten(self):
        with open(os.path.join(self.home, "config.json"), "w") as fh:
            fh.write("{not json")
        with self.assertRaises(N.AddError):
            N.add_rule("Shop Admin", ["shop admin"])
        with open(os.path.join(self.home, "config.json")) as fh:
            self.assertEqual(fh.read(), "{not json")

    def test_the_command_line(self):
        self.config(catch_all_project="A360", projects=RULES)
        self.assertEqual(N.main(["add", "--name", "Shop Admin", "--match", "shop admin",
                                 "--recap", "2026-12-03"]), 0)
        self.assertEqual(N.main(["add", "--name", "Bad", "--match", "x"]), 2)


class Recorded(Temp):
    def test_repository_projects_are_listed_once_for_the_recap_that_found_them(self):
        cfg = {"catch_all_project": "A360", "projects": RULES, "session_projects": {}, "other_project": None}
        digest = {"sessions": [{"id": "aaaaaaaa-1", "project_name": "Agentic Coach"},
                               {"id": "bbbbbbbb-2", "project_name": "A360"},
                               {"id": "cccccccc-3", "project_name": "DMS"}],
                  "minor_sessions": [{"id": "dddddddd", "project_name": "Agentic Coach"}]}
        self.assertEqual(N.record(digest, cfg, "2026-12-02"), ["Agentic Coach"])
        self.assertEqual(N.record(digest, cfg, "2026-12-02"), ["Agentic Coach"])    # a re-run
        self.assertEqual(N.record(digest, cfg, "2026-12-03"), [])                    # not new any more
        with open(N.state_file()) as fh:
            kept = json.load(fh)["projects"]["Agentic Coach"]
        self.assertEqual((kept["how"], kept["sessions"]), ("repository", ["aaaaaaaa", "dddddddd"]))
        self.assertEqual(N.record(digest, dict(cfg, catch_all_project=None), "2026-12-04"), [])

    def test_the_page_shows_the_new_projects_line(self):
        text = ("# Coach: 2026-12-03\n\nNothing notable on 2026-12-03.\n\n"
                "Checked: 2 items against the transcripts.\nNew projects: Agentic Coach, Shop Admin.\n")
        day = B.parse_daily(text)
        self.assertEqual(day["new_projects"], "Agentic Coach, Shop Admin.")
        self.assertEqual(day["checked"], "2 items against the transcripts.")
        self.assertIn("d.new_projects", B.PAGE)


class Unmatched(Temp):
    def test_lists_only_sessions_no_rule_fits(self):
        projects = os.path.join(self.tmp, "projects", "-work-A360")
        os.makedirs(projects)
        ep = time.time() - 3600
        sessions = {"11111111-aaaa": ("Pricing calculator", "build a pricing calculator page"),
                    "22222222-bbbb": ("Weight tracker fix", "fix the weight-tracker export"),
                    "33333333-cccc": ("Pinned one", "something pinned")}
        for sid, (title, prompt) in sessions.items():
            with open(os.path.join(projects, sid + ".jsonl"), "w") as fh:
                for r in ({"type": "custom-title", "customTitle": title, "sessionId": sid},
                          user(prompt, "/work/A360", ep), asst("Done.", "/work/A360", ep + 5, "m" + sid[:2])):
                    fh.write(json.dumps(r, separators=(",", ":")) + "\n")   # as Claude Code writes them
        cfg = {"catch_all_project": "A360", "projects": [RULES[0], RULES[1]],
               "session_projects": {"33333333": "A360"}, "other_project": None}
        digest = {"sessions": [{"id": sid, "project_name": "A360"} for sid in sessions]}
        out = N.unmatched(digest, os.path.join(self.tmp, "projects"), cfg)
        self.assertEqual(out["catch_all"], "A360")
        self.assertEqual([s["id"] for s in out["sessions"]], ["11111111"])
        got = out["sessions"][0]
        self.assertEqual((got["title"], got["first_prompt"]),
                         ("Pricing calculator", "build a pricing calculator page"))


if __name__ == "__main__":
    unittest.main()
