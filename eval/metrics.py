"""Metrics for every stage. Pure Python; rapidfuzz is used when installed."""
import math, re, unicodedata
from collections import Counter, defaultdict

try:
    from rapidfuzz.distance import Levenshtein as _lev
    from rapidfuzz import fuzz as _fuzz
except ImportError:                                   # slower fallback
    _lev = _fuzz = None


def norm(s):
    """Lowercase, unify unicode, collapse spaces and punctuation."""
    s = unicodedata.normalize('NFKC', str(s or '')).lower()
    s = re.sub(r'[‘’“”]', "'", s)
    s = re.sub(r'[^\w\s/.:-]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def edit_distance(a, b):
    if _lev:
        return _lev.distance(a, b)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(hyp, ref, cap=4000):
    """Character error rate of hyp against ref, on normalised text.
    Long texts are capped so the fallback stays fast."""
    h, r = norm(hyp)[:cap], norm(ref)[:cap]
    return edit_distance(h, r) / max(1, len(r))


def quote_found(quote, text, threshold=90):
    """Is the quote in the text, allowing small OCR or spacing differences?"""
    q, t = norm(quote), norm(text)
    if not q:
        return False
    if q in t:
        return True
    if _fuzz:
        return _fuzz.partial_ratio(q, t) >= threshold
    return False


def macro_f1(gold, pred):
    """gold, pred: lists of labels in the same order."""
    labels = set(gold) | set(pred)
    tp, fp, fn = Counter(), Counter(), Counter()
    for g, p in zip(gold, pred):
        if g == p:
            tp[g] += 1
        else:
            fp[p] += 1
            fn[g] += 1
    f1s, per = [], {}
    for l in labels:
        if l not in set(gold):
            continue                                  # only score real classes
        prec = tp[l] / (tp[l] + fp[l]) if tp[l] + fp[l] else 0.0
        rec = tp[l] / (tp[l] + fn[l]) if tp[l] + fn[l] else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per[l] = f1
        f1s.append(f1)
    acc = sum(g == p for g, p in zip(gold, pred)) / max(1, len(gold))
    return {'macro_f1': sum(f1s) / max(1, len(f1s)), 'accuracy': acc, 'per_class_f1': per}


# US federal docket numbers are written many ways for one case: "1:23-cv-00781", "23-CV-781-LJV",
# "23-cv-781". The case is identified by year + case type + sequence number; the office prefix, zero
# padding and judge initials are presentation.
DOCKET = re.compile(r'(?<![\w])(?:\d{1,2}:)?(\d{2})-?([a-z]{2,4})-?0*(\d{1,6})(?![\d])', re.I)


def docket_keys(s):
    """Every docket number in s as (yy, type, number)."""
    return {(y, t.lower(), int(n)) for y, t, n in DOCKET.findall(str(s or ''))}


def same_value(a, b):
    """Field values match after normalising; dates and numbers compared loosely.
    b may be a longer answer text: docket numbers are matched by case identity inside it."""
    na, nb = norm(a), norm(b)
    if na == nb:
        return True
    ka = docket_keys(a)
    if ka and ka <= docket_keys(b):
        return True
    da, db = re.sub(r'[^\d]', '', na), re.sub(r'[^\d]', '', nb)
    if da and da == db and len(da) >= 4:
        return True
    return False


def field_prf(gold_rows, pred_rows):
    """gold_rows/pred_rows: iterables of (doc_id, field, value).
    A prediction is correct when gold has the same doc, field and value.
    Returns overall and per-field precision, recall and F1."""
    gold = defaultdict(list)
    for d, f, v in gold_rows:
        gold[(d, f)].append(v)
    pred = {}
    for d, f, v in pred_rows:
        if v not in (None, ''):
            pred[(d, f)] = v
    stats = defaultdict(Counter)
    for k, vs in gold.items():
        f = k[1]
        if k in pred:
            if any(same_value(pred[k], v) for v in vs):
                stats[f]['tp'] += 1
            else:
                stats[f]['fp'] += 1
                stats[f]['fn'] += 1
        else:
            stats[f]['fn'] += 1
    def prf(c):
        p = c['tp'] / (c['tp'] + c['fp']) if c['tp'] + c['fp'] else 0.0
        r = c['tp'] / (c['tp'] + c['fn']) if c['tp'] + c['fn'] else 0.0
        return {'precision': p, 'recall': r, 'f1': 2 * p * r / (p + r) if p + r else 0.0,
                'n': c['tp'] + c['fn']}
    total = Counter()
    for c in stats.values():
        total.update(c)
    return {'overall': prf(total), 'per_field': {f: prf(c) for f, c in stats.items()}}


def recall_at_k(ranked, gold, k=10):
    if not gold:
        return None
    return len(set(ranked[:k]) & set(gold)) / len(set(gold))


def ndcg_at_k(ranked, gold, k=10):
    if not gold:
        return None
    gold = set(gold)
    dcg = sum(1 / math.log2(i + 2) for i, d in enumerate(ranked[:k]) if d in gold)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(k, len(gold))))
    return dcg / ideal if ideal else 0.0


def mrr(ranked, gold):
    for i, d in enumerate(ranked, 1):
        if d in set(gold):
            return 1 / i
    return 0.0


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


_MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september',
           'october', 'november', 'december']


def date_forms(iso):
    """Common ways a YYYY-MM-DD date is written in legal text, normalised like norm()."""
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', str(iso or '').strip())
    if not m:
        return []
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    if not 1 <= mo <= 12:
        return []
    mon, mon3 = _MONTHS[mo - 1], _MONTHS[mo - 1][:3]
    suf = 'th' if 11 <= d <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d % 10, 'th')
    out = []
    for dd in {str(d), f'{d:02d}'}:
        for mm in {str(mo), f'{mo:02d}'}:
            out += [f'{dd}.{mm}.{y}', f'{dd}/{mm}/{y}', f'{dd}-{mm}-{y}', f'{mm}/{dd}/{y}']
        out += [f'{dd} {mon} {y}', f'{dd}{suf} {mon} {y}', f'{dd} {mon3} {y}', f'{dd}-{mon3}-{y}',
                f'{mon} {dd} {y}', f'{mon3} {dd} {y}', f'{dd}{suf} day of {mon} {y}', f'{dd}{suf} of {mon} {y}']
    out.append(f'{y}-{mo:02d}-{d:02d}')
    return [norm(x).replace(',', '') for x in out]


def reachable(gold, text, publisher=None):
    """Could any system answer this from what it is allowed to see: the file's own text or the metadata
    its publisher embedded in it? The path is not allowed (it is the answer key)."""
    if publisher and any(same_value(gold, v) for v in publisher.values() if v):
        return True
    t = norm(text).replace(',', '')
    g = norm(gold)
    if not t or not g:
        return False
    if g in t or re.sub(r'\W', '', g) in re.sub(r'\W', '', t):
        return True
    if any(f in t for f in date_forms(gold)):
        return True
    ka = docket_keys(gold)
    return bool(ka and ka <= docket_keys(text))
