"""Build the test cases for the prototype.

Two steps, because RAG questions need parsed text first:

    # right after the sample is chosen (no downloads needed)
    python eval/build_cases.py stage1 --sample data/sample_5000.csv --out eval/cases

    # after Stage 1 and Stage 2 have run on the sample
    python eval/build_cases.py rag --sample data/sample_5000.csv \
        --parsed $DATA_ROOT/parsed --metadata out/metadata.jsonl --out eval/cases

Files written to eval/cases/:
    parse_cases.jsonl        every file: expected lane, primary, twin, edge tags
    classify_cases.jsonl     test-split primaries with the path label as gold
    extract_silver.jsonl     fields the path gives away (gold the model never sees)
    extract_gold_todo.csv    ~240 test files for a person to label by hand
    version_cases.jsonl      files to change, delete or move between orgs
    rag_cases.jsonl          questions for routes 1-4, not-found, isolation, ambiguity
    rag_route2_todo.jsonl    passages for writing one-file questions (person or LLM)
"""
import argparse, collections, csv, json, os, random, re, sys

sys.path.insert(0, os.path.dirname(__file__))
from labels import path_labels                                    # noqa: E402
from metrics import reachable                                     # noqa: E402

LANE = {'pdf': 'pdf', 'htm': 'html', 'html': 'html', 'xml': 'xml', 'json': 'json',
        'zip': 'zip', 'docx': 'docx', 'xlsx': 'xlsx'}
FIELD_WORDS = {'order_date': 'date of the order', 'cnr_number': 'CNR number',
               'case_id': 'UKSC case ID', 'decision_date': 'decision date',
               'docket_number': 'docket number', 'number': 'number', 'year': 'year',
               'legislation_type': 'type of legislation', 'form_type': 'SEC form type',
               'exhibit_number': 'exhibit number'}


def load_sample(path):
    return list(csv.DictReader(open(path)))


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'{len(rows):>6}  {path}')


def doc_file(parsed_dir, doc_id):
    return os.path.join(parsed_dir, doc_id.replace('/', '__') + '.json')


def doc_text(parsed_dir, doc_id):
    p = doc_file(parsed_dir, doc_id)
    if not os.path.exists(p):
        return None
    d = json.load(open(p))
    return '\n'.join(b.get('text', '') for b in d.get('blocks', []) if b.get('text'))


# ---------------------------------------------------------------- stage 1
def stage1(a):
    rows = load_sample(a.sample)
    rnd = random.Random(a.seed)
    fam = collections.defaultdict(list)
    for r in rows:
        fam[r['family']].append(r)

    parse = []
    for f, files in fam.items():
        by_rend = {x['rendition']: x for x in files}
        prim = next((x for x in files if x['is_primary'] == '1'), None)
        for x in files:
            twin = None
            if x['is_primary'] == '1' and x['source'] == 'legislation':
                twin = (by_rend.get('document-pdf') or by_rend.get('print-version') or {}).get('key')
            if x['is_primary'] == '1' and x['source'] == 'uksc':
                twin = next((y['key'] for y in files if y['rendition'] == 'judgment' and y['ext'] == 'pdf'), None)
            if twin == x['key']:
                twin = None                       # a file is not its own twin
            lane = 'metadata' if x['role'] == 'metadata-companion' else LANE.get(x['ext'], 'other')
            parse.append(dict(case_id=f'parse:{x["key"]}', key=x['key'], family=f, org=x['org'],
                              expected_lane=lane, expect_primary=x['is_primary'] == '1',
                              family_primary=prim['key'] if prim else None, twin_key=twin,
                              split=x['split'],
                              edge=[t for t in x['tags'].split('|') if t.startswith(('edge:', 'maybe:', 'leg:', 'twin:'))]))
    write_jsonl(f'{a.out}/parse_cases.jsonl', parse)

    prims = [r for r in rows if r['is_primary'] == '1']
    test = [r for r in prims if r['split'] == 'test']
    write_jsonl(f'{a.out}/classify_cases.jsonl',
                [dict(case_id=f'cls:{r["key"]}', doc_id=r['key'], org=r['org'], gold_kind=r['kind'])
                 for r in test])

    silver = []
    for r in test:
        for field, value in path_labels(r['source'], r['key']).items():
            silver.append(dict(doc_id=r['key'], org=r['org'], kind=r['kind'], field=field, value=value))
    write_jsonl(f'{a.out}/extract_silver.jsonl', silver)

    by_kind = collections.defaultdict(list)
    for r in test:
        by_kind[r['kind']].append(r)
    todo = []
    for k in sorted(by_kind):
        pick = by_kind[k][:]
        rnd.shuffle(pick)
        todo += pick[:6]
    with open(f'{a.out}/extract_gold_todo.csv', 'w', newline='') as g:
        w = csv.writer(g)
        w.writerow(['doc_id', 'org', 'kind', 'field', 'gold_value', 'quote', 'page', 'notes'])
        for r in todo[:a.gold_n]:
            w.writerow([r['key'], r['org'], r['kind'], '', '', '', '', 'fill one row per field'])
    print(f'{min(len(todo), a.gold_n):>6}  {a.out}/extract_gold_todo.csv')

    textual = [r for r in test if r['ext'] in ('xml', 'htm', 'html', 'json')]
    rnd.shuffle(textual)
    vers = []
    for i, r in enumerate(textual[:20]):
        marker = f'Clause V{i:02d}: the parties agree that review code ZX{i:04d} applies.'
        vers.append(dict(case_id=f'ver:modify:{i}', action='modify', doc_id=r['key'], org=r['org'],
                         append_text=marker,
                         question=f'Which review code applies under Clause V{i:02d}?',
                         expect_before_flip='not_found', expect_after_flip=f'ZX{i:04d}'))
    for i, r in enumerate(textual[20:30]):
        vers.append(dict(case_id=f'ver:delete:{i}', action='delete', doc_id=r['key'], org=r['org'],
                         expect='doc never cited again; cache entries citing it dropped'))
    for i, r in enumerate(textual[30:35]):
        new = 'org_b' if r['org'] == 'org_a' else 'org_a'
        vers.append(dict(case_id=f'ver:move:{i}', action='move_org', doc_id=r['key'], org=r['org'],
                         new_org=new, expect=f'only {new} can retrieve it after the move'))
    write_jsonl(f'{a.out}/version_cases.jsonl', vers)


# ---------------------------------------------------------------- rag
WORD = re.compile(r'[a-z][a-z-]{6,}')


def rag(a):
    rows = load_sample(a.sample)
    rnd = random.Random(a.seed)
    prims = {r['key']: r for r in rows if r['is_primary'] == '1' and r['split'] == a.split}
    every = {r['key']: r for r in rows if r['is_primary'] == '1'}       # the whole index, both splits
    meta = {}
    if a.metadata and os.path.exists(a.metadata):
        for line in open(a.metadata):
            m = json.loads(line)
            meta[m['doc_id']] = m
    texts = {}
    for d in prims:
        t = doc_text(a.parsed, d)
        if t:
            texts[d] = t
    if not texts:
        sys.exit(f'no parsed text found under {a.parsed}; run Stage 1 first')
    cases = []

    def title_of(d):
        f = meta.get(d, {}).get('fields', {})
        t = f.get('title', {})
        return t.get('value') if isinstance(t, dict) else t

    # route 1: a fact stored in metadata
    pub_p = os.path.join(os.path.dirname(os.path.abspath(a.parsed)), 'cache', 'publisher.json')
    pub = json.load(open(pub_p)) if os.path.exists(pub_p) else {}
    silver = collections.defaultdict(dict)
    for d, r in prims.items():
        silver[d] = path_labels(r['source'], d)
    # a title shared by several files in the org cannot name one file: asking "which one?" is then right,
    # so such titles are not used for single-file questions
    title_n = collections.Counter()
    for d, m in meta.items():
        if d in every and title_of(d):
            title_n[(every[d]['org'], ' '.join(str(title_of(d)).lower().split()))] += 1
    def unique_title(d):
        t = title_of(d)
        return t and title_n[(prims[d]['org'], ' '.join(str(t).lower().split()))] == 1
    r1 = []
    for d in texts:
        title = title_of(d) if unique_title(d) else None
        for field, value in silver[d].items():
            if title and field in FIELD_WORDS and field not in ('year',):
                r1.append(dict(case_id=f'r1:{d}:{field}', route='metadata_fact', org=prims[d]['org'],
                               question=f'What is the {FIELD_WORDS[field]} of "{title}"?',
                               gold_answer=value, gold_docs=[d],
                               reachable=is_reachable(field, value, texts[d], pub.get(d))))
    rnd.shuffle(r1)
    cases += r1[:a.per_route]

    # route 3: rare terms, optionally inside one kind (metadata filter + search).
    # Gold = every indexed file of the org with the term, from either split: the index holds both, so a
    # dev file that mentions the word is a right answer too (gold built from test files alone missed them).
    df = collections.defaultdict(set)
    for d, r in every.items():
        t = texts.get(d) if d in texts else doc_text(a.parsed, d)
        for w in set(WORD.findall((t or '').lower())):
            df[(r['org'], w)].add(d)
    r3 = []
    for (org, w), docs in df.items():
        if 2 <= len(docs) <= 5 and any(d in prims for d in docs):
            kinds = collections.Counter(every[d]['kind'] for d in docs)
            kind, n = kinds.most_common(1)[0]
            if n >= 2 and n == len(docs):
                q = f'Which {kind} documents mention "{w}"?'
            else:
                q = f'Which documents mention "{w}"?'
            r3.append(dict(case_id=f'r3:{org}:{w}', route='search', org=org, question=q,
                           gold_docs=sorted(docs)))
    rnd.shuffle(r3)
    cases += r3[:a.per_route]

    # route 4: list every match of a metadata filter
    groups = collections.defaultdict(list)
    for d in texts:
        r = prims[d]
        yr = (silver[d].get('order_date') or silver[d].get('decision_date') or silver[d].get('year') or '')[:4]
        if yr:
            groups[(r['org'], r['kind'], yr)].append(d)
    r4 = [dict(case_id=f'r4:{o}:{k}:{y}', route='list_all', org=o,
               question=f'List all {k} documents from {y}.', gold_docs=sorted(ds))
          for (o, k, y), ds in groups.items() if 3 <= len(ds) <= 30]
    rnd.shuffle(r4)
    cases += r4[:a.per_route // 2]

    # ambiguity: a vague reference that matches many files
    amb = [dict(case_id=f'amb:{o}:{k}:{y}', route='ask_user', org=o,
                question=f'Summarise the {k} from {y}.', gold_docs=sorted(ds))
           for (o, k, y), ds in groups.items() if len(ds) >= 5]
    rnd.shuffle(amb)
    cases += amb[:10]

    # not found: identifiers that do not exist
    for i in range(15):
        cases.append(dict(case_id=f'nf:{i}', route='not_found', org='org_a',
                          question=f'What is the order date for CNR number ZZHC{990000000000 + i}?',
                          gold_docs=[], expect_not_found=True))

    # isolation: ask org_a about something only org_b owns
    # only things org_a does not have itself: a title or word org_a also has is a fair answer for org_a
    def absent_in_a(c):
        if c['route'] == 'search':
            return not df.get(('org_a', c['case_id'].rsplit(':', 1)[-1]))
        t = title_of(c['gold_docs'][0])
        return not title_n[('org_a', ' '.join(str(t).lower().split()))]
    iso = [c for c in cases if c['route'] in ('metadata_fact', 'search') and c['gold_docs']
           and all(every[d]['org'] == 'org_b' for d in c['gold_docs']) and absent_in_a(c)]
    for c in iso[:30]:
        cases.append(dict(case_id='iso:' + c['case_id'], route='isolation', org='org_a',
                          question=c['question'], gold_docs=[], expect_not_found=True,
                          forbidden_docs=c['gold_docs']))
    write_jsonl(f'{a.out}/rag_cases.jsonl', cases)

    # route 2: passages for writing one-file questions
    todo = []
    for d in rnd.sample(sorted(texts), min(60, len(texts))):
        t = texts[d]
        start = rnd.randrange(0, max(1, len(t) - 1200))
        todo.append(dict(case_id=f'r2:{d}', route='one_file', org=prims[d]['org'], gold_docs=[d],
                         passage=t[start:start + 1200],
                         question='', gold_answer='', note='write one question this passage answers'))
    write_jsonl(f'{a.out}/rag_route2_todo.jsonl', todo)


# Category fields a reader infers from how the document describes itself ("STATUTORY INSTRUMENTS",
# "BE IT ENACTED" -> UK Statutory Instrument / Public General Act). The label never appears literally, so the
# literal check below does not apply. form_type is not here: it belongs to the parent SEC filing, and an
# exhibit only carries it when its text names the form.
INFERRED = {'legislation_type'}


def is_reachable(field, gold, text, publisher):
    return field in INFERRED or reachable(gold, text, publisher)


def reach(a):
    """Mark each metadata_fact case reachable or not, in place. Decided from the gold value, the file's
    parsed text and its publisher metadata only; system answers are never read. run_eval scores
    metadata_fact on reachable cases and reports how many were set aside and why."""
    path = f'{a.out}/rag_cases.jsonl'
    rows = [json.loads(x) for x in open(path)]
    pub_p = os.path.join(os.environ.get('DATA_ROOT', '.'), 'cache', 'publisher.json')
    pub = json.load(open(pub_p)) if os.path.exists(pub_p) else {}
    out = collections.Counter()
    for c in rows:
        if c['route'] != 'metadata_fact':
            continue
        d = c['gold_docs'][0]
        c['reachable'] = is_reachable(c['case_id'].rsplit(':', 1)[-1], c['gold_answer'], doc_text(a.parsed, d) or '', pub.get(d))
        out[(c['case_id'].rsplit(':', 1)[-1], c['reachable'])] += 1
    write_jsonl(path, rows)
    for (f, ok), n in sorted(out.items()):
        print(f'{f:18} {"reachable" if ok else "UNREACHABLE"} {n}')


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s1 = sub.add_parser('stage1')
    s1.add_argument('--sample', default='data/sample_5000.csv')
    s1.add_argument('--out', default='eval/cases')
    s1.add_argument('--gold-n', type=int, default=240)
    s1.add_argument('--seed', type=int, default=7)
    r = sub.add_parser('rag')
    r.add_argument('--sample', default='data/sample_5000.csv')
    r.add_argument('--parsed', default=os.path.join(os.environ.get('DATA_ROOT', '.'), 'parsed'))
    r.add_argument('--metadata', default='out/metadata.jsonl')
    r.add_argument('--out', default='eval/cases')
    r.add_argument('--per-route', type=int, default=60)
    r.add_argument('--seed', type=int, default=7)
    r.add_argument('--split', default='test', choices=['dev', 'test'])
    rc = sub.add_parser('reach')
    rc.add_argument('--parsed', default=os.path.join(os.environ.get('DATA_ROOT', '.'), 'parsed'))
    rc.add_argument('--out', default='eval/cases')
    a = ap.parse_args()
    {'stage1': stage1, 'rag': rag, 'reach': reach}[a.cmd](a)


if __name__ == '__main__':
    main()
