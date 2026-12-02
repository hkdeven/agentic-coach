# agentic-coach handoff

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
