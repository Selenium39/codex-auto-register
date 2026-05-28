# Codex Auto Register

[English](README.md) | 中文

Codex Auto Register 是一个 Python 自动化工具，用于注册 ChatGPT 账号并获取 Codex OAuth token。

它整合了手机号注册、临时邮箱验证码轮询、Sentinel token 提取、Codex OAuth 登录、token 导出，以及可选的 CLI 代理管理 API 认证文件上传功能。

## 功能特性

- 使用短信验证码注册 ChatGPT 账号
- 自动轮询临时邮箱中的 OTP 验证码
- 使用 Playwright 提取 Sentinel token
- 通过 OAuth 登录 Codex 并保存 access/refresh token
- 支持 `--count` 批量注册
- 将成功和失败记录保存为 JSON 文件
- 可选：生成本地 CLI 代理认证文件，并上传到已配置的管理 API

## 环境要求

- Python 3.10+
- Playwright 安装的 Chromium
- 已配置的短信服务 API 凭据
- 已配置的临时邮箱服务 API 凭据

安装 Python 依赖：

```bash
pip install curl_cffi playwright
playwright install chromium
```

## 配置

复制示例配置并在本地编辑：

```bash
cp config.example.json config.json
```

然后在 `config.json` 中填写必要配置：

- `chat_tempmail.api_key`
- `phone_sms.herosms_api_key`
- 可选：`cli_proxy_api.base_url`
- 可选：`cli_proxy_api.management_key`

如果 `config.json` 中包含真实密钥、内部地址、私有域名或服务凭据，不要提交到 GitHub。

## 使用方法

运行完整流程：注册账号并登录 Codex。

```bash
python main.py
```

等价的显式命令：

```bash
python main.py all
```

批量注册多个账号：

```bash
python main.py all --count 3
```

只注册账号：

```bash
python main.py register
```

使用已有账号登录 Codex：

```bash
python main.py login --phone "+1234567890" --password "your-password"
```

也可以使用邮箱登录：

```bash
python main.py login --email "user@example.com" --password "your-password"
```

也可以直接运行底层脚本：

```bash
python chatgpt_register.py --count 3
python chatgpt_register.py --no-codex
python codex_login.py --phone "+1234567890" --password "your-password"
```

## 输出文件

工具可能会生成以下本地文件和目录：

- `success/` — 成功注册或登录的记录
- `fail/` — 失败运行记录
- `tokens/` — Codex token 文件
- `cpa/` — 可选的本地 CLI 代理认证文件
- `sentinel_cache.json` — 临时 Sentinel token 和 cookie 缓存

这些文件可能包含凭据、token、cookie、手机号、邮箱或内部服务信息，不要提交到 GitHub。

推荐的 `.gitignore` 配置：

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

## CLI 代理上传

如果启用了 `cli_proxy_api.upload_auth_file`，工具会生成 Codex 认证 payload 并保存一份本地副本。若 `dry_run` 为 `false`，还会上传到已配置的管理 API。

测试新配置时，建议先保持 `dry_run` 开启。

## 安全注意事项

- 不要公开真实 API key、management key、cookie、Sentinel 缓存文件、token 文件或生成的账号记录。
- 如果密钥曾被提交或泄漏，请立即轮换或失效处理。
- 发布仓库前，请检查 `config.json`、生成的 JSON 文件和运行日志。
- 仅在你有授权的环境中使用本项目自动化账号和 token 流程，并遵守相关服务条款。

## 项目结构

```text
main.py               主 CLI 入口
chatgpt_register.py   ChatGPT 注册流程
codex_login.py        Codex OAuth 登录流程
sentinel.py           Sentinel token 提取与缓存处理
chat_tempmail.py      临时邮箱 API 辅助模块
cli_proxy_upload.py   可选的 CLI 代理认证文件导出/上传
config.example.json   安全的示例配置
```
