# 面试官材料

面向面试官 agent 的参考资产，来源是题库中 236 条行为/项目/面试方法类题目（见 `references/sources.md`）。

**这些不是题库，不直接出原题。** 原题大多是套话，直接问会得到套话回答。这里保存的是：

- 追问骨架：先问什么、再问什么、什么算答到位
- 触发信号：什么回答值得继续挖
- 评分锚点：6/8/9 分分别看什么证据
- 反模式：哪些问法会让面试变成背题

## 文件

| 文件 | 用途 |
|---|---|
| `references/project-deep-dive.md` | 项目题六层深挖骨架 |
| `references/behavior-star.md` | 行为/HR 题 STAR 追问锚点 |
| `references/rubric-anchors.md` | 评分锚点与证据要求 |
| `references/interviewer-process.md` | 面试官操作流程：准备、提问、倾听、判断、收尾 |
| `references/anti-patterns.md` | 禁止的问法与误判 |
| `references/sources.md` | 236 条来源题与所属类别 |

## 接入点

- `interviewer_engine/planning.py:514`：项目主问和拷打链生成时，用 `project-deep-dive` 的六层骨架约束顺序
- `interviewer_engine/context.py:221`：追问官上下文注入 `behavior-star` 与 `probe` 角度
- `interviewer_engine/planning.py:507`：rubric 默认锚点与 `rubric-anchors.md` 对齐
- `interviewer_engine/guards.py:253`：反模式中的重复、诱导类问法由 guards 兜底

## 使用原则

1. 先要证据，再要评价。没有当场作答证据，不写 strengths。
2. 一次只问一个问题，追问不超过三层。
3. 候选人说“没做过”就切换，不把不会当错误。
4. 不把简历内容当成候选人当场说过的话。
5. 套话只用来确定追问顺序，不能原句复读。