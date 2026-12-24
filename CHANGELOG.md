# Changelog

All notable changes to PulseWatch are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project adheres to [Semantic Versioning](https://semver.org/).

## [0.2.2] - 2026-12-02

### Added

- Dedicated SEO landing routes `/cron-dst-checker`,
  `/systemd-oncalendar-checker`, `/dead-mans-switch` and `/webhook-tester`,
  plus a 6-URL `sitemap.xml` and canonical links.
- Zero-upload browser-local `/env-sanitizer` SEO landing page (in the homepage
  top nav, tabs and `sitemap.xml`): 100% client-side JS detects and redacts
  Aliyun / Tencent Cloud / DeepSeek / OpenAI / GitHub tokens, Feishu / DingTalk
  / WeCom webhook URLs, DB URL passwords, private keys and generic secrets,
  generates a safe redacted copy plus `.env.example`, ships a one-click
  8-provider demo, and converts to `pip install leakpulse` and PulseWatch Pro.
  No backend endpoint is called with user text; guarded by
  `tests/test_env_sanitizer.py` (node syntax/behavior + no-network assertions).
- Free stateless webhook tester (`/webhook-tester` + `POST /api/webhook-test`)
  for Feishu / Lark / DingTalk / WeCom bots: dry-run HMAC-SHA256 signature
  preview or live test send with raw platform errcode/code, official-host
  SSRF allowlist, 6 req/min/IP rate limit, masked links and no persistence.
- `/webhook-tester` Chinese high-intent SEO title/description (Feishu / DingTalk
  / WeCom Webhook online debugger & HMAC signing), homepage top "Webhook 调试"
  entry, one-click demo presets (Feishu 19021 / DingTalk 310000 / WeCom 40008)
  that run local dry-run and render signature breakdown + error-code guide,
  plus clear conversion links to the free sandbox and Afdian Pro.
- `/webhook-tester` visible 5-question FAQ (Feishu 19021 / DingTalk 310000 /
  WeCom 40008 / dry-run privacy / Lark & heartbeat), matching `FAQPage`
  JSON-LD, canonical `SoftwareApplication` URL per route, and a logged-out
  "channel prefilled, create a free workspace" hint on the connect CTA.
- Limited Early Bird launch (first 20 seats): a ¥9.90 monthly Afdian order is
  auto-upgraded to 365 days of Pro and auto-issued by email. The banner and all
  conversion CTAs (pricing card, quota upgrade prompt, `/webhook-tester` CTA and
  FAQ) now share one offer copy with a 3-step claim guide (choose the ¥9.90 plan,
  leave an email, receive and activate the license), and the hardcoded
  "20/20 left" counter was replaced with "ends when full" to avoid stale scarcity.
- `FeishuNotifier` now supports Feishu custom-bot HMAC-SHA256 signing
  (`timestamp\nsecret` as key, empty body), alongside DingTalk signing, and
  stored Feishu channel signing secrets are propagated by the watchdog.
- Complete English translations for the console and pricing tabs, and automatic
  language detection for non-Chinese browsers (`?lang=en` still wins).
- GitHub Actions CI matrix on Python 3.9–3.13.
- Zero-signup sandbox now has a prominent one-click "⚡ Send first heartbeat"
  browser button (`POST /ping/<sandbox_token>`) that turns the temporary URL
  green in ~1s and reveals the "register free for 3 slots / Early Bird ¥9.9
  first-year Pro" guide right below the receipt, while keeping the copyable
  `curl` command.
- `/webhook-tester` zero-config local Dry-Run rehearsal: `POST /api/webhook-test`
  with `mode=dry_run` and no URL returns HTTP 200 (`rehearsal: true`) using an
  official demo host and demo signing key (Feishu/DingTalk HMAC-SHA256 or WeCom
  query key) without any outbound request. Live `send` still requires an
  allowlisted official HTTPS URL, and the browser validates the URL first with
  friendly Chinese guidance instead of surfacing a raw 400.

### Fixed

- Resuming a paused monitor now restarts the timeout clock from the resume
  time and clears stale `alerted`/`down_since_ts` state, instead of firing an
  immediate false `down` alert (and a delayed recovery notice) after a
  maintenance window. The database migrates additively to schema v2 by adding
  the nullable `monitors.resumed_ts` column without touching existing rows;
  repeated pause/resume calls on an unchanged state are no-ops.

### Changed

- `pyproject.toml` derives the version from `pulsewatch.__version__` instead of
  a stale static `0.1.0`, so wheel/sdist metadata matches the runtime version.
- README rewritten for the hosted v0.2.2 HTTP service: 30-second quick start,
  API reference, self-hosting, FAQ, and `tests/test_readme.py` to keep the
  document from drifting again.

## [0.2.1] - 2026-12-01

### Added

- SEO metadata, `robots.txt`, `sitemap.xml` and JSON-LD on the public pages.

## [0.2.0] - 2026-12-01

### Added

- Web console with e-mail workspaces, monitor CRUD and a `pwk_` workspace key.
- Public HTTP endpoints: `POST /ping/<token>`, `GET /badge/<token>.svg`,
  `POST /api/cron-check`, plus `/healthz`.
- Online Cron / systemd `OnCalendar` / DST checker built on CronPulse rules.
- Security hardening for tokens, headers and response bodies.

## [0.1.0] - 2026-12-01

### Added

- Heartbeat engine with the `new → up → late → down → recovered` state machine;
  `down` and `recovered` alert once per transition.
- SQLite store (`users`, `projects`, `monitors`, `pings`, `alerts`) with WAL,
  foreign keys and a unique monitor token.
- Offline HMAC licence (`pw1.<payload>.<signature>`) with e-mail binding, and
  free (3) / Pro (50) monitor quotas evaluated against the licence expiry.
- Alert adapters for Feishu, WeCom, DingTalk (including signing), e-mail and a
  log fallback; delivery results are stored with masked targets.
- 54 unit tests and a zero-dependency, MIT-licensed layout.
