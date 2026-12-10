"""Download the sample (or the full corpus) to the external SSD.

Resumable: files already on disk with the right size are skipped.
Each file is written to a temp name and renamed only after its size
matches the index, then its SHA-256 goes into the manifest.

Usage:
    export DATA_ROOT=/Volumes/<your SSD>/conqr
    python scripts/download_sample.py --sample data/sample_5000.csv \
        --urls data/legal-corpus-100k-presigned-urls.csv --workers 16

Pass --sample all to download all 100,000 files.
Output: $DATA_ROOT/raw/<key>, data/download_manifest.csv
"""
import argparse, csv, hashlib, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CHUNK = 1 << 20


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def fetch(url, dest, size, retries=4):
    if os.path.exists(dest) and os.path.getsize(dest) == size:
        return 'skipped', sha256_of(dest), ''
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + '.part'
    err = ''
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(tmp, 'wb') as f:
                while True:
                    b = r.read(CHUNK)
                    if not b:
                        break
                    f.write(b)
            got = os.path.getsize(tmp)
            if got != size:
                err = f'size {got} != {size}'
                raise IOError(err)
            os.replace(tmp, dest)
            return 'ok', sha256_of(dest), ''
        except Exception as e:                      # temporary: retry with backoff
            err = str(e)[:200]
            if '403' in err and 'Expired' in err:
                break                               # permanent: link expired
            time.sleep(2 ** attempt)
    if os.path.exists(tmp):
        os.remove(tmp)
    return 'failed', '', err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sample', default='data/sample_5000.csv', help="sample CSV, or 'all'")
    ap.add_argument('--urls', default='data/legal-corpus-100k-presigned-urls.csv')
    ap.add_argument('--root', default=os.environ.get('DATA_ROOT'))
    ap.add_argument('--manifest', default='data/download_manifest.csv')
    ap.add_argument('--workers', type=int, default=16)
    a = ap.parse_args()
    if not a.root:
        sys.exit('Set DATA_ROOT (the SSD folder) or pass --root')

    urls = {r['key']: r for r in csv.DictReader(open(a.urls))}
    if a.sample == 'all':
        keys = list(urls)
    else:
        keys = [r['key'] for r in csv.DictReader(open(a.sample))]
    missing = [k for k in keys if k not in urls]
    if missing:
        print(f'warning: {len(missing)} keys have no URL, e.g. {missing[0]}')
    jobs = [(k, urls[k]['url'], int(urls[k]['size_bytes'])) for k in keys if k in urls]
    total = sum(s for _, _, s in jobs)
    print(f'{len(jobs)} files, {total / 1e9:.2f} GB -> {a.root}/raw')

    done = 0
    with open(a.manifest, 'w', newline='') as g, ThreadPoolExecutor(a.workers) as ex:
        w = csv.writer(g)
        w.writerow(['key', 'status', 'size_bytes', 'sha256', 'error'])
        futs = {ex.submit(fetch, u, os.path.join(a.root, k), s): (k, s) for k, u, s in jobs}
        counts = {'ok': 0, 'skipped': 0, 'failed': 0}
        for fut in as_completed(futs):
            k, s = futs[fut]
            status, digest, err = fut.result()
            counts[status] += 1
            w.writerow([k, status, s, digest, err])
            done += 1
            if done % 250 == 0 or done == len(jobs):
                print(f'{done}/{len(jobs)} {counts}', flush=True)
    print('manifest ->', a.manifest)


if __name__ == '__main__':
    main()
