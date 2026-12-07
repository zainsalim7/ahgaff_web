# Overtime letter raise: duplicate detection by course overlap, ignore_previous / tag_previous, course_ids stored in teachers_list
import os
import pytest
import requests

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
if not BASE_URL:
    with open('/app/frontend/.env') as f:
        for line in f:
            if line.startswith('REACT_APP_BACKEND_URL='):
                BASE_URL = line.split('=', 1)[1].strip().rstrip('/')

TEACHER = '698e533beb4c6eb021c50302'      # حسن صالح — teaches in two depts
DEPT_A = '698e500997fef774e66e93a8'       # الشريعة والقانون (courses 69cd1f0b..., 6a343eaf...)
DEPT_B = '698e501d97fef774e66e93a9'       # الدراسات الإسلامية (courses 6ace901a..., 6ac2c04c...)
PERIOD = {'start_date': '2026-10-24', 'end_date': '2026-11-27'}
REC = {'name': 'TEST_جهة', 'title': 'TEST_رئيس الجامعة', 'suffix': 'المحترم'}
CREATED = []


@pytest.fixture(scope='module')
def s():
    sess = requests.Session()
    r = sess.post(f'{BASE_URL}/api/auth/login', json={'username': 'admin', 'password': 'admin123'})
    if r.status_code != 200:
        pytest.skip('login failed')
    sess.headers['Authorization'] = f"Bearer {r.json().get('access_token') or r.json().get('token')}"
    yield sess
    for lid in CREATED:
        sess.post(f'{BASE_URL}/api/letters/{lid}/revoke')
        sess.delete(f'{BASE_URL}/api/letters/{lid}')
    print('cleanup', CREATED)


def raise_(s, **kw):
    body = {'template_key': 'presidency', **PERIOD, 'teacher_id': TEACHER, 'recipient': REC, 'hide_empty': False, 'extra_note': 'TEST_dup_courses', **kw}
    r = s.post(f'{BASE_URL}/api/reports/teacher-workload/raise-letter', json=body, timeout=120)
    if r.status_code == 200:
        CREATED.append(r.json()['letter_id'])
    return r


def tl(s, lid):
    rows = s.get(f'{BASE_URL}/api/reports/teacher-workload/letters', params={'teacher_id': TEACHER}).json()['items']
    row = next(x for x in rows if x['letter_id'] == lid)
    return next(t for t in row['teachers_list'] if t['teacher_id'] == TEACHER)


class TestDupByCourses:
    def test_01_letter_a_stores_course_ids(self, s):
        r = raise_(s, teach_department_id=DEPT_A)
        assert r.status_code == 200, r.text
        e = tl(s, r.json()['letter_id'])
        assert set(e['course_ids']) == {'69cd1f0b12f04e7c1d6a4991', '6a343eaf15515862788eddab'}
        assert 'الفقه الإسلامي' in e['courses'] and len(e['courses']) == 2
        assert not e.get('prev_letter')

    def test_02_raised_endpoint_returns_letter_a_with_courses(self, s):
        d = s.get(f'{BASE_URL}/api/reports/teacher-workload/raised', params={**PERIOD, 'teacher_id': TEACHER}).json()
        it = next(x for x in d['items'] if x['teacher_id'] == TEACHER)
        l = next(x for x in it['letters'] if x['letter_id'] == CREATED[0])
        assert len(l['course_ids']) == 2 and len(l['courses']) == 2

    def test_03_disjoint_courses_raise_ok_without_tag(self, s):
        r = raise_(s, teach_department_id=DEPT_B)
        assert r.status_code == 200, r.text
        assert r.json()['tagged'] == 0
        e = tl(s, r.json()['letter_id'])
        assert not e.get('prev_letter')
        assert set(e['course_ids']) == {'6ace901ad7775476ff611baf', '6ac2c04cb031f88e942618de'}

    def test_04_overlapping_courses_without_flags_409(self, s):
        r = raise_(s)  # all courses -> intersects A and B
        assert r.status_code == 409, r.text
        assert 'سبق رفع' in r.json()['detail']

    def test_05_ignore_previous_200_no_tag(self, s):
        r = raise_(s, ignore_previous=True)
        assert r.status_code == 200, r.text
        assert r.json()['tagged'] == 0
        assert not tl(s, r.json()['letter_id']).get('prev_letter')
        # remove to free the period_key for the tag test
        lid = CREATED.pop()
        assert s.delete(f'{BASE_URL}/api/letters/{lid}').status_code == 200

    def test_06_tag_previous_tags(self, s):
        r = raise_(s, tag_previous=True)
        assert r.status_code == 200, r.text
        assert r.json()['tagged'] == 1
        assert tl(s, r.json()['letter_id']).get('prev_letter')

    def test_07_same_dept_A_again_after_A_overlaps_409(self, s):
        # same courses as A but different scope key (faculty_id irrelevant) — use amend mode bypasses period key; still dup by courses
        r = raise_(s, teach_department_id=DEPT_A, mode='amend')
        assert r.status_code == 409, r.text
