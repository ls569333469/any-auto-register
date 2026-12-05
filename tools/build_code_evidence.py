"""把「限流/冷却」的源码证据逐条抽取并落成文档（每条都带文件:行号与原句）。"""
from pathlib import Path

SOURCES = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re/out/sources")
OUT = Path(r"D:/Axiangmu/Snow Auto Register/docs/43-MUSE-RATE-LIMIT-CODE-EVIDENCE.md")

# (文件相对路径, 行号, 用途/结论)
CITATIONS = [
    ("com/facebook/aura/auth/login/hatchauth/HatchAuthErrorKt.java", 9,
     "HTTP 429 常量：服务端『太快了』的唯一通道"),
    ("com/facebook/aura/auth/login/hatchauth/HatchAuthErrorKt.java", 23,
     "429 → 被映射为 HatchAuthError.RateLimited"),
    ("com/facebook/aura/auth/login/nativeflow/HatchCaaRateLimit.java", 21,
     "枚举值 PLATFORM_BUDGET：平台级总量预算（不是单动作）"),
    ("com/facebook/aura/auth/login/nativeflow/HatchCaaRateLimit.java", 22,
     "枚举值 ATTEMPT_BLOCK：同一动作的短时封堵"),
    ("com/facebook/aura/auth/login/nativeflow/NativeLoginViewModel.java", 1917,
     "注册完成阶段失败 → 归类 PLATFORM_BUDGET（注册路径也有平台预算这一桶）"),
    ("com/facebook/aura/auth/login/nativeflow/NativeLoginViewModel.java", 2247,
     "二次验证失败 → 归类 ATTEMPT_BLOCK（同一动作试太多次）"),
    ("com/facebook/aura/auth/checkpoint/probe/HatchCheckpointGate.java", 96,
     "cooldownMs = clamp(next_check_after_s*1000, 30000, 3600000)：冷却上下界写死在客户端"),
    ("com/facebook/aura/auth/checkpoint/probe/HatchCheckpointGate.java", 221,
     "默认冷却 300000ms = 5 分钟"),
    ("com/facebook/aura/auth/checkpoint/probe/HatchCheckpointGateKt.java", 6,
     "MAX_COOLDOWN_MS = 3600000（最长 1 小时）"),
    ("com/facebook/aura/auth/checkpoint/probe/CheckpointStatusResponseJson.java", 153,
     "next_check_after_s 缺省值 300（服务端不给时的默认间隔）"),
    ("com/facebook/aura/auth/recovery/AccountRecoveryFailureKt.java", 13,
     "tooManyAttempts 错误串（恢复动作有次数上限）"),
    ("com/facebook/aura/activation/ageverification/AgeVerificationClientKt.java", 21,
     "年龄验证也有 rate_limited 错误串"),
    ("com/facebook/aura/activation/ageverification/AgeCheckReview.java", 274,
     "年龄验证 429 → SubmitFailureKind.RATE_LIMITED"),
    ("com/facebook/aura/gateway/HatchCvmReplaceReadPolicy.java", 15,
     "CVM 读取限流：MAX_RATE_LIMIT_PAUSE_MS = 300000（5 分钟）"),
    ("com/facebook/aura/gateway/HatchCvmReplaceReadPolicy.java", 17,
     "CVM 读取限流：RATE_LIMIT_PAUSE_MS = 30000（30 秒）"),
    ("com/facebook/aura/auth/login/nativeflow/NativeLoginSilentAuthKt.java", 67,
     "静默认证失败串 post_rate_limited"),
]


def grab(path: Path, line_no: int, radius: int = 0) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return "(文件缺失)"
    start = max(0, line_no - 1 - radius)
    end = min(len(lines), line_no + radius)
    return "\n".join(f"    {i + 1}: {lines[i].strip()}" for i in range(start, end))


def main() -> int:
    rows = []
    for rel, line_no, note in CITATIONS:
        path = SOURCES / rel
        snippet = grab(path, line_no)
        rows.append(f"### `{rel}:{line_no}`\n\n**结论**：{note}\n\n```java\n{snippet}\n```\n")

    header = """# 43 Muse 限流机制的源码证据（可逐行核查）

日期：2026-12-06。源码：`muse-re/out/sources/`（jadx 反编译 `com.facebook.aura` 18.0.0.8.161）。

**重要边界（先讲清楚）**：
下面每一条都是**客户端源码原文**，证明「限流机制存在、客户端如何响应」。
但**配额大小、窗口时刻、每设备每天多少个**这类参数**不在客户端代码里**（服务端下发/服务端判定），
客户端无法也无力决定。之前我用建号小时分布说「12:00 UTC 后通过率断崖」，那是**我们自己的数据统计**，
不是代码结论 —— 两者必须分开看。

---

## 1. 逐条源码证据

"""
    footer = """
---

## 2. 这些证据能推出什么、不能推出什么

| 命题 | 能否由上述代码证明 |
| --- | --- |
| 服务端存在 429 限流，客户端把它当 `RateLimited` 处理 | ✅ 可以（证据 1、2） |
| 失败被分成「平台预算」与「动作封堵」两类 | ✅ 可以（证据 3、4、5、6） |
| 客户端对限流有退避：最短 30s、默认 5 分钟、最长 1 小时 | ✅ 可以（证据 7、8、9、10） |
| 注册完成阶段也在「平台预算」这一桶里 | ✅ 可以（证据 5） |
| 我们账号的放行率在某个 UTC 时刻断崖 | ❌ 不能，这是**我们的数据统计**（见 docs/41、tools/hourly_outcome.py） |
| 服务端每设备/每 IP 的具体配额数字 | ❌ 不能，客户端代码里没有该常量 |

---

## 3. 我们自己的数据（与源码证据并列，不混用）

`tools/hourly_outcome.py` 输出（2026-12-05，按建号小时）：

| 建号小时(UTC) | 通过 | 候补 |
| --- | --- | --- |
| 06 | 9 | 0 |
| 07 | 13 | 23 |
| 08 | 3 | 0 |
| 09 | 1 | 0 |
| 10 | 3 | 0 |
| 11 | 22 | 20 |
| 12 | 1 | 13 |
| 13 | 0 | 9 |
| 14 | 1 | 1 |
| 15 | 0 | 1 |

这组数字**只说明我们观察到的现象**，配合上面的源码证据可以解释为「撞上了 PLATFORM_BUDGET」，
但**不能**据此断言服务端每日配额是多少、几点重置 —— 那需要更多天的数据或服务端字段。
"""
    OUT.write_text(header + "\n".join(rows) + footer, encoding="utf-8")
    print("已写入:", OUT, "行数:", len(OUT.read_text(encoding="utf-8").splitlines()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
