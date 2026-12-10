"""Self-test for the harness: builds a fake 'perfect' system on a slice of
the sample, then a broken one, and checks the scores move the right way.

    python eval/test_harness.py
"""
import csv, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from labels import path_labels                                     # noqa: E402
from metrics import cer, field_prf, macro_f1, ndcg_at_k, quote_found, recall_at_k  # noqa: E402


def unit():
    assert cer('the quick brown fox', 'the quick brown fox') == 0
    assert 0 < cer('the quick brwn fox', 'the quick brown fox') < 0.1
    assert quote_found('Quick  Brown', 'The quick brown fox')
    assert not quote_found('purple elephant', 'The quick brown fox')
    m = macro_f1(['a', 'a', 'b', 'b'], ['a', 'b', 'b', 'b'])
    assert abs(m['accuracy'] - 0.75) < 1e-9
    f = field_prf([('d1', 'date', '2019-11-14')], [('d1', 'date', '14/11/2019')])
    assert f['overall']['f1'] == 0.0                  # different digit order is a miss
    f = field_prf([('d1', 'date', '2019-11-14')], [('d1', 'date', '2019-11-14 ')])
    assert f['overall']['f1'] == 1.0
    assert recall_at_k(['x', 'a'], ['a'], 10) == 1.0 and ndcg_at_k(['a'], ['a'], 10) == 1.0
    assert path_labels('ecourts', 'raw/ecourts/hc/24_17/gujarathc/2019/GJHC240715772019_1_2019-11-14.pdf') == \
        {'cnr_number': 'GJHC240715772019', 'order_date': '2019-11-14'}
    assert path_labels('uksc', 'raw/uksc/cases/uksc-2018-0037/case.html') == {'case_id': 'UKSC 2018/0037'}
    assert path_labels('swarb', 'raw/swarb/sabalic-v-croatia-echr-14-jan-2021.json') == {'decision_date': '2021-01-14'}
    print('unit tests passed')


def run(*args):
    r = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
        raise SystemExit('command failed: ' + ' '.join(args))
    return r.stdout


def end_to_end(break_it):
    tmp = tempfile.mkdtemp()
    parsed, out, cases = f'{tmp}/parsed', f'{tmp}/out', f'{tmp}/cases'
    for d in (parsed, out, cases):
        os.makedirs(d)
    rows = list(csv.DictReader(open(f'{ROOT}/data/sample_5000.csv')))
    test = [r for r in rows if r['is_primary'] == '1' and r['split'] == 'test'][:400]
    sample = f'{tmp}/sample.csv'
    with open(sample, 'w', newline='') as g:
        w = csv.DictWriter(g, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(test)
    run('eval/build_cases.py', 'stage1', '--sample', sample, '--out', cases)

    vocab = ['indemnification', 'arbitration', 'limitation', 'jurisdiction', 'severability',
             'confidentiality', 'termination', 'assignment']
    meta, res = [], []
    for i, r in enumerate(test):
        labels = path_labels(r['source'], r['key'])
        title = f'Document {i} {r["kind"]}'
        body = f'{title}. ' + ' '.join(f'The {k} is {v}.' for k, v in labels.items())
        body += f' This text discusses {vocab[i % len(vocab)]}{i % 37:02d}word and other matters.'
        doc = {'doc_id': r['key'], 'org_id': r['org'],
               'blocks': [{'id': 'b1', 'type': 'paragraph', 'text': body, 'page': 1}]}
        json.dump(doc, open(os.path.join(parsed, r['key'].replace('/', '__') + '.json'), 'w'))
        fields = {'title': {'value': title, 'quote': title, 'page': 1, 'status': 'ok'}}
        for k, v in labels.items():
            fields[k] = {'value': 'WRONG' if break_it and k == 'order_date' else v,
                         'quote': f'The {k} is {v}.', 'page': 1, 'status': 'ok'}
        meta.append({'doc_id': r['key'], 'org_id': r['org'], 'kind': r['kind'], 'fields': fields})
        res.append({'key': r['key'], 'family': r['family'], 'status': 'pass',
                    'lane': {'htm': 'html'}.get(r['ext'], r['ext']), 'is_primary': '1',
                    'n_pages': 1, 'ocr_pages': 0})
    with open(f'{out}/metadata.jsonl', 'w') as f:
        for m in meta:
            f.write(json.dumps(m) + '\n')
    with open(f'{out}/parse_results.csv', 'w', newline='') as g:
        w = csv.DictWriter(g, fieldnames=list(res[0]))
        w.writeheader()
        w.writerows(res)
    with open(f'{out}/classify.jsonl', 'w') as f:
        for r in test:
            f.write(json.dumps({'doc_id': r['key'], 'predicted_kind': r['kind']}) + '\n')

    run('eval/build_cases.py', 'rag', '--sample', sample, '--parsed', parsed,
        '--metadata', f'{out}/metadata.jsonl', '--out', cases, '--per-route', '20')
    rag = [json.loads(l) for l in open(f'{cases}/rag_cases.jsonl')]
    owner = {r['key']: r['org'] for r in test}
    answers = []
    for c in rag:
        a = {'case_id': c['case_id'], 'route': c['route'], 'answer': c.get('gold_answer', ''),
             'citations': [{'doc_id': d, 'quote': 'This text discusses'} for d in c['gold_docs']],
             'retrieved': c['gold_docs'], 'not_found': bool(c.get('expect_not_found')),
             'asked_user': c['route'] == 'ask_user', 'latency_ms': 900, 'cost_usd': 0.004}
        if break_it and c['route'] == 'isolation':
            a['not_found'] = False
            a['citations'] = [{'doc_id': c['forbidden_docs'][0], 'quote': 'This text discusses'}]
        answers.append(a)
    with open(f'{out}/rag_answers.jsonl', 'w') as f:
        for a in answers:
            f.write(json.dumps(a) + '\n')
    rep = run('eval/run_eval.py', '--cases', cases, '--out', out, '--parsed', parsed,
              '--sample', sample, '--report', f'{tmp}/report.md')
    return rep


if __name__ == '__main__':
    unit()
    good = end_to_end(False)
    assert '**Org leaks (must be 0): 0**' in good, 'perfect system should leak nothing'
    assert 'Macro F1 | 1.000' in good
    bad = end_to_end(True)
    assert '**Org leaks (must be 0): 0**' not in bad, 'leak was not detected'
    assert '| order_date | 0.0%' in bad, 'wrong dates were not detected'
    print('end-to-end: perfect system scores clean, broken system is caught')
    print('\n--- sample report (perfect system) ---\n')
    print(good[:3000])
