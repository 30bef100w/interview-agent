"""Post-cutover HTTPS smoke checks using a temporary, isolated test account.

Run inside the backend container. Never prints passwords, tokens, or API keys.
"""
import json
import secrets

import httpx
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import User, UserLlmSetting
from app.services.auth_service import hash_password
from app.services.billing import uses_platform_key
from app.services.code_runner import available_languages
from app.services.llm.manager import resolve_llm_config

password = secrets.token_urlsafe(24)
username = '_release_check_' + secrets.token_hex(6)
uid = None
checks = []

def check(response, status=200):
    assert response.status_code == status, (response.request.method, response.request.url.path, response.status_code)
    checks.append({'method': response.request.method, 'path': response.request.url.path, 'status': response.status_code})
    return response.json() if response.content else None

try:
    with SessionLocal() as db:
        user = User(username=username, password_hash=hash_password(password),
                    is_test=1, is_admin=0, platform_quota=0)
        db.add(user)
        db.commit()
        db.refresh(user)
        uid = user.id
    with httpx.Client(base_url='https://deeplyask.online', timeout=30) as client:
        check(client.get('/api/health'))
        check(client.get('/api/ready'))
        check(client.get('/api/auth/me'), 401)
        check(client.post('/api/auth/login', json={'username': username, 'password': password + 'wrong'}), 401)
        login = check(client.post('/api/auth/login', json={'username': username, 'password': password}))
        client.headers['Authorization'] = 'Bearer ' + login['access_token']
        assert check(client.get('/api/auth/me'))['id'] == uid
        check(client.get('/api/admin/users'), 403)
        original = check(client.get('/api/settings/llm'))
        assert {'deepseek', 'zhipu', 'moonshot', 'custom'} <= {p['id'] for p in original['providers']}
        check(client.get('/api/settings/usage'))
        check(client.get('/api/resume'))
        check(client.get('/api/interview/history'))
        check(client.get('/api/interview/growth'))
        check(client.get('/api/meta/job-catalog'))
        check(client.get('/api/interview/session/1'), 404)
        custom = {'provider': 'custom', 'custom_base_url': 'https://api.deepseek.com/v1/chat/completions/',
                  'custom_model': 'release-check-' + 'x' * 70, 'api_key': ''}
        saved = check(client.put('/api/settings/llm', json=custom))
        assert not saved['use_default'] and saved['model'] == custom['custom_model']
        assert saved['custom_base_url'] == 'https://api.deepseek.com/v1'
        assert 'api_key' not in saved
        assert check(client.get('/api/settings/llm')) == saved
        with SessionLocal() as db:
            setting = db.scalar(select(UserLlmSetting).where(UserLlmSetting.user_id == uid))
            assert not uses_platform_key(db, uid)
            cfg = resolve_llm_config(setting.provider, setting.model, setting.api_key_encrypted,
                                     bool(setting.is_default), setting.custom_base_url, setting.custom_model)
            assert cfg['provider'] == 'custom' and cfg['api_key'] == ''
            assert cfg['model'] == custom['custom_model']
            assert db.get(User, uid).platform_quota == 0
        custom['custom_base_url'] = 'ftp://example.com'
        check(client.put('/api/settings/llm', json=custom), 400)
        assert check(client.get('/api/settings/llm')) == saved
        with SessionLocal() as db:
            db.get(User, uid).is_admin = 1
            db.commit()
        for route in ('/api/admin/stats', '/api/admin/analytics', '/api/admin/users',
                      '/api/admin/sessions', '/api/admin/usage/platform'):
            check(client.get(route))
    print(json.dumps({'result': 'HTTPS_SMOKE_PASSED', 'checks': checks,
                      'custom_settings_persisted': True, 'custom_quota_unchanged': True,
                      'available_code_languages': available_languages()}, ensure_ascii=False))
finally:
    if uid is not None:
        with SessionLocal() as db:
            db.execute(delete(UserLlmSetting).where(UserLlmSetting.user_id == uid))
            db.execute(delete(User).where(User.id == uid, User.username == username, User.is_test == 1))
            db.commit()
        print('TEMPORARY_TEST_ACCOUNT_REMOVED')
