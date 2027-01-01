# agentic-coach handoff

## 2027-01-01: 1.9.0, no "Delegation" activity, agent turns filed by the agents' work

Branch `feat/agent-work-activity` (worktree `~/Code/Personal/agentic-coach-wt/page-dir`), merged in PR 18 (e6b702b) and installed on the Mac mini on 2027-01-01.
- Asked by Deven: "Delegation" said nothing about the work. It was the whole cost of every main-session turn that started an agent (59% of the last 30 days); the agents' own transcripts were already filed by what they did.
- Now: such a turn's cost is shared over the activities of the session's agents that day, by the size of their work; other days' agents, then the turn's own tools and prompt, are the fallbacks. Its turn count goes to the largest activity. 12 types instead of 13. Code: `_file_agent_turns` in `coach/live.py`, `spread` in `coach/activity.py`.
- `CACHE_VERSION` stays 9 on purpose: a rebuild would lose sessions whose transcripts are gone (one of 28 December, $9.81). Old "Delegation" rows in the cache are read as agent turns.
- Verification: all 17 test files pass (test_live and test_site again after the last edit). Real data, 30 days: cost and turns unchanged ($8,073.65, 2,934); Feature Dev 14% to 39%, Testing 7% to 20%, Debugging 5% to 15%, Exploration 5% to 12%. The online coach page was checked in Chrome after the install. Not verified: the menu bar app. The mockups in docs/ and menubar/ still show the old type.

## 2027-01-01: 1.8.2, the page can be published from a folder outside ~/.claude

Branch `fix/page-dir` (worktree `~/Code/Personal/agentic-coach-wt/page-dir`), merged in PR 16 (dfaaf32) and installed on the Mac mini on 2027-01-01.
- Bug: every recap publish from `~/.claude/coach/site` was refused since 14 December. The Artifact tool was replaced by the `claude-artifacts` connector, whose `publish_files` takes no file from inside `~/.claude`; adding the folder to the session or to `additionalDirectories` does not change that. Runs that did publish had copied the page to their scratch folder.
- Fix: optional `publish_dir` in config.json (`config.py set publish_dir <folder>`). The build writes the page there too, the plan names it as `publish_file`, and the skill publishes that file. The local page stays where the menu bar app opens it. Folders inside `~/.claude` are refused.
- Verification: all 17 test files pass (2 new tests). The new build wrote both files, identical; a page built in `~/Code/Personal/claude-coach/site` was accepted by `publish_files`. Not verified: a scheduled recap on 1.8.2 end to end.
- Deven's `publish_dir` is already set to `~/Code/Personal/claude-coach/site`; the installed 1.8.2 names that file as the one to publish. Open: confirm the 09:30 run on 2027-01-02 updates the online page.

## 2026-12-14: 1.8.1, context measured against 350k, not the 1M window

Branch `fix/context-limit-350k` (worktree `~/Code/Personal/agentic-coach-wt/context-350k`), PR open against main, not merged, not live. Version 1.8.0 to 1.8.1.
- Bug: a running session at 161k read "16% context, 839k left" (against the 1M window). Claude Code autocompacts near 400k and the context-heat mod measures toward 350k, so it should read 46%, 189k left.
- Fix: one constant, `CONTEXT_LIMIT = 350000` in `coach/statusline.py`. The live feed's `context_pct` and `context_left_tokens` (`coach/live.py`, `running`) and the status line's percent use it where the model's window is larger; a 200k-window model keeps its window. The percent passes 100 over the limit; tokens left stop at 0. Level thresholds unchanged (warn 200k or 70%, crit 85%), so crit starts near 298k and always holds at 350k.
- Feed `version` and `CACHE_VERSION` not bumped: same fields, and running rows are never cached. No Swift change.
- Until 1.8.1 is merged and the plugin updated, the installed menu bar app and page keep the old figures: the once-a-minute feed runs the installed 1.8.0 code.
- PR: https://github.com/hkdeven/agentic-coach/pull/15 (commit 54213c2). Menu bar app rebuilt from this worktree and installed at `~/Applications/AgenticCoach.app` (bundle 1.6.0, built Dec 14 14:07; the one before was 0.1.0 from Nov 23).
- Verification (Dec 14). Ran: `python3 -m unittest discover -s tests` (exit 0, 826 tests, 3 new); `swift test --package-path menubar` (exit 0, 52 + 14 tests). Exercised: the worktree's `live.py show` on the real transcripts with a scratch coach home (four running sessions: 76%, 78%, 35%, 49% where the installed feed read 26%, 27%, 12%, 17%). Review: 1 subagent, 1 round, fixed 0, dismissed 6 (reasons in the PR). Not verified: the panel and page drawn with the new figures; the status line in a real terminal session.
- Not changed: the recap's `peak_context` finding (500k, `coach/signals.py`), which autocompact near 400k now keeps most sessions under. Worth a decision.

## 2026-12-04: 1.8.0 release, split pins and new projects pooled

Branch `release/2026-12-04-splits-new-projects` (worktree `~/Code/Personal/agentic-coach-wt/release`) merges feat/split-pins (d084e0c) and feat/new-project-detection (d3d367b); version 1.7.2 to 1.8.0. PR open, not merged, not live.
- Conflicts in coach/ledger.py `refile` and coach/live.py: both kept. A split pin still wins over every rule; a gone transcript whose row was filed by its repository keeps that project and carries no split.
- New test: a split pin and a new-repository session filed in one ledger scan (tests/test_split_pins.py).

## 2026-12-04: split pins (branch feat/split-pins, pushed, no PR; release branch bumps the version)

- `session_projects` pins take `{"DMS": 1, "A360": 2}`: amounts divided by weight in ledger totals, live projects, digest project totals, compare, Sessions table filter; listed once as "DMS 33%, A360 67%", reason "split by a pin". Docs: docs/SETTINGS.md. Tests: tests/test_split_pins.py.
- followthrough.py not changed: its project keys use the folder label, not the filed project.
- Verification (Dec 4): `python3 -m unittest discover tests` exit 0, 799 tests. Review: 1 subagent, 1 round, fixed 3 (label cut at 60 chars, trimmed duplicate names counted twice, compare counts fractional). Not verified: Sessions table JS filter in a browser.

## 2026-12-04: new projects found, not hidden in the catch-all

Branch `feat/new-project-detection` (worktree `~/Code/Personal/agentic-coach-wt/new-projects`), pushed, no PR, no version bump (the release branch does that). Not live.

Done: a session no rule fits that ran in another repository (worktrees resolve to it) gets a project named after it in Title Case, reason "no rule fits, new project named after its repository" (`coach/projects.py`, FILING 3 so everything is refiled). The daily recap's step 5b has Claude group the catch-all's unmatched sessions by topic and add rules through `coach/newprojects.py add` (backs up config.json, inserts right above the catch-all's rule, refuses short, wildcard and folder-path texts). Each recap ends with a `New projects:` line, shown on the page. Docs: `docs/SETTINGS.md`, "New projects are found".

Judgement calls to confirm: plain non-repo folders (home, ~/Code/Allied, scratch) stay in the catch-all; at most three topic projects per recap; the first recap after install lists every repository used that day as new.

Verification (Dec 4)
Ran: python3 -m unittest discover -s tests (exit 0: 802 tests, 23 new in tests/test_newprojects.py); `newprojects.py list` on the real Dec 3 digest with a scratch copy of the coach home (12 catch-all sessions listed)
Exercised: decide() on real folders (agentic-coach worktree -> Agentic Coach; A360, ~/Code/Allied, home -> A360)
Review: 1 subagent on the diff, 1 round. Fixed 5 (name case split a project, projects.py decide; add made a second rule for "Shop admin" vs "Shop Admin"; add accepted texts in the catch-all's folder path or wildcards, newprojects.py; "-wt" shape named existing plain folders; docs said "below every other rule"). Dismissed 1 (a deleted repo folder whose transcript remains goes back to the catch-all on refile: only the folder is gone, no repo evidence left; rare, mostly /tmp clones).
Left to CI and the Nightly: nothing else runs in CI for this repo
Not verified: a real scheduled recap running step 5b end to end; the page line in a browser (string check only); merge with feat/split-pins

## 2026-12-03: 1.7.0, sessions filed by what they discussed, and a Sessions audit table

Asked by Deven: file sessions under the right project and let him audit the filing. Branch `feat/coach-project-filing` (worktree `~/Code/Personal/.worktrees/coach-project-filing`), pushed, no PR. Not live: the installed plugin is still 1.6.0 until this merges and the plugin updates.

Done:
- A project rule can carry `content` words; a session that discussed one is filed under that rule wherever it was started (`coach/filing.py` counts them, `coach/projects.py` decides). The order of `projects` is the precedence. `catch_all_project` takes every session no rule fits. Details in `docs/SETTINGS.md`, "File a session by what it discussed".
- Counted: typed prompts, Claude's replies, agent briefs, tool-call paths and commands. Never counted: system reminders, CLAUDE.md, memory and skill text, compaction summaries, tool results, thinking, and a word after a prohibition in Claude's own text ("never touch the DMS").
- Every period lists every project (no top three and Other), in `live.json` and on the Overview.
- Overview, Sessions: one row per session for the period picked, with title, date, project, reason and cost; a project menu and sortable headings. The same rows are in `~/.claude/coach/state/session-projects.json`.
- History: the live feed files every session again as soon as the rules or the plugin version change; the ledger does at the next recap (or `ledger.py backfill --rebuild`). Counts are cached per transcript in `filing-cache.json`; a warm run is about 0.6 seconds, the first run after a change of words reads every transcript once (about 20 seconds here).
- 778 tests pass (37 new in `tests/test_filing.py`).

Deven's `~/.claude/coach/config.json` was changed the same day (backup `config.json.bak-2026-12-03`): new rule order, a Documentation Hub project, A360 as catch-all, the stray "klein-welgeluk means Manufacturing tool" rule removed, five pins. Until 1.7.0 is installed the old code reads that file by folder and title only.

Judgement calls to confirm with Deven:
- One typed mention files a session ("A360 v1.8 continuation", $2,174, goes to DMS on 5 typed prompts out of a very long session). Claude-only mentions need 10 or more and 8 per 1,000 transcript lines.
- A higher rule is skipped when its words are under a fifth of the top rule's ("DMS integration with a360" stays DMS though the manufacturing tool was typed once).
- Allied plugins and a title or folder rule for Documentation Hub sit above the content rules, because coach recaps name every project and docs sessions name every product. Documentation Hub's content words sit fourth, as asked, so docs sessions that mostly discuss the DMS or the manufacturing tool file there unless pinned.
- The Cost view's split bar still folds small projects into Other (it has four colours).

Verification (Dec 3)
Ran: python3 -m unittest discover -s tests (exit 0: 778 tests, 37 new in tests/test_filing.py)
Exercised: the built page in headless Chrome from a scratch copy of the coach home (real transcripts, read only): Overview at 1440 wide, light and dark; Sessions table project menu, sort by a heading, show all, period switch; no sideways page scroll at 500 wide. Refile of 248 sessions: 74 moved; warm feed run 0.6 s, cold 18 s.
Review: 2 subagents on the diff, 2 rounds. Fixed 12 (among them: a non-discussed rule could mark another as passing, projects.py; a hidden session's closed ledger days shown, live.py use_ledger; a pin ignored for a gone transcript, live.py judge; a list bullet hiding later mentions, filing.py). Dismissed 5 (same-size transcript rewrite: the live reader has the same limit; counts ignore exclude_dates: counts only, never text; a typed prohibition counts: the person's own words are the topic; fallback-path day mismatch after midnight; compute_days does not save the count cache: others do).
Not verified: the round 2 fixes had no third review; the published claude.ai page; a real phone (headless Chrome stops at 500 wide); the menu bar app against a live.json with more than four project rows; the installed plugin (the code runs only from the branch until merged).

Gotcha: `Edit`-style tools may turn `\uXXXX` inside the page's JavaScript into the real character; the page must keep the escape.

## Waiting for Deven
- Merge `feat/coach-project-filing` and update the plugin; the next recap then refiles the ledger.

## 2026-12-02: 1.6.0, tokens by model on the Overview

Asked by Deven: total tokens per model and average tokens per model for the selected period; he approved layout A (`docs/mockups/ModelTokensA.dc.html`, laptop board).

Done on branch `feat/model-tokens` (worktree `~/Code/Personal/.worktrees/coach-model-tokens`), pushed, no pull request yet:
- By model spans the whole row of the Overview's lower area, with a legend, and the columns Tokens (with a split bar), Avg per call and Avg per session. An opened row shows "Where the tokens went" beside "Where the errors were".
- Feed: each `models` row gains `tokens`, `token_split`, `sessions`, `avg_session_tokens`, `calls`, `call_tokens`, `avg_call_tokens`, `calls_since` (docs/LIVE-FEED.md). Calls per model are a new counter, so the live cache is version 9 and rebuilds once.
- A model with a list price and any tokens now always has a row (before, one costing under a hundredth of a cent had none), so the rows' tokens add up to the period's.
- Version 1.6.0 in plugin.json, marketplace.json and the menu bar app's Info.plist (asked for as 1.5.0, but main was already at 1.5.1).

Not built, as told: the extra-wide layout (the page still stops at 1320px), the "No model use in this period" card, options B and C.

Known limits: a model with no list price (fast mode included) has no row, so its tokens are in the period total only; the page does not say so.

## 2026-11-27: 1.5.1, tip and totals format

Asked by Deven: drop cost figures and the session/turn/time tag from every daily and weekly tip; show totals as a list, one item per total.

Done on branch `coach-tip-format` (commit 6cd1b66, worktree `~/Code/Personal/.worktrees/coach-tip-format`):
- Tips no longer carry cost or the evidence tag. The tag moves to its own `Evidence:` line in the report file, so the page can still fold the excerpt under each item; the page and chat reply do not show it.
- Totals and Estimates are bullet lists in reports, replies and the page (`totals_block`, `estimates_block` in the plan; `totals_line` kept). Weekly "Week in numbers" is a list; the cost-by-project table is unchanged.
- Old reports still render; inline tags and cost phrases are stripped from displayed tip text.
- Version 1.5.1 in plugin.json and marketplace.json. 728 tests pass. Page checked on the Today tab from a copy of the real reports.

Known limits: older weekly reports that name a session in plain text keep it; old `Do instead` lines are left as written; menubar app version not bumped.

## Decisions made while away
- Kept the evidence tag in the report file on a separate `Evidence:` line instead of deleting it, so the page's evidence fold keeps working.
- Released as 1.5.1 on a branch only; nothing pushed.

## Released 2026-11-27
- PR hkdeven/agentic-coach#8 merged (1a8756f); installed plugin updated to 1.5.1. Next scheduled daily and weekly runs use the new format.

## Waiting for Deven
- Nothing.
- 3 Dec 2026: PR 11 (content filing, all projects listed, Sessions table) merged and live on 1.7.0; the live feed needed ~/.claude/coach/live.path removed and a forced write to move to the new version. 1.7.1: a rule with "any_mention": true is never skipped as a passing mention (Deven: any mention of the manufacturing tool takes a DMS session); Claude-only mentions still need the 10-mention threshold. Open: live.path does not move on a plugin update by itself; published coach page and menu bar app not checked.
- 3 Dec 2026, 1.7.2: 1.7.1 did nothing live because common.py dropped "any_mention" when reading config.json; now kept. Local config marks both Manufacturing tool and DMS any_mention (Deven: DMS touched in any way is DMS; any manufacturing tool mention beats it).
