"""Durable local USD ledger. SQLite transactions reserve funds before API dispatch.

Only guarded calls sharing this database are covered; this is not an account balance.
Amounts are integer nano-USD, rounded up per charge. No prompts or credentials stored.
"""
import argparse
from contextlib import closing, contextmanager
from contextvars import ContextVar
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid

SCALE = 1_000_000_000
TOTAL_LIMIT = 200 * SCALE
LAUNCH_ID = uuid.uuid4().hex
_launch_id = ContextVar("budget_launch_id", default=None)


@contextmanager
def launch_scope(launch_id):
    """Carry the coordinator identity into spawned workers without new ceilings."""
    token = _launch_id.set(launch_id)
    try:
        yield
    finally:
        _launch_id.reset(token)


def current_launch_id():
    return _launch_id.get() or LAUNCH_ID

# Standard global endpoint, text + custom function tools, 30m cache only.
# Verified 2026-10-27: https://developers.openai.com/api/docs/pricing
# Model pages: /api/docs/models/gpt-6-luna and /api/docs/models/gpt-6.1-sol
RATES = {'gpt-6-luna': ('0.10', '0.01', '0.50'),
         'gpt-6.1-sol': ('2.00', '0.10', '10.00')}
PRICE_VERSION = '2026-10-27-standard-30m-' + hashlib.sha256(
    json.dumps(RATES, sort_keys=True).encode()).hexdigest()[:12]
MAX_INPUT = 1_050_000
MAX_OUTPUT = 128_000


class BudgetError(RuntimeError):
    """Fail closed before spending or when usage cannot be safely reconciled."""


def amount(value):
    try:
        d = Decimal(str(value))
    except Exception as e:
        raise BudgetError('invalid USD amount') from e
    if not d.is_finite() or d < 0:
        raise BudgetError('USD amounts must be finite and nonnegative')
    return int((d * SCALE).to_integral_value(rounding=ROUND_CEILING))


def ledger_path():
    raw = os.environ.get('COMPANION_BUDGET_DB')
    if not raw or not Path(raw).is_absolute():
        raise BudgetError('Set COMPANION_BUDGET_DB to the shared absolute ledger path; see docs/BUDGET.md')
    return Path(raw)


class Ledger:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else ledger_path()

    def connect(self):
        # mode=rw prevents a typo/missing ledger from silently resetting the budget.
        db = sqlite3.connect(self.path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def initialize(self, opening_spend):
        opening = amount(opening_spend)
        if opening > TOTAL_LIMIT:
            raise BudgetError('opening spend exceeds $200')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(self.connect()) as db, db:
            db.executescript('''
                CREATE TABLE budget (id INTEGER PRIMARY KEY CHECK(id=1), limit_n INTEGER NOT NULL,
                  opening_n INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE calls (id TEXT PRIMARY KEY, launch_id TEXT NOT NULL, model TEXT NOT NULL,
                  price_version TEXT NOT NULL, reserved_n INTEGER NOT NULL, charged_n INTEGER,
                  status TEXT NOT NULL, usage_json TEXT, response_id TEXT,
                  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT);
                CREATE TABLE reconciliations (id INTEGER PRIMARY KEY, call_id TEXT NOT NULL,
                  amount_n INTEGER NOT NULL, evidence_ref TEXT NOT NULL,
                  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            ''')
            db.execute('INSERT INTO budget(id,limit_n,opening_n) VALUES(1,?,?)', (TOTAL_LIMIT, opening))

    @staticmethod
    def _status(db):
        b = db.execute('SELECT * FROM budget WHERE id=1').fetchone()
        if b is None or b['limit_n'] != TOTAL_LIMIT:
            raise BudgetError('ledger policy mismatch; do not reset the ledger')
        row = db.execute('SELECT COALESCE(SUM(charged_n),0) spent, '
                         'COALESCE(SUM(CASE WHEN charged_n IS NULL THEN reserved_n ELSE 0 END),0) held '
                         'FROM calls').fetchone()
        spent = b['opening_n'] + row['spent']
        return {'limit_usd': b['limit_n']/SCALE, 'spent_usd': spent/SCALE,
                'reserved_usd': row['held']/SCALE,
                'available_usd': (b['limit_n']-spent-row['held'])/SCALE,
                'pricing_version': PRICE_VERSION}

    def status(self, details=True):
        with closing(self.connect()) as db:
            result = self._status(db)
            if not details:
                return result
            result['unsettled'] = [dict(r) for r in db.execute(
                "SELECT id,launch_id,model,status,reserved_n FROM calls WHERE charged_n IS NULL")]
            result['launches'] = [dict(r) for r in db.execute(
                'SELECT launch_id,COUNT(*) calls,SUM(COALESCE(charged_n,0))/1000000000.0 spent_usd, '
                'SUM(CASE WHEN charged_n IS NULL THEN reserved_n ELSE 0 END)/1000000000.0 reserved_usd '
                'FROM calls GROUP BY launch_id')]
            return result

    def reserve(self, model, max_output, launch_id=None):
        launch_id = launch_id or current_launch_id()
        if model not in RATES:
            raise BudgetError('model has no verified budget pricing; live call blocked')
        if type(max_output) is not int or not 0 < max_output <= MAX_OUTPUT:
            raise BudgetError('invalid max_output_tokens')
        # Entire model window at long-context cache-write rate. Conservative, not a
        # chars/4 guess; unused reservation is released immediately after settlement.
        pin, _, pout = map(Decimal, RATES[model])
        reserve = amount((MAX_INPUT * pin * 2 * Decimal('1.25') +
                          max_output * pout * Decimal('1.5')) / 1_000_000)
        cap = amount(os.environ.get('COMPANION_LAUNCH_BUDGET_USD', '10'))
        if not 0 < cap <= TOTAL_LIMIT:
            raise BudgetError('launch budget must be >0 and <=200 USD')
        call_id = uuid.uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._status(db)
            b = db.execute('SELECT * FROM budget WHERE id=1').fetchone()
            used = db.execute('SELECT COALESCE(SUM(COALESCE(charged_n,reserved_n)),0) FROM calls').fetchone()[0]
            launch_used = db.execute('SELECT COALESCE(SUM(COALESCE(charged_n,reserved_n)),0) '
                                     'FROM calls WHERE launch_id=?', (launch_id,)).fetchone()[0]
            if used + b['opening_n'] + reserve > b['limit_n'] or launch_used + reserve > cap:
                raise BudgetError('insufficient global or launch budget including in-flight/uncertain calls')
            db.execute('INSERT INTO calls(id,launch_id,model,price_version,reserved_n,status) VALUES(?,?,?,?,?,?)',
                       (call_id, launch_id, model, PRICE_VERSION, reserve, 'pending'))
        return call_id

    def uncertain(self, call_id):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE calls SET status='uncertain',updated_at=CURRENT_TIMESTAMP "
                       'WHERE id=? AND charged_n IS NULL', (call_id,))

    def settle(self, call_id, usage, response_id=None):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM calls WHERE id=?', (call_id,)).fetchone()
            if row is None:
                raise BudgetError('unknown reservation')
            if row['price_version'] != PRICE_VERSION:
                raise BudgetError('pricing changed since reservation; reconcile explicitly')
            cost = usage_cost(row['model'], usage)
            encoded = json.dumps(usage, sort_keys=True)
            if row['charged_n'] is not None:
                if row['charged_n'] == cost and row['usage_json'] == encoded:
                    return cost / SCALE
                raise BudgetError('conflicting duplicate settlement')
            db.execute("UPDATE calls SET charged_n=?,status='settled',usage_json=?,response_id=?,"
                       'updated_at=CURRENT_TIMESTAMP WHERE id=?', (cost, encoded, response_id, call_id))
        # Retain the actual amount even if provider behavior violates the reservation.
        if cost > row['reserved_n']:
            raise BudgetError('charge exceeded reservation; stop and reconcile provider billing')
        return cost / SCALE

    def reconcile(self, call_id, usd, evidence):
        if not evidence.strip():
            raise BudgetError('a non-secret billing evidence reference is required')
        value = amount(usd)
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM calls WHERE id=?', (call_id,)).fetchone()
            if row is None or row['charged_n'] is not None:
                raise BudgetError('only unsettled calls can be reconciled')
            db.execute("UPDATE calls SET charged_n=?,status='reconciled',updated_at=CURRENT_TIMESTAMP WHERE id=?",
                       (value, call_id))
            db.execute('INSERT INTO reconciliations(call_id,amount_n,evidence_ref) VALUES(?,?,?)',
                       (call_id,value,evidence))


def usage_cost(model, usage):
    """Nano-USD from reported usage; input/cache writes/reads are disjoint subsets."""
    if model not in RATES or not isinstance(usage, dict):
        raise BudgetError('unknown model or missing usage')
    names = ('input_tokens','cached_tokens','cache_write_tokens','output_tokens','reasoning_tokens')
    if any(type(usage.get(k)) is not int or usage[k] < 0 for k in names):
        raise BudgetError('missing or invalid token usage; reservation retained')
    i,c,w,o,r = (usage[k] for k in names)
    if c+w > i or r > o or i > MAX_INPUT or o > MAX_OUTPUT:
        raise BudgetError('inconsistent token usage; reservation retained')
    pin,pc,pout = map(Decimal,RATES[model])
    if i > 272_000:
        pin *= 2; pc *= 2; pout *= Decimal('1.5')
    return amount(((i-c-w)*pin+c*pc+w*pin*Decimal('1.25')+o*pout)/1_000_000)


def report(ledger):
    s = ledger.status(details=False)
    print(f"[budget] spent=${s['spent_usd']:.6f} reserved=${s['reserved_usd']:.6f} "
          f"available=${s['available_usd']:.6f} / $200 (local ledger)", file=sys.stderr)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init'); init.add_argument('--opening-spend',required=True)
    sub.add_parser('status')
    rec=sub.add_parser('reconcile'); rec.add_argument('call_id'); rec.add_argument('--usd',required=True)
    rec.add_argument('--evidence',required=True)
    args=p.parse_args(argv)
    from dotenv import find_dotenv, load_dotenv
    load_dotenv(find_dotenv(usecwd=True))
    try:
        ledger=Ledger()
        if args.command=='init': ledger.initialize(args.opening_spend)
        if args.command=='reconcile': ledger.reconcile(args.call_id,args.usd,args.evidence)
        print(json.dumps(ledger.status(),indent=2))
    except (BudgetError,sqlite3.Error,OSError) as e:
        p.exit(2,f'Budget unavailable: {e}\n')

if __name__=='__main__':
    main()
