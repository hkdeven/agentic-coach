#!/usr/bin/env python3
"""Work out which project a session belongs to. Python 3 stdlib only.

Before any of that, two things from config.json:
  - "exclude": rules for work that must never show anywhere. A session that
    matches is dropped from every digest, total, ledger row and page (see
    `excluded`). Exclusion wins over everything below.
  - "session_projects": a map of session id (the full id, or its first 8 or
    more characters) to a project name. It wins over every rule below. A pin
    can split a session instead: {"DMS": 1, "A360": 2} lists it once, as
    "DMS 33%, A360 67%", and every amount of it is divided by those weights
    wherever amounts are added up by project (`pin_split`, `shares`).

Order, first hit wins:
  a. the person's own rules (config.json key "projects": a list of
     {"name": "...", "match": ["substring or glob", ...], "content": ["word", ...]}),
     walked in the order they are written. A rule wins on its "match" texts,
     tested against the session's folder path and its titles without regard to
     case, or on its "content" words, tested against what the session discussed
     (filing.py counts them: typed prompts, Claude's replies, agent briefs and
     tool-call paths, never injected text). So the order of the list is the
     precedence: a rule higher up takes a session that a lower rule also fits.
     A rule's content words count as discussed when the person typed one of
     them, or Claude used them CONTENT_MIN times or more in its replies, agent
     briefs and tool calls and CONTENT_PER_1000 times or more for every 1,000
     lines of the transcript (a rule's own "content_min" overrides the first; a
     few words in a long session are a to-do list or a person's job title, not
     the topic). A passing mention
     does not take a session from what it was mostly about: a rule whose words
     come to under PASSING_SHARE of the most-mentioned rule's is skipped, unless
     the rule says "any_mention": true (then one discussed mention is enough).
  b. config.json key "catch_all_project", when set: every session that fits no
     rule is filed under it, and c, d and e below are not used. One exception:
     a session that ran inside a git checkout (or one of its worktrees) whose
     repository is not the catch-all's own (its name, tidied, is not the
     catch-all's name) gets a new project named after that repository, in Title
     Case words ("agentic-coach" becomes "Agentic Coach"). New work in a new
     repository shows as its own project instead of hiding in the catch-all.
     A plain folder that is no checkout (the home folder, a scratch folder)
     still goes to the catch-all;
  c. a folder inside a git checkout or worktree: the main repository's folder
     name (read from the .git entry while the folder still exists, otherwise
     taken from well-known worktree path shapes);
  d. the folder's own name;
  e. no folder: the name in config.json key "other_project" when it is set,
     else the session's title, else "No folder".
`decide` returns the name with the reason in plain words, for the Sessions
table; `resolve` returns the name alone.
Nothing here runs git or changes anything.
"""
import fnmatch
import os
import re

NO_FOLDER = "No folder"
HOME_FOLDER = "Home folder"
_GLOB_CHARS = re.compile(r"[*?\[]")
# <repo>/.claude/worktrees/<name>[/...], <repo>/.worktrees/<name>[/...] and
# <repo>-wt/<name>[/...] (worktrees kept beside the repository)
_WORKTREE_SHAPES = (re.compile(r"^(.*?)/\.claude/worktrees/[^/]+(?:/.*)?$"),
                    re.compile(r"^(.*?)/\.worktrees/[^/]+(?:/.*)?$"),
                    re.compile(r"^(.*?)-wt/[^/]+(?:/.*)?$"))
_cache = {}


def _matches(pattern, text):
    pattern = str(pattern).lower()
    text = (text or "").lower()
    if not pattern or not text:
        return False
    if _GLOB_CHARS.search(pattern):
        return fnmatch.fnmatchcase(text, pattern) or fnmatch.fnmatchcase(text, "*" + pattern + "*")
    return pattern in text


FILING = 3              # raise it when the way a session is filed changes: every session is then filed again
CONTENT_MIN = 10        # mentions by Claude needed when the person never typed the word
CONTENT_PER_1000 = 8    # and at least this many of them for every 1,000 lines of the transcript
LINES_KEY = "#lines"    # in a content mapping: how many lines the transcript has
PASSING_SHARE = 0.2     # under this share of the most-mentioned rule's words: a passing mention
PINNED = "pinned"
SPLIT = "split by a pin"
CATCH_ALL = "no match, catch-all"
BY_FOLDER = "named after its folder"
NEW_BY_FOLDER = "no rule fits, new project named after its repository"
_SOURCE_ORDER = (0, 2, 3, 1)        # prompt, agent brief, tool call, reply: filing.SOURCES indexes
_SOURCE_WORDS = ("in a prompt", "in a reply", "in an agent brief", "in a tool call")


def _list(v):
    return [v] if isinstance(v, str) else [x for x in (v or []) if isinstance(x, str)]


def _match_reason(rule, folder, titles):
    """Why a rule's match texts fit this session, or None."""
    for pat in _list(rule.get("match")):
        if _matches(pat, folder):
            return 'folder path contains "%s"' % pat
        if any(_matches(pat, t) for t in titles):
            return 'title contains "%s"' % pat
    return None


def content_evidence(rule, content):
    """[prompt, reply, brief, path] mentions of a rule's content words, and the word to
    name in the reason: (counts, word, source index). None when it has none."""
    counts = [0, 0, 0, 0]
    per = []
    seen = set()
    for term in _list(rule.get("content")):
        key = " ".join(term.lower().split())
        if key in seen:
            continue                 # "dms" and "DMS" are one word: counted once
        seen.add(key)
        got = (content or {}).get(key)
        if isinstance(got, (list, tuple)) and len(got) == 4 and sum(got):
            per.append((term, got))
            for i in range(4):
                counts[i] += got[i]
    if not per:
        return None
    for src in _SOURCE_ORDER:
        if counts[src]:
            term = max(per, key=lambda x: x[1][src])[0]
            return counts, term, src
    return None


def _discussed(rule, ev, lines=0):
    """True when the person typed one of the rule's words, or Claude used them often
    enough: CONTENT_MIN times or more, and CONTENT_PER_1000 or more for every 1,000
    lines of the transcript (lines: 0 when the length is not known, then not tested)."""
    counts = ev[0]
    if counts[0] >= 1:
        return True
    need = rule.get("content_min")
    need = need if isinstance(need, int) and need > 0 else CONTENT_MIN
    own = counts[1] + counts[2] + counts[3]
    return own >= need and own * 1000.0 >= CONTENT_PER_1000 * (lines or 0)


def by_rule_why(rules, folder, title, titles=(), content=None):
    """(name, reason) of the first rule that fits, or None."""
    texts = [title] + [t for t in titles or () if t and t != title]
    rules = [r for r in rules or [] if isinstance(r, dict) and r.get("name")]
    evidence = [content_evidence(r, content) if content else None for r in rules]
    lines = (content or {}).get(LINES_KEY)
    lines = lines if isinstance(lines, int) else 0
    # the most-mentioned rule among those the session did discuss: a rule that fails
    # that test cannot make another rule's words "passing"
    top = max([sum(ev[0]) for r, ev in zip(rules, evidence) if ev and _discussed(r, ev, lines)]
              or [0])
    passed = []                     # rules higher up that the session only mentioned in passing
    for rule, ev in zip(rules, evidence):
        why = _match_reason(rule, folder, texts)
        if not why and ev and _discussed(rule, ev, lines):
            n = sum(ev[0])
            if n < PASSING_SHARE * top and rule.get("any_mention") is not True:
                if str(rule["name"]) not in [p[0] for p in passed]:
                    passed.append((str(rule["name"]), n))
                continue
            why = 'mentions "%s" %s, %d mention%s in all' % (
                ev[1], _SOURCE_WORDS[ev[2]], n, "" if n == 1 else "s")
        if why:
            name = str(rule["name"])
            note = ", ".join("%s %d" % p for p in passed if p[0] != name)
            return name, why + ("; only in passing: %s" % note if note else "")
    return None


def by_rule(rules, folder, title, titles=(), content=None):
    """The first rule that matches the folder path, the title, any other title
    the session carried (a session can be retitled while it runs), or what the
    session discussed."""
    hit = by_rule_why(rules, folder, title, titles, content)
    return hit[0] if hit else None


MIN_ID = 8      # a session id prefix shorter than this is not accepted anywhere


def _pin_parts(value):
    """A pin's value as [(project, share)], shares adding up to 1, or None when it is
    not usable. A string is one project; a {project: weight} map splits the session
    by its positive weights."""
    if isinstance(value, str):
        return [(value.strip(), 1.0)] if value.strip() else None
    if not isinstance(value, dict):
        return None
    parts = []
    for name, w in value.items():
        if not (isinstance(name, str) and _clean(name) and isinstance(w, (int, float))
                and not isinstance(w, bool) and w > 0 and w < float("inf")):
            return None
        name = _clean(name)
        same = [i for i, p in enumerate(parts) if p[0] == name]
        if same:                    # two names that are one once trimmed: one project
            parts[same[0]] = (name, parts[same[0]][1] + float(w))
        else:
            parts.append((name, float(w)))
    whole = sum(w for _n, w in parts)
    return [(n, w / whole) for n, w in parts] if parts else None


def _pin(session_projects, session_id):
    """The value of the longest pin key the session id starts with, or None."""
    sid = str(session_id or "").lower()
    best = None
    if not sid or not isinstance(session_projects, dict):
        return None
    for key, value in session_projects.items():
        key = str(key).strip().lower()
        if len(key) >= MIN_ID and sid.startswith(key) and _pin_parts(value):
            if best is None or len(key) > len(best[0]):
                best = (key, value)
    return best[1] if best else None


def percents(shares):
    """Whole percents for shares that add up to 1, adding up to 100 (largest remainder)."""
    raw = [s * 100.0 for s in shares]
    out = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: -(raw[i] - out[i]))[:100 - sum(out)]:
        out[i] += 1
    return out


LABEL_MAX = 60     # what _clean keeps of a name


def split_label(parts):
    """The name a split session is listed under: "DMS 33%, A360 67%". Long project
    names are shortened so every percent fits in LABEL_MAX characters."""
    pcts = percents([s for _n, s in parts])
    room = LABEL_MAX - sum(len(" %d%%" % p) for p in pcts) - 2 * (len(parts) - 1)
    each = max(4, room // max(1, len(parts)))
    names = [_clean(n) for n, _s in parts]
    if sum(len(n) for n in names) > room:
        names = [n if len(n) <= each else n[:each].rstrip() for n in names]
    return ", ".join("%s %d%%" % (n, p) for n, p in zip(names, pcts))


def pin_split(session_projects, session_id):
    """[[project, share], ...] (shares adding up to 1) when a pin splits this session
    over two or more projects, else None."""
    parts = _pin_parts(_pin(session_projects, session_id))
    if not parts or len(parts) < 2:
        return None
    return [[_clean(n), s] for n, s in parts]


def shares(project, split=None):
    """[(project, share)] an amount of a session is divided by: its split, else all of it
    to its one project."""
    if isinstance(split, list) and split:
        try:
            out = [(str(n), float(s)) for n, s in split]
        except (TypeError, ValueError):
            out = []
        if out and all(s >= 0 for _n, s in out) and abs(sum(s for _n, s in out) - 1) < 1e-6:
            return out
    return [(project, 1.0)]


def divide(n, parts):
    """A whole count divided by shares into whole counts that add up to it exactly."""
    n = int(n or 0)
    raw = [n * s for s in parts]
    out = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: -(raw[i] - out[i]))[:n - sum(out)]:
        out[i] += 1
    return out


def divide_counts(block, parts):
    """A list of counts divided by shares: one list per share, each position adding up
    to the original count."""
    cols = [divide(v, parts) for v in block]
    return [[c[i] for c in cols] for i in range(len(parts))]


def split_models(models, parts):
    """{model: counts} divided by shares: one {model: counts} per share, each count
    adding up to the original exactly."""
    out = [{} for _ in parts]
    for key, block in (models or {}).items():
        if not isinstance(block, (list, tuple)):
            continue
        for i, piece in enumerate(divide_counts(block, parts)):
            out[i][key] = piece
    return out


def session_override(session_projects, session_id):
    """The project a session was pinned to by id in config.json, or None.

    Keys are full session ids or prefixes of at least 8 characters; the longest
    matching key wins. A split pin ({project: weight}) gives its label,
    "DMS 33%, A360 67%" (pin_split gives the shares).
    """
    parts = _pin_parts(_pin(session_projects, session_id))
    if not parts:
        return None
    return parts[0][0] if len(parts) == 1 else split_label(parts)


def excluded(rules, session_id="", texts=()):
    """True when an exclude rule covers this session.

    rules: a list of {"match": ["substring or glob", ...]} and or
    {"sessions": ["id or prefix of 8 or more characters", ...]}. Match strings
    are tested without regard to case against every text given (the folder
    path, the titles). A match text of 8 or more characters also counts when the
    session id starts with it; shorter text is never tested against ids, so a
    short word cannot hide unrelated sessions whose id happens to contain it.
    """
    sid = str(session_id or "").lower()
    for rule in rules or []:
        if not isinstance(rule, dict):
            continue
        for pat in rule.get("match") or []:
            if any(_matches(pat, t) for t in texts or ()):
                return True
            key = str(pat).strip().lower()
            if len(key) >= MIN_ID and sid and sid.startswith(key):
                return True                  # an id typed as a match text: a prefix only
        for key in rule.get("sessions") or []:
            key = str(key).strip().lower()
            if len(key) >= MIN_ID and sid and sid.startswith(key):
                return True
    return False


def text_hidden(rules, text, ids=()):
    """True when a line of an old report must not be shown: it contains an
    exclude match string, or cites an excluded session by its first 8 characters."""
    low = (text or "").lower()
    if not low:
        return False
    for rule in rules or []:
        if not isinstance(rule, dict):
            continue
        for pat in rule.get("match") or []:
            if _matches(pat, low):
                return True
        for key in rule.get("sessions") or []:
            key = str(key).strip().lower()
            if len(key) >= MIN_ID and key[:MIN_ID] in low:
                return True
    return any(i and i.lower() in low for i in ids or ())


def _git_main(folder):
    """The main repository folder for a folder inside a checkout, or None."""
    cur = folder
    for _ in range(40):
        dot = os.path.join(cur, ".git")
        if os.path.isdir(dot):
            return cur
        if os.path.isfile(dot):
            try:
                with open(dot) as fh:
                    line = fh.read(2000).strip()
            except OSError:
                return cur
            m = re.match(r"^gitdir:\s*(.+)$", line)
            if m:
                gitdir = m.group(1).strip()
                if not os.path.isabs(gitdir):
                    gitdir = os.path.normpath(os.path.join(cur, gitdir))
                common = gitdir
                try:
                    with open(os.path.join(gitdir, "commondir")) as fh:
                        common = os.path.normpath(os.path.join(gitdir, fh.read(2000).strip()))
                except OSError:
                    hit = re.match(r"^(.*?)/\.git/(?:worktrees|modules)/", gitdir + "/")
                    if hit:
                        common = hit.group(1) + "/.git"
                if os.path.basename(common) == ".git":
                    return os.path.dirname(common)
                return common          # a bare repository
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent
    return None


def _folder_info(folder):
    """(the name rules c and d give a folder path, True when it is a repository's)."""
    folder = folder.rstrip("/") or "/"
    if folder in _cache:
        return _cache[folder]
    name, repo = None, False
    home = os.path.normpath(os.path.expanduser("~"))
    if os.path.isdir(folder):
        main = _git_main(folder)
        if main:
            name = os.path.basename(main.rstrip("/"))
            if name.endswith(".git"):
                name = name[:-4]
            # a home folder or root kept under git (dotfiles) is no project's repository
            repo = os.path.normpath(main) not in (home, "/")
    if not name:
        for shape in _WORKTREE_SHAPES:
            m = shape.match(folder)
            if m and m.group(1):
                # the shape names a repository only for a worktree that is gone: a folder
                # that is there and in no checkout is no repository's
                name, repo = os.path.basename(m.group(1)), not os.path.isdir(folder)
                break
    if not name:
        if os.path.normpath(folder) == home:
            name = HOME_FOLDER
        else:
            name = os.path.basename(folder) or folder
    _cache[folder] = (name, repo)
    return name, repo


def by_folder(folder):
    """Rules c and d for a folder path."""
    return _folder_info(folder)[0]


def repo_name(folder):
    """The repository a folder belongs to (a worktree resolves to its main
    repository), or None for a folder that is in no git checkout."""
    name, repo = _folder_info(folder) if folder else (None, False)
    return name if repo and name else None


def tidy_name(name):
    """A repository name as a project name: "agentic-coach" -> "Agentic Coach".
    Words already holding a capital ("A360", "iOS") keep their spelling."""
    words = [w for w in re.split(r"[-_.\s]+", str(name or "")) if w]
    return " ".join(w if w != w.lower() else w[:1].upper() + w[1:] for w in words)


def _key(name):
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def same_project(a, b):
    """True when two names are one project spelt differently ("a360" and "A360")."""
    return bool(_key(a)) and _key(a) == _key(b)


def _clean(name):
    # one line, no table bars: the name goes into report lines and a markdown table
    return " ".join(str(name).replace("|", "/").split())[:60]


def decide(folder, title=None, rules=None, no_folder=False, session_id=None,
           session_projects=None, titles=(), other=None, content=None, catch_all=None):
    """(project name, the reason in plain words) for one session.

    content: {word: [prompt, reply, brief, path]} from filing.py, or None.
    catch_all: the project for a session no rule fits (config.json "catch_all_project")."""
    folder = folder or ""
    if no_folder or "/scratch-workspaces/" in folder:
        folder = ""
    name = session_override(session_projects, session_id)
    why = (SPLIT if pin_split(session_projects, session_id) else PINNED) if name else None
    if not name:
        hit = by_rule_why(rules, folder, title, titles, content)
        if hit:
            name, why = hit
            if catch_all and _clean(name) == catch_all:
                why = CATCH_ALL          # the catch-all written as a rule too: the same reason
    if not name and catch_all:
        own = repo_name(os.path.expanduser(folder))
        if own and not same_project(own, catch_all):
            name, why = tidy_name(own), NEW_BY_FOLDER      # a new repository: its own project
            for known in sorted(rule_names(rules, session_projects, None, other)):
                if same_project(known, name):
                    name = known               # a project of that name exists: its spelling
                    break
        else:
            name, why = catch_all, CATCH_ALL
    if not name and folder:
        name, why = by_folder(os.path.expanduser(folder)), BY_FOLDER
    if not name and other:
        name, why = other, "no folder and no rule"   # one shared row for one-off chats
    if not name:
        name, why = (title or "")[:200], "no folder: named after its title"
    name = _clean(name)
    if not name:
        return NO_FOLDER, "no folder and no title"
    return name, why


def resolve(folder, title=None, rules=None, no_folder=False, session_id=None,
            session_projects=None, titles=(), other=None, content=None, catch_all=None):
    """The project name for one session."""
    return decide(folder, title, rules, no_folder, session_id, session_projects, titles, other,
                  content, catch_all)[0]


def rule_names(rules, session_projects=None, catch_all=None, other=None):
    """Every name a session can be filed under by the settings (not by a folder's name)."""
    out = set(_clean(r["name"]) for r in rules or [] if isinstance(r, dict) and r.get("name"))
    for v in (session_projects or {}).values():
        parts = _pin_parts(v)
        if parts:
            out.update(_clean(n) for n, _s in parts)
            if len(parts) > 1:
                out.add(_clean(split_label(parts)))
    out.update(_clean(v) for v in (catch_all, other) if v)
    return out
