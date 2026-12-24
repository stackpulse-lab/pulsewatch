# PulseWatch（脉冲守望）— 定时任务心跳监控

> **在线体验 / Live instance**：<https://hook.kogasa.xyz>
> **当前版本**：v0.2.2 · MIT · 零第三方依赖（Python 标准库） · [变更日志](CHANGELOG.md)

PulseWatch 给 cron、systemd timer 和 CI 任务加一条「死了会叫你」的心跳线：
任务成功后发一个 `GET /ping/<token>`，超过 `周期 + 宽限` 没有上报就判定丢失，
按 `down → recovered` 状态机各告警一次。它回答的是 **「它今天到底跑没跑」**，
与 [`cronpulse`](https://github.com/stackpulse-lab/cronpulse)（表达式/DST/timer 漂移）
和 [`leakpulse`](https://github.com/stackpulse-lab/leakpulse)（密钥泄露）互补。

在线实例同时提供**免费、免登录**的 Cron / systemd OnCalendar / DST 体检：

| 页面 | 用途 |
| --- | --- |
| <https://hook.kogasa.xyz/cron-dst-checker> | 5 字段 Cron 解析、未来触发、永不触发、DST 漏跑/双跑 |
| <https://hook.kogasa.xyz/systemd-oncalendar-checker> | `OnCalendar=` 解析、快捷写法、星期与日期语义 |
| <https://hook.kogasa.xyz/dead-mans-switch> | 心跳监控说明与免费 3 个监控位入口 |
| <https://hook.kogasa.xyz/webhook-tester> | 飞书 / 钉钉 / 企业微信 Webhook 在线调试、HMAC-SHA256 加签验签与发送测试 |
| <https://hook.kogasa.xyz/env-sanitizer> | 纯浏览器零上传 `.env` 密钥检测与一键脱敏、生成 `.env.example`（阿里云/腾讯云/DeepSeek/OpenAI/GitHub/飞书/钉钉/企微 Webhook） |

---

## 30 秒上手（托管版，无需安装）

1. 打开 <https://hook.kogasa.xyz>，在「心跳控制台」输入邮箱创建免费工作区
   （3 个监控位）。页面会显示一次 `pwk_...` 工作区密钥，**请立即保存**——
   它是恢复控制台的唯一凭据。
2. 新建监控：例如 `nightly-backup`，周期 `86400` 秒、宽限 `600` 秒。
3. 把 ping 放在任务**成功之后**（`&&` 保证失败时不 ping）：

   ```bash
   # crontab 示例：每天 03:00 备份，成功才上报心跳
   0 3 * * * /usr/local/bin/backup.sh && \
     curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/<token> >/dev/null
   ```

4. 在控制台绑定飞书 / 企业微信 / 钉钉群机器人。停机超过 `周期 + 宽限`
   会收到一条 down 告警，恢复后收到一条 recovered 告警。
5. 需要状态徽章时用 `/badge/<token>.svg`（已设置 `no-store`，不会缓存旧状态）：

   ```markdown
   ![nightly-backup](https://hook.kogasa.xyz/badge/<token>.svg)
   ```

> `<token>` 是监控位凭据，等价于密码：只放在任务配置里，不要提交到仓库、
> 贴进公开 Issue 或截图。泄露后请删除该监控位并重建。

## 为什么不是又一个「定时任务编辑器」

| 问题 | 工具 |
| --- | --- |
| 表达式写对了吗？下次什么时候跑？DST 会不会漏/双跑？ | `cronpulse` / 在线体检 |
| timer 文件被改名、时间被改动了吗？ | `cronpulse timer-drift` |
| **它今天到底跑没跑？失败了有人知道吗？** | **PulseWatch** |
| 代码里有没有密钥泄露？ | `leakpulse` |

## 功能

- **心跳监控**：免费 **3** 个、Pro **50** 个监控位，配额按 License 有效期实时判定。
- **告警去重**：`new → up → late → down → recovered`，down 与 recovered 各只发一次，
  轮询再多次也不会刷屏。
- **多通道**：飞书、企业微信、钉钉（含加签）；库内还提供邮件适配器与日志兜底。
- **在线体检**：Cron / systemd `OnCalendar` 解析、未来触发预览、永不触发检测、
  Quartz `L/W/#` 显式报错、DST gap/overlap 提示；体检成功后直接给出「加一条心跳」入口，
  并把表达式预填到监控名，避免「体检通过就以为任务真的会跑」。
- **免登录即用**：体检不需要注册；首页还提供 **免注册 24 小时临时心跳沙盒**（`POST /api/sandbox` → `curl /ping/try_...` → `GET /api/sandbox/<token>` 实时确认），建链成功后可直接点 **「⚡ 浏览器一键模拟发送首条心跳（无需终端）」** 立即触发 `POST /ping/<sandbox_token>`，1 秒内看到状态翻绿与心跳回执，并在绿灯下方紧接「免费注册保存 3 个监控位 / 早鸟 ¥9.9 首年 Pro」引导；原始 `curl` 命令保留并可一键复制。
- **Webhook 在线调试**：`/webhook-tester` 支持飞书 / Lark / 钉钉 / 企业微信群机器人，`mode=dry_run` 且不填 URL 时进入 **零配置本地 Dry-Run 签名演练**（使用演示地址与演示加签密钥在内存中计算，返回 HTTP 200 演练态，不发外网），填入真实官方 URL 后可本地验签或真实发送测试消息并展示平台原始 `errcode`/`code` 与中文排查建议；前端在提交前对真实发送强制校验官方 HTTPS 域名并给出友好中文引导与示例，避免误点吃到生硬 400。页面内置「一键填入示例（飞书 19021 / 钉钉 310000 / 企微 40008）」让无现成 Webhook 的访客 3 秒体验，调试通过后可一键带入控制台告警通道或进入免费心跳沙盒；页尾附 5 条高意图 FAQ 与对应 `FAQPage` 结构化数据，未登录访客带入通道时会提示先创建免费工作区（预填内容保留）。
- **.env 零上传脱敏**：`/env-sanitizer` 100% 在浏览器本地 JS 完成密钥检测与脱敏（不向服务端 POST 任何文本、不写日志、不落库、断网可用），内置一键示例覆盖阿里云 / 腾讯云 / DeepSeek / OpenAI / GitHub / 飞书 / 钉钉 / 企业微信 Webhook 与数据库连接串密码，输出可安全贴给 AI 的脱敏副本和可提交的 `.env.example`，并自然导流至 `pip install leakpulse` 与 PulseWatch 早鸟 Pro。
- **实时徽章**：`/badge/<token>.svg`，无需登录，可直接嵌入 README。
- **双语控制台**：中文 / English 一键切换，动态列表、空状态与操作按钮随语言重绘；
  Pro 激活成功后清空输入框、展示到期日（UTC）并给出「配告警通道 → 建心跳监控」下一步引导。
- **离线 License**：HMAC 签名，无网络校验；可托管也可自部署。
- **可审计**：SQLite 单文件、纯标准库、MIT；告警投递结果与 ping 记录都留痕。

## 数据模型

| 表 | 作用 | 关键字段 |
| --- | --- | --- |
| `users` | 账户与套餐 | `plan`（`free`/`pro`）、`license_fingerprint`、`license_expires_ts` |
| `projects` | 用户下的项目分组 | `user_id`、`name`（同用户唯一） |
| `monitors` | 心跳监控位 | `token`（唯一）、`period_seconds`、`grace_seconds`、`status`、`alert_state`、`last_ping_ts`、`down_since_ts`、`paused`、`resumed_ts` |
| `pings` | 每次上报留痕 | `ts`、`source_ip`、`user_agent`、`status_code` |
| `alerts` | 每次投递结果 | `kind`（`down`/`recovered`）、`channel`、`target_masked`、`ok`、`error` |

- 时间统一存整数 Unix 秒（UTC），超时判断不依赖进程时区或 DST。
- SQLite 使用 WAL；外键级联删除；`monitors.token` 唯一索引防止串号。
- 监控名 1–64 字符；周期与宽限以秒为单位（控制台默认 3600 / 300）。

## 心跳状态机（防重复告警）

```
        ping                         now > period            now > period + grace
 new ─────────► up ─────────► late ─────────────────► down (告警 1 次, alert_state=alerted)
                ▲                                        │
                │                  ping                  │
                └──────────── recovered（恢复通知 1 次）◄┘
```

- `alert_state=alerted` 期间无论轮询多少次都**不再重复**发送 down 告警。
- 只有「已告警」状态收到 ping 才产生 `recovered` 事件；正常 ping 不打扰用户。
- 从未上报的监控以 `created_ts` 为基准，避免「建了但没接」永远沉默。
- 暂停（`paused=1`）的监控拒绝 ping、不评估；恢复时以恢复时刻为基准重新计时
  （`resumed_ts`）并清除旧的 `alerted` 状态，因此维护窗口后再恢复不会立刻误报
  `down`，也不会为暂停前的旧告警补发恢复通知；旧 ping 与告警记录仍保留。
- 数据库升级为 schema v2：启动时对旧库做纯增量迁移（仅 `ALTER TABLE` 增加可空
  `resumed_ts` 列），不重写、不删除任何既有行。
- 边界：`now == period` 仍算准时，`now == period + grace` 仍算未丢失；
  严格大于才升级状态，便于精确测试。

## HTTP API 速查

托管实例与自部署一致。除 `/ping`、`/badge`、`/healthz` 与体检接口外，
控制台 API 需要 `Authorization: Bearer pwk_...`（或登录后的 `pw_session` Cookie）。

| 方法与路径 | 作用 | 备注 |
| --- | --- | --- |
| `GET /healthz` | 健康检查 | 返回 `{"ok":true,"version":"0.2.2"}` |
| `GET /ping/<token>` · `POST /ping/<token>` | 上报心跳 | 200 `status=up`；未知 token 404；暂停 409 |
| `GET /badge/<token>.svg` | SVG 状态徽章 | `no-store`；未知 token 显示 `UNKNOWN` |
| `POST /api/cron-check` | 在线体检 | `{"kind":"cron|systemd","expr":"...","tz":"Asia/Shanghai","count":5}` |
| `POST /api/webhook-test` | 免登录 Webhook 调试 | `{"kind":"feishu|dingtalk|wecom","url":"https://...","secret":"","text":"","mode":"dry_run|send"}`；`dry_run` 可省略 `url` 进入零配置本地演练（返回 `rehearsal:true`，自动使用演示地址与演示加签密钥）；`send` 必须填官方 HTTPS URL；无状态、不落库，返回掩码 URL、签名与排查建议 |
| `POST /api/sandbox` · `GET /api/sandbox/<token>` | 免注册临时心跳沙盒 | 24h TTL、内存态；`try_` 前缀 token 只接受 `/ping`，不建工作区 |
| `POST /api/workspaces` | 创建免费工作区 | `{"email":"..."}` → 一次性 `workspace_key` |
| `POST /api/login` · `/api/logout` | 恢复/退出控制台 | `{"workspace_key":"pwk_..."}` |
| `GET /api/dashboard` | 监控、通道、最近告警 | 需登录 |
| `POST /api/monitors` | 新建监控 | `{"name","period_seconds","grace_seconds"}`；超额 402 |
| `POST /api/monitors/<id>/pause` | 暂停/恢复 | `{"paused":true|false}` |
| `DELETE /api/monitors/<id>` | 删除监控 | 同时删除其 ping 记录 |
| `POST /api/channels` | 绑定告警通道 | 每个工作区最多 5 个；仅官方 HTTPS 域名 |
| `DELETE /api/channels/<id>` | 移除通道 | 需登录 |
| `POST /api/license` | 激活 Pro | `{"key":"pw1...."}` |

限流（按 IP）：ping 60 次/分、徽章 120 次/分、体检 30 次/分、Webhook 调试 6 次/分、
控制台 API 60 次/分、登录 20 次/分、注册 5 次/小时。请求体上限 16 KB。

## 自部署（单机 5 分钟）

要求 Python ≥ 3.9，无第三方依赖。

```bash
# 1) 取代码并准备数据目录
git clone https://github.com/stackpulse-lab/pulsewatch.git
sudo install -d -o pulsewatch -g pulsewatch /var/lib/pulsewatch

# 2) 启动（默认只监听 127.0.0.1:8787，由反向代理提供 TLS）
export PULSEWATCH_LICENSE_SECRET='<至少 16 字符的随机串>'   # 仅用于校验 Pro 激活码
python3 -m pulsewatch.web \
  --host 127.0.0.1 --port 8787 \
  --db /var/lib/pulsewatch/pulsewatch.db \
  --base-url https://pulse.example.com
```

systemd 单元示例（按需修改用户、路径与 `EnvironmentFile`；密钥文件权限应 ≤ 0640）：

```ini
[Unit]
Description=PulseWatch heartbeat monitor
After=network-online.target

[Service]
User=pulsewatch
WorkingDirectory=/opt/pulsewatch
EnvironmentFile=/etc/pulsewatch/env
ExecStart=/usr/bin/python3 -m pulsewatch.web --host 127.0.0.1 --port 8787 \
  --db /var/lib/pulsewatch/pulsewatch.db --base-url https://pulse.example.com
Restart=on-failure
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=/var/lib/pulsewatch

[Install]
WantedBy=multi-user.target
```

Caddy 反代示例：

```caddyfile
pulse.example.com {
    reverse_proxy 127.0.0.1:8787
}
```

运维要点：

- **备份**：SQLite 在线备份比直接 `cp` 安全，且应校验完整性。

  ```bash
  sqlite3 /var/lib/pulsewatch/pulsewatch.db \
    ".backup '/var/lib/pulsewatch/backups/pulsewatch-$(date +%F).db'" \
    "PRAGMA integrity_check;"
  ```

  托管实例每日 03:30 CST 自动备份并保留 14 天快照。
- **升级**：先备份，再替换代码并重启；数据库 schema 带 `schema_meta` 版本记录。
- **密钥**：`PULSEWATCH_LICENSE_SECRET` 只放环境文件，不写入仓库、数据库或日志；
  未配置时 License 校验 fail-closed，账户按 free 处理。

## Pro 与离线 License

- 免费 **3** 个监控位；Pro **50** 个（9.9 CNY/月 · 49 CNY/年，试运营）。
  **限时早鸟**：前 20 名在 <https://afdian.com/a/stackpulse-lab> 选择 ¥9.90 月付档
  （PulseWatch Pro 月付 / 早鸟破冰位）并填写常用邮箱，后端自动升级为 365 天 Pro 并邮件发码；
  满 20 名后恢复原价（月付 30 天 / 年付 365 天 ¥49）。
  购买入口：<https://afdian.com/a/stackpulse-lab> 或
  [GitHub Issue 预约](https://github.com/stackpulse-lab/stackpulse-lab/issues)。
- 激活码格式：`pw1.<base64url(payload)>.<base64url(HMAC-SHA256)>`，
  载荷含 `email/plan/iat/exp`，**绑定申请时填写的邮箱**。
- 数据库只存激活码的 SHA-256 前 32 位指纹，便于审计但不泄露凭据。
- 到期后自动降级为 free：已有监控**不删除、继续检测**，但不能新建第 4 个。

运维侧签发（需要签名密钥）：

```bash
export PULSEWATCH_LICENSE_SECRET='<至少 16 字符的随机串>'
python3 -m pulsewatch.license issue --email owner@example.com --days 365
python3 -m pulsewatch.license check 'pw1....'
```

## 常见问题与故障排查（FAQ）

**1. 任务明明成功了，为什么还是 down？**
ping 必须放在任务**结束时**。如果 ping 在开头，而任务运行时间超过 `周期`
（例如周期 300 秒、任务跑 8 分钟），第二次心跳就会迟到。调整方式：
`period_seconds` 应大于「调度间隔 + 最长运行时间」，`grace_seconds` 留出重试余量。

**2. 到点没有收到告警？**
先确认已绑定通道（控制台 → 告警通道），并检查「最近告警」里是否有
`ok=false` 的投递失败记录。Webhook 只接受官方域名：
`open.feishu.cn` / `open.larksuite.com`、`qyapi.weixin.qq.com`、
`oapi.dingtalk.com`（必须是 HTTPS 443）。业务错误码非 0 会判为失败。

**3. 刚建的监控还没接入就告警了？**
这是预期行为：从未 ping 过的监控以创建时间为基准，超过 `周期 + 宽限`
会 down，用来暴露「建了但忘了接」。接上第一次 ping 即恢复并发送 recovered。

**4. DST 切换会不会导致误报？**
心跳按秒计算，不依赖墙钟，因此 DST 不会造成 down/recovered 误报。
DST 影响的是「任务该在几点跑」，请用在线 Cron/systemd 体检或 `cronpulse` 检查。

**5. 徽章显示 UNKNOWN 或一直不更新？**
`UNKNOWN` 表示 token 不存在或拼错（接口仍返回 SVG，HTTP 404）。
徽章响应带 `Cache-Control: no-store`，若仍看到旧图，多半是浏览器或图床缓存，
可加查询串 `?v=<日期>` 强制刷新。

**6. 换机器/重装后怎么恢复？**
用创建时保存的 `pwk_...` 工作区密钥登录；激活码与邮箱绑定，可在新实例重新激活。
数据库请从备份恢复；不要只备份 `-wal` 文件。

**7. Pro 到期后监控会消失吗？**
不会。降级为 free 后已有监控继续检测与告警，只是配额变为 3，
在超出配额期间不能新建监控。

**8. 接口返回 401 / 402 / 409 / 429 分别是什么意思？**
401 = 未登录或密钥无效；402 = 监控位配额已满（升级 Pro）；
409 = 监控处于暂停状态，ping 被拒绝；429 = 触发限流，稍后重试。

**9. 会保存任务的输出或日志吗？**
不会。只保存 ping 的时间、来源 IP（用于审计）与 User-Agent，
不接收也不存储任务 stdout/stderr。

**10. 暂停监控做维护，恢复后会立刻误报「心跳丢失」吗？**
不会。暂停期间不评估、ping 返回 409；恢复时以恢复时刻为基准重新开始一个完整的
`周期 + 宽限` 窗口，并清除暂停前残留的 `alerted` 状态，因此不会在恢复瞬间误报
`down`，也不会为暂停前的旧告警补发 `recovered`。若恢复后任务仍未上报心跳，
超过新的窗口后才会正常触发一次 `down` 告警。

## 安全边界

- 默认只绑定 `127.0.0.1:8787`，由 Caddy/Cloudflare 提供 TLS；不要直接暴露明文端口。
- 会话 Cookie 为 `HttpOnly`、`SameSite=Lax`，HTTPS 下自动加 `Secure`。
- 响应带 `X-Content-Type-Options`、`X-Frame-Options: DENY`、CSP 等安全头。
- Webhook 目标做官方域名白名单校验；库内只保存掩码后的目标
  （`scheme://host/***`），异常只记录类型名，不回显 URL 或响应体。
- `/api/webhook-test` 为无状态接口：URL、加签密钥与测试消息只在内存中计算，
  不写入 SQLite/文件/应用日志，超时 5 秒，返回体与日志仅出现掩码链接。
- 仓库不包含任何密钥；`*.db`、`.env` 已在 `.gitignore` 中排除。

## 开发与测试

```bash
python3 run_tests.py     # 纯标准库 unittest，当前 136 个测试
```

覆盖：License 签发/篡改/过期/缺密钥、免费 3 与 Pro 50 配额、项目归属、
级联删除、状态机边界（准点/迟到/丢失/恢复）、暂停、防重复告警、
三类 Webhook 载荷与飞书/钉钉 HMAC-SHA256 加签、URL/邮箱脱敏、投递失败落库、
HTTP 端到端（ping/徽章/控制台/安全头与限流）、Webhook 调试器（SSRF 白名单、
6 次/分限流、dry-run 不落盘与 send 原始错误码）、`.env` 零上传脱敏器（`node --check`、
无网络调用守卫、8 类密钥识别与 `.env.example` 占位符、脱敏结果不回显原文）、SEO 路由、
暂停恢复重新计时与 schema v2 增量迁移、早鸟定价与转化口径一致性、打包元数据。

## 路线图

1. ✅ 核心引擎 + SQLite + 单测
2. ✅ `http.server` Web UI：`/ping/<token>`、双语控制台、免费体检器、Pro 激活
3. ✅ 上线加固：XSS/CSRF/限流、`/healthz`、systemd 与每日备份、SEO 落地页（v0.2.2）
4. ⬜ 多用户团队协作与只读分享链接（待真实需求）
5. ⬜ 告警通道测试按钮与失败自动重试（待真实需求）

## English quick start

PulseWatch is a zero-dependency dead man's switch for cron, systemd timers and CI
jobs. Create a free workspace (3 monitors) at <https://hook.kogasa.xyz>, then
report success at the **end** of each job:

```bash
0 3 * * * /usr/local/bin/backup.sh && \
  curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/<token> >/dev/null
```

One down alert and one recovery alert per incident; Feishu / WeCom / DingTalk
webhooks; live SVG badges at `/badge/<token>.svg`. Pro (50 monitors) is an
offline HMAC license bound to the buyer's email. Self-host with
`python3 -m pulsewatch.web --host 127.0.0.1 --port 8787 --db /var/lib/pulsewatch/pulsewatch.db --base-url https://pulse.example.com`.
Free online Cron / systemd / DST checker: <https://hook.kogasa.xyz/cron-dst-checker>.
Free Feishu / DingTalk / WeCom webhook tester & HMAC sign checker:
<https://hook.kogasa.xyz/webhook-tester>.
Browser-only `.env` secret sanitizer (zero upload, generates `.env.example`):
<https://hook.kogasa.xyz/env-sanitizer>.

License: MIT · StackPulse Lab / 栈脉工坊
