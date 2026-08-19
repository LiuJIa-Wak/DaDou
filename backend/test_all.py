"""全面回归测试脚本 — DaDou 小说写作助手 v0.3"""

import requests

BASE = 'http://localhost:8000'
errors = []


def test(name, expected_status, resp):
    ok = resp.status_code == expected_status
    if not ok:
        errors.append(
            f'FAIL {name}: expected {expected_status}, '
            f'got {resp.status_code} -> {resp.text[:200]}'
        )
        print(f'  FAIL {name}: {resp.status_code}')
    else:
        print(f'  OK   {name}: {resp.status_code}')


# ========== 0. Health ==========
print('=== 0. Health ===')
r = requests.get(f'{BASE}/health')
test('health', 200, r)

# ========== 1. Auth ==========
print('=== 1. Auth ===')
r = requests.post(f'{BASE}/api/auth/register',
                   json={'username': 'tester01', 'password': 'abc123'})
test('register', 201, r)

r = requests.post(f'{BASE}/api/auth/register',
                   json={'username': 'tester01', 'password': 'abc123'})
test('duplicate register', 409, r)

r = requests.post(f'{BASE}/api/auth/register',
                   json={'username': 'tester03', 'password': '123'})
test('short password', 422, r)

r = requests.post(f'{BASE}/api/auth/login',
                   json={'username': 'tester01', 'password': 'abc123'})
test('login', 200, r)
token = r.json().get('access_token', '') if r.status_code == 200 else ''
headers = {'Authorization': f'Bearer {token}'} if token else {}

r = requests.post(f'{BASE}/api/auth/login',
                   json={'username': 'tester01', 'password': 'wrong'})
test('wrong password', 401, r)

r = requests.get(f'{BASE}/api/auth/me', headers=headers)
test('me', 200, r)

r = requests.put(f'{BASE}/api/auth/me/llm',
                  json={'api_key': 'sk-test'}, headers=headers)
test('update llm', 200, r)
if r.status_code == 200 and not r.json().get('has_custom_llm'):
    errors.append('BUG: has_custom_llm should be True after setting api_key')

# ========== 2. User Isolation ==========
print('=== 2. User Isolation ===')
r = requests.post(f'{BASE}/api/auth/register',
                   json={'username': 'tester02', 'password': 'abc456'})
test('register user2', 201, r)
r2 = requests.post(f'{BASE}/api/auth/login',
                    json={'username': 'tester02', 'password': 'abc456'})
token2 = r2.json().get('access_token', '')
headers2 = {'Authorization': f'Bearer {token2}'}

# ========== 3. Tools ==========
print('=== 3. Tools ===')
r = requests.get(f'{BASE}/api/tools', headers=headers)
test('list tools', 200, r)
if r.status_code == 200:
    tools = r.json().get('tools', [])
    if len(tools) != 12:
        errors.append(f'BUG: expected 12 tools, got {len(tools)}')

# ========== 5. Novel Projects ==========
print('=== 5. Novel Projects ===')
r = requests.post(f'{BASE}/api/projects', json={
    'title': '测试小说', 'genre': '玄幻',
    'synopsis': '一个测试项目', 'word_count_target': 100000,
}, headers=headers)
test('create project', 201, r)
project_id = r.json().get('id', '') if r.status_code == 201 else None

r = requests.get(f'{BASE}/api/projects', headers=headers)
test('list projects', 200, r)
if r.status_code == 200 and len(r.json()) == 0:
    errors.append('BUG: project list should not be empty')

if project_id:
    r = requests.get(f'{BASE}/api/projects/{project_id}', headers=headers)
    test('get project', 200, r)

    r = requests.put(f'{BASE}/api/projects/{project_id}',
                      json={'title': '测试小说v2'}, headers=headers)
    test('update project', 200, r)

r = requests.get(f'{BASE}/api/projects', headers=headers2)
test('isolation: user2 sees empty projects', 200, r)
if r.status_code == 200 and len(r.json()) != 0:
    errors.append('BUG: 用户2看到了用户1的项目')

# ========== 6. Chapters ==========
print('=== 6. Chapters ===')
if project_id:
    r = requests.post(f'{BASE}/api/projects/{project_id}/chapters',
                       json={'title': '第一章 觉醒'}, headers=headers)
    test('create chapter', 201, r)
    ch1_id = r.json().get('id', '') if r.status_code == 201 else None

    r = requests.post(f'{BASE}/api/projects/{project_id}/chapters',
                       json={'title': '第二章 修炼'}, headers=headers)
    test('create chapter 2', 201, r)
    ch2_id = r.json().get('id', '') if r.status_code == 201 else None

    if ch1_id:
        r = requests.put(f'{BASE}/api/projects/{project_id}/chapters/{ch1_id}',
                          json={'content': '天元大陆，青阳城。\n\n叶凡睁开双眼...',
                                'title': '第一章 觉醒之日'},
                          headers=headers)
        test('update chapter content', 200, r)
        if r.status_code == 200:
            data = r.json()
            if data.get('word_count', 0) == 0:
                errors.append('BUG: word_count should be > 0 after saving content')

    r = requests.get(f'{BASE}/api/projects/{project_id}/chapters', headers=headers)
    test('list chapters', 200, r)
    if r.status_code == 200 and len(r.json()) != 2:
        errors.append(f'BUG: expected 2 chapters, got {len(r.json())}')

    # reorder
    if ch1_id and ch2_id:
        r = requests.patch(f'{BASE}/api/projects/{project_id}/chapters/reorder',
                            json={'order': [ch2_id, ch1_id]}, headers=headers)
        test('reorder chapters', 200, r)

    if ch2_id:
        r = requests.delete(
            f'{BASE}/api/projects/{project_id}/chapters/{ch2_id}',
            headers=headers)
        test('delete chapter', 204, r)
else:
    ch1_id = None
    print('  SKIP chapter tests (no project)')

# ========== 7. Settings ==========
print('=== 7. Settings ===')
if project_id:
    r = requests.post(f'{BASE}/api/projects/{project_id}/settings', json={
        'category': 'character', 'name': '主角-叶凡',
        'content': '18岁，叶家少主，天生神体',
    }, headers=headers)
    test('create setting', 201, r)
    setting_id = r.json().get('id', '') if r.status_code == 201 else None

    r = requests.get(f'{BASE}/api/projects/{project_id}/settings',
                      headers=headers)
    test('list settings', 200, r)

    if setting_id:
        r = requests.put(
            f'{BASE}/api/projects/{project_id}/settings/{setting_id}',
            json={'content': '18岁，叶家少主，觉醒天级灵脉'}, headers=headers)
        test('update setting', 200, r)

        r = requests.delete(
            f'{BASE}/api/projects/{project_id}/settings/{setting_id}',
            headers=headers)
        test('delete setting', 204, r)

# ========== 8. Writing Sessions ==========
print('=== 8. Writing Sessions ===')
if project_id:
    r = requests.get(f'{BASE}/api/writing/projects/{project_id}/sessions',
                      headers=headers)
    test('list writing sessions', 200, r)

# ========== 9. Auth Required ==========
print('=== 9. Auth Required ===')
auth_paths = [
    ('GET', '/api/auth/me'),
    ('GET', '/api/projects'),
    ('POST', '/api/projects'),
    ('GET', '/api/tools'),
]
for method, path in auth_paths:
    if method == 'GET':
        r = requests.get(f'{BASE}{path}')
    elif method == 'POST':
        r = requests.post(f'{BASE}{path}')
    test(f'auth: {method} {path}', 401, r)

# ========== Cleanup ==========
print('=== Cleanup ===')
if project_id:
    r = requests.delete(f'{BASE}/api/projects/{project_id}', headers=headers)
    test('delete project', 204, r)

# ========== Summary ==========
print()
print('=' * 50)
if errors:
    print(f'{len(errors)} BUGS FOUND:')
    for e in errors:
        print(f'  {e}')
else:
    print('ALL TESTS PASSED - 0 bugs found')
print('=' * 50)
