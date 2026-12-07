# Legacy letter (teachers_list without course_ids) must still count as duplicate even for disjoint courses
import os, requests
from pymongo import MongoClient
from bson import ObjectId
B = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
db = MongoClient(os.environ['MONGO_URL'])[os.environ['DB_NAME']]
s = requests.Session()
s.headers['Authorization'] = 'Bearer ' + s.post(f'{B}/api/auth/login', json={'username': 'admin', 'password': 'admin123'}).json()['access_token']
P = {'template_key': 'presidency', 'start_date': '2026-10-24', 'end_date': '2026-11-27', 'teacher_id': '698e533beb4c6eb021c50302', 'hide_empty': False,
     'recipient': {'name': 'TEST_جهة', 'title': 'TEST_r'}, 'extra_note': 'TEST_legacy'}
created = []
try:
    r = s.post(f'{B}/api/reports/teacher-workload/raise-letter', json={**P, 'teach_department_id': '698e500997fef774e66e93a8'}); print('A', r.status_code)
    lid = r.json()['letter_id']; created.append(lid)
    db.letters.update_one({'_id': ObjectId(lid)}, {'$unset': {'linked_report.teachers_list.$[].course_ids': '', 'linked_report.teachers_list.$[].courses': ''}})
    r = s.post(f'{B}/api/reports/teacher-workload/raise-letter', json={**P, 'teach_department_id': '698e501d97fef774e66e93a9'})
    print('B legacy disjoint ->', r.status_code, 'PASS' if r.status_code == 409 else 'FAIL', r.text[:150])
    if r.status_code == 200: created.append(r.json()['letter_id'])
    r = s.post(f'{B}/api/reports/teacher-workload/raise-letter', json={**P, 'teach_department_id': '698e501d97fef774e66e93a9', 'ignore_previous': True})
    print('B legacy ignore ->', r.status_code, r.json().get('tagged'))
    if r.status_code == 200: created.append(r.json()['letter_id'])
finally:
    for lid in created:
        print('del', lid, s.delete(f'{B}/api/letters/{lid}').status_code)
    for lid in created + ['6b171edf1ec952b0b592f953', '6b171ee01ec952b0b592f95a', '6b171ee01ec952b0b592f969']:
        db.overtime_letter_links.delete_many({'letter_id': lid})
    print('remaining TEST letters:', db.letters.count_documents({'linked_report.type': 'overtime'}))
