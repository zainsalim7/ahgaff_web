import requests, json, sys
A = 'https://api.ahgaff.net/api'
def login():
    r = requests.post(A + '/auth/login', json={'username': '22222', 'password': __import__('os').environ['PROD_PW']}, timeout=40)
    r.raise_for_status(); j = r.json()
    return {'Authorization': 'Bearer ' + j['access_token']}, j.get('user', {})
def get(h, path, **params):
    r = requests.get(A + path, headers=h, params=params, timeout=90)
    return r.status_code, (r.json() if r.headers.get('content-type', '').startswith('application/json') else r.text[:200])
