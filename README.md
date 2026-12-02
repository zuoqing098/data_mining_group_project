# 游戏时长越长，用户就越满意吗？

Steam 玩家参与度与口碑评价的关系研究。以 Steam 公开评论的推荐选择作为口碑指标，研究评价时游玩时长的连续关联、四象限、游戏内差异与口径敏感性。四名成员按空闲时间领取、接续或验收任务。

## 研究入口

- [实际数据审计](docs/DATA_AUDIT.md)覆盖 UCSD 原始文件、时点与匹配损失、Valve 试采和历史替代源。
- [研究设计](docs/RESEARCH_DESIGN.md)包含问题、非线性与游戏内对照、不确定性、稳健性和扩展。
- [数据契约](docs/DATA_CONTRACT.md)定义来源、样本、字段、单位、排除与公开范围。
- [候选任务池](docs/TASK_POOL.md)按依赖与验收组织，可随进展更新。
- [试采成果](reports/pilot/README.md)提供实际聚合表、图和运行记录。
- [报告和答辩框架](docs/REPORT_OUTLINE.md)列出从问题到图表证据与交付的对应关系。

## 复现小规模试采

在仓库根目录用 Python 3.11–3.13 创建独立虚拟环境。测试过的版本为 Python 3.13.9。使用同一快照可重跑分析。再次调用接口将得到新的快照，历史评论也可能因编辑或删除产生差异。

```sh
python -m venv .venv
# 激活 .venv 后运行下列命令
python -m pip install -r requirements.txt
python -m steam_project.fetch --config configs/pilot.json --output data/raw/valve-pilot.jsonl.gz
python -m steam_project.audit valve --input data/raw/valve-pilot.jsonl.gz --out data/processed/valve-pilot
python -m steam_project.analysis --input data/processed/valve-pilot/reviews.csv --out runs/pilot-descriptive
python -m steam_project.association --input data/processed/valve-pilot/reviews.csv --out runs/pilot-association
python -m pytest -q
```

需要代理时在 `fetch` 加 `--proxy` 和本机代理地址。使用新的原始快照路径及运行目录，保存旁边的采集记录与输出清单。运行目录、原始评论和评论者级记录留本地。项目仓库保存聚合证据。

UCSD 审计可从 [官方页面](https://cseweb.ucsd.edu/~jmcauley/datasets.html#steam_data) 下载 `australian_user_reviews.json.gz`、`australian_users_items.json.gz`、`bundle_data.json.gz` 和 `steam_games.json.gz` 放进 `data/raw/ucsd` 后运行。

```sh
python -m steam_project.audit ucsd --input data/raw/ucsd --out data/processed/ucsd-v1
python -m steam_project.analysis --input data/processed/ucsd-v1/reviews.csv --out runs/ucsd-v1 --skip-models
```

`configs/pilot.json` 记录了实际试采的游戏、窗口和页数。正式取样和模型协议由小组按审计后的研究设计确认。源码在 `steam_project/`，本地检查在 `tests/`。对外输出按 [报告框架](docs/REPORT_OUTLINE.md) 连接数据和证据。

## 小组协作

**Clone 或同步后先读 [HANDOFF.md](HANDOFF.md)。修改前先提醒成员哪些原始要求尚未覆盖、是否有片面理解，以及从哪里接续。上传前核对原始目标、后续更正与课程要求，按“要求—交付—证据”检查完成程度，再审阅实际提交的变更。**

共享仓库由 GitHub 账号 `zuoqing098` 管理。组员使用自己的 GitHub 账号访问。选题已确定，优先复核课程要求、已有数据审计和本地环境。 [项目仓库](https://github.com/zuoqing098/data_mining_group_project)

- [项目 skill](.agents/skills/steam-relay/SKILL.md)
- [实际命令与记录格式](.agents/skills/steam-relay/references/commands.md)
- [研究任务图与质量要求](.agents/skills/steam-relay/references/steam-research.md)
- [并发、交接与验收协议](.agents/skills/steam-relay/references/protocol.md)
- [上传审核与接手提醒](.agents/skills/steam-relay/references/upload-and-arrival.md)

## 首次使用

1. 克隆共享仓库并在仓库目录打开 agent。Codex 从仓库内的 `.agents/skills/steam-relay/` 发现 skill。成员也可以输入 `$steam-relay`，或让其他 agent 直接读取 [SKILL.md](.agents/skills/steam-relay/SKILL.md)。
2. Skill 随这个仓库获取和更新。安装范围限定在项目目录。每人准备 Python 3.11–3.13 和 Git，使用自己的账号。
3. 仓库所有者收到用户名后邀请组员。成员确认推送权限和四个固定成员 ID 后，由所有者或指定成员初始化一次任务状态，再按当前进展分批添加与调整任务。

```text
git clone https://github.com/zuoqing098/data_mining_group_project.git
```

确定名单后按需登记三张启动任务卡。`P00` 核对课程要求，`P01` 复核已有数据审计，`P02` 验证运行环境。其他任务可随进度增补或修订。

```text
python .agents/skills/steam-relay/scripts/relay.py init --members m1 m2 m3 m4 --member m1
python .agents/skills/steam-relay/scripts/relay.py add --member m1 --spec .agents/skills/steam-relay/assets/task-course-requirements.json
python .agents/skills/steam-relay/scripts/relay.py add --member m1 --spec .agents/skills/steam-relay/assets/task-data-audit.json
python .agents/skills/steam-relay/scripts/relay.py add --member m1 --spec .agents/skills/steam-relay/assets/task-environment.json
python .agents/skills/steam-relay/scripts/relay.py status
```

将上述 `m1 m2 m3 m4` 换成真实成员 ID。`relay-state` 是独立协调分支，不要合并到 `main`。初始化后的任务仍需实际数据、课程材料或环境条件才能开展；缺少条件就记录阻塞，不能凭空补齐。

每人可以直接给自己的 agent：

> 先读取 AGENTS.md、HANDOFF.md 和 .agents/skills/steam-relay/SKILL.md。我是成员〔固定ID〕，今天有〔时间〕。先查询远端任务状态并提醒我未完成、未验证和审核缺口，再处理我可以验收的任务、接续暂停任务或领取依赖齐全的新任务。领取成功后再修改；每次上传前审核全部上传内容和工作完整性，结束时规范提交或暂停交接。

## 日常体验

- 有空：让 agent 读任务池，领取一个任务并建立本次独立分支。
- 做到一半离开：让 agent 提交、推送、记录真实下一步并暂停；其他人从准确检查点接手。
- 做完：创建 PR，登记候选检查点，等待另一成员验收。
- 有人有空验收：领取审查，核对准确 SHA、实际运行和结论；通过后普通合并并检查远端 main，最后登记完成。
- 网络异常：保留本地工作，确认远端操作结果，不能把未上传内容声明为已交接。

审阅者至少是最后提交者以外的另一名真实成员；如果参与过前序实现，应在验收证据说明。关键研究结论优先由未实质参与该实现的人复核。这是同伴复核，不等同于与所有历史贡献完全隔离的审计。

## 已实现与边界

脚本实现：追加式状态写入与竞争拒绝、成员占用上限、任务范围冲突、会话 token 检查、已发布检查点与结构交接、版本/依赖检查、同伴验收登记、普通合并祖先校验。

代码编辑、源代码提交和推送、GitHub PR 操作、真正运行检查由成员及其 agent 执行。脚本保存证据并检查结构，不自动证明证据真实，不直接核验 GitHub 审批或 CI。拥有仓库写权限的人可以绕过脚本；远端规则可用并配置后，才增加相应服务端保护。

首次正式使用前，用一个独立的小任务演练领取、交接与验收。
