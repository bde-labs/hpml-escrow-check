import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional, Tuple

MAX_BYTES = 1000000
MAX_JSON_DEPTH = 64
_NESTING_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\[\s\S])*(?:"|\\?$)|[\[\]{}]')


def _check_json_depth(text):
    depth = 0
    for match in _NESTING_TOKEN_RE.finditer(text):
        token = match.group(0)
        if token == '[' or token == '{':
            depth += 1
            if depth > MAX_JSON_DEPTH:
                fail('nested too deep')
        elif token == ']' or token == '}':
            if depth > 0:
                depth -= 1

class InputError(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)

@dataclass(frozen=True)
class Creditor:
    kind: str
    assets: Decimal
    first_liens: int
    rural: bool
    own_escrow: bool

@dataclass(frozen=True)
class Stated:
    hpml: Optional[bool] = None
    escrow_required: Optional[bool] = None
    escrow_established: Optional[bool] = None
    appraisal_required: Optional[bool] = None
    escrow_cancel_earliest: Optional[date] = None
    escrow_cancel_request_date: Optional[date] = None
    unpaid_principal: Optional[Decimal] = None
    original_value: Optional[Decimal] = None
    delinquent: Optional[bool] = None

@dataclass(frozen=True)
class Loan:
    apr: Decimal
    apor: Decimal
    lien: str
    amount: Decimal
    conforming_limit: Decimal
    rate_set_date: date
    consummation_date: date
    purpose_flags: Tuple[str, ...]
    condo_master_policy: bool
    qualified_mortgage: bool
    streamlined_refi: bool
    creditor: Optional[Creditor]
    commitment_to_buyer_qualifies: bool
    stated: Stated

def key(k):
    return json.dumps(k)

def fail(message):
    raise InputError(message)

def pairs(items):
    result = {}
    for k, v in items:
        if k in result:
            fail('duplicate key ' + key(k))
        result[k] = v
    return result

def number(k, v, rate=False, positive=False):
    pattern = r'[0-9]{1,2}\.[0-9]{3}' if rate else r'(0|[1-9][0-9]{0,11})(\.[0-9]{2})?'
    if not isinstance(v, str) or not re.fullmatch(pattern, v):
        fail(key(k) + (' must be a string like "7.125" (three decimals)' if rate else ' must be a string like "250000.00" (no commas)'))
    value = Decimal(v)
    if positive and value <= 0:
        fail(key(k) + ' must be more than 0')
    return value

def day(k, v):
    if not isinstance(v, str):
        fail(key(k) + ' must be a date string')
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', v):
        fail(key(k) + ': not a date; write YYYY-MM-DD')
    try:
        result = date.fromisoformat(v)
    except ValueError:
        fail(key(k) + ': not a real calendar date')
    if not date(2000, 1, 1) <= result <= date(2099, 12, 31):
        fail(key(k) + ': outside the supported range 2000-01-01 to 2099-12-31')
    return result

def boolean(k, v):
    if type(v) is not bool:
        fail(key(k) + ' must be true or false')
    return v

def creditor(v):
    if not isinstance(v, dict):
        fail('"creditor" must be an object')
    if len(v) != 1 or next(iter(v)) not in ('small_creditor', 'idi'):
        fail('"creditor" must have exactly one key: "small_creditor" or "idi"')
    kind, inner = next(iter(v.items()))
    if not isinstance(inner, dict):
        fail(key(kind) + ' must be an object')
    count = 'first_liens_sold_prev_year' if kind == 'small_creditor' else 'first_liens_prev_year'
    keys = ('assets', count, 'rural_or_underserved_prev_year', 'maintains_own_escrow')
    for k in inner:
        if k not in keys:
            fail('unknown key ' + key(k) + ' in ' + key(kind))
    for k in keys:
        if k not in inner:
            fail('missing ' + key(k) + ' in ' + key(kind))
    assets = number('assets', inner['assets'])
    n = inner[count]
    if type(n) is not int or not 0 <= n <= 1000000000:
        fail(key(count) + ' must be a whole number from 0 to 1000000000')
    return Creditor(kind, assets, n, boolean(keys[2], inner[keys[2]]), boolean(keys[3], inner[keys[3]]))

def stated(v):
    if not isinstance(v, dict):
        fail('"stated" must be an object')
    keys = Stated.__dataclass_fields__
    for k in v:
        if k not in keys:
            fail('unknown key ' + key(k) + ' in "stated"')
    parsed = {}
    for k, value in v.items():
        if k in ('hpml', 'escrow_required', 'escrow_established', 'appraisal_required', 'delinquent'):
            parsed[k] = boolean(k, value)
        elif k.startswith('escrow_cancel_'):
            parsed[k] = day(k, value)
        else:
            parsed[k] = number(k, value, positive=k == 'original_value')
    group = ('escrow_cancel_request_date', 'unpaid_principal', 'original_value', 'delinquent')
    if 0 < sum(k in v for k in group) < 4:
        fail('cancellation fields must come together: ' + ', '.join(map(key, group)))
    return Stated(**parsed)

def load_loan(data):
    if len(data) > MAX_BYTES:
        fail('larger than 1000000 bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        fail('not UTF-8')
    _check_json_depth(text)
    try:
        obj = json.loads(text, object_pairs_hook=pairs,
                         parse_constant=lambda _: fail('NaN and Infinity are not JSON'))
    except (json.JSONDecodeError, ValueError):
        fail('not valid JSON')
    except RecursionError:
        fail('nested too deep')
    if not isinstance(obj, dict):
        fail('top level must be an object')
    required = ('apr', 'apor', 'lien', 'amount', 'conforming_limit', 'rate_set_date', 'consummation_date')
    allowed = required + ('purpose_flags', 'condo_master_policy', 'qualified_mortgage', 'streamlined_refi', 'creditor', 'commitment_to_buyer_qualifies', 'stated')
    for k in obj:
        if k not in allowed:
            fail('unknown key ' + key(k))
    for k in required:
        if k not in obj:
            fail('missing ' + key(k))
    apr = number('apr', obj['apr'], rate=True)
    apor = number('apor', obj['apor'], rate=True)
    lien = obj['lien']
    if lien not in ('first', 'subordinate'):
        fail('"lien" must be "first" or "subordinate"')
    amount = number('amount', obj['amount'], positive=True)
    limit = number('conforming_limit', obj['conforming_limit'], positive=True)
    rate_date = day('rate_set_date', obj['rate_set_date'])
    closing = day('consummation_date', obj['consummation_date'])
    flags = obj.get('purpose_flags', [])
    if not isinstance(flags, list):
        fail('"purpose_flags" must be a list')
    seen = []
    for flag in flags:
        if not isinstance(flag, str) or flag not in ('coop', 'initial_construction', 'bridge_12_months_or_less', 'reverse', 'pace', 'mobile_home_boat_trailer'):
            fail('unknown purpose flag ' + key(flag))
        if flag in seen:
            fail('repeated purpose flag ' + key(flag))
        seen.append(flag)
    bools = [boolean(k, obj.get(k, False)) for k in ('condo_master_policy', 'qualified_mortgage', 'streamlined_refi')]
    cred = creditor(obj['creditor']) if 'creditor' in obj else None
    commitment = boolean('commitment_to_buyer_qualifies', obj.get('commitment_to_buyer_qualifies', True))
    st = stated(obj['stated']) if 'stated' in obj else Stated()
    if rate_date > closing:
        fail('"rate_set_date" is after "consummation_date"')
    if st.escrow_cancel_request_date is not None and st.escrow_cancel_request_date < closing:
        fail('"escrow_cancel_request_date" is before "consummation_date"')
    return Loan(apr, apor, lien, amount, limit, rate_date, closing, tuple(seen), *bools, cred, commitment, st)
