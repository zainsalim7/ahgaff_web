# Overtime letter: course_ids filter on raise-letter / letter-status / period key + teacher 403 on raised-courses (iteration_245)
import pytest
import requests
from pymongo import MongoClient
from bson import ObjectId

BASE_URL = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
ENV = dict(l.split('=', 1) for l in open('/app/backend/.env').read().splitlines() if '=' in l)
db = MongoClient(ENV['MONGO_URL'].strip('"'))[ENV['DB_NAME'].strip('"')]

TEACHER = '698e533beb4c6eb021c50302'
DEPT_A = '698e500997fef774e66e93a8'
CA = '69cd1f0b12f04e7c1d6a4991'   # course in DEPT_A (marked on old letter)
PERIOD = {'start_date': '2026-10-24', 'end_date': '2026-11-27'}
BASEKEY = f"{PERIOD['start_date']}|{PERIOD['end_date']}||||{TEACHER}"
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


def _del(sess, lid):
    sess.delete(f'{BASE_URL}/api/letters/{lid}')
    db.letters.delete_one({'_id': ObjectId(lid), 'linked_report.type': 'overtime'})
    db.overtime_letter_links.delete_many({'letter_id': lid})


@pytest.fixture(scope='module')
def s():
    sess = login('admin', 'admin123')
    yield sess
    for lid in CREATED:
        _del(sess, lid)
    print('cleanup', CREATED)


def raise_(s, **kw):
    body = {'template_key': 'presidency', **PERIOD, 'teacher_id': TEACHER, 'recipient': REC, 'hide_empty': False, 'extra_note': 'TEST_course_filter', **kw}
    r = s.post(f'{BASE_URL}/api/reports/teacher-workload/raise-letter', json=body, timeout=120)
    if r.status_code == 200:
        CREATED.append(r.json()['letter_id'])
    return r


def status(s, **kw):
    return s.get(f'{BASE_URL}/api/reports/teacher-workload/letter-status', params={**PERIOD, 'teacher_id': TEACHER, **kw}).json()


def put(s, **kw):
    return s.put(f'{BASE_URL}/api/reports/teacher-workload/raised-courses', json={'letter_id': ST['old'], 'teacher_id': TEACHER, 'course_id': CA, 'course_name': ST.get('ca_name', 'X'), 'on': True, **kw})


def sheet_ot(s, course_ids=None):
    p = {**PERIOD, 'teacher_id': TEACHER}
    if course_ids:
        p['course_ids'] = course_ids
    d = s.get(f'{BASE_URL}/api/reports/teacher-workload', params=p, timeout=120).json()
    t = next(x for x in d['teachers'] if x['teacher_db_id'] == TEACHER)
    return t


class TestCourseFilterLetter:
    def test_01_old_letter_unfiltered_key_unchanged(self, s):
        r = raise_(s)
        assert r.status_code == 200, r.text
        lid = r.json()['letter_id']
        ST['old'] = lid
        doc = db.letters.find_one({'_id': ObjectId(lid)})
        assert doc['linked_report']['period_key'] == BASEKEY
        assert doc['linked_report']['course_ids'] == []
        te = next(t for t in doc['linked_report']['teachers_list'] if t['teacher_id'] == TEACHER)
        ST['all_courses'] = list(te['course_ids'])
        ST['names'] = dict(zip(te['course_ids'], te['courses']))
        ST['ca_name'] = ST['names'][CA]
        others = [c for c in te['course_ids'] if c != CA]
        assert len(others) >= 2, others
        ST['cb'], ST['cc'] = others[0], others[1]
        db.letters.update_one({'_id': ObjectId(lid)}, {'$unset': {'linked_report.teachers_list.$[].course_ids': '', 'linked_report.teachers_list.$[].courses': ''}})
        assert status(s)['has_active'] is True

    def test_02_teacher_put_403_admin_200(self, s):
        t = login('teacher180156', 'teacher123')
        r = put(t)
        assert r.status_code == 403, r.text
        doc = db.letters.find_one({'_id': ObjectId(ST['old'])})
        te = next(x for x in doc['linked_report']['teachers_list'] if x['teacher_id'] == TEACHER)
        assert not te.get('course_ids')
        r = put(s)
        assert r.status_code == 200 and r.json()['ok'] is True

    def test_03_status_with_unmarked_course_filter_is_separate_key(self, s):
        assert status(s, course_ids=ST['cb'])['has_active'] is False
        assert status(s)['has_active'] is True

    def test_04_raise_unmarked_course_succeeds_and_only_that_course(self, s):
        r = raise_(s, course_ids=ST['cb'])
        assert r.status_code == 200, r.text
        assert r.json()['tagged'] == 0
        lid = r.json()['letter_id']
        ST['lb'] = lid
        doc = db.letters.find_one({'_id': ObjectId(lid)})
        lr = doc['linked_report']
        assert lr['period_key'] == BASEKEY + f"|c:{ST['cb']}"
        assert lr['course_ids'] == [ST['cb']]
        te = next(t for t in lr['teachers_list'] if t['teacher_id'] == TEACHER)
        assert te['course_ids'] == [ST['cb']], te
        sh = sheet_ot(s, ST['cb'])
        assert [c['course_id'] for c in sh['courses']] == [ST['cb']]
        assert te['overtime_hours'] == round(max(0.0, sh['summary']['overtime_hours']), 2)
        assert lr['overtime_hours'] == sh['summary']['overtime_hours'] or lr['overtime_hours'] == round(max(0.0, sh['summary']['overtime_hours']), 2)
        ST['full_ot'] = sheet_ot(s)['summary']['overtime_hours']
        print('cb ot', te['overtime_hours'], 'full ot', ST['full_ot'])
        link = db.overtime_letter_links.find_one({'letter_id': lid})
        assert link['period_key'] == lr['period_key']
        assert status(s, course_ids=ST['cb'])['has_active'] is True

    def test_05_same_course_filter_twice_needs_amend(self, s):
        r = raise_(s, course_ids=ST['cb'])
        assert r.status_code == 409 and 'مرفوعة مسبقاً' in r.json()['detail'], r.text

    def test_06_same_filter_amend_hits_course_dup(self, s):
        # amend bypasses period-key check; previous letter for cb now has course_ids=[cb] -> course dup 409 unless tag/ignore
        r = raise_(s, course_ids=ST['cb'], mode='amend')
        assert r.status_code == 409 and 'سبق رفع' in r.json()['detail'], r.text
        r = raise_(s, course_ids=ST['cb'], mode='amend', tag_previous=True)
        assert r.status_code == 200, r.text
        assert r.json()['tagged'] == 1

    def test_07_different_course_filter_allowed(self, s):
        assert status(s, course_ids=ST['cc'])['has_active'] is False
        r = raise_(s, course_ids=ST['cc'])
        assert r.status_code == 200, r.text
        doc = db.letters.find_one({'_id': ObjectId(r.json()['letter_id'])})
        assert doc['linked_report']['period_key'].endswith(f"|c:{ST['cc']}")

    def test_08_order_insensitive_key(self, s):
        a, b = sorted([ST['cb'], ST['cc']])
        assert status(s, course_ids=f'{b},{a}') == status(s, course_ids=f'{a}, {b}')

    def test_09_marked_course_filter_is_dup(self, s):
        r = raise_(s, course_ids=CA)
        assert r.status_code == 409 and 'سبق رفع' in r.json()['detail'], r.text

    def test_10_no_course_filter_unchanged_key_dup(self, s):
        r = raise_(s)
        assert r.status_code == 409 and 'مرفوعة مسبقاً' in r.json()['detail'], r.text

    def test_11_course_ids_ignored_without_teacher(self, s):
        # course filter only applies with teacher_id -> key unchanged
        d = s.get(f'{BASE_URL}/api/reports/teacher-workload/letter-status', params={**PERIOD, 'course_ids': ST['cb']}).json()
        d2 = s.get(f'{BASE_URL}/api/reports/teacher-workload/letter-status', params={**PERIOD}).json()
        assert d == d2
