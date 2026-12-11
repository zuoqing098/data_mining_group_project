# 当前交接：zheruizhang1018 本次做到哪一步（2026-12-09 10:35 UTC+8）

> 本节由本次执行者手写，记录**代码与结果**的真实进度。relay-state 中的任务状态与本节的偏差见第 4 小节；内容以 main 的提交为准。

## 1. 本次完成的交付（按任务）

| 任务 | 状态 | 交付物 | 证据 | 提交 |
|---|---|---|---|---|
| P01 正式数据审计 | 已提交验收（PR #2 已合并） | docs/DATA_AUDIT.md 新增“正式数据核验”；docs/data/steam2021/ | 17 片全量扫描 21,747,371 行；逐片 SHA-256；99M 口径未擅自换算 | 32d18b3 → ac4019d |
| P02 运行环境复验 | 已提交验收（PR #3 已合并） | docs/environment.md；requirements.txt 版本标记 | 干净 venv 安装成功、47 项测试通过；修掉 pyarrow 21 无 cp314 wheel 的问题 | f6c6d93 → 3ef1ef4 |
| P03 数据契约 v1 | 已完成，未走 relay | docs/DATA_CONTRACT.md；configs/formal-sample.json | 纳入顺序与流转计数；字段映射；不能回答的问题 | 3660e91 |
| P04a 研究协议 v1 | 已完成，未走 relay | docs/RESEARCH_DESIGN.md 第 8 节；configs/formal-research.json | 分箱、阈值、权重、稳健性清单在读结果前固定 | 4bbdedb |
| P05 正式分析表 | 已完成，未走 relay | steam_project/formal_import.py；tests/test_formal_import.py；reports/formal/data/ | 21,747,371 → 21,586,790 行，流转闭合；约 3 分钟、峰值 4.3 GB | d62b661 |
| P06 描述性结果 | 已完成，未走 relay | reports/formal/descriptive/（含 3 张图） | 分箱推荐率 + Wilson；评论加权与游戏等权并列 | d62b661 |
| P07 四象限 | 已完成，未走 relay | reports/formal/quadrants/ | 10h 主阈值 + 2/5/20/50 与游戏内分位敏感性 | d62b661 |
| P08a 划分与评分入口 | 已完成（2026-12-11 补齐） | steam_project/formal_evaluation.py；tests/test_formal_evaluation.py；reports/formal/evaluation/split.json | 60/20/20，test 862,490，reviewer 重叠 0，指纹 434f9dfd… | c36d903 |
| P08b1 建模与基线 | 部分完成 | reports/formal/evaluation/ | 4 个模型对比（log loss/AUC/AP/Brier） | 4bbdedb |
| P14a 展示初稿 | 草稿完成 | reports/presentation/steam-playtime-deck.pptx（12 页，带讲稿备注） | 三张源图在 reports/formal/descriptive/figures/ | b4d4de3 |

## 2. 关键结果（可直接用于报告与答辩）

- 纳入 21,586,790 条评论、315 个游戏、2010-11 至 2021-01；推荐率 87.5%。
- 总体推荐率呈倒 U：<1h 66.4% → 10–20h 91.4% → 100h+ 83.9%（评论加权）。
- 游戏等权后 100h+ 为 91.1%，高于评论加权；同一游戏内部 176 个可比游戏中 143 个在长时端更高（中位 +1.8pp）。
- 结论：总体下降是游戏组成造成的（辛普森悖论），不是“玩得久就不满意”。
- 建模：仅时长 AUC 0.615，仅游戏 0.792，游戏+时长 0.811；log loss 0.367 / 0.312 / 0.302。

## 3. 下一位请按这个顺序接手

1. **补 PPT 的姓名、学号与真实分工**（封面第 6 行、最后一页表格的“成员”列目前是“待填”），然后按 7–8 分钟排练一遍。
2. **P10a 稳健性对照**（尚未开始，答辩最可能被问）：按 configs/formal-research.json 的 R1–R6 逐项跑，输出到 reports/formal/robustness/。
3. **P08b2/P08c**：加一个随机森林对照（同一划分、同一预算），并把模型解释写成一段可引用文字。
4. **P11/P12/P14b**：结论矩阵与报告章节（1 月 9 日提交），可直接把 PPT 各页扩写成小节。

## 4. 与 relay-state 的偏差（重要，别被状态误导）

- P01、P02 已 submit，停在 review，代码已合并进 main —— **内容已交付，只差另一名成员 approve 与 complete 登记**。
- P03–P08 是按成员 zheruizhang1018 的授权直接提交 main 的，**没有 claim、没有 submit、也没有交接记录**。relay 里它们仍显示 ready。
- 因此：**任务状态请看本节和 git log，不要只看 relay 的 ready/review**。要补齐登记，可由任一成员 claim 后用 pause 或 submit 把检查点写回；不要为了让状态好看而跳过审核。
- scope 方面：本轮改动落在 docs/、configs/、steam_project/、tests/、reports/ 内的既有任务声明范围内，未新增跨任务接口。

## 5. 未完成与未验证（如实列出）

- RQ4 的 6 项稳健性对照一项都没跑（去极值、剔除 2020、仅英语、仅 Steam 购买、仅未编辑、累计时长替代）。
- 只有逻辑回归类模型，没有随机森林等“课程方法”对照（P08b2 待做，做法见 docs/HANDOFF-P08-RELAY.md 第 4 节）。
- 关联模型（样条 + 游戏固定效应）未在本机运行：设计矩阵在 2,000 万行上过重，尚未改为分组二项 GLM。
- PPT 的成员分工是占位；报告尚未开始。
- 原始数据只在本机（data/raw/steam2021，4.58 GB，不入库），其他成员需自行下载；步骤写在 README。

## 6. 本地数据与重建命令

    1) 取数（17 片，约 4.68 GB）：按 README 的下载地址逐片取到 data/raw/steam2021/
    2) 生成分析表（21,586,790 行）：
       python -m steam_project.formal_import --config configs/formal-sample.json --input data/raw/steam2021 --out data/processed/steam2021-curated --reports reports/formal/data
    3) 描述与四象限：
       python -m steam_project.analysis --input data/processed/steam2021-curated/descriptive.parquet --out runs/formal-descriptive --skip-models
    4) 建模对比：
       python -m steam_project.analysis --input data/processed/steam2021-curated-model/reviews.parquet --out runs/formal-model

---

# 接手先读：完整性与未完成工作提醒

本文件是固定接手入口，不维护另一份可能过期的任务状态。最新交接、检查点和审核记录以远端 `relay-state` 的 `state.json` 为准；默认克隆出的 `main` 可能不含尚未合并的阶段成果。

## Agent 在首次 clone / 重新打开 / 同步后的必做动作

1. 读取 `AGENTS.md` 和 `.agents/skills/steam-relay/SKILL.md`。
2. 查询远端任务池，再查询未完成任务及相关上游和下游。核对待领取卡是否仍适用，区分可以接续的交付和需要先查证的决定。
3. 读取原始要求与后续更正，以及交接记录中的任务理解、需求覆盖表、遗漏/理解假设、审核结论、检查点和下一步。不能只看上人自拟清单；重点判断是否只完成局部而遗漏真实目标。
4. **在第一次修改前，用当前会话直接提醒成员。** 用下面的格式，按实际记录填写；没有可靠记录写“状态未知”，不能推断已完成。

```text
接手提醒：存在未完成 / 未充分验证的工作。
任务：〔任务ID、标题、当前状态〕
本次工作完整性：〔完整 / 不完整 / 未知〕
上传审核：〔已覆盖本次全部差异 / 仍有缺口 / 未登记〕
尚未完成或验证：〔逐项列出〕
遗漏要求或理解偏差：〔原本需要什么、目前为什么只覆盖了局部〕
会影响什么：〔能否运行、能否比较、能否写入正式结论〕
准确检查点：〔分支与SHA；需要时从这里接续〕
建议先做：〔第一步具体操作〕
```

不要求成员再次确认才能继续。提醒后按既有授权与任务依赖推进。没有未完成提醒时也简要说明已核对状态、当前可领取工作；未配置远端或状态分支不可读时说明状态无法确认，并先恢复信息。

## 查询方式

```text
python .agents/skills/steam-relay/scripts/relay.py status
python .agents/skills/steam-relay/scripts/relay.py status --task T01
```

把 `T01` 替换为实际任务。汇总状态不会显示完整交接，必须继续读取需要接手任务的详情。已有脚本保留交接中的扩展审核字段，但不自动验证其真实性。

原生 `git clone` 本身不会弹出上述提醒。这项行为由读取本仓库入口的 agent 执行；成员独立手动 clone 后，也应先让 agent 读取 `AGENTS.md`。本项目不安装自动 Git 钩子或额外登录插件。
## 7. 如何补齐 relay 登记（交给任一非本次执行者的成员）

只有 P01、P02 能立刻登记：它们已 submit 且代码已进 main。P03–P07 **不能**马上登记——P03 依赖 P00 与 P01，而 P00 仍 blocked、P01 未 complete；后面 P04a→P05→P06/P07 是串行依赖。所以先完成下面两步，P03 才有条件。

**P01**（检查点 32d18b31dcc42d0ac99308e561736250bc7efde4，PR #2）

    git pull --ff-only
    python3 .agents/skills/steam-relay/scripts/relay.py begin-review P01 --member <你的成员ID>
    # 核对 PR #2 的差异与 docs/data/steam2021/audit.json，写 .git/review-P01.json：
    #   target_sha = 32d18b31dcc42d0ac99308e561736250bc7efde4
    #   checks 里填你实际跑过的命令与结果
    python3 .agents/skills/steam-relay/scripts/relay.py approve P01 --member <你的成员ID> --token <begin-review 返回的 token> --evidence .git/review-P01.json
    # 合并后检查证据 .git/postmerge-P01.json 的 target_sha 必须等于当前 origin/main
    python3 .agents/skills/steam-relay/scripts/relay.py complete P01 --member <你的成员ID> --evidence .git/postmerge-P01.json

**P02**（检查点 f6c6d938c6b2c83eb67827a5780aeebe58949ea5，PR #3）：同上，把 P01 换成 P02。

注意：approve 的成员不能是提交者 zheruizhang1018；complete 时 origin/main 必须是包含检查点的普通合并，当前是 6206700f3493f96b5834a5316bba136d9b707337。

P00 完成后（需要能查阅 final.pdf 的成员），P03 才可 claim；P03→P04a→P05 需依次完成，P06/P07 才能接。在此之前，P03–P07 的交付以 git log 与本文件为准。

---
