#!/usr/bin/env python3
"""What a session talked about, for filing it under a project. Python 3 stdlib only.

A project rule in config.json may carry "content": a list of words. A session
that discussed any of them is filed under that rule (projects.py decides the
order). This module finds those words in a transcript and keeps the counts.

  python3 coach/filing.py write     write <coach home>/state/session-projects.json
  python3 coach/filing.py show      print the same rows; only the cache is written

What counts as "discussed", by where the word was found:
  prompt   a prompt the person typed
  reply    Claude's own answer text
  brief    the brief Claude wrote for an agent (Agent or Task prompt, a message to one)
  path     a tool call's file path, folder, search pattern or shell command, and
           the folder the session was working in

What never counts: system reminders, injected CLAUDE.md and memory text, skill
text, compaction summaries, scheduled-task and command wrappers, tool results
(file contents), tool definitions and Claude's thinking. Every session of a
repository carries the same injected text, so a word found only there says
nothing about the session. In Claude's own replies and briefs a word that
follows a prohibition in the same sentence ("do not push, never touch the
DMS") does not count either: that is a standing rule repeated, not the topic.

A word matches as a whole word: "dms" matches "IQ-Allied-DMS" and "the DMS",
not "roadmaps". Case is ignored.

Speed: counts are kept per transcript in <coach home>/filing-cache.json, keyed
by size and modified time. A transcript that did not change is not opened; one
that grew is read from where the last read stopped. A line that holds none of
the words is never parsed. A change to the list of words reads every
transcript once more.

Only counts are stored, never transcript text.
"""
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C  # noqa: E402

CACHE_VERSION = 1
LINES_KEY = "#lines"            # the same word as projects.LINES_KEY
SOURCES = ("prompt", "reply", "brief", "path")
# the order a reason is picked in: what the person typed says most, an answer least
REASON_ORDER = ("prompt", "brief", "path", "reply")
SOURCE_WORDS = {"prompt": "in a prompt", "reply": "in a reply", "brief": "in an agent brief",
                "path": "in a tool call"}
_AGENT_TOOLS = ("Agent", "Task")
_BRIEF_KEYS = ("prompt", "description", "message")
_PATH_KEYS = ("file_path", "path", "notebook_path", "cwd", "command", "pattern", "glob")
_ALNUM = re.compile(r"[a-z0-9]")
# In Claude's own text, a word that follows a prohibition in the same sentence is a
# standing rule being repeated ("do not push, do not touch the DMS"), not the topic.
_HANDS_OFF = re.compile(r"\b(?:not|don't|dont|didn't|never|no|nor|without)\b[^.!?;:]*$")


def cache_file():
    return os.path.join(C.coach_home(), "filing-cache.json")


def export_file():
    return os.path.join(C.coach_home(), "state", "session-projects.json")


# ---------- the words ----------

def content_terms(rules):
    """Every content word of every rule, lower case, each once, sorted."""
    out = set()
    for rule in rules or []:
        if not isinstance(rule, dict):
            continue
        for term in rule.get("content") or []:
            term = " ".join(str(term).lower().split())
            if term:
                out.add(term)
    return sorted(out)


def terms_sig(terms):
    return hashlib.sha256(json.dumps(sorted(terms)).encode("utf-8")).hexdigest()[:12]


def _term_re(term):
    """A word of the list as a pattern: whole word where its own edge is a letter or digit."""
    head = r"(?<![a-z0-9])" if _ALNUM.match(term[0]) else ""
    tail = r"(?![a-z0-9])" if _ALNUM.match(term[-1]) else ""
    return re.compile(head + re.escape(term) + tail)


class Finder(object):
    """Counts the words in pieces of text."""

    def __init__(self, terms):
        self.terms = list(terms)
        self.res = [(t, _term_re(t)) for t in self.terms]
        self.raw = [t.encode("utf-8") for t in self.terms]
        # the word as it sits inside a JSON string: a space may be any white space
        self.sig = terms_sig(self.terms)

    def maybe(self, line):
        """True when a raw line may hold a word (a cheap test before parsing it)."""
        low = line.lower()
        for t in self.raw:
            if t in low:
                return True
            if b" " in t and t.replace(b" ", b"\\n") in low:
                return True
        return False

    def count(self, text, source, hits):
        if not text:
            return
        guard = source in ("reply", "brief")
        # for the guard a new line ends a sentence, as a full stop does ("- never push")
        low = " ".join((text.replace("\n", " . ") if guard else text).lower().split())
        at = SOURCES.index(source)
        for term, rx in self.res:
            if term in low:
                n = 0
                for m in rx.finditer(low):
                    if guard and _HANDS_OFF.search(low, max(0, m.start() - 120), m.start()):
                        continue                 # "do not touch the DMS": a rule, not the topic
                    n += 1
                if n:
                    hits.setdefault(term, [0, 0, 0, 0])[at] += n


# ---------- one record ----------

def _typed(d):
    """The text of a prompt the person typed, or "" (the same tests live.py uses)."""
    if d.get("isCompactSummary") or d.get("isMeta") or d.get("isVisibleInTranscriptOnly"):
        return ""
    m = d.get("message")
    content = m.get("content") if isinstance(m, dict) else None
    texts = []
    if isinstance(content, str):
        texts.append(content)
    elif isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                texts.append(b.get("text") or "")
    raw = "\n".join(texts).strip()
    if not raw:
        return ""
    origin = d.get("origin")
    if isinstance(origin, dict):
        if origin.get("kind") != "human":
            return ""
    elif raw.startswith(C.NON_HUMAN_PREFIXES):
        return ""
    if raw.startswith("<command-name>") or raw.startswith("<scheduled-task"):
        return ""
    return C.strip_noise(raw)


def _queued(d):
    """A prompt typed while Claude was busy (kept as an attachment record), or ""."""
    a = d.get("attachment")
    if not isinstance(a, dict) or a.get("type") != "queued_command":
        return ""
    prompt = a.get("prompt")
    if not isinstance(prompt, str) or a.get("commandMode", "prompt") != "prompt":
        return ""
    origin = a.get("origin") if isinstance(a.get("origin"), dict) else {}
    human = origin.get("kind") == "human" if origin else not prompt.startswith(C.NON_HUMAN_PREFIXES)
    return C.strip_noise(prompt) if human else ""


def feed(d, finder, entry):
    """Count the words in one transcript record into entry["hits"]."""
    hits = entry.setdefault("hits", {})
    t = d.get("type")
    if d.get("isSidechain"):
        return
    cwd = d.get("cwd")
    if isinstance(cwd, str) and cwd:
        # each folder the session worked in counts once; only a fingerprint of it is kept
        key = hashlib.md5(cwd.encode("utf-8", "replace")).hexdigest()[:10]
        if key not in entry.setdefault("cwds", []):
            entry["cwds"].append(key)
            finder.count(cwd, "path", hits)
    if t == "user":
        finder.count(_typed(d), "prompt", hits)
    elif t == "attachment":
        finder.count(_queued(d), "prompt", hits)
    elif t == "assistant":
        m = d.get("message")
        content = m.get("content") if isinstance(m, dict) else None
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text":
                finder.count(C.strip_noise(b.get("text") or ""), "reply", hits)
            elif bt == "tool_use":
                inp = b.get("input")
                if not isinstance(inp, dict):
                    continue
                name = b.get("name") or ""
                agent = name in _AGENT_TOOLS or name.endswith("SendMessage")
                for key in (_BRIEF_KEYS if agent else _PATH_KEYS):
                    v = inp.get(key)
                    if isinstance(v, str):
                        finder.count(v, "brief" if agent else "path", hits)


def new_entry():
    return {"off": 0, "size": 0, "mtime": 0, "lines": 0, "hits": {}}


def scan_records(records, terms):
    """Counts for an iterable of transcript records (dicts). For tests and tools."""
    finder = terms if isinstance(terms, Finder) else Finder(terms)
    entry = new_entry()
    for d in records:
        if isinstance(d, dict):
            feed(d, finder, entry)
    return entry["hits"]


def scan_file(path, entry, finder):
    """Read what is new in one transcript into its entry. False when it cannot be opened."""
    try:
        fh = open(path, "rb")
    except OSError:
        return False
    with fh:
        st = os.fstat(fh.fileno())
        if entry.get("off", 0) > st.st_size:
            entry.clear()
            entry.update(new_entry())            # the file was rewritten: start it again
        fh.seek(entry.get("off", 0))
        off = entry.get("off", 0)
        lines = entry.get("lines", 0)
        for line in fh:
            if not line.endswith(b"\n"):
                break                            # a line still being written
            off += len(line)
            lines += 1
            if not finder.maybe(line):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            try:
                feed(d, finder, entry)
            except (AttributeError, TypeError, ValueError, KeyError, IndexError):
                continue                         # one malformed record must not stop the read
        entry["off"] = off
        entry["lines"] = lines
        entry["size"] = st.st_size
        entry["mtime"] = st.st_mtime
    return True


# ---------- the cache ----------

class Topics(object):
    """Word counts per transcript, read from and kept in filing-cache.json.

    hits(path) is {} when no rule has content words, so a setup without them
    never opens a transcript here.
    """

    def __init__(self, rules=None, cfg=None, path=None):
        if rules is None:
            cfg = cfg if cfg is not None else C.load_config()
            rules = cfg.get("projects")
        self.finder = Finder(content_terms(rules))
        self.path = path or cache_file()
        self.files = None
        self.dirty = False
        self.read = 0                            # transcripts opened by this object

    def _load(self):
        if self.files is not None:
            return
        self.files = {}
        try:
            with open(self.path) as fh:
                raw = json.load(fh)
        except (OSError, ValueError):
            return
        if (isinstance(raw, dict) and raw.get("v") == CACHE_VERSION
                and raw.get("terms") == self.finder.sig and isinstance(raw.get("files"), dict)):
            self.files = raw["files"]

    def hits(self, path):
        """{word: [prompt, reply, brief, path]} for one transcript, {} when it has none,
        with the transcript's line count under "#lines" (projects.LINES_KEY).

        A transcript that is gone keeps the counts read while it was there."""
        if not self.finder.terms or not path:
            return {}
        self._load()
        entry = self.files.get(path)
        try:
            st = os.stat(path)
        except OSError:
            st = None
        if st is not None and (entry is None or entry.get("size") != st.st_size
                               or entry.get("mtime") != st.st_mtime):
            if entry is None:
                entry = self.files[path] = new_entry()
            if scan_file(path, entry, self.finder):
                self.read += 1
                self.dirty = True
        if not entry or not entry.get("hits"):
            return {}
        out = dict(entry["hits"])
        out[LINES_KEY] = entry.get("lines", 0)
        return out

    def known(self, path):
        """True when the cache holds counts for this transcript."""
        if not self.finder.terms:
            return True
        self._load()
        return path in self.files

    def blank(self, path):
        """Keep nothing of a transcript but how far it was read (work that is never shown)."""
        if self.files is None or path not in self.files:
            return
        e = self.files[path]
        if e.get("hits") or e.get("cwds"):
            e["hits"], e["cwds"] = {}, []
            self.dirty = True

    def forget(self, keep):
        """Drop entries of transcripts that are neither on disk nor in keep (paths still shown)."""
        self._load()
        for path in list(self.files):
            if path not in keep and not os.path.exists(path):
                del self.files[path]
                self.dirty = True

    def save(self):
        if not self.dirty or self.files is None:
            return
        folder = os.path.dirname(self.path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = "%s.%d.tmp" % (self.path, os.getpid())
        with open(tmp, "w") as fh:
            json.dump({"v": CACHE_VERSION, "terms": self.finder.sig, "files": self.files}, fh,
                      separators=(",", ":"))
        os.replace(tmp, self.path)
        self.dirty = False


# ---------- the audit file ----------

def write_export(rows, updated, path=None):
    """Write the per-session filing (what the page's Sessions table shows) as JSON."""
    path = path or export_file()
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w") as fh:
        json.dump({"version": 1, "updated": updated, "sessions": rows}, fh, indent=1,
                  ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args not in (["write"], ["show"]):
        sys.stdout.write(__doc__)
        return 0 if args in (["-h"], ["--help"]) else 2
    import live as LV
    rows = []
    feed_ = LV.snapshot(sessions=rows)
    if args == ["write"]:
        sys.stdout.write(write_export(rows, feed_.get("updated")) + "\n")
    else:
        sys.stdout.write(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(C.run_main(main))
