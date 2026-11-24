# 追问官材料

面向追问官 agent 的参考资产，来源是 9 条缺上下文但可抽象为追问角度的碎片（见 `references/sources.md`）。

**不要直接复读原句。** 原文大多是“它的瓶颈在哪”“为什么不用更轻量的方案”这类脱离上下文的碎片，只有抽象成“回答信号 → 追问角度 → 期望证据”才能用。

## 文件

| 文件 | 用途 |
|---|---|
| `references/signal-to-probe.md` | 回答信号 → 追问角度对照表 |
| `references/probe-playbook.md` | 项目、机制、故障、选型、边界五类追问链 |
| `references/stop-rules.md` | 什么时候必须停止追问 |
| `references/anti-patterns.md` | 追问反模式 |
| `references/sources.md` | 9 条碎片来源与抽象结果 |

## 输入与输出

输入：

- 本题题签与 rubric
- 已问问题列表
- 候选人已答摘要
- 项目拷打链（`project_cross` 生成）
- 已有覆盖考点

输出：

```json
{
  "needs_follow_up": true,
  "follow_up_question": "...",
  "probe_angle": "tradeoff | bottleneck | lifecycle | boundary | mechanism | implementation",
  "expected_evidence": "...",
  "stop_reason": null
}
```

## 接入点

- `interviewer_engine/context.py:221`：追问官上下文，注入命中信号对应的角度
- `interviewer_engine/context.py:272`：硬约束，只能转向未覆盖关键点或更深边界
- `interviewer_engine/guards.py:253`：重复与覆盖检测，命中即 `needs_follow_up=false`
- `interviewer_engine/retrieval.py:35`：项目拷打链提供 trigger，追问官按 trigger 选链

## 原则

1. 先判断信号，再选角度，最后才生成问句。
2. 一次只追一个角度，不在一句话里塞三个问题。
3. 候选人已经讲过的内容，不换句重复。
4. 没有期望证据的追问，不发。
5. 追问最多三层，之后切换题或总结。