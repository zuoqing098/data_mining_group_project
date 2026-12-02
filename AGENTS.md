# 四人 Steam 项目入口

处理这个项目的第一项任务时，先读取 `.agents/skills/steam-relay/SKILL.md`，按其中的首次加载流程工作。确认当前 clone 的 `origin` 为 `zuoqing098/data_mining_group_project`。Skill 随仓库保存在 `.agents/skills/`，安装和使用均限定在本项目工作区。

**首次 clone、重新打开或同步项目后，先读取 `HANDOFF.md` 并查询远端接力状态。修改文件前必须先向当前成员说明未完成工作、审核缺口、失败/未运行检查和下一步；存在不完整或状态未知的工作时明确提醒，不得直接称项目已完成。**

**每次上传前，先还原原始任务及后续更正，按“要求—交付—证据”检查有无片面理解、遗漏或擅自缩小任务。自拟验收清单和程序运行成功都不能代替对完整目标的核对。再按 `.agents/skills/steam-relay/references/upload-and-arrival.md` 检查全部上传差异；缺口必须交接，下一人先收到提醒。完整性不以是否使用全量数据定义。**

- 每人独立克隆/工作区，使用自己的 GitHub 账号和固定成员 ID。
- 任务状态以远端 `relay-state` 为准，Issue 标签、聊天与本地文档不充当领取锁。
- 代码与小型最终结果通过任务分支和 PR 汇入 `main`；状态分支不合入 `main`。
- 大型原始数据使用统一来源和版本，仓库只保留清单、处理入口和复现说明。
- 选题已确定为 Steam 游玩时长与评论推荐。先读 `docs/DATA_AUDIT.md`、`docs/DATA_CONTRACT.md` 和 `docs/RESEARCH_DESIGN.md`，确认评价时长、快照口径和目标总体。课程要求的唯一来源是 `final.pdf`，项目中的规模、展示、报告与验收要求见 `docs/course/REQUIREMENTS.md`。

`docs/TASK_POOL.md` 是可调整的候选工作图。实际领取与交接以远端状态为准。按进展补充、拆分或修订任务。调整研究协议时登记理由、受影响产出和需要复跑的结果。
