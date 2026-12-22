import json, collections, re, difflib, sys
sys.path.insert(0, '/tmp')
from match import nz, tn, cls, P, CUR, dn
R = [r for r in json.load(open('/tmp/rows.json')) if 'ماجستير' not in r['class']]
DID = {v: k for k, v in dn.items()}
FAC = '69c5b075a8d4cb46fcad4a9a'; SEM = '6af1a60b56513dc73c35179b'
RENAME = {('الشريعة و السنة', 2, 'فقه المعاملات'): 'فقه المعاملات -1', ('الشريعة والقانون', 2, 'أحاديث الأحكام - 2'): 'أحاديث الأحكام'}
cur = collections.defaultdict(dict)
for c in CUR:
    if c.get('term') == 2 and c.get('department_id') in dn and c.get('is_active') is not False: cur[(dn[c['department_id']], c['level'])].setdefault(nz(c['name']), []).append(c)
T = collections.defaultdict(list)
for t in P['teachers']: T[tn(t['full_name'])].append(t)
RM = collections.defaultdict(list)
for r in P['rooms']: RM[nz(r['name'])].append(r)
problems = []; tmap = {}
def teacher(name):
    name = name.split(' / ')[0].strip()
    if name in tmap: return tmap[name]
    OV = {'د/ عبدالله بن حامد باعلوي': 'د/ عبدالله بن حامد', 'د/ عمر بن حامد باعلوي': 'د. عمر حامد محمد باعلوي'}
    if name in OV:
        tmap[name] = [x for x in P['teachers'] if x['full_name'].strip() == OV[name]]; return tmap[name]
    k = tn(name)
    if k in T: c = T[k]
    else:
        parts = re.sub(r'^(أ\.م|أ\.د|د|أ)\s*[./]\s*', '', name).split()
        def fp(full): return [nz(x) for x in re.sub(r'^(أ\s*\.\s*م|أ\s*\.\s*د|د|أ)\s*[./]?\s+', '', full.strip()).split()]
        c = [t for ts in T.values() for t in ts if fp(t['full_name'])[:1] == [nz(parts[0])] and all(nz(p) in fp(t['full_name']) for p in parts)]
    tmap[name] = c; return c
plan = []
for r in R:
    d, lv, sec = cls(r['class'])
    if d.startswith('؟'): d = 'القسم العام - شريعة-تريم'
    nm = RENAME.get((d, lv, r['course']), r['course'])
    cc = cur[(d, lv)].get(nz(nm), [])
    tc = teacher(r['teacher']); rm = RM.get(nz(r['room']), [])
    rmf = [x for x in rm if x.get('faculty_id') == FAC] or rm
    if len(cc) != 1: problems.append(('course', d, lv, nm, len(cc)))
    if len(tc) != 1: problems.append(('teacher', r['teacher'], [t['full_name'] for t in tc]))
    if len(rmf) != 1: problems.append(('room', r['room'], [(x['name'], x.get('faculty_id')) for x in rm]))
    plan.append({'dep': d, 'dep_id': DID[d], 'level': lv, 'section': sec, 'day': r['day'], 'slot': r['period'], 'time': r['time'], 'course': nm, 'cc_id': cc[0]['id'] if len(cc) == 1 else None,
                 'teacher_pdf': r['teacher'], 'teacher': tc[0]['full_name'] if len(tc) == 1 else None, 'teacher_id': tc[0]['id'] if len(tc) == 1 else None,
                 'room': rmf[0]['name'] if len(rmf) == 1 else None, 'room_id': rmf[0]['id'] if len(rmf) == 1 else None})
json.dump(plan, open('/tmp/plan.json', 'w'), ensure_ascii=False)
if __name__ == '__main__':
    print(len(plan), 'slots;', 'problems:', len(problems))
    for p in sorted(set(map(str, problems))): print('  ', p)
    # one teacher per course-section?
    g = collections.defaultdict(set)
    for p in plan: g[(p['dep'], p['level'], p['section'], p['course'])].add(p['teacher_pdf'])
    print('course-sections:', len(g), 'multi-teacher:', [(k, v) for k, v in g.items() if len(v) > 1])
    secs = collections.defaultdict(set)
    for p in plan: secs[(p['dep'], p['level'])].add(p['section'])
    print({f'{k[0]} م{k[1]}': ''.join(sorted(v)) or '—' for k, v in sorted(secs.items(), key=str)})
    print('== fuzzy teacher mapping')
    for n, c in sorted(tmap.items()):
        if c and tn(n) != tn(c[0]['full_name']): print('  ', n, '→', ' | '.join(t['full_name'] for t in c))
    print('level1 curriculum:', [c[0]['name'] for c in cur[('القسم العام - شريعة-تريم', 1)].values()])
    print('teacher faculties:', collections.Counter(t.get('faculty_id') == FAC for n, c in tmap.items() for t in c[:1]))
