"""Pick the 5,000-file prototype sample from the URL-free corpus index.

Whole families are picked, never single files, so the family + primary step
is tested on real groups. Every source and every document type is covered,
and edge cases are forced in on purpose (see BUCKETS).

Usage:
    python scripts/select_sample.py --index data/corpus_index.csv \
        --out data/sample_5000.csv --summary analysis/sample_5000_summary.md

Output columns:
    source, key, size_bytes, ext, role, doc_type, kind, family, rendition,
    is_primary, split, org, group_key, tags
"""
import argparse, collections, csv, hashlib, os, random

TARGET = 5000
SEED = 7

# File budget per source (sums to 5,000). Small sources get more than
# their share so every type has enough files to measure.
SOURCE_BUDGET = {
    'legislation': 1100, 'ecourts': 900, 'edgar': 900, 'govinfo': 500,
    'swarb': 400, 'uksc': 400, 'egazette': 400, 'indiacode': 250, 'scotus': 150,
}
TYPE_FLOOR = 8          # min families per (source, doc_type) when available
HUGE_BYTES = 50 * 2**20
LARGE_BYTES = 10 * 2**20
TINY_BYTES = 1024
MAX_HUGE = 8            # files over 50 MB (Federal Register issues etc.)
TEST_SHARE = 0.30       # share of groups held out for testing
ORG_B_SHARE = 0.40      # share of families owned by org_b (isolation tests)


def h(s):
    return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16)


def rendition(row):
    base = os.path.basename(row['key'])
    if row['source'] == 'legislation':
        r = base.split('__')[0]
        return 'manifest' if base == 'manifest.xml' else r.rstrip('-0123456789')
    if row['source'] == 'uksc':
        if base == 'case.html':
            return 'case-page'
        return base.split('__')[0]
    return row['ext']


def family_of(row):
    """Family = all files of one document. Legislation, UKSC and govinfo
    group by folder (fixes regnal-year paths such as apgb/Geo3/8/1)."""
    if row['source'] in ('legislation', 'uksc', 'govinfo'):
        return os.path.dirname(row['key']).replace('raw/', '', 1)
    return row['family']


def group_key(row):
    """Leakage guard: near-copies (same court, filer or statute series)
    must land on the same side of the dev/test split."""
    p = row['key'].split('/')
    s = row['source']
    if s == 'ecourts':
        return f'ecourts/{p[4]}/{p[5]}'            # court + year
    if s == 'edgar':
        return f'edgar/{p[3]}'                     # filer (CIK)
    if s == 'legislation':
        return f'legislation/{p[2]}/{p[3]}'        # type + year
    if s == 'govinfo':
        return f'govinfo/{p[2]}/{p[3]}'            # collection + year
    return row['family']


def kind_of(row):
    """Document kind used for coverage floors. EDGAR kinds ignore the form
    (8-K, 10-K...) and India Code kinds ignore the state: those are
    attributes of the same kind of document, not new kinds."""
    p = row['key'].split('/')
    if row['source'] == 'edgar' and len(p) > 5:
        ex = p[5].split('.')[0]
        return 'SEC exhibit ' + ex + ': ' + row['doc_type'].split(': ', 1)[-1]
    if row['source'] == 'indiacode' and len(p) > 3:
        return 'India Code ' + p[3].replace('_', ' ')
    return row['doc_type']


def court(row):
    return row['key'].split('/')[4] if row['source'] == 'ecourts' else ''


def primary_flags(files):
    """Pick the one file per family that is parsed as the main text."""
    src = files[0]['source']
    flags = {f['key']: False for f in files}
    docs = [f for f in files if f['role'] in ('document', 'alternate-rendition')]
    if not docs:
        return flags                               # e.g. manifest-only
    if src == 'legislation':
        order = ['revised', 'original', 'document-pdf', 'print-version']
        ranked = sorted(docs, key=lambda f: order.index(f['rendition'])
                        if f['rendition'] in order else 9)
        flags[ranked[0]['key']] = True
    elif src == 'uksc':
        html = [f for f in docs if 'html' in f['rendition']]
        flags[(html or docs)[0]['key']] = True
    elif src == 'govinfo':
        non_zip = [f for f in docs if f['ext'] != 'zip']
        flags[(non_zip or docs)[0]['key']] = True
    else:
        for f in docs:                             # one-file families
            flags[f['key']] = True
    return flags


def family_tags(files):
    tags = set()
    rend = {f['rendition'] for f in files}
    s = files[0]['source']
    if s == 'legislation':
        if 'revised' in rend and 'original' in rend:
            tags.add('leg:revised+original')
        if 'revised' in rend and 'original' not in rend:
            tags.add('leg:revised-only')
        if rend == {'manifest'}:
            tags.add('leg:manifest-only')
        if any(f['role'] == 'supporting-document' for f in files):
            tags.add('leg:has-supporting')
        if {'original', 'document-pdf'} <= rend or {'revised', 'document-pdf'} <= rend:
            tags.add('twin:xml+pdf')
    if s == 'uksc':
        if any('html' in r for r in rend) and any(f['ext'] == 'pdf' and 'judgment' in f['rendition'] for f in files):
            tags.add('twin:html+pdf')
        if 'case-page' in rend:
            tags.add('uksc:case-page')
    for f in files:
        size = int(f['size_bytes'])
        if f['ext'] == 'zip':
            tags.add('edge:zip')
        if size > HUGE_BYTES:
            tags.add('edge:huge>50MB')
        elif size > LARGE_BYTES:
            tags.add('edge:large>10MB')
        if size < TINY_BYTES:
            tags.add('edge:tiny<1KB')
        if 'exhibit 10:' in f['doc_type']:
            tags.add('meta:contract-ex10')
        if f['source'] == 'egazette':
            tags.add('maybe:hindi-or-scanned')
        if f['source'] == 'ecourts' and court(f) == 'patnahcucisdb94':
            tags.add('maybe:multi-case-order')
    return tags


# Forced buckets: (tag, number of families wanted)
BUCKETS = [
    ('meta:contract-ex10', 350), ('edge:tiny<1KB', 80),
    ('leg:revised+original', 60), ('leg:revised-only', 30), ('leg:manifest-only', 40),
    ('leg:has-supporting', 40), ('twin:xml+pdf', 40), ('twin:html+pdf', 60),
    ('uksc:case-page', 60), ('edge:zip', 60), ('edge:large>10MB', 30),
    ('maybe:multi-case-order', 120),
    ('maybe:hindi-or-scanned', 150),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--index', default='data/corpus_index.csv')
    ap.add_argument('--out', default='data/sample_5000.csv')
    ap.add_argument('--summary', default='analysis/sample_5000_summary.md')
    ap.add_argument('--target', type=int, default=TARGET)
    ap.add_argument('--seed', type=int, default=SEED)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    scale = a.target / TARGET

    rows = list(csv.DictReader(open(a.index)))
    fams = collections.defaultdict(list)
    for r in rows:
        r['rendition'] = rendition(r)
        r['family'] = family_of(r)
        fams[r['family']].append(r)

    info = {}
    for fid, files in fams.items():
        main_doc = next((f for f in files if f['role'] == 'document'), files[0])
        info[fid] = dict(source=files[0]['source'], doc_type=main_doc['doc_type'], kind=kind_of(main_doc),
                         n=len(files), tags=family_tags(files),
                         court=court(files[0]),
                         huge=any(int(f['size_bytes']) > HUGE_BYTES for f in files))

    budget = {s: round(b * scale) for s, b in SOURCE_BUDGET.items()}
    used = collections.Counter()
    chosen, why = [], collections.defaultdict(set)
    huge_taken = 0

    def take(fid, reason):
        nonlocal huge_taken
        if fid in why:
            why[fid].add(reason)
            return True
        i = info[fid]
        if used[i['source']] + i['n'] > budget[i['source']] * 1.02:
            return False
        if i['huge']:
            if huge_taken >= MAX_HUGE:
                return False
            huge_taken += 1
        chosen.append(fid)
        why[fid].add(reason)
        used[i['source']] += i['n']
        return True

    ids = sorted(fams)
    rnd.shuffle(ids)

    # 1. every document type gets a floor
    by_type = collections.defaultdict(list)
    for fid in ids:
        by_type[(info[fid]['source'], info[fid]['kind'])].append(fid)
    for key in sorted(by_type):
        for fid in by_type[key][:TYPE_FLOOR]:
            take(fid, 'type-floor')

    # 2. every High Court gets a floor
    by_court = collections.defaultdict(list)
    for fid in ids:
        if info[fid]['court']:
            by_court[info[fid]['court']].append(fid)
    for c in sorted(by_court):
        for fid in by_court[c][:20]:
            take(fid, 'court-floor')

    # 3. forced edge-case buckets
    for tag, want in BUCKETS:
        want = max(1, round(want * scale))
        have = sum(1 for f in chosen if tag in info[f]['tags'])
        for fid in ids:
            if have >= want:
                break
            if tag in info[fid]['tags'] and fid not in why and take(fid, 'bucket:' + tag):
                have += 1

    # 4. the 8 largest files, to test splitting (capped by MAX_HUGE)
    for fid in sorted((f for f in ids if info[f]['huge']),
                      key=lambda f: -max(int(x['size_bytes']) for x in fams[f])):
        take(fid, 'bucket:edge:huge>50MB')

    # 5. near-duplicate candidates: same source, ext and exact size, other family
    seen = {}
    pairs = 0
    for fid in ids:
        for f in fams[fid]:
            k = (f['source'], f['ext'], f['size_bytes'])
            if int(f['size_bytes']) < 4096:
                continue
            if k in seen and seen[k] != fid and pairs < round(25 * scale):
                if take(seen[k], 'bucket:dup-candidate') and take(fid, 'bucket:dup-candidate'):
                    pairs += 1
            seen.setdefault(k, fid)

    # 6. fill each source to its budget at random, weighted by type size
    for s in budget:
        pool = [f for f in ids if info[f]['source'] == s and f not in why]
        for fid in pool:
            if used[s] >= budget[s]:
                break
            take(fid, 'random-fill')

    out_rows = []
    for fid in chosen:
        files = fams[fid]
        prim = primary_flags(files)
        tags = set(info[fid]['tags']) | why[fid] | {'kind:' + info[fid]['kind']}
        g = group_key(files[0])
        split = 'test' if (h(g) % 1000) / 1000 < TEST_SHARE else 'dev'
        org = 'org_b' if (h('org:' + fid) % 1000) / 1000 < ORG_B_SHARE else 'org_a'
        for f in files:
            out_rows.append(dict(source=f['source'], key=f['key'], size_bytes=f['size_bytes'],
                                 ext=f['ext'], role=f['role'], doc_type=f['doc_type'], kind=kind_of(f),
                                 family=fid, rendition=f['rendition'],
                                 is_primary=int(prim[f['key']]), split=split, org=org,
                                 group_key=g, tags='|'.join(sorted(tags))))

    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'w', newline='') as g:
        w = csv.DictWriter(g, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    write_summary(a.summary, out_rows, rows, budget)
    print(f'{len(out_rows)} files in {len(chosen)} families -> {a.out}')


def write_summary(path, out, all_rows, budget):
    by_src = collections.Counter(r['source'] for r in out)
    gb = sum(int(r['size_bytes']) for r in out) / 1e9
    types_all = {(r['source'], kind_of(r)) for r in all_rows}
    types_in = {(r['source'], r['kind']) for r in out}
    tags = collections.Counter()
    fam_tags = {}
    for r in out:
        fam_tags.setdefault(r['family'], set()).update(r['tags'].split('|'))
    for t in fam_tags.values():
        tags.update(x for x in t if not x.startswith('kind:'))
    lines = ['# 5,000-file prototype sample', '',
             f'- Files: {len(out):,} in {len(fam_tags):,} families, {gb:.1f} GB to download',
             f'- Document kinds covered: {len(types_in)} of {len(types_all)}',
             f'- Primary files (parsed as main text): {sum(int(r["is_primary"]) for r in out):,}',
             f'- Split: dev {sum(r["split"] == "dev" for r in out):,} files, test {sum(r["split"] == "test" for r in out):,} files',
             f'- Orgs: org_a {sum(r["org"] == "org_a" for r in out):,} files, org_b {sum(r["org"] == "org_b" for r in out):,} files',
             '', '## Files per source', '', '| Source | Files | Budget |', '| --- | --- | --- |']
    for s, n in by_src.most_common():
        lines.append(f'| {s} | {n} | {budget.get(s, "")} |')
    lines += ['', '## Edge cases and test buckets (families)', '', '| Tag | Families |', '| --- | --- |']
    for t, n in sorted(tags.items()):
        lines.append(f'| {t} | {n} |')
    missing = sorted(types_all - types_in)
    if missing:
        lines += ['', '## Kinds not in the sample', ''] + [f'- {s}: {t}' for s, t in missing]
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    open(path, 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
