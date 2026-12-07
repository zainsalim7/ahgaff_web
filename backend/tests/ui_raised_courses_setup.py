# Helper for UI test: `setup` creates TEST old overtime letter (course_ids stripped); `cleanup <lid>` removes it + links
import sys, requests
from pymongo import MongoClient
from bson import ObjectId
B = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0].rstrip('/')
ENV = dict(l.split('=', 1) for l in open('/app/backend/.env').read().splitlines() if '=' in l)
db = MongoClient(ENV['MONGO_URL'].strip('"'))[ENV['DB_NAME'].strip('"')]
s = requests.Session()
s.headers['Authorization'] = 'Bearer ' + s.post(f'{B}/api/auth/login', json={'username': 'admin', 'password': 'admin123'}).json()['access_token']
if sys.argv[1] == 'setup':
    r = s.post(f'{B}/api/reports/teacher-workload/raise-letter', json={'template_key': 'presidency', 'start_date': '2026-10-24', 'end_date': '2026-11-27',
               'teacher_id': '698e533beb4c6eb021c50302', 'hide_empty': False, 'recipient': {'name': 'TEST_جهة', 'title': 'TEST_r'}, 'extra_note': 'TEST_ui_marks'})
    lid = r.json()['letter_id']
    db.letters.update_one({'_id': ObjectId(lid)}, {'$unset': {'linked_report.teachers_list.$[].course_ids': '', 'linked_report.teachers_list.$[].courses': ''}})
    print(lid, db.letters.find_one({'_id': ObjectId(lid)})['number_display'])
else:
    for lid in sys.argv[2:]:
        print(s.delete(f'{B}/api/letters/{lid}').status_code)
        db.letters.delete_one({'_id': ObjectId(lid), 'linked_report.type': 'overtime'})
        db.overtime_letter_links.delete_many({'letter_id': lid})
    print('overtime letters left:', db.letters.count_documents({'linked_report.type': 'overtime'}))
