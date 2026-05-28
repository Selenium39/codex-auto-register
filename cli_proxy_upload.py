import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode

from curl_cffi import requests as curl_requests


DEFAULTS = {
    "base_url": "",
    "management_key": "",
    "upload_auth_file": False,
    "dry_run": True,
    "timeout": 20,
    "filename_template": "codex-{email}.json",
    "local_copy_dir": "cpa",
    "fail_on_upload_error": False,
}


class CLIProxyUploadError(RuntimeError):
    pass


def _settings(cfg):
    settings = dict(DEFAULTS)
    settings.update(cfg.get("cli_proxy_api", {}))
    settings["base_url"] = settings["base_url"].rstrip("/")
    return settings


def _decode_codex_auth_claims(id_token):
    try:
        parts = id_token.split(".")
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(payload))
        return decoded.get("https://api.openai.com/auth", {})
    except Exception:
        return {}


def build_cli_proxy_codex_payload(result):
    tokens = result.get("tokens") or {}
    email = result.get("_email") or result.get("email") or ""
    id_token = tokens.get("id_token") or result.get("id_token", "")
    claims = _decode_codex_auth_claims(id_token)
    user_id = claims.get("chatgpt_user_id") or claims.get("user_id") or result.get("_user_id", "")
    account_id = claims.get("chatgpt_account_id") or result.get("chatgpt_account_id") or ""
    if not isinstance(account_id, str) or len(account_id.strip()) != 36:
        account_id = ""
    else:
        account_id = account_id.strip()
    plan_type = claims.get("chatgpt_plan_type") or result.get("_plan_type", "")
    payload = {
        "type": "codex",
        "email": email,
        "id_token": id_token,
        "access_token": tokens.get("access_token") or result.get("access_token", ""),
        "refresh_token": tokens.get("refresh_token") or result.get("refresh_token", ""),
        "account_id": account_id,
        "last_refresh": result.get("last_refresh", ""),
        "auth_mode": result.get("auth_mode", "chatgpt"),
        "OPENAI_API_KEY": result.get("OPENAI_API_KEY"),
        "_email": email,
        "_email_id": result.get("_email_id", ""),
        "_user_id": user_id,
        "_plan_type": plan_type,
    }
    if account_id:
        payload["chatgpt_account_id"] = account_id
    if user_id:
        payload["chatgpt_user_id"] = user_id
    if plan_type:
        payload["chatgpt_plan_type"] = plan_type
    return payload


def _safe_part(value):
    value = str(value or "").strip()
    value = value.replace("+", "")
    value = re.sub(r"[^A-Za-z0-9@._-]+", "_", value)
    return value.strip("._-")


def save_cli_proxy_auth_file(cfg, name, payload):
    settings = _settings(cfg)
    local_dir = Path(settings.get("local_copy_dir") or "cpa")
    if not local_dir.is_absolute():
        local_dir = Path(__file__).parent / local_dir
    local_dir.mkdir(parents=True, exist_ok=True)
    path = local_dir / name
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"  CPA auth saved: {path}")
    return path


def make_auth_filename(result, phone=None, cfg=None):
    cfg = cfg or {}
    settings = _settings(cfg)
    tokens = result.get("tokens") or {}
    email = _safe_part(result.get("_email") or result.get("email"))
    safe_phone = _safe_part(phone)
    account_id = _safe_part(tokens.get("account_id"))
    timestamp = str(int(time.time()))

    if email:
        fallback = f"codex-{email}.json"
    elif safe_phone:
        fallback = f"codex-{safe_phone}.json"
    elif account_id:
        fallback = f"codex-{account_id}.json"
    else:
        fallback = f"codex-{timestamp}.json"

    template = settings.get("filename_template") or "codex-{email}.json"
    values = {
        "email": email,
        "safe_phone": safe_phone,
        "phone": safe_phone,
        "account_id": account_id,
        "timestamp": timestamp,
    }
    try:
        name = template.format(**values)
    except Exception:
        name = fallback

    name = _safe_part(name)
    if not name or name.lower() == "json":
        name = fallback
    if not name.lower().endswith(".json"):
        name = f"{name}.json"
    if name in {".json", "json"}:
        name = fallback
    return name


def upload_codex_auth_to_cli_proxy(cfg, result, phone=None):
    settings = _settings(cfg)
    if not settings.get("upload_auth_file"):
        return {"enabled": False, "uploaded": False, "skipped": True}

    name = make_auth_filename(result, phone=phone, cfg=cfg)
    payload = build_cli_proxy_codex_payload(result)
    endpoint = f"{settings['base_url']}/v0/management/auth-files"
    local_path = None

    if not payload.get("account_id"):
        message = "Codex credential missing 36-character chatgpt_account_id; re-login with bound email before upload"
        if settings.get("fail_on_upload_error"):
            raise CLIProxyUploadError(message)
        print(f"  CLIProxyAPI upload skipped: {message}")
        return {"enabled": True, "uploaded": False, "skipped": True, "name": name, "error": message}

    local_path = save_cli_proxy_auth_file(cfg, name, payload)

    key = settings.get("management_key", "")
    if not key:
        message = "cli_proxy_api.management_key is required for auth upload"
        if settings.get("fail_on_upload_error"):
            raise CLIProxyUploadError(message)
        print(f"  CLIProxyAPI upload skipped: {message}")
        return {"enabled": True, "uploaded": False, "skipped": True, "name": name, "local_path": str(local_path), "error": message}

    if settings.get("dry_run"):
        print(f"  CLIProxyAPI upload dry-run: {name}")
        return {"enabled": True, "uploaded": False, "dry_run": True, "name": name, "local_path": str(local_path), "payload": payload}

    url = f"{endpoint}?{urlencode({'name': name})}"
    try:
        resp = curl_requests.post(
            url,
            headers={
                "Authorization": f"Bearer {key}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json=payload,
            impersonate="chrome",
            timeout=settings.get("timeout", 20),
        )
        if 200 <= resp.status_code < 300:
            print(f"  CLIProxyAPI upload: ok {name}")
            return {"enabled": True, "uploaded": True, "name": name, "local_path": str(local_path), "status_code": resp.status_code}
        message = f"CLIProxyAPI upload failed [{resp.status_code}]: {resp.text[:200]}"
        if settings.get("fail_on_upload_error"):
            raise CLIProxyUploadError(message)
        print(f"  {message}")
        return {"enabled": True, "uploaded": False, "name": name, "local_path": str(local_path), "status_code": resp.status_code, "error": message}
    except Exception as exc:
        if settings.get("fail_on_upload_error"):
            raise
        print(f"  CLIProxyAPI upload failed: {exc}")
        return {"enabled": True, "uploaded": False, "name": name, "local_path": str(local_path) if local_path else None, "error": str(exc)}
