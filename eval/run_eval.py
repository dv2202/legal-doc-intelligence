"""Score the system's outputs against the test cases and write a report.

Each stage is scored only if its output file exists, so this can run after
every phase. Output contracts are in eval/README.md.

    python eval/run_eval.py --cases eval/cases --out out \
        --parsed $DATA_ROOT/parsed --report eval/reports/latest.md
"""
import argparse, collections, csv, datetime, json, os, sys

sys.path.insert(0, os.path.dirname(__file__))
from metrics import (cer, field_prf, macro_f1, mean, ndcg_at_k, norm,     # noqa: E402
                     quote_found, recall_at_k, same_value)
from build_cases import doc_text                                          # noqa: E402


def jl(path):
    return [json.loads(l) for l in open(path)] if os.path.exists(path) else []


def pct(x):
    return '—' if x is None else f'{100 * x:.1f}%'


def num(x):
    return '—' if x is None else f'{x:.3f}'


def table(head, rows):
    out = ['| ' + ' | '.join(head) + ' |', '|' + ' --- |' * len(head)]
    out += ['| ' + ' | '.join(str(c) for c in r) + ' |' for r in rows]
    return out


# ---------------------------------------------------------------- parse
def score_parse(a, L):
    cases = jl(f'{a.cases}/parse_cases.jsonl')
    path = f'{a.out}/parse_results.csv'
    if not cases or not os.path.exists(path):
        return
    res = {r['key']: r for r in csv.DictReader(open(path))}
    L += ['## Parsing', '']
    prim = [c for c in cases if c['expect_primary']]
    got = [res.get(c['key'], {}) for c in prim]
    status = collections.Counter(g.get('status', 'missing') for g in got)
    lane_ok = [res[c['key']].get('lane') == c['expected_lane'] for c in prim if c['key'] in res]
    L += table(['Measure', 'Value'], [
        ['Primary files', len(prim)],
        ['Parsed (pass)', f"{status['pass']} ({pct(status['pass'] / max(1, len(prim)))})"],
        ['Temporary errors', status['temporary_error']],
        ['Permanent errors', status['permanent_error']],
        ['Missing from results', status['missing']],
        ['Routed to the right lane', pct(mean(lane_ok))],
        ['Pages sent to OCR', sum(int(g.get('ocr_pages') or 0) for g in got)],
    ])
    fam_ok = []
    by_fam = collections.defaultdict(list)
    for k, r in res.items():
        if r.get('is_primary') in ('1', 'true', 'True'):
            by_fam[r.get('family', '')].append(k)
    for c in prim:
        if c['family'] in by_fam:
            fam_ok.append(c['key'] in by_fam[c['family']])
    L += ['', f'- Primary file chosen correctly: {pct(mean(fam_ok))} of {len(fam_ok)} families']
    edge = collections.defaultdict(list)
    for c in prim:
        for t in c['edge']:
            edge[t].append(res.get(c['key'], {}).get('status') == 'pass')
    if edge:
        L += ['', '**Pass rate by edge case**', '']
        L += table(['Edge case', 'Files', 'Pass'], [[t, len(v), pct(mean(v))] for t, v in sorted(edge.items())])
    twins = []
    if a.parsed:
        for c in prim:
            if c.get('twin_key'):
                t1, t2 = doc_text(a.parsed, c['key']), doc_text(a.parsed, c['twin_key'])
                if t1 and t2:
                    twins.append(cer(t2, t1))
    if twins:
        L += ['', f'- Twin check (PDF text vs XML/HTML text): mean CER {num(mean(twins))} on {len(twins)} pairs; '
                  f'{sum(x > 0.10 for x in twins)} pairs above 10%']
    L += ['']


# ---------------------------------------------------------------- classify
def score_classify(a, L):
    cases = jl(f'{a.cases}/classify_cases.jsonl')
    preds = {p['doc_id']: p for p in jl(f'{a.out}/classify.jsonl')}
    if not cases or not preds:
        return
    gold, pred = [], []
    for c in cases:
        if c['doc_id'] in preds:
            gold.append(c['gold_kind'])
            pred.append(preds[c['doc_id']].get('predicted_kind', 'unknown'))
    m = macro_f1(gold, pred)
    unknown = sum(p == 'unknown' for p in pred)
    L += ['## Classification (path hidden)', '']
    L += table(['Measure', 'Value'], [['Files scored', len(gold)], ['Macro F1', num(m['macro_f1'])],
                                      ['Accuracy', pct(m['accuracy'])], ['Sent to unknown queue', unknown]])
    worst = sorted(m['per_class_f1'].items(), key=lambda x: x[1])[:8]
    L += ['', '**Weakest kinds**', ''] + table(['Kind', 'F1'], [[k, num(v)] for k, v in worst]) + ['']


# ---------------------------------------------------------------- extract
def score_extract(a, L):
    preds = jl(f'{a.out}/metadata.jsonl')
    if not preds:
        return
    pred_rows, quotes = [], []
    for m in preds:
        text = doc_text(a.parsed, m['doc_id']) if a.parsed else None
        for f, v in m.get('fields', {}).items():
            v = v if isinstance(v, dict) else {'value': v}
            if v.get('status', 'ok') == 'ok':
                pred_rows.append((m['doc_id'], f, v.get('value')))
                if text is not None and v.get('quote'):
                    quotes.append(quote_found(v['quote'], text))
    L += ['## Metadata extraction', '']
    silver = jl(f'{a.cases}/extract_silver.jsonl')
    if silver:
        s = field_prf([(x['doc_id'], x['field'], x['value']) for x in silver], pred_rows)
        L += ['**Against path labels (fields the model never saw)**', '']
        L += table(['Field', 'Precision', 'Recall', 'F1', 'Files'],
                   [[f, pct(v['precision']), pct(v['recall']), pct(v['f1']), v['n']]
                    for f, v in sorted(s['per_field'].items())])
        o = s['overall']
        L += ['', f"- Overall F1 {pct(o['f1'])} on {o['n']} labelled values", '']
        # Fields the file's schema does not ask the model for (publisher-only fields such as cnr_number and
        # form_type, or fields a type schema dropped) score 0 above by design. Shown separately here.
        in_schema = {(m['doc_id'], f) for m in preds for f in m.get('fields', {})}
        s2 = field_prf([(x['doc_id'], x['field'], x['value']) for x in silver
                        if (x['doc_id'], x['field']) in in_schema], pred_rows)
        o2 = s2['overall']
        out_fields = sorted({x['field'] for x in silver if (x['doc_id'], x['field']) not in in_schema})
        L += [f"- Overall F1 {pct(o2['f1'])} on the {o2['n']} labelled values whose field is in the file's schema"
              f" (not in the schema: {', '.join(out_fields) or 'none'})", '']
    gold_path = a.gold or f'{a.cases}/extract_gold.csv'
    if os.path.exists(gold_path):
        gold = [(r['doc_id'], r['field'], r['gold_value']) for r in csv.DictReader(open(gold_path))
                if r.get('field') and r.get('gold_value')]
        if gold:
            g = field_prf(gold, pred_rows)
            o = g['overall']
            L += ['**Against hand-checked gold**', '']
            L += table(['Field', 'Precision', 'Recall', 'F1', 'Files'],
                       [[f, pct(v['precision']), pct(v['recall']), pct(v['f1']), v['n']]
                        for f, v in sorted(g['per_field'].items())])
            L += ['', f"- Overall F1 {pct(o['f1'])} on {o['n']} gold values", '']
    review = sum(1 for m in preds for v in m.get('fields', {}).values()
                 if isinstance(v, dict) and v.get('status') == 'review')
    L += [f'- Proof quotes found in the text: {pct(mean(quotes))} of {len(quotes)} values',
          f'- Values sent to review: {review}', '']


# ---------------------------------------------------------------- rag
def score_rag(a, L, owner):
    cases = {c['case_id']: c for c in jl(f'{a.cases}/rag_cases.jsonl')}
    for c in jl(f'{a.cases}/rag_route2.jsonl'):            # route-2 questions once written
        cases[c['case_id']] = c
    answers = {x['case_id']: x for x in jl(f'{a.out}/rag_answers.jsonl')}
    if not cases or not answers:
        return
    by_route = collections.defaultdict(lambda: collections.defaultdict(list))
    leaks, bad_cites, n_cites = 0, 0, 0
    hand = {g['case_id']: g['right'] for g in jl(f'{a.cases}/rag_route2_grades.jsonl')}
    lat, cost = [], []
    unreach = collections.Counter()
    for cid, c in cases.items():
        x = answers.get(cid)
        if not x:
            continue
        R = by_route[c['route']]
        if c.get('reachable') is False:          # gold not in the file's text or publisher metadata:
            unreach[cid.rsplit(':', 1)[-1]] += 1  # left out of the route's scores; leaks, citations,
            R = collections.defaultdict(list)     # latency and cost still count it
        cited = [ct.get('doc_id') for ct in x.get('citations', [])]
        ranked = x.get('retrieved') or cited
        nf = bool(x.get('not_found'))
        R['route_ok'].append(x.get('route') == c['route'] or
                             (c['route'] in ('not_found', 'isolation') and nf))
        for ct in x.get('citations', []):
            n_cites += 1
            if owner.get(ct.get('doc_id')) not in (None, c['org']):
                leaks += 1
            t = doc_text(a.parsed, ct.get('doc_id')) if a.parsed else None
            if t is not None and not quote_found(ct.get('quote', ''), t):
                bad_cites += 1
        if c.get('expect_not_found'):
            R['not_found_ok'].append(nf and not set(cited) & set(c.get('forbidden_docs', [])))
            continue
        if c['route'] == 'ask_user':
            R['asked_user'].append(bool(x.get('asked_user')))
            continue
        gold = c.get('gold_docs', [])
        R['recall@10'].append(recall_at_k(ranked, gold, 10))
        R['ndcg@10'].append(ndcg_at_k(ranked, gold, 10))
        if c['route'] == 'metadata_fact':
            R['answer_ok'].append(norm(c['gold_answer']) in norm(x.get('answer', '')) or
                                  same_value(c['gold_answer'], x.get('answer', '')))
        if c['route'] == 'list_all':
            got = set(cited)
            R['list_recall'].append(len(got & set(gold)) / max(1, len(gold)))
            R['list_precision'].append(len(got & set(gold)) / max(1, len(got)) if got else 0.0)
        if c['route'] == 'one_file' and c.get('gold_answer'):
            if cid in hand:                      # free-text answers: a person's grade beats substring match
                R['answer_ok'].append(hand[cid])
            else:
                R['answer_ok'].append(norm(c['gold_answer']) in norm(x.get('answer', '')))
        R['false_not_found'].append(nf)
        if x.get('latency_ms') is not None:
            lat.append(x['latency_ms'])
        if x.get('cost_usd') is not None:
            cost.append(x['cost_usd'])
    L += ['## RAG and answering', '']
    cols = ['route_ok', 'recall@10', 'ndcg@10', 'answer_ok', 'list_recall', 'list_precision',
            'not_found_ok', 'asked_user', 'false_not_found']
    rows = []
    for r in ['metadata_fact', 'one_file', 'search', 'list_all', 'ask_user', 'not_found', 'isolation']:
        if r in by_route:
            R = by_route[r]
            n = max(len(v) for v in R.values())
            rows.append([r, n] + [pct(mean(R[k])) if R.get(k) else '—' for k in cols])
    L += table(['Route', 'Cases', 'Right route', 'Recall@10', 'nDCG@10', 'Answer right', 'List recall',
                'List precision', 'Not-found right', 'Asked user', 'Wrong not-found'], rows)
    lat.sort()
    if unreach:
        L += ['', f'- metadata_fact is scored on reachable cases only: {sum(unreach.values())} set aside because the gold '
              f'value is not in the file\'s text or publisher metadata, only in its path '
              f'({", ".join(f"{f} {n}" for f, n in sorted(unreach.items()))}). Rule: eval/build_cases.py reach.']
    if hand:
        L += ['', f'- One-file "answer right" is hand-graded ({len(hand)} answers, eval/reports/rag_route2_handgrade.md); free-text answers fail a substring match.']
    L += ['', f'- **Org leaks (must be 0): {leaks}**',
          f'- Citations whose quote is not in the cited file: {bad_cites} of {n_cites}',
          f'- Latency p50 / p95: {lat[len(lat) // 2] if lat else "—"} / {lat[int(len(lat) * 0.95)] if lat else "—"} ms',
          f'- Mean cost per question: {"$%.4f" % mean(cost) if cost else "—"}', '']


def score_versions(a, L):
    res = jl(f'{a.out}/version_results.jsonl')
    if not res:
        return
    L += ['## Updates and versioning', '']
    L += table(['Case', 'Action', 'Passed', 'Note'],
               [[r['case_id'], r.get('action', ''), 'yes' if r.get('passed') else 'NO', r.get('note', '')]
                for r in res])
    L += ['', f"- Passed {sum(bool(r.get('passed')) for r in res)} of {len(res)}", '']


def score_cost(a, L):
    path = f'{a.out}/cost_log.csv'
    if not os.path.exists(path):
        return
    by = collections.defaultdict(float)
    files = set()
    for r in csv.DictReader(open(path)):
        by[r['stage']] += float(r['cost_usd'])
        files.add(r.get('doc_id'))
    L += ['## Cost', ''] + table(['Stage', 'USD'], [[k, f'{v:.2f}'] for k, v in sorted(by.items())])
    L += ['', f'- Total ${sum(by.values()):.2f}; per file ${sum(by.values()) / max(1, len(files)):.4f}', '']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cases', default='eval/cases')
    ap.add_argument('--out', default='out')
    ap.add_argument('--parsed', default=os.path.join(os.environ.get('DATA_ROOT', '.'), 'parsed'))
    ap.add_argument('--sample', default='data/sample_5000.csv')
    ap.add_argument('--gold', default=None)
    ap.add_argument('--report', default='eval/reports/latest.md')
    a = ap.parse_args()
    owner = {}
    if os.path.exists(a.sample):
        owner = {r['key']: r['org'] for r in csv.DictReader(open(a.sample))}
    L = [f'# Prototype eval report', '', f'Run at {datetime.datetime.now():%Y-%m-%d %H:%M}', '']
    for f in (score_parse, score_classify, score_extract):
        f(a, L)
    score_rag(a, L, owner)
    score_versions(a, L)
    score_cost(a, L)
    os.makedirs(os.path.dirname(a.report) or '.', exist_ok=True)
    open(a.report, 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L))


if __name__ == '__main__':
    main()
