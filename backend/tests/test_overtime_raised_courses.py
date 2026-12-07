# Overtime sheet: PUT /reports/teacher-workload/raised-courses (mark courses of an OLD letter w/o course_ids) + effect on dup detection
import os
import pytest
import requests
from pymongo import MongoClient
from bson import ObjectId

BASE_URL = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
ENV = dict(l.split('=', 1) for l in open('/app/backend/.env').read().splitlines() if '=' in l)
db = MongoClient(ENV['MONGO_URL'].strip('"'))[ENV['DB_NAME'].strip('"')]

TEACHER = '698e533beb4c6eb021c50302'
DEPT_A = '698e500997fef774e66e93a8'
DEPT_B = '698e501d97fef774e66e93a9'
CA = '69cd1f0b12f04e7c1d6a4991'   # course in DEPT_A
PERIOD = {'start_date': '2026-10-24', 'end_date': '2026-11-27'}
REC = {'name': 'TEST_جهة', 'title': 'TEST_رئيس الجامعة'}
CREATED = []
ST = {}


def login(u, p):
    s = requests.Session()
    r = s.post(f'{BASE_URL}/api/auth/login', json={'username': u, 'password': p})
    if r.status_code != 200:
        pytest.skip(f'login {u} failed')
    s.headers['Authorization'] = f"Bearer {r.json().get('access_token') or r.json().get('token')}"
    return s


@pytest.fixture(scope='module')
def s():
    sess = login('admin', 'admin123')
    yield sess
    for lid in CREATED:
        sess.delete(f'{BASE_URL}/api/letters/{lid}')
        db.letters.delete_one({'_id': ObjectId(lid), 'linked_report.type': 'overtime'})
        db.overtime_letter_links.delete_many({'letter_id': lid})
    print('cleanup', CREATED)


def raise_(s, **kw):
    body = {'template_key': 'presidency', **PERIOD, 'teacher_id': TEACHER, 'recipient': REC, 'hide_empty': False, 'extra_note': 'TEST_raised_courses', **kw}
    r = s.post(f'{BASE_URL}/api/reports/teacher-workload/raise-letter', json=body, timeout=120)
    if r.status_code == 200:
        CREATED.append(r.json()['letter_id'])
    return r


def raised_letter(s, lid):
    d = s.get(f'{BASE_URL}/api/reports/teacher-workload/raised', params={**PERIOD, 'teacher_id': TEACHER}).json()
    it = next((x for x in d['items'] if x['teacher_id'] == TEACHER), None)
    return next((l for l in (it or {}).get('letters', []) if l['letter_id'] == lid), None)


def put(s, **kw):
    return s.put(f'{BASE_URL}/api/reports/teacher-workload/raised-courses', json={'letter_id': ST['lid'], 'teacher_id': TEACHER, 'course_id': CA, 'course_name': ST.get('ca_name', 'X'), 'on': True, **kw})


class TestRaisedCourses:
    def test_01_create_old_letter(self, s):
        r = raise_(s)
        assert r.status_code == 200, r.text
        lid = r.json()['letter_id']
        ST['lid'] = lid
        doc = db.letters.find_one({'_id': ObjectId(lid)})
        te = next(t for t in doc['linked_report']['teachers_list'] if t['teacher_id'] == TEACHER)
        ST['ca_name'] = te['courses'][te['course_ids'].index(CA)]
        ST['orig'] = {k: doc.get(k) for k in ('subject', 'body', 'status', 'number_display')}
        ST['ot'] = te.get('overtime_hours')
        db.letters.update_one({'_id': ObjectId(lid)}, {'$unset': {'linked_report.teachers_list.$[].course_ids': '', 'linked_report.teachers_list.$[].courses': ''}})
        l = raised_letter(s, lid)
        assert l and l['course_ids'] == [] and l['courses'] == []

    def test_02_teacher_forbidden(self, s):
        t = login('teacher180156', 'teacher123')
        r = put(t)
        assert r.status_code == 403, r.text
        assert raised_letter(s, ST['lid'])['course_ids'] == []

    def test_03_teacher_not_in_letter_404_and_bad_id_400(self, s):
        assert put(s, teacher_id='000000000000000000000000').status_code == 404
        assert put(s, letter_id='bad').status_code == 400
        assert put(s, letter_id=str(ObjectId())).status_code == 404

    def test_04_mark_on_persists_and_idempotent(self, s):
        assert put(s).status_code == 200
        assert put(s).status_code == 200
        l = raised_letter(s, ST['lid'])
        assert l['course_ids'] == [CA] and l['courses'] == [ST['ca_name']]
        doc = db.letters.find_one({'_id': ObjectId(ST['lid'])})
        assert {k: doc.get(k) for k in ('subject', 'body', 'status', 'number_display')} == ST['orig']
        te = next(t for t in doc['linked_report']['teachers_list'] if t['teacher_id'] == TEACHER)
        assert te.get('overtime_hours') == ST['ot']

    def test_05_disjoint_dept_b_now_not_duplicate(self, s):
        r = raise_(s, teach_department_id=DEPT_B)
        assert r.status_code == 200, r.text
        assert r.json()['tagged'] == 0
        lid = CREATED.pop()
        s.delete(f'{BASE_URL}/api/letters/{lid}')
        db.letters.delete_one({'_id': ObjectId(lid), 'linked_report.type': 'overtime'})
        db.overtime_letter_links.delete_many({'letter_id': lid})

    def test_06_intersecting_dept_a_still_duplicate(self, s):
        r = raise_(s, teach_department_id=DEPT_A)
        assert r.status_code == 409, r.text

    def test_07_unmark_returns_to_legacy(self, s):
        assert put(s, on=False).status_code == 200
        l = raised_letter(s, ST['lid'])
        assert l['course_ids'] == [] and l['courses'] == []
        r = raise_(s, teach_department_id=DEPT_B)
        assert r.status_code == 409, r.text
