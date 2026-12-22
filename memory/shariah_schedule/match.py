import json, collections, re, difflib
R = json.load(open('/tmp/rows.json')); P = json.load(open('/tmp/prod_raw.json')); CUR = json.load(open('/tmp/prod_curr.json'))
dn = {d['id']: d['name'].strip() for d in P['departments']}
TR = {ord(a): b for a, b in zip('٠١٢٣٤٥٦٧٨٩أإآىة', '0123456789ااايه')}
def nz(s):
    s = str(s or '').translate(TR)
    s = re.sub(r'[\s\-–—_/().،,]+', '', s); return s.replace('ـ', '').replace('ؤ', 'و').replace('ئ', 'ي')
def tn(s):
    s = re.sub(r'^(أ\.م|ا\.م|أ\.د|د|أ|ا)\s*[./]\s*', '', s.strip()); return nz(s)
DEP = {'شريعة وقانون': 'الشريعة والقانون', 'الشريعة والسنة': 'الشريعة و السنة', 'شريعة': 'الشريعة'}
LV = {'الأول': 1, 'الثاني': 2, 'الثالث': 3, 'الرابع': 4, 'الخامس': 5}
def cls(t):
    m = re.match(r'المستوى (\S+) ?(.*)', t); lv = LV[m[1]]; rest = m[2].strip()
    if 'ماجستير' in rest: return ('الفقه وأصوله - ماجستير', 1, '')
    sec = ''
    if rest[-2:] in (' أ', ' ب', ' ج', ' د'): sec, rest = rest[-1], rest[:-2].strip()
    return (DEP.get(rest, rest or '؟ المستوى الأول'), lv, sec)
cur = collections.defaultdict(dict)
for c in CUR:
    if c.get('term') == 2 and c.get('department_id') in dn: cur[(dn[c['department_id']], c['level'])][nz(c['name'])] = c
T = {tn(t['full_name']): t for t in P['teachers']}
RM = {nz(r['name']): r for r in P['rooms']}
pc = collections.defaultdict(collections.Counter)
for r in R: r['cls'] = cls(r['class']); pc[tuple(r['cls'])][r['course']] += 1
if __name__ == '__main__':
    miss_c = collections.defaultdict(set); extra = {}
    for k in sorted(pc, key=str):
        cu = cur.get((k[0], k[1]), {})
        for c in pc[k]:
            if nz(c) not in cu:
                near = difflib.get_close_matches(nz(c), list(cu), 1, 0.6)
                miss_c[(k[0], k[1])].add((c, cu[near[0]]['name'] if near else None))
        extra[k] = [v['name'] for n, v in cu.items() if n not in {nz(c) for c in pc[k]}]
    print('== PDF courses not in curriculum term2 (exact) → nearest:')
    for k, v in miss_c.items(): print(' ', k, sorted(v, key=str))
    print('== curriculum term2 courses not in PDF:')
    for k, v in extra.items():
        if v: print(' ', k, v)
    mt = sorted({r['teacher'] for r in R if ' / ' not in r['teacher'] and tn(r['teacher']) not in T})
    print('== teachers not matched', len(mt), 'of', len({r['teacher'] for r in R}))
    for t in mt: print('  ', t, '→', [T[x]['full_name'] for x in difflib.get_close_matches(tn(t), list(T), 2, 0.55)])
    print('== rooms not matched', sorted({r['room'] for r in R if nz(r['room']) not in RM}))
    print('== lectures per course per class (weekly count) distribution', collections.Counter(n for v in pc.values() for n in v.values()))
    json.dump(R, open('/tmp/rows.json', 'w'), ensure_ascii=False)
