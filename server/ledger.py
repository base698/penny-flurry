"""PF-1 rehearsal ledger. All state transitions run under one SQLite writer."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

JARS = ("spend", "grow", "give")
UNIT = 10**12  # subunits per cent. Decimal text on disk avoids 64-bit overflow.
MAX = 999999999
DAY = 86400


def uid():
    return str(uuid4())


def iso(sec):
    return datetime.fromtimestamp(sec, timezone.utc).isoformat().replace("+00:00", "Z")


def dump(v):
    return json.dumps(v, allow_nan=False, separators=(",", ":"), sort_keys=True)


class Problem(Exception):
    def __init__(self, status, code, detail, **values):
        super().__init__(detail)
        self.body = dict(status=status, code=code, detail=detail, **values)


def check(condition, message="Invalid request.", code="invalid", status=400, **extra):
    if not condition:
        raise Problem(status, code, message, **extra)


def number(n, lo=0, hi=MAX):
    check(
        type(n) is int and lo <= n <= hi,
        "Amount or setting outside its allowed range.",
        "range",
        422,
    )
    return n


def fields(obj, *keys):
    check(type(obj) is dict and set(obj) == set(keys))


def text(value, size=80):
    check(isinstance(value, str) and 0 < len(value.strip()) <= size)
    return value.strip()


@contextmanager
def transaction(path):
    db = sqlite3.connect(path, timeout=8, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()  # rolls back incomplete operations


PASSKEYS = """CREATE TABLE IF NOT EXISTS passkeys(actor TEXT REFERENCES people,rp TEXT,credential BLOB UNIQUE,pub BLOB,counter INTEGER,PRIMARY KEY(actor,rp))"""


def migrate(path, rp):
    """Passkeys are scoped to the site that registered them (tailnet or Cloudflare)."""
    with transaction(path) as db:
        db.execute(PASSKEYS)
        db.execute(
            "INSERT OR IGNORE INTO passkeys SELECT id,?,credential,pub,counter FROM people WHERE credential IS NOT NULL",
            (rp,),
        )


SCHEMA = """
CREATE TABLE household(zone TEXT, rehearsal INTEGER CHECK(rehearsal=1));
CREATE TABLE children(id TEXT PRIMARY KEY,name TEXT,revision INTEGER,profile TEXT);
CREATE TABLE policies(child TEXT REFERENCES children,day TEXT,data TEXT,actor TEXT,created INTEGER,
 PRIMARY KEY(child,day));
CREATE TABLE accounts(child TEXT REFERENCES children,jar TEXT,units TEXT,through_day TEXT,
 PRIMARY KEY(child,jar));
CREATE TABLE journal(seq INTEGER PRIMARY KEY,child TEXT REFERENCES children,jar TEXT,units TEXT,
 kind TEXT,at INTEGER,day TEXT,bps INTEGER,actor TEXT,card TEXT,request TEXT,reason TEXT);
CREATE UNIQUE INDEX one_close ON journal(child,jar,day) WHERE kind='interest';
CREATE UNIQUE INDEX one_post ON journal(request,kind) WHERE kind IN ('deposit','withdraw','reversal');
CREATE TRIGGER fixed_entries BEFORE UPDATE ON journal BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER keep_entries BEFORE DELETE ON journal BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TABLE cards(id TEXT PRIMARY KEY,child TEXT REFERENCES children,pub BLOB UNIQUE,created INTEGER,
 revoked INTEGER,reason TEXT);
CREATE UNIQUE INDEX one_card ON cards(child) WHERE revoked IS NULL;
CREATE TABLE requests(id TEXT PRIMARY KEY,child TEXT REFERENCES children,card TEXT REFERENCES cards,
 actor TEXT,jar TEXT,direction TEXT,amount INTEGER,before INTEGER,after INTEGER,rev INTEGER,
 state TEXT,created INTEGER,expiry INTEGER,receipt TEXT UNIQUE,posted INTEGER,posted_rev INTEGER,
 offer BLOB,challenge BLOB,decision BLOB);
CREATE UNIQUE INDEX one_unresolved ON requests(child) WHERE state IN ('requested','posted');
CREATE TABLE events(id INTEGER PRIMARY KEY,at INTEGER,actor TEXT,action TEXT,target TEXT,detail TEXT);
CREATE TABLE operations(actor TEXT,key TEXT,input TEXT,result TEXT,status INTEGER,PRIMARY KEY(actor,key));
CREATE TABLE people(id TEXT PRIMARY KEY,login TEXT UNIQUE,role TEXT,credential BLOB UNIQUE,pub BLOB,counter INTEGER,disabled INTEGER DEFAULT 0);
CREATE TABLE passkeys(actor TEXT REFERENCES people,rp TEXT,credential BLOB UNIQUE,pub BLOB,counter INTEGER,PRIMARY KEY(actor,rp));
CREATE TABLE sessions(id TEXT PRIMARY KEY,actor TEXT REFERENCES people,access TEXT UNIQUE,expires INTEGER,
 refresh TEXT UNIQUE,idle INTEGER,csrf TEXT,kind TEXT,created INTEGER,revoked INTEGER);
CREATE TABLE used_refresh(hash TEXT PRIMARY KEY,session TEXT);
CREATE TABLE tickets(hash TEXT PRIMARY KEY,kind TEXT,login TEXT,expires INTEGER,data TEXT);
"""


def setup(path, zone, people, owner, now):
    # Only an explicit first-run setup can supply practice opening entries.
    with transaction(path) as db:
        check(
            not db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchone()
        )
        db.executescript("BEGIN IMMEDIATE;" + SCHEMA)
        db.execute("INSERT INTO household VALUES (?,1)", (zone,))
        db.execute(
            "INSERT INTO people(id,login,role) VALUES (?,?,'owner')", (uid(), owner)
        )
        ledger = Ledger(db, now)
        start = (ledger.today - timedelta(days=1)).isoformat()
        for index, person in enumerate(people):
            cid = uid()
            pet = dict(
                species=("fox", "frog")[index % 2],
                color=("orange", "lime")[index % 2],
                nickname="",
                accessory="scarf",
                external=None,
            )
            db.execute(
                "INSERT INTO children VALUES (?,?,1,?)",
                (cid, text(person["name"]), dump(pet)),
            )
            rules = dict(
                effectiveDate=ledger.day,
                timeZone=zone,
                replacementFeeCents=0,
                accounts=[
                    dict(
                        account=j,
                        annualBps=r,
                        donationsOnly=j == "give",
                        windowSeconds=30 * DAY if j == "grow" else 0,
                    )
                    for j, r in zip(JARS, (200, 600, 800))
                ],
            )
            db.execute(
                "INSERT INTO policies VALUES (?,?,?,?,?)",
                (cid, ledger.day, dump(rules), "setup", now),
            )
            for j in JARS:
                db.execute("INSERT INTO accounts VALUES (?,?,'0',?)", (cid, j, start))
                ledger.entry(
                    cid,
                    j,
                    number(person[j]) * UNIT,
                    "opening",
                    "setup",
                    reason="Practice opening balance",
                )


class Ledger:
    def __init__(self, db, now):
        self.db, self.now = db, int(now)
        self.zone = ZoneInfo(
            self.one("SELECT zone FROM household WHERE rehearsal=1")[0]
        )
        self.today = datetime.fromtimestamp(self.now, self.zone).date()
        self.day = self.today.isoformat()

    def sql(self, query, *params):
        return self.db.execute(query, params)

    def one(self, query, *params):
        row = self.sql(query, *params).fetchone()
        check(row is not None, "Record unavailable.", "missing", 404)
        return row

    def event(self, actor, name, target, detail=""):
        self.sql(
            "INSERT INTO events(at,actor,action,target,detail) VALUES(?,?,?,?,?)",
            self.now,
            actor,
            name,
            target,
            detail,
        )

    def policy(self, child, day=None):
        return json.loads(
            self.one(
                "SELECT data FROM policies WHERE child=? AND day<=? ORDER BY day DESC LIMIT 1",
                child,
                day or self.day,
            )[0]
        )

    def units(self, c, j):
        return int(
            self.one("SELECT units FROM accounts WHERE child=? AND jar=?", c, j)[0]
        )

    def entry(
        self,
        c,
        j,
        delta,
        kind,
        actor,
        card=None,
        req=None,
        reason="",
        day=None,
        bps=None,
    ):
        total = self.units(c, j) + delta
        check(
            0 <= total and total // UNIT <= MAX,
            "Balance needs manual review.",
            "balance",
            422,
        )
        self.sql(
            "INSERT INTO journal(child,jar,units,kind,at,day,bps,actor,card,request,reason) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            c,
            j,
            str(delta),
            kind,
            self.now,
            day or self.day,
            bps,
            actor,
            card,
            req,
            reason,
        )
        self.sql(
            "UPDATE accounts SET units=? WHERE child=? AND jar=?", str(total), c, j
        )

    def bump(self, c):
        self.sql("UPDATE children SET revision=revision+1 WHERE id=?", c)
        self.sql(
            "UPDATE requests SET state='stale' WHERE child=? AND state='requested'", c
        )

    @staticmethod
    def interest(units, bps):
        return (units * bps + 1825000) // 3650000

    def catch_up(self):
        self.sql(
            "UPDATE requests SET state='expired' WHERE state='requested' AND expiry<=?",
            self.now,
        )
        changed = set()
        for a in self.sql(
            "SELECT * FROM accounts WHERE through_day<?",
            (self.today - timedelta(days=1)).isoformat(),
        ).fetchall():
            c, j = a["child"], a["jar"]
            d = date.fromisoformat(a["through_day"]) + timedelta(days=1)
            while d < self.today:
                day = d.isoformat()
                rate = next(
                    p["annualBps"]
                    for p in self.policy(c, day)["accounts"]
                    if p["account"] == j
                )
                amount = self.interest(self.units(c, j), rate)
                self.entry(c, j, amount, "interest", "daily", day=day, bps=rate)
                self.sql(
                    "UPDATE accounts SET through_day=? WHERE child=? AND jar=?",
                    day,
                    c,
                    j,
                )
                d += timedelta(days=1)
                changed.add(c)
        for c in changed:
            self.bump(c)

    def account(self, c, rule):
        j = rule["account"]
        t = self.one(
            """SELECT max(posted) FROM requests WHERE child=? AND jar=? AND
                  direction='withdraw' AND state IN ('posted','exchanged')""",
            c,
            j,
        )[0]
        unlock = t + rule["windowSeconds"] if t is not None else 0
        return {
            **rule,
            "balanceCents": self.units(c, j) // UNIT,
            "nextWithdrawalAt": iso(unlock) if unlock > self.now else None,
        }

    def child(self, c):
        row = self.one("SELECT * FROM children WHERE id=?", c)
        current = self.sql(
            "SELECT id FROM requests WHERE child=? AND state IN ('requested','posted')",
            c,
        ).fetchone()
        return dict(
            childId=c,
            displayName=row["name"],
            revision=row["revision"],
            accounts=[self.account(c, r) for r in self.policy(c)["accounts"]],
            unresolved=self.request(current[0]) if current else None,
        )

    def family(self, actor):
        return dict(
            actorId=actor["id"],
            role=actor["role"],
            children=[
                self.child(r[0])
                for r in self.sql("SELECT id FROM children ORDER BY rowid")
            ],
        )

    def details(self, c):
        card = self.sql(
            "SELECT id FROM cards WHERE child=? AND revoked IS NULL", c
        ).fetchone()
        history = self.sql(
            """SELECT kind,jar,units,day,at,reason FROM journal WHERE child=?
                            ORDER BY seq DESC LIMIT 60""",
            c,
        )
        return dict(
            rehearsal=True,
            cardId=card[0] if card else None,
            profile=json.loads(
                self.one("SELECT profile FROM children WHERE id=?", c)[0]
            ),
            rules=self.policy(c),
            nextRules=[
                json.loads(row[0])
                for row in self.sql(
                    "SELECT data FROM policies WHERE child=? AND day>? ORDER BY day",
                    c,
                    self.day,
                )
            ],
            history=[
                dict(
                    kind=r["kind"],
                    account=r["jar"],
                    day=r["day"],
                    at=iso(r["at"]),
                    cents=int(r["units"]) / UNIT,
                    reason=r["reason"],
                )
                for r in history
            ],
        )

    def rules(self, c, body, actor):
        fields(body, "effectiveDate", "accounts", "timeZone", "replacementFeeCents")
        check(body["timeZone"] == self.zone.key, "Use the household time zone.")
        d = date.fromisoformat(body["effectiveDate"])
        check(
            d > self.today and d.isoformat() == body["effectiveDate"],
            "Choose a future date.",
        )
        number(body["replacementFeeCents"], 0, 999999)
        check(type(body["accounts"]) is list and len(body["accounts"]) == 3)
        for a in body["accounts"]:
            fields(a, "account", "annualBps", "windowSeconds", "donationsOnly")
            number(a["annualBps"], 0, 10000)
            number(a["windowSeconds"], 0, 31536000)
            check(type(a["donationsOnly"]) is bool)
        check({a["account"] for a in body["accounts"]} == set(JARS))
        self.child(c)
        self.sql(
            "INSERT INTO policies VALUES (?,?,?,?,?) ON CONFLICT(child,day) DO UPDATE SET data=excluded.data, actor=excluded.actor,created=excluded.created",
            c,
            d.isoformat(),
            dump(body),
            actor,
            self.now,
        )
        self.event(actor, "rules", c, dump(body))
        self.bump(c)
        return body

    def profile(self, c, body, actor):
        fields(body, "nickname", "species", "color", "accessory", "external")
        check(type(body["nickname"]) is str and len(body["nickname"]) <= 16)
        check(body["species"] in ("fox", "frog", "dragon"))
        for k in ("color", "accessory"):
            text(body[k], 24)
        if body["external"] is not None:
            fields(body["external"], "balanceCents", "asOf")
            number(body["external"]["balanceCents"])
            check(date.fromisoformat(body["external"]["asOf"]) <= self.today)
        self.child(c)
        self.sql("UPDATE children SET profile=? WHERE id=?", dump(body), c)
        self.bump(c)
        self.event(actor, "profile", c)
        return body

    def request(self, rid):
        r = self.one("SELECT * FROM requests WHERE id=?", rid)
        data = dict(
            requestId=rid,
            childId=r["child"],
            cardId=r["card"],
            initiatorId=r["actor"],
            account=r["jar"],
            amountCents=r["amount"],
            direction=r["direction"],
            revision=r["rev"],
            state=r["state"],
            beforeCents=r["before"],
            afterCents=r["after"],
            expiresAt=iso(r["expiry"]),
        )
        if r["receipt"]:
            data.update(
                receiptId=r["receipt"],
                postedAt=iso(r["posted"]),
                revision=r["posted_rev"],
            )
        return data

    def validate(self, c, j, direction, amount):
        number(amount, 1, 999999)
        check(j in JARS and direction in ("deposit", "withdraw"))
        account = next(a for a in self.child(c)["accounts"] if a["account"] == j)
        before = account["balanceCents"]
        if direction == "withdraw":
            check(
                not account["nextWithdrawalAt"],
                "This account is still in its withdrawal window.",
                "cooldown",
                422,
            )
            check(before >= amount, "Insufficient funds.", "insufficient", 422)
        after = before + (amount if direction == "deposit" else -amount)
        number(after)
        return before, after

    def available_child(self, c):
        child = self.child(c)
        if child["unresolved"]:
            raise Problem(
                409,
                "unresolved",
                "Finish the current exchange first.",
                existingRequestId=child["unresolved"]["requestId"],
            )
        return child

    def deposit(self, actor, body):
        """An adult has already received the cash. No outstanding handoff or card."""
        return self.cash(actor, body, "deposit")

    def withdraw(self, actor, body):
        """An adult has already handed over the cash. Recorded without a card."""
        return self.cash(actor, body, "withdraw")

    def cash(self, actor, body, direction):
        flag = "cashReceived" if direction == "deposit" else "cashGiven"
        fields(body, "childId", "account", "amountCents", "revision", flag, "note")
        check(
            body[flag] is True,
            "Confirm receipt of the cash first."
            if direction == "deposit"
            else "Confirm the cash was handed over first.",
        )
        check(
            isinstance(body["note"], str) and len(body["note"]) <= 160,
            "Check the note.",
        )
        c, j, amount = body["childId"], body["account"], body["amountCents"]
        child = self.available_child(c)
        revision = number(body["revision"], 1)
        check(
            revision == child["revision"],
            "Balance changed. Refresh and check recent activity.",
            "stale",
            409,
        )
        before, after = self.validate(c, j, direction, amount)
        rid, receipt = uid(), uid()
        self.sql(
            """INSERT INTO requests(id,child,actor,jar,direction,amount,before,after,rev,
                state,created,expiry,receipt,posted,posted_rev)
                VALUES(?,?,?,?,?,?,?,?,?,'exchanged',?,?,?,?,?)""",
            rid,
            c,
            actor,
            j,
            direction,
            amount,
            before,
            after,
            revision,
            self.now,
            self.now,
            receipt,
            self.now,
            revision + 1,
        )
        delta = amount * UNIT if direction == "deposit" else -amount * UNIT
        self.entry(
            c, j, delta, direction, actor, req=rid, reason=body["note"].strip()
        )
        self.bump(c)
        self.event(actor, "cash_received" if direction == "deposit" else "cash_given", rid)
        return self.request(rid)

    def quote(self, actor, body):
        fields(body, "childId", "account", "direction", "amountCents")
        c, j, d, a = (
            body[k] for k in ("childId", "account", "direction", "amountCents")
        )
        child = self.available_child(c)
        before, after = self.validate(c, j, d, a)
        card = self.sql(
            "SELECT id FROM cards WHERE child=? AND revoked IS NULL", c
        ).fetchone()
        check(card, "Pair the assigned card first.", "unpaired", 409)
        rid = uid()
        self.sql(
            """INSERT INTO requests(id,child,card,actor,jar,direction,amount,before,after,rev,
                 state,created,expiry) VALUES(?,?,?,?,?,?,?,?,?,?,'requested',?,?)""",
            rid,
            c,
            card[0],
            actor,
            j,
            d,
            a,
            before,
            after,
            child["revision"],
            self.now,
            self.now + 90,
        )
        self.event(actor, "quote", rid)
        return self.request(rid)

    def decide(self, r, approve, digest):
        # Called only after the card signature and its pinned offer have been verified.
        c, j, rid = r["child"], r["jar"], r["id"]
        check(
            r["state"] == "requested" and r["expiry"] > self.now,
            "Offer is no longer current.",
            "expired",
            410,
        )
        check(self.child(c)["revision"] == r["rev"], "Balance changed.", "stale", 409)
        check(
            self.validate(c, j, r["direction"], r["amount"])
            == (r["before"], r["after"])
        )
        if approve:
            self.entry(
                c,
                j,
                (r["after"] - r["before"]) * UNIT,
                r["direction"],
                r["actor"],
                r["card"],
                rid,
            )
            self.sql(
                "UPDATE requests SET state='posted',receipt=?,posted=?,posted_rev=?,decision=? WHERE id=?",
                uid(),
                self.now,
                r["rev"] + 1,
                digest,
                rid,
            )
            self.bump(c)
        else:
            self.sql(
                "UPDATE requests SET state='declined',decision=? WHERE id=?",
                digest,
                rid,
            )
        self.event(r["card"], "accept" if approve else "decline", rid)

    def finish(self, rid, action, person, body):
        r = self.one("SELECT * FROM requests WHERE id=?", rid)
        actor = person["id"]
        check(
            (person["role"] == "owner" if action == "reverse" else actor == r["actor"]),
            "Only the responsible parent can do that.",
            "forbidden",
            403,
        )
        check(
            r["state"] == ("requested" if action == "cancel" else "posted"),
            "Check the current receipt.",
            "conflict",
            409,
        )
        reason = ""
        if action == "reverse":
            fields(body, "reason")
            reason = text(body["reason"], 250)
            c, j = r["child"], r["jar"]
            delta = (r["before"] - r["after"]) * UNIT
            # One unresolved exchange per child. Only daily closes can follow this posting.
            adjusted = self.units(c, j)
            closes = self.sql(
                "SELECT units,bps FROM journal WHERE child=? AND jar=? AND kind='interest' AND seq>(SELECT seq FROM journal WHERE request=? AND kind IN ('deposit','withdraw')) ORDER BY seq",
                c,
                j,
                rid,
            ).fetchall()
            adjusted += delta - sum(int(cl["units"]) for cl in closes)
            check(adjusted >= 0, "Manual reconciliation required.", "reconcile", 409)
            for cl in closes:
                adjusted += self.interest(adjusted, cl["bps"])
            interest_delta = adjusted - self.units(c, j) - delta
            self.entry(c, j, delta, "reversal", actor, r["card"], rid, reason)
            if interest_delta:
                self.entry(
                    c,
                    j,
                    interest_delta,
                    "interest correction",
                    actor,
                    r["card"],
                    rid,
                    reason,
                )
            self.bump(c)
        state = {"cancel": "cancelled", "reverse": "reversed", "exchange": "exchanged"}[
            action
        ]
        self.sql("UPDATE requests SET state=? WHERE id=?", state, rid)
        self.event(actor, state, rid, reason)
        return self.request(rid)
