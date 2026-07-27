"""全面回归测试脚本"""
import requests, os, tempfile

BASE = 'http://localhost:8000'
errors = []

def test(name, expected_status, resp):
    ok = resp.status_code == expected_status
    if not ok:
        errors.append(f'FAIL {name}: expected {expected_status}, got {resp.status_code} -> {resp.text[:200]}')
        print(f'  FAIL {name}: {resp.status_code}')
    else:
        print(f'  OK   {name}: {resp.status_code}')

# ========== 0. Health ==========
print('=== 0. Health ===')
r = requests.get(f'{BASE}/health')
test('health', 200, r)

# ========== 1. Auth ==========
print('=== 1. Auth ===')
r = requests.post(f'{BASE}/api/auth/register', json={'username':'tester01','password':'abc123'})
test('register', 201, r)

r = requests.post(f'{BASE}/api/auth/register', json={'username':'tester01','password':'abc123'})
test('duplicate register', 409, r)

r = requests.post(f'{BASE}/api/auth/register', json={'username':'tester03','password':'123'})
test('short password', 422, r)

r = requests.post(f'{BASE}/api/auth/login', json={'username':'tester01','password':'abc123'})
test('login', 200, r)
token = r.json().get('access_token','') if r.status_code == 200 else ''
headers = {'Authorization': f'Bearer {token}'} if token else {}

r = requests.post(f'{BASE}/api/auth/login', json={'username':'tester01','password':'wrong'})
test('wrong password', 401, r)

r = requests.get(f'{BASE}/api/auth/me', headers=headers)
test('me', 200, r)

r = requests.put(f'{BASE}/api/auth/me/llm', json={'api_key':'sk-test'}, headers=headers)
test('update llm', 200, r)
if r.status_code == 200 and not r.json().get('has_custom_llm'):
    errors.append('BUG: has_custom_llm should be True after setting api_key')

# ========== 2. User Isolation ==========
print('=== 2. User Isolation ===')
r = requests.post(f'{BASE}/api/auth/register', json={'username':'tester02','password':'abc456'})
test('register user2', 201, r)
r2 = requests.post(f'{BASE}/api/auth/login', json={'username':'tester02','password':'abc456'})
token2 = r2.json().get('access_token','')
headers2 = {'Authorization': f'Bearer {token2}'}

# ========== 3. Agents ==========
print('=== 3. Agents ===')
r = requests.post(f'{BASE}/api/agents', json={
    'name': '小说助手', 'system_prompt': '你是小说分析助手',
    'tools_json': '["document_reader","text_summarizer","keyword_extractor"]'
}, headers=headers)
test('create agent', 201, r)
agent_id = r.json().get('id','') if r.status_code == 201 else None

r = requests.get(f'{BASE}/api/agents', headers=headers)
test('list agents', 200, r)

if agent_id:
    r = requests.get(f'{BASE}/api/agents/{agent_id}', headers=headers)
    test('get agent', 200, r)

r = requests.get(f'{BASE}/api/agents', headers=headers2)
test('isolation: user2 sees empty', 200, r)
if r.status_code == 200 and len(r.json()) != 0:
    errors.append('BUG: 用户2看到了用户1的智能体')

if agent_id:
    r = requests.get(f'{BASE}/api/agents/{agent_id}', headers=headers2)
    test('isolation: user2 cant access user1 agent', 404, r)

if agent_id:
    r = requests.put(f'{BASE}/api/agents/{agent_id}', json={'name': '深度小说助手'}, headers=headers)
    test('update agent', 200, r)

if agent_id:
    r = requests.delete(f'{BASE}/api/agents/{agent_id}', headers=headers)
    test('delete agent', 204, r)

# ========== 4. Conversations ==========
print('=== 4. Conversations ===')
r = requests.post(f'{BASE}/api/agents', json={
    'name': '测试助手', 'system_prompt': '你是一个测试助手',
    'tools_json': '["calculator","text_summarizer"]'
}, headers=headers)
agent_id = r.json().get('id','') if r.status_code == 201 else None

r = requests.post(f'{BASE}/api/chat/conversations', json={'title': '测试对话', 'agent_id': agent_id}, headers=headers)
test('create conversation', 201, r)
conv_id = r.json().get('id','') if r.status_code == 201 else None

r = requests.get(f'{BASE}/api/chat/conversations', headers=headers)
test('list conversations', 200, r)

if conv_id:
    r = requests.get(f'{BASE}/api/chat/conversations/{conv_id}/messages', headers=headers)
    test('get messages', 200, r)

r = requests.get(f'{BASE}/api/chat/conversations', headers=headers2)
test('isolation: user2 conv empty', 200, r)
if r.status_code == 200 and len(r.json()) != 0:
    errors.append('BUG: 用户2看到了用户1的对话')

if conv_id:
    r = requests.delete(f'{BASE}/api/chat/conversations/{conv_id}', headers=headers)
    test('delete conversation', 204, r)

# ========== 5. Tools ==========
print('=== 5. Tools ===')
r = requests.get(f'{BASE}/api/tools', headers=headers)
test('list tools', 200, r)
if r.status_code == 200:
    tools = r.json().get('tools', [])
    if len(tools) != 8:
        errors.append(f'BUG: expected 8 tools, got {len(tools)}')

# ========== 6. RAG ==========
print('=== 6. RAG ===')
with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
    f.write('人工智能是计算机科学的一个分支。机器学习是人工智能的核心技术。深度学习基于神经网络。')
    tmp_txt = f.name

with open(tmp_txt, 'rb') as f:
    r = requests.post(f'{BASE}/api/rag/upload', files={'file': ('ai.txt', f, 'text/plain')}, headers=headers)
test('upload txt', 201, r)
doc_id = r.json().get('id','') if r.status_code == 201 else None

r = requests.get(f'{BASE}/api/rag/documents', headers=headers)
test('list documents', 200, r)

r = requests.post(f'{BASE}/api/rag/search', json={'query': '什么是机器学习', 'top_k': 3}, headers=headers)
test('search', 200, r)
if r.status_code == 200 and len(r.json().get('results', [])) == 0:
    errors.append('BUG: RAG search returned 0 results')

r = requests.get(f'{BASE}/api/rag/documents', headers=headers2)
test('isolation: user2 docs empty', 200, r)
if r.status_code == 200 and len(r.json()) != 0:
    errors.append('BUG: 用户2看到了用户1的文档')

if doc_id:
    r = requests.delete(f'{BASE}/api/rag/documents/{doc_id}', headers=headers)
    test('delete document', 204, r)

with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
    f.write('{}')
    tmp_json = f.name
with open(tmp_json, 'rb') as f:
    r = requests.post(f'{BASE}/api/rag/upload', files={'file': ('test.json', f, 'application/json')}, headers=headers)
test('reject unsupported format', 400, r)

r = requests.delete(f'{BASE}/api/rag/clear', headers=headers)
test('clear kb', 204, r)

os.unlink(tmp_txt)
os.unlink(tmp_json)

# ========== 7. Auth Required ==========
print('=== 7. Auth Required ===')
for method, path in [
    ('GET', '/api/auth/me'),
    ('GET', '/api/agents'),
    ('POST', '/api/agents'),
    ('GET', '/api/chat/conversations'),
    ('POST', '/api/chat/conversations'),
    ('GET', '/api/rag/documents'),
    ('POST', '/api/rag/search'),
]:
    if method == 'GET':
        r = requests.get(f'{BASE}{path}')
    elif method == 'POST':
        r = requests.post(f'{BASE}{path}')
    test(f'auth: {method} {path}', 401 if path != '/api/rag/upload' else 403, r)
    # 403 for upload (multipart), 401 for rest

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
