# Codex Auto Register

English | [中文](README.zh-CN.md)

Codex Auto Register is a Python automation tool for registering ChatGPT accounts and obtaining Codex OAuth tokens through API-based flows.

It combines phone-number registration, temporary email verification, Sentinel token extraction, Codex OAuth login, token export, and optional auth-file upload to a configured CLI proxy management API.

## Features

- Register ChatGPT accounts with SMS verification
- Poll temporary email inboxes for OTP codes
- Extract Sentinel tokens with Playwright
- Log in to Codex through OAuth and save access/refresh tokens
- Batch registration with `--count`
- Save success and failure records as JSON files
- Optionally create local CLI proxy auth files and upload them to a configured management API

## Requirements

- Python 3.10+
- Chromium installed by Playwright
- API credentials for your configured SMS provider
- API credentials for your configured temporary email provider

Install Python dependencies:

```bash
pip install curl_cffi playwright
playwright install chromium
```

## Configuration

Copy the example config and edit it locally:

```bash
cp config.example.json config.json
```

Then fill in the required values in `config.json`:

- `chat_tempmail.api_key`
- `phone_sms.herosms_api_key`
- Optional: `cli_proxy_api.base_url`
- Optional: `cli_proxy_api.management_key`

Do not commit your real `config.json` if it contains private keys, internal URLs, domains, or service credentials.

## Usage

Run the full flow, which registers an account and then logs in to Codex:

```bash
python main.py
```

Equivalent explicit command:

```bash
python main.py all
```

Register multiple accounts:

```bash
python main.py all --count 3
```

Register only:

```bash
python main.py register
```

Log in to Codex with an existing account:

```bash
python main.py login --phone "+1234567890" --password "your-password"
```

Or log in with an email address:

```bash
python main.py login --email "user@example.com" --password "your-password"
```

You can also use the lower-level scripts directly:

```bash
python chatgpt_register.py --count 3
python chatgpt_register.py --no-codex
python codex_login.py --phone "+1234567890" --password "your-password"
```

## Output files

The tool may create these local files and directories:

- `success/` — successful registration/login records
- `fail/` — failed run records
- `tokens/` — Codex token files
- `cpa/` — optional local CLI proxy auth files
- `sentinel_cache.json` — temporary Sentinel tokens and cookies

These files can contain credentials, tokens, cookies, phone numbers, emails, or internal service details. Do not commit them.

Recommended `.gitignore` entries:

```gitignore
config.json
sentinel_cache.json
success/
fail/
tokens/
cpa/
__pycache__/
.DS_Store
```

## CLI proxy upload

If `cli_proxy_api.upload_auth_file` is enabled, the tool will build a Codex auth payload and save a local copy. If `dry_run` is `false`, it will also upload the payload to the configured management API.

Keep `dry_run` enabled while testing new configurations.

## Security notes

- Never publish real API keys, management keys, cookies, Sentinel cache files, token files, or generated account records.
- Rotate any secret that was committed or shared accidentally.
- Review `config.json`, generated JSON files, and logs before publishing the repository.
- Use this project only in environments where you are authorized to automate account and token workflows, and follow the terms of the services you interact with.

## Project structure

```text
main.py               Main CLI entry point
chatgpt_register.py   ChatGPT registration flow
codex_login.py        Codex OAuth login flow
sentinel.py           Sentinel token extraction and cache handling
chat_tempmail.py      Temporary email API helper
cli_proxy_upload.py   Optional CLI proxy auth-file export/upload
config.example.json   Safe example configuration
```
