"""Self-contained bilingual HTML UI for PulseWatch (zero external CDN)."""

from __future__ import annotations
import html

# High-intent FAQ for the /webhook-tester SEO landing page.  The same pairs feed
# both the visible <details> block and the FAQPage JSON-LD in render_page().
WEBHOOK_FAQ = [
    (
        "飞书机器人 Webhook 报 19021（sign match fail）怎么排查？",
        "飞书加签以「timestamp(秒) + 换行 + signing_key」作为 HMAC-SHA256 的 key，消息体为空串，结果 Base64 后再 URL 编码为 timestamp 与 sign 查询参数。请确认机器人后台「签名校验」密钥完全一致、服务器时间与标准时间偏差不超过 1 小时；可直接点击上方「一键填入 · 飞书 19021」在本地 dry_run 对比签名拆解。",
        "How do I fix Feishu webhook error 19021 (sign match fail)?",
        "Feishu signs with HMAC-SHA256 where the key is timestamp (seconds) + newline + signing_key and the message is an empty string, then Base64-encodes and URL-encodes it as timestamp and sign query parameters. Verify the signing key in the bot settings, keep the server clock within 1 hour, and click the Feishu 19021 demo preset above to compare a local dry-run breakdown.",
    ),
    (
        "钉钉机器人报 310000 是签名错还是关键词没命中？",
        "两者都会返回 310000。钉钉加签以 signing_key 作为 HMAC key、以「timestamp(毫秒) + 换行 + signing_key」作为消息体，时间戳必须是 13 位毫秒；同时检查机器人安全设置是否启用了自定义关键词或 IP 白名单，测试消息需要包含关键词。可切换平台到钉钉后点击「一键填入 · 钉钉 310000」查看签名拆解。",
        "Does DingTalk error 310000 mean a bad signature or a keyword mismatch?",
        "Both return 310000. DingTalk uses signing_key as the HMAC key and timestamp (milliseconds) + newline + signing_key as the message body, so the timestamp must be 13-digit milliseconds. Also check custom keywords and the IP allowlist in the bot security settings; the test text must contain a configured keyword. Switch to DingTalk and run the 310000 demo preset to inspect the signature breakdown.",
    ),
    (
        "企业微信机器人为什么不需要加签？40008 是什么错误？",
        "企业微信群机器人把凭据放在 Webhook URL 的 key 查询参数中，官方不支持加签，因此加签输入框会被禁用。40008 表示消息体或 msgtype 不合法，需发送 {\"msgtype\":\"text\",\"text\":{\"content\":\"非空文本\"}}；93000/40001 表示 key 无效或机器人已被移除，45009/45033 表示触发 20 条/分钟的频率限制。",
        "Why does the WeCom bot not need a signature, and what is error 40008?",
        "WeCom group bots carry credentials in the key query parameter of the webhook URL and do not support HMAC signing, so the secret field is disabled. Error 40008 means an invalid message body or msgtype: send {\"msgtype\":\"text\",\"text\":{\"content\":\"non-empty text\"}}. 93000/40001 mean an invalid key or removed bot, and 45009/45033 mean the 20 messages/minute rate limit was hit.",
    ),
    (
        "dry_run 会真的往群里发消息吗？Webhook 和密钥会被保存吗？",
        "不会。dry_run 只在服务端内存中计算签名并返回完整请求预览、签名拆解与报错排查对照，不发起任何外网请求；输入不会写入数据库、文件或日志，返回的 URL 一律脱敏。只有点击「真实发送测试消息」才会请求平台，超时 5 秒，单 IP 每分钟最多 6 次，且仅允许飞书/Lark、钉钉、企业微信官方 HTTPS 443 域名（防 SSRF）。",
        "Does dry-run send a real message, and are my webhook and secret stored?",
        "No. Dry-run only computes the signature in memory and returns the request preview, signature breakdown and error-code guide without any outbound request. Inputs are never written to the database, files or logs, and every surfaced URL is masked. Only the live send button contacts the platform, with a 5 second timeout, 6 requests/minute/IP, and an official HTTPS 443 host allowlist for Feishu/Lark, DingTalk and WeCom (SSRF guard).",
    ),
    (
        "支持飞书国际版 Lark 吗？调试通过后怎样防止定时任务静默失联？",
        "支持：平台保持选择「飞书」，填入 open.larksuite.com 的官方 HTTPS 地址即可。通道打通后可点击结果区下方的「一键带入告警通道」，把该 Webhook 接入 PulseWatch 心跳监控：在 cron/systemd 任务成功路径追加一行 curl，超过「周期 + 宽限」未上报就自动告警到群里，恢复后只再通知一次。免费 3 个监控位；Pro 50 位早鸟 ¥9.9 首年（限前 20 名，选 ¥9.90 月付档自动升级 365 天；原价 ¥9.9/月 / ¥49/年，爱发电自动发码）。",
        "Is Lark supported, and how do I prevent silent cron failures after the webhook works?",
        "Yes. Keep the platform set to Feishu and use an official open.larksuite.com HTTPS URL. Once the channel works, click the one-click connect button below the result to bring the webhook into PulseWatch heartbeat monitoring: append one curl call to the cron/systemd success path and get one alert when the job misses period + grace, plus one recovery notice. Free 3 monitors; Pro 50 slots at an Early Bird ¥9.9 for the first year (first 20 seats: choose the ¥9.90 monthly plan to auto-upgrade to 365 days; regular ¥9.9/month or ¥49/year, auto-issued on Afdian).",
    ),
]


ENV_SANITIZER_HTML = '''
  <section id="tab-envsanitizer" class="panel">
    <div class="card">
      <h2 data-i18n="env_h">在线 .env 密钥检测与一键脱敏（生成 .env.example）</h2>
      <p class="muted" data-i18n="env_desc">纯前端本地计算、断网可用、零数据上传：所有正则匹配与脱敏都在你的浏览器内存里完成，页面不会向服务器发送任何文本。</p>
      <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;">
        <span class="pill pill-up" data-i18n="env_badge1">100% 浏览器本地计算</span>
        <span class="pill pill-new" data-i18n="env_badge2">零上传 · 不写日志 · 不落库</span>
        <span class="pill pill-late" data-i18n="env_badge3">覆盖阿里云 / 腾讯云 / DeepSeek / OpenAI / GitHub / 飞书 / 钉钉 / 企微 Webhook</span>
      </div>
      <div style="margin-top:12px;">
        <label for="envInput" data-i18n="env_in_lbl">粘贴 .env / 配置文件内容（仅在当前页面内存处理）</label>
        <textarea id="envInput" class="mono" rows="9" style="width:100%;padding:10px;border-radius:8px;border:1px solid var(--border);background:#0b1224;color:var(--text);font-size:13px;" placeholder="DEEPSEEK_API_KEY=sk-...&#10;FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/..."></textarea>
      </div>
      <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn btn-primary" id="envRunBtn" type="button" data-i18n="env_run">本地检测并脱敏</button>
        <button class="btn" id="envPresetBtn" type="button" data-i18n="env_preset">一键填入示例（8 类密钥）</button>
        <button class="btn" id="envClearBtn" type="button" data-i18n="env_clear">清空</button>
      </div>
      <div id="envMsg" style="margin-top:8px;"></div>
      <div id="envResult" style="display:none;margin-top:14px;">
        <div id="envStats" class="ok-box"></div>
        <div class="grid2" style="margin-top:12px;">
          <div>
            <label for="envOutput" data-i18n="env_out_lbl">脱敏后的副本（可安全贴给 AI 排错）</label>
            <textarea id="envOutput" class="mono" rows="8" readonly style="width:100%;padding:10px;border-radius:8px;border:1px solid var(--border);background:#070c18;color:var(--text);font-size:12px;"></textarea>
            <button class="btn" id="envCopyBtn" type="button" style="margin-top:6px;" data-i18n="env_copy">复制脱敏副本</button>
          </div>
          <div>
            <label for="envExample" data-i18n="env_ex_lbl">生成的 .env.example（可安全提交 Git）</label>
            <textarea id="envExample" class="mono" rows="8" readonly style="width:100%;padding:10px;border-radius:8px;border:1px solid var(--border);background:#070c18;color:var(--text);font-size:12px;"></textarea>
            <button class="btn" id="envCopyExampleBtn" type="button" style="margin-top:6px;" data-i18n="env_copy_ex">复制 .env.example</button>
          </div>
        </div>
        <div style="margin-top:12px;"><strong data-i18n="env_findings_h">检测到的敏感项（仅展示掩码，不回显原文）</strong><div id="envFindings" class="muted" style="margin-top:6px;font-size:13px;"></div></div>
        <div id="envCta" class="ok-box" style="margin-top:14px;">
          <strong data-i18n="env_cta_h">脱敏完成 → 两步堵住密钥泄露与定时任务静默失联</strong>
          <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px;">
            <div style="flex:1 1 260px;background:rgba(2,132,199,.12);border:1px solid #0ea5e955;border-radius:9px;padding:12px;">
              <div style="font-weight:600;" data-i18n="env_cta_leak_h">① 防密钥进入 Git / CI / 历史</div>
              <div class="muted" style="margin:4px 0 8px;" data-i18n="env_cta_leak_p">安装零依赖开源扫描器 LeakPulse，提交前与 CI 自动拦截：<code>pip install leakpulse</code></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button class="btn btn-primary" id="envCopyPipBtn" type="button" data-i18n="env_copy_pip">复制 pip install leakpulse</button>
                <a class="btn" href="https://pypi.org/project/leakpulse/" target="_blank" rel="noopener">PyPI</a>
                <a class="btn" href="https://github.com/stackpulse-lab/leakpulse" target="_blank" rel="noopener">GitHub</a>
              </div>
            </div>
            <div style="flex:1 1 260px;background:rgba(34,197,94,.10);border:1px solid #22c55e55;border-radius:9px;padding:12px;">
              <div style="font-weight:600;" data-i18n="env_cta_mon_h">② 盯住定时任务与备份，别让它们静默失败</div>
              <div class="muted" style="margin:4px 0 8px;" data-i18n="env_cta_mon_p">PulseWatch 心跳监控：任务超时未上报自动告警到飞书 / 企微 / 钉钉，恢复后再通知一次。免费 3 位；Pro 50 位早鸟 ¥9.9 首年（限前 20 名，选 ¥9.90 月付档自动升级 365 天；原价 ¥9.9/月 / ¥49/年，爱发电自动发码）。</div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button class="btn btn-primary" id="envMonBtn" type="button" data-i18n="env_mon_btn">去控制台建免费心跳（3 位）</button>
                <a class="btn" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" data-i18n="env_pro_link">Pro 早鸟 ¥9.9 首年 · 爱发电自动发码</a>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
'''

# Deliberately a plain Python string (not an f-string) so JS regex/braces stay
# readable.  This block must stay 100% client-side: no fetch/XHR/beacon/network.
ENV_SANITIZER_SCRIPT = r'''
// ---- ENV_SANITIZER_START ----
Object.assign(I18N.en, {
  nav_env: ".env Sanitizer (Zero Upload)",
  tab_env: ".env Secret Sanitizer",
  env_h: "Online .env Secret Detector & One-Click Redactor (.env.example Generator)",
  env_desc: "100% browser-local, works offline, zero upload: all regex matching and redaction run in your browser memory. Nothing is ever sent to the server.",
  env_badge1: "100% browser-local",
  env_badge2: "Zero upload · no logs · no storage",
  env_badge3: "Covers Aliyun / Tencent / DeepSeek / OpenAI / GitHub / Feishu / DingTalk / WeCom Webhooks",
  env_in_lbl: "Paste .env or config content (processed in this page's memory only)",
  env_run: "Detect & redact locally",
  env_preset: "Fill demo example (8 secret types)",
  env_clear: "Clear",
  env_out_lbl: "Redacted copy (safe to paste to AI for debugging)",
  env_ex_lbl: "Generated .env.example (safe to commit)",
  env_copy: "Copy redacted copy",
  env_copy_ex: "Copy .env.example",
  env_findings_h: "Detected secrets (masked preview only, raw values never echoed)",
  env_cta_h: "Redaction done -> close both gaps: secret leaks and silent cron failures",
  env_cta_leak_h: "1) Keep secrets out of Git / CI / history",
  env_cta_leak_p: "Install zero-dependency LeakPulse to block secrets in pre-commit and CI: <code>pip install leakpulse</code>",
  env_copy_pip: "Copy pip install leakpulse",
  env_cta_mon_h: "2) Watch cron jobs and backups so they never fail silently",
  env_cta_mon_p: "PulseWatch heartbeat monitoring alerts Feishu / WeCom / DingTalk once when a job misses period + grace, and once on recovery. 3 free slots; Pro 50 slots at Early Bird ¥9.9 first year (first 20 seats; pick the ¥9.90 monthly plan to auto-upgrade to 365 days; regular ¥9.9/mo or ¥49/yr, auto-issued on Afdian).",
  env_mon_btn: "Create a free heartbeat (3 slots)",
  env_pro_link: "Pro Early Bird ¥9.9 first year · auto-issued on Afdian"
});
const ENV_PRESET_TEXT = [
  "# Production .env (synthetic demo values, never paste real keys)",
  "ALIYUN_ACCESS_KEY_ID=LTAIEXAMPLEONLY123456",
  "ALIYUN_ACCESS_KEY_SECRET=ExampleOnlySecretValue1234567890",
  "TENCENTCLOUD_SECRET_ID=AKIDEXAMPLEONLY1234567890",
  "TENCENTCLOUD_SECRET_KEY=ExampleOnlyTencentSecret123456",
  "DEEPSEEK_API_KEY=sk-" + "exampleonly1234567890abcdef1234",
  "OPENAI_API_KEY=sk-" + "proj-exampleonly1234567890abcdef",
  "GITHUB_TOKEN=ghp_" + "EXAMPLEONLY1234567890abcdef123456",
  "FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/example-only-0000",
  "DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=exampleonly123456",
  "WECOM_WEBHOOK=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=example-only-0000",
  "DATABASE_URL=postgres://app:exampleonlypass@db.internal:5432/app",
  "NODE_ENV=production"
].join("\n");
function envMaskKeep(s, head, tail) {
  s = String(s || "");
  if (s.length <= head + tail + 2) return s.slice(0, 1) + "***";
  return s.slice(0, head) + "***" + s.slice(-tail);
}
function envMaskUrl(s) {
  return String(s || "").replace(/^([a-z][a-z0-9+.-]*:\/\/[^/?#\s]+).*$/i, "$1/***");
}
function envStrongRules() {
  return [
    {id: "feishu-webhook", label: "飞书 / Lark Webhook", sev: "high",
     re: /https:\/\/open\.(?:feishu\.cn|larksuite\.com)\/open-apis\/bot\/v2\/hook\/[A-Za-z0-9_-]+/,
     mask: function (v) { return v.replace(this.re, function (m) { return m.replace(/\/hook\/.*$/, "/hook/***"); }); },
     example: function (v) { return v.replace(this.re, function (m) { return m.replace(/\/hook\/.*$/, "/hook/<your-feishu-token>"); }); }},
    {id: "dingtalk-webhook", label: "钉钉 Webhook", sev: "high",
     re: /https:\/\/oapi\.dingtalk\.com\/robot\/send\?access_token=[A-Za-z0-9]+/,
     mask: function (v) { return v.replace(this.re, function (m) { return m.replace(/access_token=[^&]+/, "access_token=***"); }); },
     example: function (v) { return v.replace(this.re, "https://oapi.dingtalk.com/robot/send?access_token=<your-access-token>"); }},
    {id: "wecom-webhook", label: "企业微信 Webhook", sev: "high",
     re: /https:\/\/qyapi\.weixin\.qq\.com\/cgi-bin\/webhook\/send\?key=[A-Za-z0-9_-]+/,
     mask: function (v) { return v.replace(this.re, function (m) { return m.replace(/key=[^&]+/, "key=***"); }); },
     example: function (v) { return v.replace(this.re, "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<your-wecom-key>"); }},
    {id: "private-key", label: "私钥块", sev: "high",
     re: /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
     mask: function (v) { return v.replace(this.re, "<REDACTED_PRIVATE_KEY>"); },
     example: function (v) { return v.replace(this.re, "<your_private_key>"); }},
    {id: "github-token", label: "GitHub Token", sev: "high",
     re: /\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b/,
     mask: function (v) { return v.replace(this.re, function (m) { return envMaskKeep(m, 5, 4); }); },
     example: function (v) { return v.replace(this.re, "<your_github_token>"); }},
    {id: "aliyun-access-key-id", label: "阿里云 AccessKey ID", sev: "high",
     re: /\bLTAI[A-Za-z0-9]{12,24}\b/,
     mask: function (v) { return v.replace(this.re, function (m) { return envMaskKeep(m, 4, 4); }); },
     example: function (v) { return v.replace(this.re, "<your_aliyun_access_key_id>"); }},
    {id: "tencent-secret-id", label: "腾讯云 SecretId", sev: "high",
     re: /\bAKID[A-Za-z0-9]{13,40}\b/,
     mask: function (v) { return v.replace(this.re, function (m) { return envMaskKeep(m, 4, 4); }); },
     example: function (v) { return v.replace(this.re, "<your_tencent_secret_id>"); }},
    {id: "llm-api-key", label: "大模型 API Key", sev: "high",
     re: /\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b/,
     mask: function (v) { return v.replace(this.re, function (m) { return envMaskKeep(m, 5, 4); }); },
     example: function (v) { return v.replace(this.re, "<your_api_key>"); }},
    {id: "db-url-password", label: "数据库 / URL 内嵌密码", sev: "high",
     re: /((?:mysql|postgres|postgresql|redis|rediss|mongodb|amqp|amqps|https?):\/\/[^:\s/@]+:)([^@\s/]+)(@)/,
     mask: function (v) { return v.replace(this.re, function (m, p1, p2, p3) { return p1 + "***" + p3; }); },
     example: function (v) { return v.replace(this.re, function (m, p1, p2, p3) { return p1 + "<your_password>" + p3; }); }},
    {id: "bearer-token", label: "Bearer Token", sev: "high",
     re: /\bBearer\s+[A-Za-z0-9._~+\/-]{12,}=*/i,
     mask: function (v) { return v.replace(this.re, "Bearer ***"); },
     example: function (v) { return v.replace(this.re, "Bearer <your_token>"); }}
  ];
}
function envIsPlaceholder(v) {
  return /^(<[^>]*>|\$\{[^}]*\}|your[_-].*|change[_-]?me|replace[_-]?me|todo|none|null|true|false|\d+|\*+|-+)$/i.test(String(v || "").trim());
}
function envMatchValue(key, raw) {
  var val = String(raw == null ? "" : raw).trim();
  var quote = "";
  if (val.length >= 2 && (val.charAt(0) === '"' || val.charAt(0) === "'") && val.charAt(val.length - 1) === val.charAt(0)) {
    quote = val.charAt(0); val = val.slice(1, -1);
  }
  var up = String(key || "").toUpperCase();
  var rules = envStrongRules();
  for (var i = 0; i < rules.length; i++) {
    var r = rules[i];
    if (!r.re.test(val)) continue;
    var det = {id: r.id, label: r.label, sev: r.sev, strong: true, masked: r.mask.call(r, val), example: r.example.call(r, val)};
    if (r.id === "llm-api-key") {
      if (up.indexOf("DEEPSEEK") >= 0) {
        det = {id: "deepseek-key", label: "DeepSeek API Key", sev: "high", strong: true, masked: det.masked, example: det.example.replace("<your_api_key>", "<your_deepseek_api_key>")};
      } else if (up.indexOf("OPENAI") >= 0 || /^sk-(?:proj-|svcacct-)/.test(val)) {
        det = {id: "openai-key", label: "OpenAI API Key", sev: "high", strong: true, masked: det.masked, example: det.example.replace("<your_api_key>", "<your_openai_api_key>")};
      }
    }
    det.masked = quote + det.masked + quote;
    det.example = quote + det.example + quote;
    return det;
  }
  if (envIsPlaceholder(val) || val.length < 4) return null;
  var keyRule = null;
  if (/ALIYUN/.test(up) && /SECRET/.test(up)) {
    keyRule = {id: "aliyun-access-key-secret", label: "阿里云 AccessKey Secret", sev: "high", example: "<your_aliyun_access_key_secret>"};
  } else if (/TENCENT|TXY/.test(up) && /SECRET_?KEY/.test(up)) {
    keyRule = {id: "tencent-secret-key", label: "腾讯云 SecretKey", sev: "high", example: "<your_tencent_secret_key>"};
  } else if (/(^|_)(API_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|ACCESS_KEY|AUTH|CREDENTIAL|WEBHOOK|SIGNING_KEY)(_|$)/.test(up) || /(KEY|TOKEN|SECRET|PASSWORD)$/.test(up)) {
    keyRule = {id: "generic-secret", label: "通用密钥 / 口令", sev: "medium", example: "<your_" + (String(key || "secret").toLowerCase().replace(/[^a-z0-9]+/g, "_")) + ">"};
  }
  if (!keyRule) return null;
  var masked = /:\/\//.test(val) ? envMaskUrl(val) : envMaskKeep(val, 3, 2);
  return {id: keyRule.id, label: keyRule.label, sev: keyRule.sev, strong: false,
          masked: quote + masked + quote, example: quote + keyRule.example + quote};
}
function sanitizeEnvText(text) {
  var src = String(text == null ? "" : text).replace(/\r\n?/g, "\n");
  var lines = src.split("\n");
  var outLines = [], exLines = [], findings = [];
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i];
    var trimmed = line.trim();
    if (!trimmed || trimmed.charAt(0) === "#") { outLines.push(line); exLines.push(line); continue; }
    var m = /^(\s*(?:export\s+)?)([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.*)$/.exec(line);
    if (m) {
      var det = envMatchValue(m[2], m[3]);
      if (det) {
        outLines.push(m[1] + m[2] + "=" + det.masked);
        exLines.push(m[1] + m[2] + "=" + det.example);
        findings.push({line: i + 1, key: m[2], id: det.id, label: det.label, sev: det.sev, preview: det.masked});
      } else {
        outLines.push(line); exLines.push(line);
      }
      continue;
    }
    var raw = envMatchValue("", line);
    if (raw && raw.strong) {
      outLines.push(raw.masked); exLines.push(raw.example);
      findings.push({line: i + 1, key: "(text)", id: raw.id, label: raw.label, sev: raw.sev, preview: raw.masked});
    } else {
      outLines.push(line); exLines.push(line);
    }
  }
  return {output: outLines.join("\n"), example: exLines.join("\n"), findings: findings, scanned: lines.length};
}
function envShowMsg(ok, text) {
  var el = document.getElementById("envMsg");
  if (el) el.innerHTML = text ? "<div class=\"" + (ok ? "ok-box" : "err-box") + "\">" + esc(text) + "</div>" : "";
}
function envRun() {
  var input = document.getElementById("envInput");
  var box = document.getElementById("envResult");
  var text = input && input.value ? input.value : "";
  if (!text.trim()) {
    envShowMsg(false, tr("请先粘贴 .env 内容，或点击「一键填入示例」。", "Paste some .env content first, or click the demo example button."));
    if (box) box.style.display = "none";
    return null;
  }
  envShowMsg(true, "");
  var res = sanitizeEnvText(text);
  var out = document.getElementById("envOutput");
  var ex = document.getElementById("envExample");
  if (out) out.value = res.output;
  if (ex) ex.value = res.example;
  var stats = document.getElementById("envStats");
  if (stats) {
    if (res.findings.length) {
      stats.className = "ok-box";
      stats.textContent = tr(
        "已在本地浏览器脱敏 " + res.findings.length + " 项敏感信息（扫描 " + res.scanned + " 行）— 未向任何服务器发送数据。",
        "Redacted " + res.findings.length + " secrets locally in your browser (scanned " + res.scanned + " lines) — nothing was sent to any server."
      );
    } else {
      stats.className = "warn-box";
      stats.textContent = tr(
        "未匹配到已知密钥规则（扫描 " + res.scanned + " 行）。请人工复核自定义格式密钥；本页不会上传任何文本。",
        "No known secret patterns matched (" + res.scanned + " lines scanned). Review custom formats manually; nothing is uploaded."
      );
    }
  }
  var fl = document.getElementById("envFindings");
  if (fl) {
    if (!res.findings.length) {
      fl.innerHTML = "<span class=\"muted\">" + esc(tr("未发现敏感项。", "No secrets detected.")) + "</span>";
    } else {
      fl.innerHTML = res.findings.map(function (f) {
        var cls = f.sev === "high" ? "pill-down" : "pill-late";
        return "<div style=\"padding:5px 0;border-bottom:1px solid var(--border);\"><span class=\"pill " + cls + "\">" + esc(f.sev.toUpperCase()) + "</span> " +
          esc(tr("第 ", "line ") + f.line + tr(" 行", "")) + " · <code>" + esc(f.key) + "</code> · " + esc(f.label) + " · <code>" + esc(f.preview) + "</code></div>";
      }).join("");
    }
  }
  if (box) box.style.display = "block";
  var cta = document.getElementById("envCta");
  if (cta) cta.style.display = "block";
  return res;
}
function envPreset() {
  var input = document.getElementById("envInput");
  if (input) input.value = ENV_PRESET_TEXT;
  return envRun();
}
function envClear() {
  var input = document.getElementById("envInput");
  if (input) input.value = "";
  var box = document.getElementById("envResult");
  if (box) box.style.display = "none";
  envShowMsg(true, "");
  var fl = document.getElementById("envFindings");
  if (fl) fl.innerHTML = "";
}
var _envRunBtn = document.getElementById("envRunBtn");
if (_envRunBtn) _envRunBtn.onclick = envRun;
var _envPresetBtn = document.getElementById("envPresetBtn");
if (_envPresetBtn) _envPresetBtn.onclick = envPreset;
var _envClearBtn = document.getElementById("envClearBtn");
if (_envClearBtn) _envClearBtn.onclick = envClear;
var _envCopyBtn = document.getElementById("envCopyBtn");
if (_envCopyBtn) _envCopyBtn.onclick = function () { copyText(document.getElementById("envOutput").value, _envCopyBtn); };
var _envCopyExBtn = document.getElementById("envCopyExampleBtn");
if (_envCopyExBtn) _envCopyExBtn.onclick = function () { copyText(document.getElementById("envExample").value, _envCopyExBtn); };
var _envCopyPipBtn = document.getElementById("envCopyPipBtn");
if (_envCopyPipBtn) _envCopyPipBtn.onclick = function () { copyText("pip install leakpulse", _envCopyPipBtn); };
var _envMonBtn = document.getElementById("envMonBtn");
if (_envMonBtn) _envMonBtn.onclick = function () {
  var tab = document.querySelector('.tab[data-tab="console"]');
  if (tab) tab.click();
  var email = document.getElementById("regEmail");
  if (email && email.focus) email.focus();
};
// ---- ENV_SANITIZER_END ----
'''

def render_index(base_url: str, version: str) -> str:
    safe_base = html.escape(base_url.rstrip("/"))
    safe_ver = html.escape(version)
    faq_html = "".join(
        f'<details style="margin-top:8px;"><summary style="cursor:pointer;font-weight:600;" '
        f'data-i18n="wh_faq_q{idx}">{html.escape(q_zh)}</summary>'
        f'<p class="muted" style="margin:6px 0 0;" data-i18n="wh_faq_a{idx}">{html.escape(a_zh)}</p></details>'
        for idx, (q_zh, a_zh, _q_en, _a_en) in enumerate(WEBHOOK_FAQ, 1)
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PulseWatch · StackPulse Lab — Cron/systemd 体检与定时任务心跳监控</title>
<meta name="description" content="Free online Cron &amp; systemd OnCalendar DST trap checker + zero-dependency Dead Man&#39;s Switch heartbeat monitor (Feishu/WeCom/DingTalk alerts, SVG badges).">
<link rel="canonical" href="{safe_base}/">
<meta property="og:type" content="website">
<meta property="og:title" content="PulseWatch — Online Cron / systemd DST Checker &amp; Heartbeat Monitor">
<meta property="og:description" content="Check cron expressions, systemd OnCalendar schedules, DST gaps/overlaps, and monitor production jobs with zero-dependency Dead Man&#39;s Switch heartbeats.">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<meta property="og:url" content="{safe_base}/">
<meta property="og:image" content="{safe_base}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="PulseWatch — Cron / systemd DST Checker &amp; Heartbeat Monitor">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{safe_base}/og.png">
<meta name="twitter:image:alt" content="PulseWatch — Cron / systemd DST Checker &amp; Heartbeat Monitor">
<meta name="twitter:title" content="PulseWatch — Cron / systemd DST Checker &amp; Heartbeat Monitor">
<meta name="twitter:description" content="Zero-login online Cron &amp; systemd OnCalendar DST trap checker + Dead Man&#39;s Switch heartbeat monitoring by StackPulse Lab.">
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"SoftwareApplication","name":"PulseWatch","applicationCategory":"DeveloperApplication","operatingSystem":"Web, Linux","url":"{safe_base}/","offers":{{"@type":"Offer","price":"0","priceCurrency":"CNY"}}}}</script>
<style>
:root {{ --bg:#0b1020; --card:#121a2f; --card2:#18233f; --border:#243354; --text:#e6edf7; --muted:#93a4c3; --accent:#38bdf8; --accent2:#22c55e; --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif; line-height:1.6; }}
a {{ color:var(--accent); text-decoration:none; }} a:hover {{ text-decoration:underline; }}
code {{ font-family:var(--mono); background:rgba(148,163,184,.12); padding:1px 5px; border-radius:4px; font-size:.92em; }}
.wrap {{ max-width:1000px; margin:0 auto; padding:20px 16px 56px; }}
header {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; padding:10px 0 20px; border-bottom:1px solid var(--border); }}
.brand {{ display:flex; align-items:center; gap:10px; }}
.dot {{ width:11px; height:11px; border-radius:50%; background:var(--accent2); box-shadow:0 0 10px var(--accent2); }}
.brand h1 {{ margin:0; font-size:20px; }}
.sub,.muted {{ color:var(--muted); font-size:13px; }}
.nav,.row {{ display:flex; gap:10px; flex-wrap:wrap; align-items:center; }}
.row {{ align-items:flex-end; }}
.btn {{ display:inline-flex; align-items:center; padding:8px 13px; border-radius:8px; border:1px solid var(--border); background:var(--card2); color:var(--text); cursor:pointer; font-size:13px; font-weight:500; }}
.btn:hover {{ border-color:var(--accent); }}
.btn-primary {{ background:#0284c7; border-color:#0ea5e9; color:#fff; }}
.btn-danger {{ background:rgba(239,68,68,.12); border-color:rgba(239,68,68,.4); color:#fca5a5; }}
.tabs {{ display:flex; align-items:center; gap:8px; margin:18px 0 14px; flex-wrap:wrap; }}
.tab {{ padding:9px 15px; border-radius:9px; border:1px solid var(--border); background:var(--card); color:var(--muted); cursor:pointer; font-weight:600; font-size:14px; }}
.tab.active {{ background:#0c4a6e; border-color:var(--accent); color:#fff; }}
.tab-pricing {{ margin-left:auto; border-color:rgba(245,158,11,.45); background:rgba(245,158,11,.08); color:#fde68a; }}
.tab-pricing:hover {{ border-color:#f59e0b; color:#fff; }}
.tab-pricing.active {{ background:#92400e; border-color:#f59e0b; color:#fff; }}
@media (max-width:760px) {{ .tab-pricing {{ margin-left:0; }} }}
.panel {{ display:none; }} .panel.active {{ display:block; }}
.card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px; margin-bottom:16px; }}
.card h2 {{ margin:0 0 8px; font-size:17px; }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:14px; }}
label {{ display:block; font-size:12px; color:var(--muted); margin-bottom:4px; }}
input,select {{ width:100%; padding:9px 11px; border-radius:8px; border:1px solid var(--border); background:#0b1224; color:var(--text); font-size:14px; }}
input.mono {{ font-family:var(--mono); }}
.field {{ flex:1 1 180px; min-width:140px; }}
.out {{ background:#070c18; border:1px solid var(--border); border-radius:10px; padding:14px; margin-top:12px; font-family:var(--mono); font-size:13px; white-space:pre-wrap; word-break:break-word; }}
.pill {{ display:inline-block; padding:2px 9px; border-radius:999px; font-size:12px; font-weight:600; }}
.pill-up {{ background:rgba(34,197,94,.16); color:#86efac; }} .pill-new {{ background:rgba(56,189,248,.16); color:#7dd3fc; }}
.pill-late {{ background:rgba(245,158,11,.18); color:#fcd34d; }} .pill-down {{ background:rgba(239,68,68,.2); color:#fca5a5; }} .pill-paused {{ background:rgba(148,163,184,.18); color:#cbd5e1; }}
.mon-item {{ border:1px solid var(--border); background:#0d1528; border-radius:10px; padding:14px; margin-top:10px; }}
.mon-head {{ display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }}
.codebox {{ display:flex; gap:8px; align-items:center; margin-top:8px; background:#070c18; border:1px solid var(--border); padding:8px 10px; border-radius:8px; font-family:var(--mono); font-size:12px; overflow-x:auto; }}
.codebox code {{ flex:1; white-space:nowrap; }}
.warn-box {{ background:rgba(245,158,11,.12); border:1px solid rgba(245,158,11,.35); color:#fde68a; padding:10px 12px; border-radius:8px; margin-top:10px; font-size:13px; }}
.ok-box {{ background:rgba(34,197,94,.12); border:1px solid rgba(34,197,94,.35); color:#bbf7d0; padding:10px 12px; border-radius:8px; margin-top:10px; font-size:13px; }}
.err-box {{ background:rgba(239,68,68,.12); border:1px solid rgba(239,68,68,.4); color:#fecaca; padding:10px 12px; border-radius:8px; margin-top:10px; font-size:13px; }}
.price-card {{ border:1px solid var(--border); border-radius:10px; padding:16px; background:#0d1528; }}
.price-card.pro {{ border-color:var(--accent); background:linear-gradient(180deg,rgba(14,165,233,.1),rgba(13,21,40,1)); }}
.price-num {{ font-size:24px; font-weight:700; margin:6px 0; }}
footer {{ margin-top:24px; padding-top:14px; border-top:1px solid var(--border); color:var(--muted); font-size:12px; display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand"><span class="dot"></span><div><h1>PulseWatch <span class="sub" data-i18n="brand_sub">栈脉工坊 · v{safe_ver}</span></h1><div class="sub" data-i18n="tagline">Cron / systemd 免费在线体检 + 零依赖定时任务心跳监控</div></div></div>
    <div class="nav"><a class="btn btn-primary" id="navEnvSanitizer" href="/env-sanitizer" data-i18n="nav_env">.env 脱敏（零上传）</a><a class="btn" id="navWebhookTester" href="/webhook-tester" data-i18n="nav_wh">Webhook 调试（飞书/钉钉/企微）</a><a class="btn" href="https://github.com/stackpulse-lab/pulsewatch" target="_blank" rel="noopener">GitHub</a><a class="btn" href="https://github.com/stackpulse-lab" target="_blank" rel="noopener" data-i18n="more_tools">更多工具</a><button class="btn" id="langBtn" type="button">English</button></div>
  </header>

  <div id="earlyBirdBar" style="margin:12px 0 14px;padding:11px 14px;border:1px solid rgba(245,158,11,.45);background:rgba(245,158,11,.08);border-radius:10px;display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap;">
    <div style="font-size:13px;line-height:1.55;">
      <strong style="color:#fbbf24;" data-i18n="eb_tag">🔥 早鸟破冰位（限前 20 名 · 额满恢复原价）</strong>
      <span data-i18n="eb_desc">200 元开源实验进行中：在爱发电选择 <strong>¥9.90 月付档（PulseWatch Pro 月付 / 早鸟破冰位）</strong> 并填写常用邮箱，前 20 名自动升级 <strong>1 年 Pro（365 天 · 50 监控位，原价 ¥49/年）</strong>，付款后自动发码到邮箱。</span>
    </div>
    <a class="btn btn-primary" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" style="white-space:nowrap;" data-i18n="eb_btn">¥9.9 锁定 1 年早鸟位（选 ¥9.90 档）→</a>
  </div>

  <div class="tabs">
    <button class="tab active" data-tab="checker" data-i18n="tab_checker">Cron / systemd 体检</button>
    <button class="tab" data-tab="console" data-i18n="tab_console">心跳监控控制台</button>
    <button class="tab" data-tab="webhook" data-i18n="tab_webhook">Webhook 调试 / 验签</button>
    <button class="tab" data-tab="envsanitizer" data-i18n="tab_env">.env 脱敏（零上传）</button>
    <button class="tab tab-pricing" data-tab="pricing" data-i18n="tab_pricing">方案与定价（免费 / Pro）</button>
  </div>

  <section id="tab-checker" class="panel active">
    <div class="card">
      <h2 data-i18n="chk_title">在线 Cron &amp; systemd OnCalendar + 夏令时（DST）陷阱体检</h2>
      <p class="muted" data-i18n="chk_desc">免登录即用，由开源零依赖引擎 <code>cronpulse-cli</code> 驱动：解释表达式、预览未来触发时间、拦截永不触发与 Quartz 专有方言。</p>
      <div class="row">
        <div class="field" style="flex:0 0 150px;"><label data-i18n="chk_kind">语法类型</label><select id="chkKind"><option value="cron">Cron (5-field)</option><option value="systemd">systemd OnCalendar</option></select></div>
        <div class="field" style="flex:2 1 240px;"><label data-i18n="chk_expr">表达式</label><input id="chkExpr" class="mono" value="0 2 * * *"></div>
        <div class="field" style="flex:1 1 170px;"><label data-i18n="chk_tz">时区 (IANA)</label><input id="chkTz" class="mono" value="Asia/Shanghai" list="tzList"><datalist id="tzList"><option value="Asia/Shanghai"></option><option value="UTC"></option><option value="America/New_York"></option><option value="Europe/Berlin"></option><option value="Asia/Tokyo"></option></datalist></div>
        <button class="btn btn-primary" id="chkRunBtn" type="button" data-i18n="chk_btn">立即体检</button>
      </div>
      <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn" type="button" onclick="presetCron('cron','0 2 * * *','America/New_York')" data-i18n="preset_dst">DST 陷阱 (NY 02:00)</button>
        <button class="btn" type="button" onclick="presetCron('cron','0 0 30 2 *','Asia/Shanghai')" data-i18n="preset_never">永不触发 (2月30日)</button>
        <button class="btn" type="button" onclick="presetCron('cron','0 0 15W * *','Asia/Shanghai')" data-i18n="preset_quartz">Quartz 专有 (15W)</button>
        <button class="btn" type="button" onclick="presetCron('systemd','*-*-* 01,06,21:00:00','Asia/Shanghai')" data-i18n="preset_sd">systemd 低谷定时</button>
      </div>
      <div id="chkResult" class="out" style="display:none;"></div>
      <div id="chkCta" class="ok-box" style="display:none;margin-top:12px;">
        <strong data-i18n="cta_h">体检通过 ≠ 任务真的跑了</strong>
        <div class="muted" style="margin:4px 0 10px;" data-i18n="cta_p">表达式没问题只代表「到点应该跑」。任务失败、卡住或被跳过时没人会收到通知——在该任务末尾加一条 <code>curl</code> 心跳，超过「周期 + 宽限」未报到就告警到飞书 / 企业微信 / 钉钉，恢复后再通知一次。</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-primary" id="ctaMonBtn" type="button" data-i18n="cta_mon">免费加一个心跳（3 个监控位）</button>
          <a class="btn" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" data-i18n="cta_pro">Pro 50 个监控位 · 早鸟 ¥9.9 首年（限前 20 名）</a>
        </div>
      </div>
      <div id="sandboxBox" class="card" style="margin-top:16px;border-color:#2563eb55;background:#0f172a08;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <div>
            <h3 style="margin:0 0 4px;" data-i18n="sb_title">⚡ 免注册 10 秒实测心跳监控</h3>
            <div class="muted" style="font-size:13px;" data-i18n="sb_desc">不用填邮箱、不用设密码：点一下生成 24 小时临时心跳 URL，本机跑一次 <code>curl</code> 或点测试按钮，2 秒内实时亮绿灯。</div>
          </div>
          <button class="btn btn-primary" id="sbCreateBtn" type="button" data-i18n="sb_btn">生成临时心跳 URL</button>
        </div>
        <div id="sbActive" style="display:none;margin-top:12px;">
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px;">
            <span id="sbBadge" class="badge" style="background:#f59e0b;color:#fff;padding:3px 9px;border-radius:4px;font-size:12px;font-weight:700;">WAITING</span>
            <span id="sbStatusTxt" class="muted" style="font-size:13px;"></span>
          </div>
          <div class="out mono" id="sbCmd" style="user-select:all;"></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
            <button class="btn btn-primary" id="sbSimBtn" type="button" style="font-weight:700;padding:10px 16px;font-size:14px;" data-i18n="sb_sim">⚡ 浏览器一键模拟发送首条心跳（无需终端）</button>
            <button class="btn" id="sbCopyBtn" type="button" data-i18n="sb_copy">复制 curl 命令</button>
          </div>
          <div id="sbUpBox" class="ok-box" style="display:none;margin-top:12px;">
            <strong data-i18n="sb_up_h">🎉 首次心跳已收到，临时地址已亮绿灯（24 小时有效）</strong>
            <div class="muted" style="margin:4px 0 8px;" data-i18n="sb_up_p">这只是临时演示地址。注册免费工作区可永久保存 3 个监控位，接入飞书 / 企业微信 / 钉钉告警；需要更多位可看早鸟 ¥9.9 首年 Pro（限前 20 名）。</div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button class="btn btn-primary" id="sbSaveBtn" type="button" data-i18n="sb_save">免费注册保存 3 个监控位（接入飞书/企微/钉钉）→</button>
              <a class="btn" id="sbProLink" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" data-i18n="sb_up_pro">Pro 50 位 · 早鸟 ¥9.9 首年（限前 20 名 · 自动发码）→</a>
            </div>
          </div>
        </div>
      </div>
      <p class="muted" style="margin-top:12px;" data-i18n="offline_tools">离线 CLI：<code>pip install cronpulse-cli</code> · 密钥防泄露：<code>pip install leakpulse</code> · 端口体检：<code>pip install portpulse-cli</code></p>
    </div>
  </section>

  <section id="tab-console" class="panel">
    <div id="authCard" class="card">
      <h2 data-i18n="auth_title">创建或恢复你的心跳监控工作区</h2>
      <p class="muted" data-i18n="auth_desc">无需密码：输入邮箱生成专属工作区密钥（<code>pwk_...</code>），免费享 3 个监控位；老用户粘贴密钥即可恢复。</p>
      <div class="grid2">
        <div><label data-i18n="auth_new">新工作区（输入邮箱）</label><div class="row"><div class="field"><input id="regEmail" type="email" placeholder="you@example.com"></div><button class="btn btn-primary" id="regBtn" type="button" data-i18n="auth_create">一键创建</button></div></div>
        <div><label data-i18n="auth_restore">已有工作区密钥（<code>pwk_...</code>）</label><div class="row"><div class="field"><input id="loginKey" class="mono" placeholder="pwk_..."></div><button class="btn" id="loginBtn" type="button" data-i18n="auth_login">恢复会话</button></div></div>
      </div>
      <div id="authMsg"></div>
    </div>

    <div id="dashWrap" style="display:none;">
      <div class="card">
        <div class="mon-head"><div><h2 style="margin:0;"><span id="dashEmail"></span> · <span class="pill pill-new" id="dashPlan">FREE</span></h2><div class="muted" id="dashQuota"></div></div><div class="nav"><button class="btn" id="refreshBtn" type="button" data-i18n="refresh">刷新状态</button><button class="btn btn-danger" id="logoutBtn" type="button" data-i18n="logout">退出</button></div></div>
        <div id="newKeyBanner" class="warn-box" style="display:none;"></div>
        <div id="quotaUpgrade" class="warn-box" style="display:none;margin-top:8px;">
          <strong data-i18n="up_h">免费版 3 个监控位已用完</strong>
          <div class="muted" style="margin:4px 0 8px;" data-i18n="up_p">升级 PulseWatch Pro 解锁 50 个监控位：早鸟 ¥9.9 首年（限前 20 名，选 ¥9.90 月付档自动升级 365 天），原价 9.9 CNY/月 · 49 CNY/年；已有监控与告警不受影响。</div>
          <a class="btn btn-primary" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" data-i18n="up_buy">爱发电升级 Pro</a>
        </div>
      </div>
      <div class="card">
        <h2 data-i18n="create_mon_h">新建定时任务心跳监控</h2>
        <div class="row">
          <div class="field"><label data-i18n="mon_name">任务名称</label><input id="monName" placeholder="nightly-db-backup"></div>
          <div class="field" style="flex:0 0 150px;"><label data-i18n="mon_period">周期（秒）</label><input id="monPeriod" type="number" value="3600" min="60" max="86400"></div>
          <div class="field" style="flex:0 0 150px;"><label data-i18n="mon_grace">宽限（秒）</label><input id="monGrace" type="number" value="300" min="0" max="86400"></div>
          <button class="btn btn-primary" id="createMonBtn" type="button" data-i18n="mon_add">添加监控</button>
        </div>
        <div id="monMsg"></div>
        <div id="monList" style="margin-top:12px;"></div>
      </div>
      <div class="grid2">
        <div class="card">
          <h2 data-i18n="chan_h">告警通道（飞书 / 企微 / 钉钉）</h2>
          <p class="muted" data-i18n="chan_p">仅允许官方 HTTPS Webhook 域名，丢失与恢复各推一次。</p>
          <div class="row">
            <div class="field" style="flex:0 0 120px;"><label data-i18n="chan_kind">类型</label><select id="chanKind"><option value="feishu" data-i18n="chan_feishu">飞书</option><option value="wecom" data-i18n="chan_wecom">企业微信</option><option value="dingtalk" data-i18n="chan_dingtalk">钉钉</option></select></div>
            <div class="field"><label>Webhook URL (HTTPS)</label><input id="chanUrl" class="mono" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..."></div>
          </div>
          <div class="row" style="margin-top:8px;"><div class="field"><label data-i18n="chan_sec">飞书 / 钉钉加签密钥（可选）</label><input id="chanSecret" class="mono" placeholder="SEC..."></div><button class="btn btn-primary" id="addChanBtn" type="button" data-i18n="chan_save">保存通道</button></div>
          <div id="chanMsg"></div><div id="chanList" style="margin-top:10px;"></div>
        </div>
        <div class="card">
          <h2 data-i18n="lic_h">激活 PulseWatch Pro</h2>
          <p class="muted" data-i18n="lic_p">输入 <code>pw1....</code> 离线激活码立即解锁 50 个监控位。支持 <a href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener">爱发电</a> 或 <a href="https://github.com/stackpulse-lab/stackpulse-lab/issues" target="_blank" rel="noopener">GitHub Issue</a> 申请。</p>
          <div class="row"><div class="field"><input id="licKey" class="mono" placeholder="pw1...."></div><button class="btn btn-primary" id="licBtn" type="button" data-i18n="lic_btn">激活 Pro</button></div>
          <div id="licMsg"></div>
          <div id="licSuccess" class="ok-box" style="display:none;margin-top:10px;">
            <strong data-i18n="lic_ok_h">Pro 已激活</strong>
            <div style="margin-top:4px;"><span data-i18n="lic_exp_lbl">有效期至（UTC）</span>: <code id="licExp">-</code></div>
            <div style="margin-top:8px;font-weight:600;" data-i18n="lic_next_h">接下来两步</div>
            <ol style="margin:4px 0 0 18px;padding:0;" class="muted">
              <li data-i18n="lic_next_s1">先添加告警通道（飞书 / 企业微信 / 钉钉），确保告警能触达你的群。</li>
              <li data-i18n="lic_next_s2">新建心跳监控，并把生成的 <code>curl</code> 命令追加到任务成功之后。</li>
            </ol>
            <div style="margin-top:8px;"><a href="https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/pulsewatch-pro" target="_blank" rel="noopener" data-i18n="lic_docs">Pro 使用与 FAQ</a></div>
          </div>
          <h3 style="font-size:14px;margin:14px 0 6px;" data-i18n="alerts_h">最近告警</h3><div id="alertList" class="muted">暂无告警记录</div>
        </div>
      </div>
    </div>
  </section>

  <section id="tab-pricing" class="panel">
    <div class="grid2">
      <div class="price-card"><h3 data-i18n="p_free_h">Free · 免费版</h3><div class="price-num">0 CNY</div><ul class="muted" data-i18n="p_free_ul"><li>无限次在线 Cron / systemd + DST 体检</li><li>3 个定时任务心跳监控位</li><li>飞书 / 企业微信 / 钉钉 Webhook 告警</li><li>实时 SVG 状态徽章 + MIT 核心开源</li></ul></div>
      <div class="price-card pro"><h3 data-i18n="p_pro_h">Pro · 个人 / 小团队版</h3><div class="price-num" data-i18n="p_pro_num">早鸟 ¥9.9 / 首年 <span style="font-size:13px;font-weight:400;color:var(--muted);">（限前 20 名；选 ¥9.90 月付档自动升级 365 天；原价 ¥9.9/月 · ¥49/年）</span></div><ul class="muted" data-i18n="p_pro_ul"><li><strong>50 个</strong>定时任务心跳监控位</li><li>离线签名激活码，支持托管或自部署</li><li>附 LeakPulse + CronPulse CI 巡检模板</li><li>优先 Issue 响应与规则定制支持</li></ul><div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap;"><a class="btn btn-primary" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" data-i18n="p_buy">爱发电获取 Pro</a><a class="btn" href="https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/ci-secrets-cron-health" target="_blank" rel="noopener" data-i18n="p_offer">团队体检交付包</a></div></div>
    </div>
    <div class="card" id="ebHow" style="margin-top:12px;">
      <strong data-i18n="eb_how_h">如何领取早鸟 ¥9.9 首年 Pro（限前 20 名）？</strong>
      <ol class="muted" style="margin:8px 0 0;padding-left:20px;" data-i18n="eb_how_steps"><li>打开爱发电，选择 ¥9.90 档（PulseWatch Pro 月付 / 早鸟破冰位）；</li><li>下单时填写常用邮箱（发码唯一凭证；备注里写邮箱同样有效）；</li><li>付款成功后自动签发 365 天离线激活码并邮件发送，在「心跳监控控制台」粘贴激活即可；满 20 名后恢复原价（月付 30 天 / 年付 365 天 ¥49）。</li></ol>
    </div>
  </section>

  <section id="tab-webhook" class="panel">
    <div class="card">
      <h2 data-i18n="wh_title">飞书 / 钉钉 / 企业微信 Webhook 在线调试与 HMAC-SHA256 加签验签</h2>
      <p class="muted" data-i18n="wh_desc">免登录即用：仅放行官方 HTTPS 443 Webhook 域名。dry-run 只在本机内存计算签名，不发外网；真实发送超时 5 秒。输入不写入数据库或日志。</p>
      <div id="whPresets" style="margin-top:10px;padding:12px 14px;border:1px dashed var(--border);border-radius:9px;display:flex;flex-direction:column;gap:8px;">
        <div class="muted" style="font-size:12px;" data-i18n="wh_preset_lbl">一键填入示例（飞书 19021 / 钉钉 310000 / 企微 40008）— 无需现成 Webhook，点击即本地 dry_run：</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <button class="btn" id="whPresetFeishu" type="button" data-wh-preset="feishu" data-i18n="wh_preset_feishu" onclick="whPreset('feishu')">一键填入 · 飞书 19021</button>
          <button class="btn" id="whPresetDingtalk" type="button" data-wh-preset="dingtalk" data-i18n="wh_preset_dingtalk" onclick="whPreset('dingtalk')">一键填入 · 钉钉 310000</button>
          <button class="btn" id="whPresetWecom" type="button" data-wh-preset="wecom" data-i18n="wh_preset_wecom" onclick="whPreset('wecom')">一键填入 · 企微 40008</button>
        </div>
      </div>
      <div class="row" style="margin-top:12px;align-items:flex-start;">
        <div class="field" style="flex:0 0 160px;"><label data-i18n="wh_kind">平台</label><select id="whKind"><option value="feishu" data-i18n="chan_feishu">飞书</option><option value="dingtalk" data-i18n="chan_dingtalk">钉钉</option><option value="wecom" data-i18n="chan_wecom">企业微信</option></select></div>
        <div class="field" style="flex:2 1 280px;"><label>Webhook URL (HTTPS)</label><input id="whUrl" class="mono" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..."><div class="muted" style="font-size:12px;margin-top:4px;" data-i18n="wh_url_hint">官方域名：飞书 open.feishu.cn / Lark open.larksuite.com · 钉钉 oapi.dingtalk.com · 企微 qyapi.weixin.qq.com。留空点「零配置 Dry-Run 演练」即可先看完整请求体、HMAC-SHA256 签名与报错对照；仅真实发送需要填地址。</div></div>
      </div>
      <div class="row" style="margin-top:8px;">
        <div class="field"><label data-i18n="wh_secret">加签密钥（飞书 / 钉钉可选）</label><input id="whSecret" class="mono" placeholder="SEC... / signing key"></div>
        <div class="field"><label data-i18n="wh_text">测试消息</label><input id="whText" value="PulseWatch webhook test"></div>
      </div>
      <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn btn-primary" id="whRehearseBtn" type="button" style="font-weight:700;" data-i18n="wh_rehearse">⚡ 零配置 Dry-Run 签名演练（无需填 URL）</button>
        <button class="btn" id="whDryBtn" type="button" data-i18n="wh_dry">本地验签 / 预览（不发外网）</button>
        <button class="btn" id="whSendBtn" type="button" data-i18n="wh_send">真实发送测试消息</button>
        <button class="btn" id="whCopyBtn" type="button" data-i18n="wh_copy">一键复制 curl</button>
      </div>
      <div id="whResult" class="out" style="display:none;"></div>
      <div id="whCta" class="ok-box" style="display:none;margin-top:12px;">
        <strong data-i18n="wh_cta_h">通道已打通 → 一键将此告警通道接入 PulseWatch 定时任务心跳监控（免费 3 位 / Pro 50 位早鸟 ¥9.9 首年）</strong>
        <div class="muted" style="margin-top:4px;" data-i18n="wh_cta_p">任务失联超过「周期 + 宽限」自动推送到该通道，恢复后再通知一次；也可先创建免费工作区体验 3 个监控位。</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
          <button class="btn btn-primary" id="whConnectBtn" type="button" data-i18n="wh_cta_btn">一键带入告警通道 → 建免费心跳</button>
          <a class="btn" id="whSandboxLink" href="/#sandboxBox" data-i18n="wh_cta_sandbox">先玩 10 秒免注册心跳沙盒</a>
          <a class="btn" id="whProLink" href="https://afdian.com/a/stackpulse-lab" target="_blank" rel="noopener" data-i18n="wh_cta_pro">Pro 50 位 · 早鸟 ¥9.9 首年（限前 20 名；原价 ¥9.9/月 / ¥49/年）· 爱发电自动发码</a>
        </div>
      </div>
      <p class="muted" style="margin-top:12px;" data-i18n="wh_hint">常见报错：19021/310000 加签不匹配或时间偏差、19024/关键词未命中、19022 IP 白名单、93000/300001 token 无效、HTTP 404 机器人已删除。</p>
      <div id="whFaq" style="margin-top:16px;border-top:1px solid var(--border);padding-top:12px;">
        <h3 style="font-size:15px;margin:0 0 4px;" data-i18n="wh_faq_h">常见问题（FAQ）</h3>
        {faq_html}
      </div>
    </div>
  </section>

{ENV_SANITIZER_HTML}
  <footer><span>© 2026 StackPulse Lab · 栈脉工坊</span><span><code>{safe_base}/ping/&lt;token&gt;</code> · <a href="/healthz">/healthz</a></span></footer>
</div>
<script>
let lang="zh";const I18N={{en:{{brand_sub:"by StackPulse Lab · v{safe_ver}",tagline:"Free Cron / systemd DST checker + zero-dependency Dead Man's Switch heartbeat monitor",more_tools:"More Tools",tab_checker:"Cron / systemd Checker",tab_console:"Heartbeat Console",tab_pricing:"Pricing (Free / Pro)",chk_title:"Online Cron & systemd OnCalendar + DST Trap Checker",chk_desc:"No login required. Powered by cronpulse-cli: explain schedules, preview runs, catch never-firing dates and Quartz errors.",chk_kind:"Dialect",chk_expr:"Expression",chk_tz:"Timezone (IANA)",chk_btn:"Check Schedule",auth_title:"Create or Restore Workspace",auth_desc:"Enter email to mint a workspace key (pwk_...) with 3 free monitors, or paste your key to resume.",auth_new:"New workspace (email)",auth_create:"Create Free",auth_restore:"Existing key (pwk_...)",auth_login:"Restore",nav_home:"Home",nav_dst:"Cron DST Checker",nav_sd:"systemd OnCalendar Checker",nav_dms:"Dead Man's Switch Heartbeat",refresh:"Refresh",logout:"Sign Out",up_h:"Free tier limit reached (3 monitors)",up_p:"Upgrade to PulseWatch Pro for 50 monitor slots: Early Bird ¥9.9 for the first year (first 20 seats; pick the ¥9.90 monthly plan to auto-upgrade to 365 days), regular 9.9 CNY/mo · 49 CNY/yr. Existing monitors and alerts keep running.",up_buy:"Upgrade on Afdian",create_mon_h:"New Heartbeat Monitor",mon_name:"Job Name",mon_period:"Period (sec)",mon_grace:"Grace (sec)",mon_add:"Add Monitor",chan_h:"Alert Channels (Feishu / WeCom / DingTalk)",chan_p:"Official HTTPS webhook hosts only. One alert on down, one on recovery.",chan_kind:"Provider",chan_sec:"Feishu / DingTalk Secret (optional)",chan_save:"Save Channel",lic_h:"Activate PulseWatch Pro",lic_p:"Paste your offline <code>pw1....</code> license key to unlock 50 monitors. Get Pro via <a href='https://afdian.com/a/stackpulse-lab' target='_blank' rel='noopener'>Afdian</a> or <a href='https://github.com/stackpulse-lab/stackpulse-lab/issues' target='_blank' rel='noopener'>GitHub Issues</a>.",lic_btn:"Activate Pro",alerts_h:"Recent Alerts",p_free_h:"Free Tier",p_free_ul:"<li>Unlimited online Cron / systemd + DST checks</li><li>3 heartbeat monitor slots</li><li>Feishu / WeCom / DingTalk webhook alerts</li><li>Live SVG badges + MIT open-source core</li>",p_pro_h:"Pro · Indie / Small Team",eb_tag:"🔥 Early Bird (First 20 Seats · Ends When Full)",eb_desc:"200 CNY open-source experiment: choose the <strong>¥9.90 monthly plan (PulseWatch Pro monthly / Early Bird)</strong> on Afdian and enter your email; the first 20 seats are auto-upgraded to <strong>1 full year of Pro (365 days · 50 monitors, reg. ¥49/yr)</strong>, with the license auto-sent by email after payment.",eb_btn:"Claim ¥9.9 / 1-Year Pro (pick ¥9.90 plan) →",eb_how_h:"How to claim the Early Bird ¥9.9 first-year Pro (first 20 seats)?",eb_how_steps:"<li>Open Afdian and choose the ¥9.90 plan (PulseWatch Pro monthly / Early Bird);</li><li>Enter your regular email at checkout (the only delivery address; an email in the order note also works);</li><li>After payment a 365-day offline license is auto-issued and emailed — paste it in the Heartbeat Console to activate. After 20 seats regular pricing returns (30 days monthly / 365 days for ¥49).</li>",p_pro_num:"Early Bird ¥9.9 / 1st yr (first 20; pick the ¥9.90 monthly plan to auto-upgrade to 365 days; reg. ¥9.9/mo · ¥49/yr)",p_pro_ul:"<li><strong>50</strong> heartbeat monitor slots</li><li>Offline signed license key (hosted or self-hosted)</li><li>Includes LeakPulse + CronPulse CI audit templates</li><li>Priority Issue support &amp; custom rule help</li>",p_buy:"Get Pro on Afdian",p_offer:"Team Audit Pack",cta_h:"A valid expression does not mean the job actually ran",cta_p:"Parsing only proves it should run on schedule. If the job fails, hangs, or is skipped, nobody hears about it — append one <code>curl</code> heartbeat to the job. Missing a period + grace window alerts your Feishu / WeCom / DingTalk group once, and once more on recovery.",cta_mon:"Add a free heartbeat (3 slots)",cta_pro:"Pro: 50 slots · Early Bird ¥9.9 first year (first 20)",preset_dst:"DST trap (NY 02:00)",preset_never:"Never fires (Feb 30)",preset_quartz:"Quartz-only (15W)",preset_sd:"systemd off-peak",sb_title:"⚡ Zero-Signup 10-Second Live Heartbeat Trial",sb_desc:"No email or password needed: generate a 24h temporary ping URL, run one <code>curl</code> or click Simulate, and watch it turn green in 2 seconds.",sb_btn:"Generate Instant Ping URL",sb_copy:"Copy curl Command",sb_sim:"⚡ Send first heartbeat in one click (no terminal)",sb_save:"Register free & save 3 monitor slots (Feishu/WeCom/DingTalk) →",sb_up_h:"🎉 First heartbeat received — your temporary ping URL is green (valid 24h)",sb_up_p:"This is only a temporary demo URL. Register a free workspace to permanently keep 3 monitors with Feishu / WeCom / DingTalk alerts, or grab Early Bird ¥9.9 first-year Pro (50 slots, first 20 seats).",sb_up_pro:"Pro 50 slots · Early Bird ¥9.9 first year (first 20 · auto-issued) →",offline_tools:"Offline CLI: <code>pip install cronpulse-cli</code> · Secret scan: <code>pip install leakpulse</code> · Port audit: <code>pip install portpulse-cli</code>",chan_feishu:"Feishu",chan_wecom:"WeCom",chan_dingtalk:"DingTalk",lic_ok_h:"Pro activated",lic_exp_lbl:"Valid until (UTC)",lic_next_h:"Next steps",lic_next_s1:"Add an alert channel (Feishu / WeCom / DingTalk) so alerts reach your team.",lic_next_s2:"Create a heartbeat monitor, then append the generated <code>curl</code> command after the job succeeds.",lic_docs:"Pro setup &amp; FAQ",nav_wh:"Webhook Tester (Feishu/DingTalk/WeCom)",tab_webhook:"Webhook Debugger",wh_title:"Online Feishu / DingTalk / WeCom Webhook Tester & HMAC-SHA256 Signature Checker",wh_desc:"No login required. Only official HTTPS 443 webhook hosts are allowed. dry-run computes signatures in memory with no outbound request; live send times out after 5s. Inputs are never written to the database or logs.",wh_kind:"Platform",wh_url_hint:"Official hosts: open.feishu.cn / open.larksuite.com · oapi.dingtalk.com · qyapi.weixin.qq.com. Leave the URL empty and click Zero-config Dry-Run to preview the full payload, HMAC-SHA256 signature and error-code guide; a URL is only required for live send.",wh_rehearse:"⚡ Zero-config Dry-Run signature rehearsal (no URL needed)",wh_secret:"Signing secret (optional for Feishu / DingTalk)",wh_text:"Test message",wh_dry:"Dry-run sign & preview (no network)",wh_send:"Send real test message",wh_copy:"Copy curl",wh_cta_h:"Channel verified → connect this alert channel to PulseWatch heartbeat monitoring (3 free / 50 Pro slots · Early Bird ¥9.9 first year)",wh_cta_p:"Get alerted once when a job misses period + grace, and once on recovery; or start with the free 3-monitor workspace.",wh_cta_btn:"Use this channel → create free heartbeat",wh_cta_pro:"Pro 50 slots · Early Bird ¥9.9 first year (first 20; reg. ¥9.9/mo / ¥49/yr) · auto-issued on Afdian",wh_cta_sandbox:"Try the 10-second no-signup heartbeat sandbox",wh_preset_lbl:"One-click demos (Feishu 19021 / DingTalk 310000 / WeCom 40008) — no real webhook needed; runs local dry-run:",wh_preset_feishu:"Demo · Feishu 19021",wh_preset_dingtalk:"Demo · DingTalk 310000",wh_preset_wecom:"Demo · WeCom 40008",wh_hint:"Common errors: 19021/310000 signature or clock mismatch, 19024/keyword not matched, 19022 IP allowlist, 40008/93000/300001 invalid payload or token, HTTP 404 bot removed."}}}};
const ORIG={{}};document.querySelectorAll("[data-i18n]").forEach(e=>ORIG[e.dataset.i18n]=e.innerHTML);
let lastDash=null,lastNewKey=null,lastLicExpires=null;
function tr(zh,en){{return lang==="en"?en:zh;}}
function fmtDate(ts){{if(!ts)return "-";const d=new Date(Number(ts)*1000);return isNaN(d.getTime())?"-":d.toISOString().slice(0,10);}}
function renderLicSuccess(){{const el=document.getElementById("licExp");if(el)el.textContent=fmtDate(lastLicExpires);}}
function renderNewKeyBanner(k){{const b=document.getElementById("newKeyBanner");if(!b)return;if(!k){{b.style.display="none";b.innerHTML="";return;}}b.style.display="block";b.innerHTML=esc(tr("请妥善保存工作区密钥（仅显示一次）：","Save your workspace key (shown once): "))+"<code>"+esc(k)+"</code>";}}
function setLang(l){{lang=l==="en"?"en":"zh";document.documentElement.lang=lang==="en"?"en":"zh-CN";document.getElementById("langBtn").textContent=lang==="en"?"中文":"English";document.querySelectorAll("[data-i18n]").forEach(e=>{{const k=e.dataset.i18n;e.innerHTML=lang==="en"&&I18N.en[k]?I18N.en[k]:ORIG[k];}});if(lastDash)renderDashboard(lastDash);if(lastNewKey)renderNewKeyBanner(lastNewKey);if(lastLicExpires!==null)renderLicSuccess();if(sbState)renderSandbox();}}document.getElementById("langBtn").onclick=()=>{{const next=lang==="zh"?"en":"zh";try{{localStorage.setItem("pw_lang",next);}}catch(_e){{}}setLang(next);}};(function(){{const q=new URLSearchParams(location.search).get("lang");let saved=null;try{{saved=localStorage.getItem("pw_lang");}}catch(_e){{}}const autoEn=!(navigator.language||"").toLowerCase().startsWith("zh");const init=q||saved||(autoEn?"en":"zh");if(init==="en")setLang("en");}})();
document.querySelectorAll(".tab").forEach(b=>{{b.onclick=()=>{{document.querySelectorAll(".tab").forEach(x=>x.classList.remove("active"));document.querySelectorAll(".panel").forEach(x=>x.classList.remove("active"));b.classList.add("active");document.getElementById("tab-"+b.dataset.tab).classList.add("active");if(b.dataset.tab==="console")loadDashboard();}};}});
async function api(p,o={{}}){{const r=await fetch(p,Object.assign({{headers:{{"Content-Type":"application/json"}}}},o));return{{status:r.status,data:await r.json().catch(()=>({{ok:false,error:"Invalid JSON"}}))}};}}
function presetCron(k,e,t){{document.getElementById("chkKind").value=k;document.getElementById("chkExpr").value=e;document.getElementById("chkTz").value=t;runCronCheck();}}
async function runCronCheck(){{const box=document.getElementById("chkResult");const cta=document.getElementById("chkCta");if(cta)cta.style.display="none";box.style.display="block";box.textContent="Checking...";const{{data}}=await api("/api/cron-check",{{method:"POST",body:JSON.stringify({{kind:document.getElementById("chkKind").value,expr:document.getElementById("chkExpr").value,tz:document.getElementById("chkTz").value,count:5}})}});if(!data.ok){{box.textContent="ERROR ("+(data.error_kind||"invalid")+"): "+data.error;return;}}let out="OK: "+data.explanation+"\\nTimezone: "+data.timezone+"\\n";out+=!data.fires?("NEVER FIRES: "+data.check_note+"\\n"):("\\nNext "+data.runs.length+" runs:\\n"+data.runs.map((r,i)=>"  "+(i+1)+". "+r).join("\\n")+"\\n");if(data.dst_warnings&&data.dst_warnings.length)out+="\\nDST notes:\\n"+data.dst_warnings.map(w=>"  - "+w).join("\\n");box.textContent=out;if(cta)cta.style.display="block";}}
document.getElementById("chkRunBtn").onclick=runCronCheck;
document.getElementById("ctaMonBtn").onclick=()=>{{document.querySelector('.tab[data-tab="console"]').click();const n=document.getElementById("monName");if(n){{if(!n.value)n.value="heartbeat: "+document.getElementById("chkExpr").value;n.focus();}}}};
function esc(s){{return String(s||"").replace(/[&<>"]/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[c]);}}
function showMsg(i,ok,t){{document.getElementById(i).innerHTML=t?`<div class="${{ok?"ok-box":"err-box"}}">${{esc(t)}}</div>`:"";}}
function copyText(t,b){{navigator.clipboard.writeText(t).then(()=>{{b.textContent=tr("已复制","Copied");setTimeout(()=>b.textContent=tr("复制","Copy"),1200);}});}}
function renderDashboard(data){{
lastDash=data;
document.getElementById("dashEmail").textContent=data.email;
document.getElementById("dashPlan").textContent=data.plan.toUpperCase();
let q=tr("监控位：","Monitors: ")+data.used+" / "+data.limit;
if(data.plan==="pro"&&data.expires_ts)q+=" · "+tr("有效期至（UTC） ","valid until (UTC) ")+fmtDate(data.expires_ts);
document.getElementById("dashQuota").textContent=q;
const ub=document.getElementById("quotaUpgrade");if(ub)ub.style.display=(data.plan==="free"&&data.used>=data.limit)?"block":"none";
document.getElementById("monList").innerHTML=!data.monitors.length?`<p class="muted">${{esc(tr("暂无监控任务","No monitors yet"))}}</p>`:data.monitors.map(m=>`<div class="mon-item"><div class="mon-head"><div><strong>${{esc(m.name)}}</strong> <span class="pill pill-${{esc(m.state)}}">${{esc(m.state.toUpperCase())}}</span> <span class="muted">${{m.period_seconds}}s + ${{m.grace_seconds}}s</span></div><div class="nav"><img src="${{esc(m.badge_url)}}" alt="badge" style="height:20px;"><button class="btn" onclick="pingNow('${{esc(m.token)}}')">Ping</button><button class="btn" onclick="togglePause(${{m.id}},${{m.paused?"false":"true"}})">${{m.paused?esc(tr("恢复","Resume")):esc(tr("暂停","Pause"))}}</button><button class="btn btn-danger" onclick="delMon(${{m.id}})">${{esc(tr("删除","Delete"))}}</button></div></div><div class="codebox"><code>${{esc(m.curl_cmd)}}</code><button class="btn" onclick="copyText(this.previousElementSibling.textContent,this)">${{esc(tr("复制","Copy"))}}</button></div></div>`).join("");
document.getElementById("chanList").innerHTML=!data.channels.length?`<p class="muted">${{esc(tr("未配置 Webhook","No alert channels configured"))}}</p>`:data.channels.map(c=>`<div class="mon-head" style="padding:6px 0;border-bottom:1px solid var(--border);"><span><strong>${{esc(c.kind)}}</strong> · <code>${{esc(c.target_masked)}}</code></span><button class="btn btn-danger" onclick="delChan(${{c.id}})">${{esc(tr("移除","Remove"))}}</button></div>`).join("");
document.getElementById("alertList").innerHTML=!data.alerts.length?`<span class="muted">${{esc(tr("暂无告警记录","No alerts yet"))}}</span>`:data.alerts.slice(0,8).map(a=>`<div style="font-size:12px;padding:4px 0;border-bottom:1px solid var(--border);">${{esc(a.kind.toUpperCase())}} · ${{esc(a.monitor_name)}} · ${{esc(a.channel)}} · ${{a.ok?"OK":esc(a.error||"ERR")}}</div>`).join("");
}}
async function loadDashboard(){{const{{status,data}}=await api("/api/dashboard");if(status===401||!data.ok){{lastDash=null;document.getElementById("authCard").style.display="block";document.getElementById("dashWrap").style.display="none";return;}}document.getElementById("authCard").style.display="none";document.getElementById("dashWrap").style.display="block";renderDashboard(data);}}
document.getElementById("regBtn").onclick=async()=>{{const{{data}}=await api("/api/workspaces",{{method:"POST",body:JSON.stringify({{email:document.getElementById("regEmail").value.trim()}})}});if(!data.ok)return showMsg("authMsg",false,data.error);lastNewKey=data.workspace_key;renderNewKeyBanner(data.workspace_key);loadDashboard();}};
document.getElementById("loginBtn").onclick=async()=>{{const{{data}}=await api("/api/login",{{method:"POST",body:JSON.stringify({{workspace_key:document.getElementById("loginKey").value.trim()}})}});if(!data.ok)return showMsg("authMsg",false,data.error);showMsg("authMsg",true,"");loadDashboard();}};
document.getElementById("logoutBtn").onclick=async()=>{{await api("/api/logout",{{method:"POST"}});lastNewKey=null;renderNewKeyBanner(null);loadDashboard();}};
document.getElementById("refreshBtn").onclick=loadDashboard;
document.getElementById("createMonBtn").onclick=async()=>{{const{{data}}=await api("/api/monitors",{{method:"POST",body:JSON.stringify({{name:document.getElementById("monName").value.trim(),period_seconds:Number(document.getElementById("monPeriod").value),grace_seconds:Number(document.getElementById("monGrace").value)}})}});if(!data.ok){{const ub=document.getElementById("quotaUpgrade");if(ub&&data.code==="quota_exceeded")ub.style.display="block";return showMsg("monMsg",false,data.error+(data.code==="quota_exceeded"?tr(" · 升级 Pro："," · Upgrade to Pro: ")+"https://afdian.com/a/stackpulse-lab":""));}}document.getElementById("monName").value="";showMsg("monMsg",true,tr("已创建","Created"));loadDashboard();}};
async function pingNow(t){{await fetch("/ping/"+encodeURIComponent(t),{{method:"POST"}});loadDashboard();}}
async function togglePause(i,p){{await api(`/api/monitors/${{i}}/pause`,{{method:"POST",body:JSON.stringify({{paused:p}})}});loadDashboard();}}
async function delMon(i){{await api(`/api/monitors/${{i}}`,{{method:"DELETE"}});loadDashboard();}}
document.getElementById("addChanBtn").onclick=async()=>{{const{{data}}=await api("/api/channels",{{method:"POST",body:JSON.stringify({{kind:document.getElementById("chanKind").value,target_url:document.getElementById("chanUrl").value.trim(),secret:document.getElementById("chanSecret").value.trim()}})}});if(!data.ok)return showMsg("chanMsg",false,data.error);document.getElementById("chanUrl").value="";document.getElementById("chanSecret").value="";showMsg("chanMsg",true,tr("已保存","Saved"));loadDashboard();}};
async function delChan(i){{await api(`/api/channels/${{i}}`,{{method:"DELETE"}});loadDashboard();}}
document.getElementById("licBtn").onclick=async()=>{{const keyEl=document.getElementById("licKey");const panel=document.getElementById("licSuccess");showMsg("licMsg",true,"");if(panel)panel.style.display="none";lastLicExpires=null;const{{data}}=await api("/api/license",{{method:"POST",body:JSON.stringify({{key:keyEl.value.trim()}})}});if(!data.ok){{showMsg("licMsg",false,data.error);return;}}keyEl.value="";lastLicExpires=data.expires_ts||null;renderLicSuccess();if(panel)panel.style.display="block";await loadDashboard();}};
var sbState=null,sbTimer=null,sbPolls=0;
function renderSandbox(){{
  const box=document.getElementById("sbActive");if(!box||!sbState)return;
  box.style.display="block";
  document.getElementById("sbCmd").textContent=sbState.curl_cmd||"";
  const b=document.getElementById("sbBadge");
  const st=document.getElementById("sbStatusTxt");
  const up=document.getElementById("sbUpBox");
  const sim=document.getElementById("sbSimBtn");
  if(sbState.status==="up"){{
    b.style.background="#16a34a";b.textContent=tr("在线 · 已收到心跳","UP · PING RECEIVED");
    const ts=sbState.last_ping_ts?new Date(sbState.last_ping_ts*1000).toISOString().replace("T"," ").slice(0,19)+" UTC":"";
    st.textContent=tr(`已收到第 ${{sbState.ping_count}} 次实时心跳（${{ts}}）— 该临时地址 24 小时后过期`,`Received ping #${{sbState.ping_count}} (${{ts}}) — temporary URL expires in 24h`);
    if(up)up.style.display="block";
    if(sim)sim.textContent=tr("✅ 已收到心跳 · 再模拟一次","✅ Heartbeat received · Simulate again");
  }}else{{
    b.style.background="#f59e0b";b.textContent=tr("等待首次心跳","WAITING FOR PING");
    st.textContent=tr("点下方蓝色按钮「浏览器一键模拟发送首条心跳」立即亮绿灯，或复制 curl 到终端运行","Click the blue Send first heartbeat button below to turn it green, or copy the curl command into your terminal");
    if(up)up.style.display="none";
    if(sim)sim.textContent=tr("⚡ 浏览器一键模拟发送首条心跳（无需终端）","⚡ Send first heartbeat in one click (no terminal)");
  }}
}}
async function pollSandbox(){{
  if(!sbState||!sbState.token)return;
  if(++sbPolls>90){{clearInterval(sbTimer);sbTimer=null;return;}}
  const{{status,data}}=await api("/api/sandbox/"+encodeURIComponent(sbState.token));
  if(status===200&&data.ok){{sbState=data;renderSandbox();if(data.status==="up"){{clearInterval(sbTimer);sbTimer=null;}}}}
  else if(status===404){{clearInterval(sbTimer);sbTimer=null;}}
}}
const _sbCreate=document.getElementById("sbCreateBtn");
if(_sbCreate)_sbCreate.onclick=async()=>{{
  _sbCreate.disabled=true;
  try{{
    const{{status,data}}=await api("/api/sandbox",{{method:"POST",body:"{{}}"}});
    if(status!==201||!data.ok){{alert(data.error||"Failed");return;}}
    sbState=data;sbPolls=0;renderSandbox();
    if(sbTimer)clearInterval(sbTimer);
    sbTimer=setInterval(pollSandbox,2000);
    pollSandbox();
  }}finally{{_sbCreate.disabled=false;}}
}};
const _sbCopy=document.getElementById("sbCopyBtn");
if(_sbCopy)_sbCopy.onclick=()=>{{if(sbState&&sbState.curl_cmd)copyText(sbState.curl_cmd,_sbCopy);}};
const _sbSim=document.getElementById("sbSimBtn");
if(_sbSim)_sbSim.onclick=async()=>{{
  if(!sbState||!sbState.token)return;
  _sbSim.disabled=true;
  try{{
    const r=await fetch("/ping/"+encodeURIComponent(sbState.token),{{method:"POST"}});
    if(!r.ok){{const st=document.getElementById("sbStatusTxt");if(st)st.textContent=tr("模拟发送失败，请再点一次或复制 curl 到终端运行","Simulation failed — retry or copy the curl command into your terminal");return;}}
    await pollSandbox();
  }}catch(_e){{
    const st=document.getElementById("sbStatusTxt");if(st)st.textContent=tr("网络异常，请再点一次重试","Network error — please retry");return;
  }}finally{{_sbSim.disabled=false;}}
}};
const _sbSave=document.getElementById("sbSaveBtn");
if(_sbSave)_sbSave.onclick=()=>{{document.querySelector('.tab[data-tab="console"]').click();const e=document.getElementById("regEmail");if(e)e.focus();}};
var whLast=null,whLastUrl="";
const WH_PRESETS={{
  feishu:{{kind:"feishu",url:"https://open.feishu.cn/open-apis/bot/v2/hook/demo-feishu-19021",secret:"SECdemo-feishu-19021",text:"[PulseWatch] nightly-backup ok (demo)"}},
  dingtalk:{{kind:"dingtalk",url:"https://oapi.dingtalk.com/robot/send?access_token=demo-dingtalk-310000",secret:"SECdemo-dingtalk-310000",text:"[PulseWatch] nightly-backup ok (demo)"}},
  wecom:{{kind:"wecom",url:"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=demo-wecom-40008",secret:"",text:"[PulseWatch] nightly-backup ok (demo)"}}
}};
const WH_ERROR_GUIDE={{
  feishu:[{{code:"19021",hint:"加签不匹配或时间戳偏差（秒级，需在 1 小时内）"}},{{code:"19022",hint:"机器人开启 IP 白名单，需放行出口 IP"}},{{code:"19024",hint:"消息未命中机器人自定义关键词"}}],
  dingtalk:[{{code:"310000",hint:"加签不匹配、时间戳非毫秒或未命中自定义关键词"}},{{code:"300001/40001",hint:"access_token 无效或机器人不存在"}},{{code:"130101/410100",hint:"触发机器人频率限制（20 条/分钟）"}}],
  wecom:[{{code:"40008",hint:"消息体或消息类型不合法，确认 msgtype=text 且 text.content 非空"}},{{code:"93000/40001",hint:"Webhook key 无效或机器人已被移除"}},{{code:"45009/45033",hint:"触发频率限制（20 条/分钟）"}}]
}};
function whKind(){{var e=document.getElementById("whKind");return e&&e.value?e.value:"feishu";}}
function whVal(id){{var e=document.getElementById(id);return e&&e.value?String(e.value).trim():"";}}
function syncWhSecret(){{var k=whKind();var s=document.getElementById("whSecret");if(!s)return;if(k==="wecom"){{s.disabled=true;s.placeholder=tr("企业微信无需加签","WeCom does not use signing");}}else{{s.disabled=false;s.placeholder=k==="feishu"?"Feishu signing key":"SEC... (DingTalk)";}}}}
const WH_HOSTS={{feishu:["open.feishu.cn","open.larksuite.com"],dingtalk:["oapi.dingtalk.com"],wecom:["qyapi.weixin.qq.com"]}};
function whCheckUrl(kind,raw){{
  if(!raw)return{{ok:true,empty:true}};
  let u;try{{u=new URL(raw);}}catch(_e){{return{{ok:false,msg:tr("URL 格式不合法，请粘贴完整 https:// 开头的官方群机器人 Webhook 地址","Invalid URL — paste the full official https:// group-bot webhook URL")}};}}
  if(u.protocol!=="https:")return{{ok:false,msg:tr("仅支持 HTTPS 官方 Webhook 地址（防 SSRF）","Only HTTPS official webhook URLs are allowed (SSRF guard)")}};
  if((WH_HOSTS[kind]||[]).indexOf((u.hostname||"").toLowerCase())<0)return{{ok:false,msg:tr("域名不在官方白名单：飞书 open.feishu.cn / Lark open.larksuite.com · 钉钉 oapi.dingtalk.com · 企微 qyapi.weixin.qq.com","Host not in the official allowlist: Feishu open.feishu.cn / Lark open.larksuite.com · DingTalk oapi.dingtalk.com · WeCom qyapi.weixin.qq.com")}};
  if(u.port&&u.port!=="443")return{{ok:false,msg:tr("仅支持默认 HTTPS 443 端口","Only default HTTPS port 443 is allowed")}};
  if(!u.pathname||u.pathname==="/")return{{ok:false,msg:tr("URL 缺少机器人 token 路径，请复制完整 Webhook 地址","URL is missing the bot token path — copy the full webhook URL")}};
  return{{ok:true}};
}}
async function whPreset(kind){{
  const p=WH_PRESETS[kind];if(!p)return;
  const sel=document.getElementById("whKind");if(sel)sel.value=p.kind;
  const u=document.getElementById("whUrl");if(u)u.value=p.url;
  const s=document.getElementById("whSecret");if(s)s.value=p.secret;
  const t=document.getElementById("whText");if(t)t.value=p.text;
  syncWhSecret();
  await runWhTest("dry_run");
}}
async function whRehearse(){{
  const k=whKind();const p=WH_PRESETS[k];
  const t=document.getElementById("whText");if(t&&!t.value&&p)t.value=p.text;
  await runWhTest("dry_run",{{rehearsal:true}});
}}
async function runWhTest(mode,opts){{
  opts=opts||{{}};
  const box=document.getElementById("whResult"),cta=document.getElementById("whCta");
  if(cta)cta.style.display="none";
  const kind=whKind();
  const rehearsal=(mode==="dry_run"&&(opts.rehearsal===true||!whVal("whUrl")));
  const rawUrl=rehearsal?"":whVal("whUrl");
  const chk=whCheckUrl(kind,rawUrl);
  if(chk.ok&&!rawUrl&&mode==="send"){{chk.ok=false;chk.msg=tr("真实发送需要填写官方群机器人 Webhook URL（飞书 open.feishu.cn / 钉钉 oapi.dingtalk.com / 企微 qyapi.weixin.qq.com）；没有现成地址可先点「⚡ 零配置 Dry-Run 演练」。","Live send requires the official group-bot webhook URL (Feishu open.feishu.cn / DingTalk oapi.dingtalk.com / WeCom qyapi.weixin.qq.com); click Zero-config Dry-Run if you do not have one yet.");}}
  if(!chk.ok){{
    if(box){{box.style.display="block";box.textContent=tr("无法提交：","Cannot submit: ")+chk.msg+"\\n\\n"+tr("没有现成 Webhook？直接点「⚡ 零配置 Dry-Run 签名演练」或上方飞书/钉钉/企微一键示例，无需真实地址即可看到完整请求体、HMAC-SHA256 签名拆解与报错排查对照；只有「真实发送」模式才需要填写官方域名 Webhook URL。","No real webhook yet? Click Zero-config Dry-Run or one of the demo presets above to preview the full payload, HMAC-SHA256 signature breakdown and error-code guide; only Live Send requires an official webhook URL.");}}
    return;
  }}
  if(box){{box.style.display="block";box.textContent=mode==="dry_run"?tr("正在本地计算签名...","Computing signature locally..."):tr("正在发送测试消息...","Sending test message...");}}
  const payload={{kind:kind,url:rawUrl,secret:whVal("whSecret"),text:whVal("whText")||"PulseWatch webhook test",mode:mode}};
  const res=await api("/api/webhook-test",{{method:"POST",body:JSON.stringify(payload)}});
  const status=res.status,data=res.data;
  if(!data.ok){{if(box)box.textContent="ERROR ("+status+"): "+(data.error||"failed");return;}}
  whLast=data;whLastUrl=rehearsal?"":rawUrl;
  const req=data.request||{{}};
  let lines=[];
  if(mode==="dry_run"){{
    lines.push("DRY RUN OK"+(data.rehearsal?tr(" · 零配置本地演练（未发送外网）"," · zero-config local rehearsal (nothing sent)"):"")+" · "+data.channel+" · "+(req.method||"POST")+" "+(req.url_masked||data.masked_url));
    if(data.rehearsal)lines.push(tr("演练说明：已自动使用演示 Webhook 与演示加签密钥，仅在内存中计算，不会访问外网；填入真实官方 URL 后可点「真实发送测试消息」。","Rehearsal: a demo webhook URL and demo signing key were used in memory; nothing was sent. Fill a real official URL to send a live test."));
    lines.push("Headers: "+JSON.stringify(req.headers||{{}}));
    lines.push("Body: "+(req.body_json||""));
    if(req.signed_query)lines.push("Signed query: "+req.signed_query);
  }}else{{
    lines.push((data.success?"SEND OK":"SEND FAILED")+" · "+data.channel+" · HTTP "+(data.http_status==null?"-":data.http_status));
    if(data.platform_code_key!=null)lines.push("Platform "+data.platform_code_key+": "+data.platform_code+(data.platform_message?" ("+data.platform_message+")":""));
    if(data.error)lines.push("Error: "+data.error);
    lines.push("Request: "+(req.method||"POST")+" "+(req.url_masked||data.masked_url));
    if(req.signed_query)lines.push("Signed query: "+req.signed_query);
  }}
  const sb=data.sign_breakdown||{{}};
  if(sb.algorithm){{
    lines.push("");
    lines.push(tr("签名拆解：","Signature breakdown: ")+sb.algorithm+" · key="+(sb.key||"-")+" · message="+(sb.message||"-")+(sb.timestamp_unit&&sb.timestamp_unit!=="none"?" · timestamp_unit="+sb.timestamp_unit:"")+(sb.secret_source==="demo"?tr(" · 演示密钥"," · demo key"):""));
  }}
  const guide=data.error_guide||WH_ERROR_GUIDE[data.channel]||[];
  if(guide.length){{
    lines.push("");
    lines.push(tr("报错排查对照：","Error code reference:"));
    guide.forEach(g=>lines.push("  "+g.code+" · "+g.hint));
  }}
  lines.push("");lines.push(tr("常见报错排查：","Troubleshooting:"));
  (data.troubleshooting||[]).forEach(t=>lines.push("  - "+t));
  if(box)box.textContent=lines.join("\\n");
  if(cta)cta.style.display=(mode==="dry_run"||data.success)?"block":"none";
}}
function whSh(s){{const sq=String.fromCharCode(39),bs=String.fromCharCode(92);return String(s).replace(/'/g,sq+bs+sq+sq);}}
function whCurl(){{
  if(!whLast)return "";
  const req=whLast.request||{{}};
  let u=whLastUrl||req.url_masked||whLast.masked_url||"";
  if(req.signed_query)u+=(u.indexOf("?")>=0?"&":"?")+req.signed_query;
  const body=req.body_json||JSON.stringify(req.body||{{}});
  return "curl -fsS -m 10 -X POST '"+whSh(u)+"' -H 'Content-Type: application/json' -d '"+whSh(body)+"'";
}}
const _whKind=document.getElementById("whKind");
if(_whKind)_whKind.onchange=syncWhSecret;
const _whRehearse=document.getElementById("whRehearseBtn");
if(_whRehearse)_whRehearse.onclick=()=>whRehearse();
const _whDry=document.getElementById("whDryBtn");
if(_whDry)_whDry.onclick=()=>runWhTest("dry_run");
const _whSend=document.getElementById("whSendBtn");
if(_whSend)_whSend.onclick=()=>runWhTest("send");
const _whCopy=document.getElementById("whCopyBtn");
if(_whCopy)_whCopy.onclick=()=>{{const c=whCurl();if(c)copyText(c,_whCopy);}};
const _whConnect=document.getElementById("whConnectBtn");
if(_whConnect)_whConnect.onclick=()=>{{
  document.querySelector('.tab[data-tab="console"]').click();
  const k=whKind();const sel=document.getElementById("chanKind");if(sel)sel.value=k;
  const realUrl=whVal("whUrl");
  const u=document.getElementById("chanUrl");if(u)u.value=realUrl;
  const s=document.getElementById("chanSecret");if(s)s.value=(k==="wecom"?"":whVal("whSecret"));
  const dw=document.getElementById("dashWrap");
  const loggedIn=dw&&dw.style.display!=="none";
  if(!loggedIn){{
    showMsg("authMsg",true,realUrl?tr("告警通道信息已预填在本页。请先输入邮箱创建免费工作区（3 个监控位），或粘贴已有 pwk_ 密钥恢复会话，回到控制台点击「保存通道」即可。","Channel details are prefilled on this page. Create a free workspace (3 monitors) or restore with your pwk_ key, then click Save Channel in the console."):tr("已带入平台与加签密钥。请先输入邮箱创建免费工作区（3 个监控位）或恢复会话，再粘贴真实官方 Webhook URL 保存通道（演练用演示地址不会保存）。","Platform and signing secret prefilled. Create a free workspace (3 monitors) or restore your session, then paste the real official webhook URL to save the channel (demo rehearsal URLs are never saved)."));
    const em=document.getElementById("regEmail");if(em&&em.focus)em.focus();
  }}else if(!realUrl){{showMsg("chanMsg",false,tr("请先填写真实官方 Webhook URL 再保存通道（当前为本地演练，演示地址不会保存）。","Fill in the real official webhook URL before saving the channel (local rehearsal demo URLs are never saved)."));}}
  else if(u&&u.focus){{u.focus();}}
}};
{ENV_SANITIZER_SCRIPT}
</script></body></html>"""



SEO_ROUTES = {
    "/": {
        "title": "PulseWatch · 栈脉工坊 — Cron/systemd 体检与定时任务心跳监控",
        "desc": "Free online Cron & systemd OnCalendar DST trap checker + zero-dependency Dead Man's Switch heartbeat monitor (Feishu/WeCom/DingTalk alerts, SVG badges).",
        "og_title": "PulseWatch — Online Cron / systemd DST Checker & Heartbeat Monitor",
        "tab": "checker",
        "kind": "cron",
        "expr": "0 2 * * *",
        "tz": "Asia/Shanghai",
        "seo_heading_zh": "免费在线定时体检与零依赖心跳监控",
        "seo_body_zh": "支持 5 字段 Cron、systemd <code>OnCalendar</code>、夏令时（DST）漏跑/双跑检测、永不触发拦截，以及 1 条 <code>curl</code> 即可接入的定时任务心跳告警（支持飞书 / 企业微信 / 钉钉）。",
        "seo_heading_en": "Free Online Cron/systemd Checker & Zero-Dependency Heartbeat Monitor",
        "seo_body_en": "Validate 5-field Cron, systemd <code>OnCalendar</code>, DST spring-forward/fall-back traps, and monitor production jobs with one <code>curl</code> call (Feishu / WeCom / DingTalk alerts).",
    },
    "/cron-dst-checker": {
        "title": "Online Cron DST Trap Checker — Catch Skipped & Duplicate Runs | PulseWatch",
        "desc": "Free online cron expression and Daylight Saving Time (DST) checker. Detect spring-forward skipped jobs, fall-back duplicate runs, never-firing dates (Feb 30), and Quartz L/W/# syntax errors.",
        "og_title": "Online Cron DST Trap Checker — Spring-Forward & Fall-Back Audit",
        "tab": "checker",
        "kind": "cron",
        "expr": "0 2 * * *",
        "tz": "America/New_York",
        "seo_heading_zh": "为什么定时任务会在夏令时（DST）切换夜静默漏跑或双跑？",
        "seo_body_zh": "典型线上事故：在 <code>America/New_York</code> 或 <code>Europe/Berlin</code> 时区把备份设在 <code>0 2 * * *</code>，春季拨快时钟会直接跳过整次执行，秋季拨慢时钟则可能重复跑两次。用上方免登录体检器即可提前排查，CI 中可使用 <code>pip install cronpulse-cli</code>。",
        "seo_heading_en": "Why Cron Jobs Silently Fail on DST Transitions (Spring-Forward & Fall-Back)",
        "seo_body_en": "Scheduling <code>0 2 * * *</code> in <code>America/New_York</code> or <code>Europe/Berlin</code> skips a run on Spring-Forward night and can fire twice on Fall-Back night. Audit schedules above or run <code>pip install cronpulse-cli</code> in CI.",
    },
    "/systemd-oncalendar-checker": {
        "title": "Online systemd OnCalendar Checker & Timer Preview | PulseWatch",
        "desc": "Free online systemd OnCalendar schedule parser and next-run preview tool. Validate systemd timer expressions, inspect IANA timezone schedules, and prevent production timer drift.",
        "og_title": "Online systemd OnCalendar Checker & Timer Drift Guard",
        "tab": "checker",
        "kind": "systemd",
        "expr": "*-*-* 01,06,21:00:00",
        "tz": "Asia/Shanghai",
        "seo_heading_zh": "上线前在线校验 systemd 定时器 OnCalendar 表达式",
        "seo_body_zh": "无需登录 Linux 跑 <code>systemd-analyze calendar</code>，直接在浏览器预览 <code>OnCalendar=*-*-* 01,06,21:00:00</code> 等表达式的未来触发时间；多机清单漂移检查可安装 <code>pip install cronpulse-cli</code> 运行 <code>cronpulse timer-drift</code>。",
        "seo_heading_en": "Validate systemd Timer OnCalendar Expressions Before Deploying",
        "seo_body_en": "Preview <code>OnCalendar=*-*-* 01,06,21:00:00</code> and other systemd schedules right in your browser without invoking <code>systemd-analyze calendar</code>. Run <code>cronpulse timer-drift</code> via <code>pip install cronpulse-cli</code> in CI.",
    },
    "/dead-mans-switch": {
        "title": "Free Cron Heartbeat Monitor (Dead Man's Switch) — Feishu / WeCom / DingTalk | PulseWatch",
        "desc": "Zero-dependency Dead Man's Switch heartbeat monitoring for cron jobs, database backups, and systemd timers. 3 free monitors with curl ping URLs, SVG badges, and Feishu/WeCom/DingTalk alerts.",
        "og_title": "PulseWatch Dead Man's Switch — Stop Silent Cron & Backup Failures",
        "tab": "console",
        "kind": "cron",
        "expr": "0 2 * * *",
        "tz": "Asia/Shanghai",
        "seo_heading_zh": "一行 curl 拦住定时任务与数据库备份静默失败",
        "seo_body_zh": "在任意 cron 任务或 systemd 服务末尾追加 <code>&amp;&amp; curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/&lt;token&gt;</code>。一旦任务超过「周期 + 宽限时间」未报到，PulseWatch 会向你的飞书、企业微信或钉钉群推送一次失联告警，并在恢复后通知一次，绝不刷屏。",
        "seo_heading_en": "Monitor Silent Cron & Backup Failures with One curl Call",
        "seo_body_en": "Append <code>&amp;&amp; curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/&lt;token&gt;</code> to any cron job or systemd service. If a job misses its period + grace window, PulseWatch alerts your Feishu, WeCom, or DingTalk group once and notifies again upon recovery.",
    },
    "/env-sanitizer": {
        "title": "在线 .env 密钥脱敏与 .env.example 生成器（纯浏览器零上传）| .env Sanitizer & Secret Redactor | PulseWatch",
        "desc": "免登录在线 .env 脱敏工具：纯前端本地计算、零上传、断网可用，自动识别并掩码阿里云 / 腾讯云 / DeepSeek / OpenAI / GitHub / 飞书 / 钉钉 / 企业微信 Webhook 等密钥，一键复制脱敏副本与 .env.example，并可配合 pip install leakpulse 防止密钥进入 Git。Free browser-only .env sanitizer and .env.example generator with zero upload.",
        "og_title": "在线 .env 密钥脱敏与 .env.example 生成器 — 纯浏览器零上传 | PulseWatch",
        "tab": "envsanitizer",
        "kind": "cron",
        "expr": "0 2 * * *",
        "tz": "Asia/Shanghai",
        "seo_heading_zh": "把 .env 贴给 AI 排错或提交仓库前，先做本地密钥脱敏",
        "seo_body_zh": "所有检测与脱敏都在浏览器内存完成，不向服务器发送任何文本：覆盖阿里云、腾讯云、DeepSeek、OpenAI、GitHub、飞书 / 钉钉 / 企微 Webhook、数据库连接串密码与私钥块，一键生成可安全分享的脱敏副本和可提交的 <code>.env.example</code>。仓库与 CI 防泄露请用 <code>pip install leakpulse</code>，定时任务防静默失联可接入 PulseWatch 心跳监控（免费 3 位；Pro 50 位早鸟 ¥9.9 首年，限前 20 名）。",
        "seo_heading_en": "Redact .env secrets locally before pasting to AI or committing",
        "seo_body_en": "All matching and redaction run in your browser memory — no text is ever uploaded. Covers Aliyun, Tencent Cloud, DeepSeek, OpenAI, GitHub tokens, Feishu / DingTalk / WeCom webhook URLs, database URL passwords and private keys, generating a safe-to-share redacted copy plus a committable <code>.env.example</code>. Block leaks in Git and CI with <code>pip install leakpulse</code>, and watch cron jobs with PulseWatch heartbeats (3 free / 50 Pro slots · Early Bird ¥9.9 first year, first 20 seats).",
    },
    "/webhook-tester": {
        "title": "飞书/钉钉/企业微信 Webhook 在线调试与 HMAC 加签验签 | Feishu DingTalk WeCom Webhook Tester | PulseWatch",
        "desc": "免登录在线调试飞书、钉钉、企业微信群机器人 Webhook：一键示例（19021/310000/40008）本地 dry_run 预览 HMAC-SHA256 加签与请求体，真实发送测试消息并返回原始 errcode 与中文排查建议；调试通过后一键接入 PulseWatch 定时任务心跳监控。Free Feishu/DingTalk/WeCom webhook tester & HMAC sign checker.",
        "og_title": "飞书/钉钉/企业微信 Webhook 在线调试与加签验签 — Free Feishu/DingTalk/WeCom Webhook Tester",
        "tab": "webhook",
        "kind": "feishu",
        "expr": "0 2 * * *",
        "tz": "Asia/Shanghai",
        "seo_heading_zh": "飞书 / 钉钉 / 企业微信 Webhook 在线调试与加签验签",
        "seo_body_zh": "免登录在线校验机器人 Webhook 域名与 HMAC-SHA256 加签算法，支持 dry-run 本地计算签名与真实发送测试消息，返回平台原始 errcode/code 与中文排查建议；调试通过后可一键接入 PulseWatch 定时任务心跳监控（免费 3 位；Pro 50 位早鸟 ¥9.9 首年，限前 20 名）。",
        "seo_heading_en": "Debug Feishu, DingTalk & WeCom Webhooks with HMAC-SHA256 Signing",
        "seo_body_en": "No login required: validate official webhook hosts, preview Feishu/DingTalk HMAC-SHA256 signatures offline with dry-run, or send a real test message and inspect raw errcode/code with troubleshooting tips. Then connect the channel to PulseWatch heartbeat monitoring (3 free / 50 Pro slots · Early Bird ¥9.9 first year, first 20 seats).",
    },
}


def render_page(base_url: str, version: str, route: str = "/") -> str:
    meta = SEO_ROUTES.get(route, SEO_ROUTES["/"])
    page = render_index(base_url, version)
    safe_base = html.escape(base_url.rstrip("/"))
    canonical = safe_base + ("/" if route == "/" else route)

    page = page.replace(
        "<title>PulseWatch · StackPulse Lab — Cron/systemd 体检与定时任务心跳监控</title>",
        f"<title>{html.escape(meta['title'])}</title>",
        1,
    )
    page = page.replace(
        '<meta name="description" content="Free online Cron &amp; systemd OnCalendar DST trap checker + zero-dependency Dead Man&#39;s Switch heartbeat monitor (Feishu/WeCom/DingTalk alerts, SVG badges).">',
        f'<meta name="description" content="{html.escape(meta["desc"])}">',
        1,
    )
    page = page.replace(
        f'<link rel="canonical" href="{safe_base}/">',
        f'<link rel="canonical" href="{canonical}">',
        1,
    )
    page = page.replace(
        '<meta property="og:title" content="PulseWatch — Online Cron / systemd DST Checker &amp; Heartbeat Monitor">',
        f'<meta property="og:title" content="{html.escape(meta["og_title"])}">',
        1,
    )
    page = page.replace(
        f'<meta property="og:url" content="{safe_base}/">',
        f'<meta property="og:url" content="{canonical}">',
        1,
    )

    seo_card = (
        '<div class="card" style="margin-top:8px;">'
        f'<h2 style="font-size:15px;" data-i18n="seo_h">{html.escape(meta["seo_heading_zh"])}</h2>'
        f'<p class="muted" style="margin:6px 0 10px;" data-i18n="seo_b">{meta["seo_body_zh"]}</p>'
        '<div class="muted" style="display:flex;gap:14px;flex-wrap:wrap;font-size:12px;">'
        '<a href="/" data-i18n="nav_home">首页</a>'
        '<a href="/cron-dst-checker" data-i18n="nav_dst">Cron 夏令时体检</a>'
        '<a href="/systemd-oncalendar-checker" data-i18n="nav_sd">systemd OnCalendar 体检</a>'
        '<a href="/dead-mans-switch" data-i18n="nav_dms">定时任务心跳监控</a>'
        '<a href="/webhook-tester" data-i18n="nav_wh">Webhook 调试</a>'
        '<a href="/env-sanitizer" data-i18n="nav_env">.env 脱敏</a>'
        '</div></div>\n  <footer>'
    )
    page = page.replace("  <footer>", seo_card, 1)

    import json as _json
    import re as _re

    # Route-specific structured data: canonical app URL on every page and a
    # FAQPage graph on /webhook-tester matching the visible FAQ copy.
    ld_app = {
        "@type": "SoftwareApplication",
        "name": "PulseWatch",
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Web, Linux",
        "url": canonical,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CNY"},
    }
    if route == "/webhook-tester":
        ld_obj = {
            "@context": "https://schema.org",
            "@graph": [
                ld_app,
                {
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": q_zh,
                            "acceptedAnswer": {"@type": "Answer", "text": a_zh},
                        }
                        for q_zh, a_zh, _q_en, _a_en in WEBHOOK_FAQ
                    ],
                },
            ],
        }
    else:
        ld_obj = {"@context": "https://schema.org", **ld_app}
    ld_json = _json.dumps(ld_obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = _re.sub(
        r'<script type="application/ld\+json">.*?</script>',
        lambda _m: f'<script type="application/ld+json">{ld_json}</script>',
        page,
        count=1,
        flags=_re.S,
    )

    faq_js = (
        f'I18N.en.wh_faq_h={_json.dumps("Frequently Asked Questions (FAQ)", ensure_ascii=False)};'
        'ORIG.wh_faq_h=document.querySelector("[data-i18n=wh_faq_h]").innerHTML;'
    )
    for idx, (_q_zh, _a_zh, q_en, a_en) in enumerate(WEBHOOK_FAQ, 1):
        faq_js += (
            f'I18N.en.wh_faq_q{idx}={_json.dumps(q_en, ensure_ascii=False)};'
            f'I18N.en.wh_faq_a{idx}={_json.dumps(a_en, ensure_ascii=False)};'
            f'ORIG.wh_faq_q{idx}=document.querySelector("[data-i18n=wh_faq_q{idx}]").innerHTML;'
            f'ORIG.wh_faq_a{idx}=document.querySelector("[data-i18n=wh_faq_a{idx}]").innerHTML;'
        )

    init_js = (
        f'I18N.en.seo_h={_json.dumps(meta["seo_heading_en"])};'
        f'I18N.en.seo_b={_json.dumps(meta["seo_body_en"])};'
        f'ORIG.seo_h=document.querySelector("[data-i18n=seo_h]").innerHTML;'
        f'ORIG.seo_b=document.querySelector("[data-i18n=seo_b]").innerHTML;'
        + faq_js
        + f'document.getElementById("chkKind").value={_json.dumps(meta["kind"])};'
        f'document.getElementById("chkExpr").value={_json.dumps(meta["expr"])};'
        f'document.getElementById("chkTz").value={_json.dumps(meta["tz"])};'
        # The initial setLang() call runs before this block, so the per-route
        # English copy is applied only when the user toggles the language.
        # Re-apply the current language after registering I18N/ORIG so English
        # visitors (auto-detected or ?lang=en) never see the Chinese SEO card.
        "setLang(lang);"
    )
    if meta["tab"] != "checker":
        init_js += "document.querySelector('.tab[data-tab=\"" + meta["tab"] + "\"]').click();"
    page = page.replace("</script></body>", init_js + "</script></body>", 1)
    return page
