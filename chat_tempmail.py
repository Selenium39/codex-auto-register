import random
import re
import string
import time
from urllib.parse import quote

from curl_cffi import requests as curl_requests


class ChatTempMailError(RuntimeError):
    pass


def _settings(cfg):
    return cfg.get("chat_tempmail", {})


def _timeout(cfg):
    return cfg.get("timeouts", {}).get("request", 20)


def _base_url(cfg):
    return _settings(cfg).get("base_url", "https://chat-tempmail.com").rstrip("/")


def _url(cfg, path):
    return f"{_base_url(cfg)}{path}"


def _headers(cfg):
    api_key = _settings(cfg).get("api_key", "")
    if not api_key or api_key.startswith("your_"):
        raise ChatTempMailError("chat_tempmail.api_key is required")
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-API-Key": api_key,
    }


def _json_response(resp, label):
    if resp.status_code < 200 or resp.status_code >= 300:
        raise ChatTempMailError(f"{label} failed [{resp.status_code}]: {resp.text[:300]}")
    try:
        return resp.json()
    except Exception as exc:
        raise ChatTempMailError(f"{label} returned invalid JSON: {resp.text[:300]}") from exc


def _request(cfg, method, path, label, **kwargs):
    resp = curl_requests.request(
        method,
        _url(cfg, path),
        headers=_headers(cfg),
        impersonate="chrome",
        timeout=_timeout(cfg),
        **kwargs,
    )
    return _json_response(resp, label)


def get_domains(cfg):
    data = _request(cfg, "GET", "/api/email/domains", "ChatTempMail domains")
    domains = data.get("domains") or []
    if not domains:
        raise ChatTempMailError("ChatTempMail returned no available domains")
    return domains


def choose_domain(cfg):
    mail_cfg = _settings(cfg)
    domain = mail_cfg.get("domain") or cfg.get("chatgpt", {}).get("mail_domain")
    if domain:
        return domain
    return get_domains(cfg)[0]


def generate_email_name(cfg):
    length = cfg.get("chatgpt", {}).get("email_username_length", 12)
    return "".join(random.choices(string.ascii_lowercase, k=length))


def create_temp_email(cfg):
    mail_cfg = _settings(cfg)
    payload = {
        "name": generate_email_name(cfg),
        "expiryTime": mail_cfg.get("expiry_time", 3600000),
        "domain": choose_domain(cfg),
    }
    data = _request(cfg, "POST", "/api/emails/generate", "ChatTempMail email creation", json=payload)
    email_id = data.get("id")
    email = data.get("email")
    if not email_id or not email:
        raise ChatTempMailError(f"ChatTempMail email creation returned unexpected payload: {data}")
    return {"id": email_id, "email": email}


def list_emails(cfg, cursor=None):
    params = {"cursor": cursor} if cursor else None
    return _request(cfg, "GET", "/api/emails", "ChatTempMail email list", params=params)


def find_email_id_by_address(cfg, email):
    cursor = None
    while True:
        data = list_emails(cfg, cursor)
        for item in data.get("emails") or []:
            if item.get("address") == email or item.get("email") == email:
                return item.get("id")
        cursor = data.get("nextCursor")
        if not cursor:
            return None


def list_messages(cfg, email_id, cursor=None):
    params = {"cursor": cursor} if cursor else None
    return _request(
        cfg,
        "GET",
        f"/api/emails/{quote(email_id, safe='')}",
        "ChatTempMail message list",
        params=params,
    )


def get_message(cfg, email_id, message_id):
    data = _request(
        cfg,
        "GET",
        f"/api/emails/{quote(email_id, safe='')}/{quote(message_id, safe='')}",
        "ChatTempMail message detail",
    )
    return data.get("message") or {}


def delete_email(cfg, email_id):
    data = _request(
        cfg,
        "DELETE",
        f"/api/emails/{quote(email_id, safe='')}",
        "ChatTempMail email deletion",
    )
    return bool(data.get("success"))


def delete_message(cfg, email_id, message_id):
    data = _request(
        cfg,
        "DELETE",
        f"/api/emails/{quote(email_id, safe='')}/{quote(message_id, safe='')}",
        "ChatTempMail message deletion",
    )
    return bool(data.get("success"))


def extract_otp(message):
    raw = " ".join([
        message.get("subject") or "",
        message.get("content") or "",
        message.get("html") or "",
    ])
    clean = re.sub(r"<style[^>]*>.*?</style>", "", raw, flags=re.DOTALL)
    clean = re.sub(r"<[^>]+>", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    match = re.search(r"(?<!\d)(\d{6})(?!\d)", clean)
    return match.group(1) if match else None


def poll_email_otp(cfg, email_id, timeout_seconds=None, poll_interval=None):
    timeout_seconds = timeout_seconds or cfg.get("timeouts", {}).get("email_poll", 120)
    poll_interval = poll_interval or cfg.get("timeouts", {}).get("poll_interval", 3)
    deadline = time.time() + timeout_seconds

    while time.time() < deadline:
        cursor = None
        while True:
            data = list_messages(cfg, email_id, cursor)
            for item in data.get("messages") or []:
                message_id = item.get("id")
                if not message_id:
                    continue
                message = get_message(cfg, email_id, message_id)
                code = extract_otp(message)
                if code:
                    if _settings(cfg).get("auto_delete_messages"):
                        delete_message(cfg, email_id, message_id)
                    return code
            cursor = data.get("nextCursor")
            if not cursor:
                break
        print(".", end="", flush=True)
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        time.sleep(min(poll_interval, remaining))
    return None
