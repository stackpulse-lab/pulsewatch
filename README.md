# PulseWatch（脉冲守望）— 定时任务心跳监控

> **Live instance / 在线体验**：<https://hook.kogasa.xyz>（免费在线 Cron/systemd + DST 体检 & 定时任务心跳监控）

> 给 cron / systemd timer / CI 任务加一条「死了会叫你」的心跳线。
> 零第三方依赖：Python 标准库 `sqlite3` + `hmac`，可离线自托管。

当前里程碑：**第 1 步 —— 核心引擎 + SQLite 数据层 + 单元测试**。
HTTP 服务、双语 Web 控制台与免费体检器在第 2 步落地；本步骤不监听任何端口。

## 为什么不是又一个「定时任务编辑器」

`cronpulse` 解决「表达式写对了吗、timer 漂移了吗」，PulseWatch 解决
「它今天到底跑没跑」。任务侧只需在成功后发一个 GET 请求：

```bash
curl -fsS -m 5 https://pulse.example.com/ping/<token> >/dev/null
```

超过 `周期 + 宽限` 没有请求即判定丢失，按 `down → recovered` 状态机只告警
一次，恢复后再补一条恢复通知。

## 数据模型

| 表 | 作用 | 关键字段 |
| --- | --- | --- |
| `users` | 账户与套餐 | `plan` (`free`/`pro`)、`license_fingerprint`、`license_expires_ts` |
| `projects` | 用户下的项目分组 | `user_id`、`name`（同用户唯一） |
| `monitors` | 心跳监控位 | `token`（唯一）、`period_seconds`、`grace_seconds`、`status`、`alert_state`、`last_ping_ts`、`down_since_ts`、`paused` |
| `pings` | 每次上报留痕 | `ts`、`source_ip`、`user_agent`、`status_code` |
| `alerts` | 每次投递结果 | `kind` (`down`/`recovered`)、`channel`、`target_masked`、`ok`、`error` |

- 监控位配额：免费 **3** 个，Pro **50** 个（由 License 有效期实时决定，不信任库中静态标记）。
- 时间统一存整数 Unix 秒（UTC），超时判断不依赖进程时区。
- 外键级联删除；`monitors.token` 唯一索引防止串号。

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
- 暂停（`paused=1`）的监控不上报、不评估；恢复后重新计时。

边界：`now == period` 仍算准时，`now == period + grace` 仍算未丢失；
严格大于才升级状态，便于精确测试。

## 离线 License（HMAC，无网络）

```
pw1.<base64url(payload)>.<base64url(HMAC-SHA256(secret, payload_b64))>
payload = {"v":1,"email":"...","plan":"pro","iat":...,"exp":...}
```

- 密钥只从环境变量 `PULSEWATCH_LICENSE_SECRET`（≥16 字符）读取，**不写入仓库、数据库或日志**。
- 未配置密钥时校验 fail-closed（返回 `license_secret_unconfigured`），账户按 free 处理。
- 有效期、套餐、签发邮箱都在签名载荷内；账户邮箱不匹配则拒绝激活。
- 数据库只存 License 的 SHA-256 前 32 位指纹，便于审计但不泄露密钥。

签发（仅运维侧，需 secret）：

```bash
export PULSEWATCH_LICENSE_SECRET='<至少 16 字符的随机串>'
python3 -m pulsewatch.license issue --email owner@example.com --days 365
python3 -m pulsewatch.license check 'pw1....'
```

## 告警适配器

| 通道 | 类 | 行为 |
| --- | --- | --- |
| 飞书群机器人 | `FeishuNotifier` | `{"msg_type":"text","content":{"text":...}}` |
| 企业微信群机器人 | `WeComNotifier` | `{"msgtype":"text","text":{"content":...}}` |
| 钉钉群机器人 | `DingTalkNotifier` | 支持 `secret` 加签（timestamp + HMAC-SHA256） |
| 邮件 | `EmailNotifier` | 复用宿主已有的发信函数，不内置 SMTP/凭据 |
| 日志兜底 | `LogNotifier` | 未配置任何通道时仍留痕 |

- 投递失败不抛异常：结果（`ok`/`error`）写入 `alerts` 表，便于控制台显示「告警未送达」。
- Webhook URL 含凭据，`target_masked` 只保留 `scheme://host/***`；异常只记录类型名，
  不回显响应体或 URL，避免二次泄露。
- 业务错误（`errcode`/`code`/`StatusCode` 非 0）判为失败并截断错误信息。

## 用法（第 1 步可运行的部分）

```python
from pulsewatch.db import Store
from pulsewatch.engine import HeartbeatEngine
from pulsewatch import notifiers

store = Store("data/pulsewatch.db")
user = store.create_user("owner@example.com")
engine = HeartbeatEngine(store, base_url="https://pulse.example.com")

m = engine.create_monitor(user["id"], "nightly-backup", period_seconds=86400, grace_seconds=600)

# 任务成功后调用（第 2 步由 HTTP 层转调）
engine.ping(m["token"], source_ip="10.0.0.5", user_agent="curl/8")

# 由常驻调度器每分钟调用一次
for event in engine.check():
    notifiers.dispatch(store, event, [notifiers.LogNotifier()])
```

## 测试

```bash
cd /opt/auto_biz/repos/pulsewatch
python3 run_tests.py          # 纯标准库 unittest
```

覆盖：License 签发/篡改/过期/缺密钥、免费 3 与 Pro 50 配额、项目归属、
alerts/pings 级联删除、状态机边界（准点/迟到/丢失/恢复）、暂停、防重复告警、
三类 Webhook 载荷与钉钉加签、URL/邮箱脱敏、投递失败落库。

## 安全边界

- 本步骤不发网络请求（测试用注入的假 opener），不监听端口，不读写 `.env`。
- 数据库文件、`.env`、`*.db` 已在 `.gitignore` 中排除。
- License secret 与客户 Webhook 凭据只存在于运行时环境与调用方配置。

## 路线图

1. ✅ 核心引擎 + SQLite + 单测（本步骤）
2. ⬜ `http.server` Web UI：`/ping/<token>`、控制台、双语免费体检器、Pro 激活入口
3. ⬜ 端到端冒烟、XSS/CSRF/限流、`/healthz`、systemd 与备份脚本

License: MIT · StackPulse Lab / 栈脉工坊
