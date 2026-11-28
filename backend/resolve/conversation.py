"""Small local advisory notebook. No task database, execution port or model-written facts."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

WORDS = re.compile(r"\w{3,}", re.UNICODE)
# A deliberately conservative fast path. Other statements remain attributed user turns.
FACT = re.compile(
    r"(?:^|[.!?]\s+|(?:actually|correction)[:,]?\s+)(?:my ([\w -]{1,32}?) (?:is|are) |i (prefer) )((?:[^.!?\n]|(?<=\d)\.(?=\d)){1,160})(?=[!?]|\.(?!\d)|$)",
    re.I,
)


def literal_notes(text):
    """Extract only explicitly attributed statements, not model-generated facts."""
    return {" ".join((m[1] or m[2]).lower().split()): re.sub(r"^now\s+(?=[\d₹$€£])", "", m[3].strip(), flags=re.I)
            for m in FACT.finditer(text) if m[3].strip()}


def notes_only_request(text):
    # Only acknowledge standalone declarations. Mixed questions continue to inference.
    if "?" in text:
        return False
    matches = list(FACT.finditer(text))
    if not matches:
        return False
    remainder = FACT.sub("", text).strip(" .!\n\t")
    return not remainder


class SessionMemory:
    def __init__(self, path, session):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session):
            raise ValueError(
                "Session name must be 1–64 letters, digits, underscores or hyphens"
            )
        self.path, self.session = Path(path), session
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions(session TEXT PRIMARY KEY, epoch INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, session TEXT, user TEXT, reply TEXT);
                CREATE INDEX IF NOT EXISTS turns_by_session ON turns(session,id);
                CREATE TABLE IF NOT EXISTS notes(session TEXT, name TEXT, value TEXT, PRIMARY KEY(session,name));
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def clear(self):
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO sessions VALUES(?,1) ON CONFLICT(session) DO UPDATE SET epoch=epoch+1",
                (self.session,),
            )
            db.execute("DELETE FROM turns WHERE session=?", (self.session,))
            db.execute("DELETE FROM notes WHERE session=?", (self.session,))

    def record(self, user, reply, *, epoch=None, notes_only=False):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if epoch is not None and epoch != self._epoch(db):
                return  # A clear while inference was running must not restore forgotten history.
            for name, value in literal_notes(user).items():
                old = db.execute(
                    "SELECT value FROM notes WHERE session=? AND name=?",
                    (self.session, name),
                ).fetchone()
                if old and old[0] != value:
                    # Remove stale mentions so they cannot win against the correction on retrieval.
                    db.execute(
                        "DELETE FROM turns WHERE session=? AND (instr(lower(user),lower(?)) OR instr(lower(reply),lower(?)))",
                        (self.session, old[0], old[0]),
                    )
                db.execute(
                    "INSERT OR REPLACE INTO notes VALUES(?,?,?)",
                    (self.session, name, value),
                )
            if not notes_only:
                db.execute(
                    "INSERT INTO turns(session,user,reply) VALUES(?,?,?)",
                    (self.session, user[:2000], reply[:800]),
                )
            for table, limit in (("turns", 24), ("notes", 12)):
                db.execute(
                    f"DELETE FROM {table} WHERE session=? AND rowid NOT IN (SELECT rowid FROM {table} WHERE session=? ORDER BY rowid DESC LIMIT ?)",
                    (self.session, self.session, limit),
                )

    def _epoch(self, db):
        row = db.execute(
            "SELECT epoch FROM sessions WHERE session=?", (self.session,)
        ).fetchone()
        return row[0] if row else 0

    def context(self, query):
        return self.snapshot(query)[1]

    def snapshot(self, query):
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            epoch = self._epoch(db)
            turns = db.execute(
                "SELECT id,user,reply FROM turns WHERE session=? ORDER BY id DESC LIMIT 24",
                (self.session,),
            ).fetchall()
            notes = db.execute(
                "SELECT name,value FROM notes WHERE session=? ORDER BY rowid DESC LIMIT 12",
                (self.session,),
            ).fetchall()
        if not turns and not notes:
            return epoch, ""
        words = set(WORDS.findall(query.casefold()))

        def relevance(row):
            return len(words.intersection(WORDS.findall(row[1].casefold())))

        candidates = turns[:1] + sorted(turns[1:], key=relevance, reverse=True)[:3]
        # Encode past turns only as attributed data. Bound the serialized size even for escaped input.
        data = {"user_statements": {}, "previous_turns": []}

        def encode():
            return json.dumps(data, ensure_ascii=False, separators=(",", ":"))

        for key, value in notes:
            data["user_statements"][key] = value
            if len(encode()) > 850:
                del data["user_statements"][key]
        for seq, user, reply in candidates:
            data["previous_turns"].append(
                {"turn": seq, "user": user[:300], "assistant": reply[:240]}
            )
            if len(encode()) > 2200:
                data["previous_turns"].pop()
        data["previous_turns"].sort(key=lambda item: item["turn"])
        return epoch, encode()


def with_context(current, context):
    if not context:
        return current
    return json.dumps(
        {"current_request": current, "advisory_memory": json.loads(context)},
        ensure_ascii=False,
    )
