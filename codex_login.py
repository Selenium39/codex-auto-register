"""Codex OAuth login — acquire access/refresh tokens via pure API calls.

Requires an existing ChatGPT account (phone + password).
Handles both first-time login (add-email) and subsequent logins (email OTP).

Usage:
  python codex_login.py --phone +573238903957 --password 'A8i6HDvW9!A1'
"""
import json, time, base64, hashlib, os, secrets, sys, argparse
from urllib.parse import quote, parse_qs, urlparse, urlencode
from pathlib import Path
from curl_cffi import requests as curl_requests

sys.path.insert(0, str(Path(__file__).parent))
from sentinel import extract_sentinel, clear_cache
from chat_tempmail import create_temp_email, delete_email, find_email_id_by_address, poll_email_otp
from cli_proxy_upload import upload_codex_auth_to_cli_proxy

CFG = json.load(open(Path(__file__).parent / "config.json"))
UA = CFG["http"]["user_agent_chrome"]


def login(phone, password, login_email=None, login_email_id=None):
    """Full Codex OAuth login via API. Returns enriched token dict."""
    timings = []
    def tick(label): timings.append((label, time.time())); print(f'[{label}]', end=' ', flush=True)
    def tock(): timings[-1] = (timings[-1][0], time.time() - timings[-1][1])

    print(f'Codex OAuth Login (API)')
    if phone:
        print(f'  Phone: {phone}')
    if login_email:
        print(f'  Email: {login_email}')

    # ── 1. Sentinel ──
    tick('Sentinel')
    clear_cache()
    sd = extract_sentinel(use_proxy=False)
    if not sd:
        raise SystemExit('Sentinel extraction failed')
    tock()

    # Build session with Cloudflare-only cookies
    auth_prefixes = ('oai-login-csrf', 'oai-did', 'oai-client-auth', 'auth-session',
                     'auth_provider', 'login_session', 'unified_session',
                     'rg_context', 'iss_context')
    session = curl_requests.Session()
    for pair in sd['cookie_str'].split('; '):
        if '=' in pair:
            k, v = pair.split('=', 1)
            if not any(k.startswith(p) for p in auth_prefixes):
                session.cookies.set(k, v, domain='.openai.com')

    api_h = {
        'User-Agent': UA,
        'Accept': 'application/json',
        'Accept-Language': 'en-US,en;q=0.9',
        'Content-Type': 'application/json',
        'Origin': 'https://auth.openai.com',
        'openai-sentinel-token': sd['sentinel_token'],
    }
    browser_h = {**api_h, 'Accept': 'text/html,application/xhtml+xml'}

    # PKCE
    cv = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
    cc = base64.urlsafe_b64encode(hashlib.sha256(cv.encode()).digest()).decode().rstrip('=')
    st = secrets.token_urlsafe(16)
    client_id = CFG['chatgpt']['codex_client_id']
    redirect_uri = 'http://localhost:1455/auth/callback'
    scope = 'openid email profile offline_access'

    # ── 2. OAuth redirect → get CSRF cookie ──
    tick('OAuth')
    oauth_url = (
        f'https://auth.openai.com/oauth/authorize'
        f'?client_id={client_id}&scope={quote(scope)}&response_type=code'
        f'&redirect_uri={quote(redirect_uri)}&prompt=login&state={st}'
        f'&code_challenge={cc}&code_challenge_method=S256'
        f'&codex_cli_simplified_flow=true&id_token_add_organizations=true'
        f'&originator=codex_cli_rs'
    )
    session.get(oauth_url, headers=browser_h, impersonate='chrome',
                allow_redirects=True, timeout=30)
    session.get('https://auth.openai.com/log-in', headers=browser_h, impersonate='chrome',
                allow_redirects=True, timeout=30)
    tock()

    # ── 3. Username ──
    username = {'kind': 'email', 'value': login_email} if login_email else {'kind': 'phone_number', 'value': phone}
    tick('Email' if login_email else 'Phone')
    r = session.post('https://auth.openai.com/api/accounts/authorize/continue',
                     json={'username': username},
                     headers=api_h, impersonate='chrome', timeout=30)
    d = r.json()
    print(f'  → {d.get("page",{}).get("type","?")}')

    session.get('https://auth.openai.com/api/accounts/client_auth_session_dump',
                headers=api_h, impersonate='chrome', timeout=30)
    tock()

    # ── 4. Password ──
    tick('Password')
    r = session.post('https://auth.openai.com/api/accounts/password/verify',
                     json={'password': password},
                     headers=api_h, impersonate='chrome', timeout=30)
    d = r.json()
    next_url = d.get('continue_url', '')
    page_type = d.get('page', {}).get('type', '?')
    print(f'  → {page_type}')
    tock()

    # ── 5. Email ──
    tick('Email')
    poll_email_id = None
    if login_email:
        if page_type == 'add_email':
            raise SystemExit('Email login requested but account still requires add_email')
        poll_email = login_email
        poll_email_id = login_email_id or find_email_id_by_address(CFG, poll_email)
        if not poll_email_id:
            raise SystemExit(f'Could not find ChatTempMail mailbox for {poll_email}')
    elif page_type == 'add_email':
        mailbox = create_temp_email(CFG)
        auto_email = mailbox['email']
        poll_email_id = mailbox['id']
        r = session.post('https://auth.openai.com/api/accounts/add-email/send',
                         json={'email': auto_email},
                         headers=api_h, impersonate='chrome', timeout=30)
        d = r.json()
        next_url = d.get('continue_url', '')
        poll_email = auto_email
    else:
        r = session.get('https://auth.openai.com/api/accounts/client_auth_session_dump',
                        headers=api_h, impersonate='chrome', timeout=30)
        poll_email = r.json().get('client_auth_session', {}).get('email', '')
        if not poll_email:
            raise SystemExit('Could not determine account email')
        poll_email_id = find_email_id_by_address(CFG, poll_email)
        if not poll_email_id:
            raise SystemExit(f'Could not find ChatTempMail mailbox for {poll_email}')
    print(f'  → {poll_email}')
    tock()

    # ── 6. Email OTP ──
    tick('Email OTP')
    ecode = poll_email_otp(CFG, poll_email_id)

    if not ecode:
        raise SystemExit('\n  FAILED: Email OTP timeout')
    print(f' {ecode}!')

    r = session.post('https://auth.openai.com/api/accounts/email-otp/validate',
                     json={'code': ecode},
                     headers=api_h, impersonate='chrome', timeout=30)
    d = r.json()
    next_url = d.get('continue_url', '')
    tock()

    # ── 7. Workspace → Consent → Code ──
    tick('Consent')
    r = session.get('https://auth.openai.com/api/accounts/client_auth_session_dump',
                    headers=api_h, impersonate='chrome', timeout=30)
    ws = r.json().get('client_auth_session', {}).get('workspaces', [])
    workspace_id = None
    if ws:
        workspace_id = ws[0].get('id')
        r = session.post('https://auth.openai.com/api/accounts/workspace/select',
                         json={'workspace_id': workspace_id},
                         headers=api_h, impersonate='chrome', timeout=30)
        next_url = r.json().get('continue_url', '')

    r = session.get(next_url, headers=browser_h, impersonate='chrome',
                    allow_redirects=False, timeout=30)
    r = session.get(r.headers['Location'], headers=browser_h, impersonate='chrome',
                    allow_redirects=False, timeout=30)
    r = session.get(r.headers['Location'], headers=browser_h, impersonate='chrome',
                    allow_redirects=False, timeout=30)
    loc = r.headers.get('Location', '')

    auth_code = (parse_qs(urlparse(loc).query).get('code') or [None])[0]
    if not auth_code:
        raise SystemExit(f'No code in: {loc[:150]}')
    tock()

    # ── 8. Exchange ──
    tick('Token')
    body = urlencode({
        'grant_type': 'authorization_code', 'code': auth_code,
        'redirect_uri': redirect_uri, 'client_id': client_id,
        'code_verifier': cv,
    })
    r = curl_requests.post('https://auth.openai.com/oauth/token', data=body,
                           headers={'Content-Type': 'application/x-www-form-urlencoded',
                                    'Accept': 'application/json'},
                           impersonate='chrome', timeout=30)
    if r.status_code != 200:
        raise SystemExit(f'Token exchange failed [{r.status_code}]: {r.text[:300]}')

    t = r.json()
    tock()

    # Extract ChatGPT account metadata from JWT
    account_id = None
    user_id = None
    plan_type = None
    try:
        parts = t.get('id_token', '').split('.')
        payload = parts[1] + '=' * (-len(parts[1]) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(payload))
        auth = decoded.get('https://api.openai.com/auth', {})
        account_id = auth.get('chatgpt_account_id')
        user_id = auth.get('chatgpt_user_id') or auth.get('user_id')
        plan_type = auth.get('chatgpt_plan_type')
    except:
        pass

    result = {
        'auth_mode': 'chatgpt',
        'OPENAI_API_KEY': None,
        'tokens': {
            'id_token': t.get('id_token', ''),
            'access_token': t.get('access_token', ''),
            'refresh_token': t.get('refresh_token', ''),
            'account_id': account_id,
        },
        'last_refresh': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        '_email': poll_email,
        '_email_id': poll_email_id,
        '_user_id': user_id,
        '_plan_type': plan_type,
    }

    # Save
    tokens_dir = Path(__file__).parent / 'tokens'
    tokens_dir.mkdir(exist_ok=True)
    identifier = login_email or phone
    safe_identifier = identifier.replace('+', '').replace('@', '_at_').replace('/', '_')
    fname_phone = tokens_dir / f'codex-{safe_identifier}.json'
    with open(fname_phone, 'w') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    fname_auth = tokens_dir / f'auth_{safe_identifier}.json'
    with open(fname_auth, 'w') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    upload_codex_auth_to_cli_proxy(CFG, result, phone=phone)

    if CFG.get('chat_tempmail', {}).get('auto_delete_email'):
        try:
            delete_email(CFG, poll_email_id)
        except Exception as exc:
            print(f'  ChatTempMail cleanup failed: {exc}')

    # Timing summary
    print(f'\n{"=" * 50}')
    print(f'{"Step":<30} {"Time (s)":>10}')
    print(f'{"─" * 50}')
    total = 0
    for name, elapsed in timings:
        print(f'{name:<30} {elapsed:>10.2f}')
        total += elapsed
    print(f'{"─" * 50}')
    print(f'{"TOTAL":<30} {total:>10.2f}')
    print(f'{"=" * 50}')

    print(f'\n  ACCESS_TOKEN:  {t.get("access_token","")[:60]}...')
    print(f'  REFRESH_TOKEN: {t.get("refresh_token","")[:60]}...')
    print(f'  Saved to {fname_auth}')
    print('*** SUCCESS! ***')
    return result


def main():
    parser = argparse.ArgumentParser(description="Codex OAuth Login (API-only)")
    parser.add_argument('--phone')
    parser.add_argument('--email')
    parser.add_argument('--email-id')
    parser.add_argument('--password', required=True)
    args = parser.parse_args()
    if not args.phone and not args.email:
        parser.error('requires --phone or --email')
    login(args.phone, args.password, login_email=args.email, login_email_id=args.email_id)


if __name__ == '__main__':
    main()
