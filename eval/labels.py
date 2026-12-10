"""Free labels taken from file paths.

The system never sees the path when it classifies or extracts, so these
labels are an honest test of what it reads from the text. Each rule only
emits a label when the path pattern matches exactly.
"""
import os, re

MONTHS = {m: i for i, m in enumerate(
    ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}
LEG_TYPES = {'ukpga': 'UK Public General Act', 'uksi': 'UK Statutory Instrument',
             'ssi': 'Scottish Statutory Instrument', 'wsi': 'Welsh Statutory Instrument',
             'nisr': 'Northern Ireland Statutory Rule', 'asp': 'Act of the Scottish Parliament',
             'eur': 'EU Regulation', 'eudn': 'EU Decision', 'eudr': 'EU Directive'}


def path_labels(source, key):
    """Return {field: value} for the core fields the path gives away."""
    p = key.split('/')
    base = os.path.basename(key)
    out = {}
    if source == 'legislation' and len(p) >= 6 and p[3].isdigit():
        out['year'] = p[3]
        if p[4].isdigit():
            out['number'] = p[4]
        if p[2] in LEG_TYPES:
            out['legislation_type'] = LEG_TYPES[p[2]]
    elif source == 'edgar' and len(p) >= 6:
        out['form_type'] = p[2]
        ex = p[5]
        if re.fullmatch(r'\d+(\.\d+)?', ex):
            out['exhibit_number'] = ex
    elif source == 'ecourts':
        m = re.match(r'([A-Z]{4}\d{12})_\d+_(\d{4}-\d{2}-\d{2})', base)
        if m:
            out['cnr_number'] = m.group(1)
            out['order_date'] = m.group(2)
    elif source == 'uksc' and len(p) >= 4:
        m = re.fullmatch(r'uksc-(\d{4})-(\d{4})', p[3])
        if m:
            out['case_id'] = f'UKSC {m.group(1)}/{m.group(2)}'
    elif source == 'swarb':
        m = re.search(r'-(\d{1,2})-([a-z]{3})-(\d{4})(?:-\d+)?\.json$', base)
        if m and m.group(2) in MONTHS:
            out['decision_date'] = f'{m.group(3)}-{MONTHS[m.group(2)]:02d}-{int(m.group(1)):02d}'
    elif source == 'govinfo' and len(p) >= 5:
        m = re.fullmatch(r'USCOURTS-([a-z]+)-(\d+)_(\d{2})-([a-z]{2})-(\d+)', p[4])
        if m:
            out['docket_number'] = f'{m.group(2)}:{m.group(3)}-{m.group(4)}-{m.group(5)}'
    return out
