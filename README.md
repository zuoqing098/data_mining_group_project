# Steam 四人接力协作包

四人不固定职责，谁有空谁领取、接续或验收任务。项目采用 GitHub；每人使用自己的工作区与 agent。包内提供可加载的项目 skill、标准 Git 协调脚本、任务与交接模板，以及完整方案。

**Clone 或同步后先读 [HANDOFF.md](HANDOFF.md)。修改前先提醒成员哪些原始要求尚未覆盖、是否有片面理解，以及从哪里接续。上传前核对原始目标、后续更正与课程要求，按“要求—交付—证据”检查完成程度，再审阅实际提交的变更。**

共享仓库由 GitHub 账号 `zuoqing098` 管理。组员使用自己的 GitHub 账号访问。Steam 数据盘点和选题由小组从任务池领取。 [项目仓库](https://github.com/zuoqing098/data_mining_group_project)

- [项目 skill](skills/steam-relay/SKILL.md)
- [实际命令与记录格式](skills/steam-relay/references/commands.md)
- [研究任务图与质量要求](skills/steam-relay/references/steam-research.md)
- [并发、交接与验收协议](skills/steam-relay/references/protocol.md)
- [上传审核与接手提醒](skills/steam-relay/references/upload-and-arrival.md)

## 首次使用

1. 仓库所有者收到其余三人的 GitHub 用户名后邀请他们加入。成员接受邀请后各自克隆，确认能推送自己的分支和拉取更新。
2. 每人准备 Python 3.10+、Git 和能读写文件、运行命令的 agent。
3. 名单确定后，选择四个固定成员 ID，再由一人执行一次初始化并添加初始任务。ID 用于标识成员，任务按空闲时间领取。

```text
python skills/steam-relay/scripts/relay.py init --members m1 m2 m3 m4 --member m1
python skills/steam-relay/scripts/relay.py add --member m1 --spec skills/steam-relay/assets/task-data-audit.json
python skills/steam-relay/scripts/relay.py add --member m1 --spec skills/steam-relay/assets/task-course-requirements.json
python skills/steam-relay/scripts/relay.py add --member m1 --spec skills/steam-relay/assets/task-environment.json
python skills/steam-relay/scripts/relay.py status
```

将上述 `m1 m2 m3 m4` 换成真实成员 ID。`relay-state` 是独立协调分支，不要合并到 `main`。初始化后的任务仍需实际数据、课程材料或环境条件才能开展；缺少条件就记录阻塞，不能凭空补齐。

每人可以直接给自己的 agent：

> 先读取 AGENTS.md、HANDOFF.md 和 skills/steam-relay/SKILL.md。我是成员〔固定ID〕，今天有〔时间〕。先查询远端任务状态并提醒我未完成、未验证和审核缺口，再处理我可以验收的任务、接续暂停任务或领取依赖齐全的新任务。领取成功后再修改；每次上传前审核全部上传内容和工作完整性，结束时规范提交或暂停交接。

不要求相同品牌的 agent。项目 skill 保存在仓库中，四人使用同一版本；显式要求读取即可，不依赖某款工具自动发现。需要工具内的 `$steam-relay` 入口时，再各自按该工具的安装方式安装 `skills/steam-relay/`，后续同步更新。本包没有修改本机全局配置。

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
