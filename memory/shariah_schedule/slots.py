import sys, json, requests, time
sys.path.insert(0, '/tmp')
from prod import *
h, u = login(); SEM = '6af1a60b56513dc73c35179b'; FAC = '69c5b075a8d4cb46fcad4a9a'
plan = json.load(open('/tmp/plan.json')); limit = int(sys.argv[1]) if len(sys.argv) > 1 else 10**6
sc, ws = get(h, '/weekly-schedule', faculty_id=FAC, semester_id=SEM)
have = {(s['course_id'], s['day'], s['slot_number']): s for s in ws}
log = json.load(open('/tmp/slots_log.json')) if __import__('os').path.exists('/tmp/slots_log.json') else []
done = 0
for p in plan:
    k = (p['course_id'], p['day'], p['slot'])
    if k in have: continue
    if done >= limit: break
    body = {'faculty_id': FAC, 'department_id': p['dep_id'], 'level': p['level'], 'section': p['section'], 'day': p['day'], 'slot_number': p['slot'], 'course_id': p['course_id'],
            'teacher_id': p['teacher_id'], 'room_id': p['room_id'], 'slot_type': 'theory'}
    r = requests.post(A + '/weekly-schedule', headers=h, json=body, timeout=60)
    j = r.json() if r.headers.get('content-type', '').startswith('application/json') else {'raw': r.text[:200]}
    log.append({'k': k, 'status': r.status_code, 'resp': j if r.status_code != 200 else {'id': j.get('id')}})
    if r.status_code != 200: print('FAIL', p['dep'], p['level'], p['section'], p['day'], p['slot'], p['course'], r.status_code, json.dumps(j, ensure_ascii=False)[:300], flush=True)
    elif done == 0: print('first:', json.dumps(j, ensure_ascii=False)[:700], flush=True)
    done += 1
    json.dump(log, open('/tmp/slots_log.json', 'w'), ensure_ascii=False)
print('created attempts', done, 'ok', sum(1 for l in log if l['status'] == 200), flush=True)
