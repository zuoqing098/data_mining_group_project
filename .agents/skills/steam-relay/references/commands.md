# 命令与记录格式

## 前置条件与初始化

需要 Python 3.10+、Git、已克隆的 GitHub 仓库、四人的仓库写权限和各自配置好的 Git 身份/登录。本工具不安装依赖、不保存凭据、不自动克隆仓库。应使用完整克隆，避免浅克隆缺少祖先记录。

首次 clone、重新打开或同步后，按 `upload-and-arrival.md` 和根目录 `HANDOFF.md` 执行接手检查；先用 status 读列表，再逐一读取未完成/失效任务详情，向当前成员提醒后才编辑。所有任务分支 push 之前，同样按该规范审核全部上传范围与工作完整性。

从 [项目仓库](https://github.com/zuoqing098/data_mining_group_project) 克隆并在仓库内使用 `.agents/skills/steam-relay/`。成员名单确认后，由仓库所有者或指定成员初始化 `relay-state`。按 `docs/TASK_POOL.md` 和实际材料分批建立、拆分与修订任务。`relay-state` 作为独立的协调分支。

以下是仓库根目录中的命令。把 `m1 m2 m3 m4` 替换为四人的固定 ID；它们标识真实成员，不代表固定职责。

```text
python .agents/skills/steam-relay/scripts/relay.py init --members m1 m2 m3 m4 --member m1
python .agents/skills/steam-relay/scripts/relay.py add --member m1 --spec .agents/skills/steam-relay/assets/task-data-audit.json
python .agents/skills/steam-relay/scripts/relay.py status
```

默认远端为 `origin`，代码主分支为 `main`。其他名称可在初始化时指定 `--main`；全局参数 `--repo`、`--remote` 写在子命令前。初始化只创建独立状态分支；不会改变当前检出分支或索引。

任务所需材料或代码基线尚不可用时，登记时加 `--blocked-reason`，写清障碍和解除条件。此时任务没有领取人或检查点，成员可用 `status --task` 查询。确认条件满足后用 `unblock` 释放。

## 领取与接手

```text
python .agents/skills/steam-relay/scripts/relay.py claim T01 --member m1
```

先看 `status` 中的 `waiting_on`、`version_problems` 和 `blocked_reason`。已登记的 `ready` 任务在上游成果验收有效、输入版本匹配时才能领取。`status --task` 可继续查看上游和交付物。

保存返回的 `operation_id`、`task.lease.token`、分支名与起点 SHA。按返回的 `next` 命令建立分支。领取成功后才开工；若竞争失败，刷新状态再选任务。不要用强推处理状态冲突。

新任务的起点是当时远端 `main`；暂停任务的起点是上次准确检查点。接续后如需同步 `main`，普通合并，保留已有检查点的祖先关系，并验证兼容性。

## 暂停或受阻

先实际提交本次源文件，再推送本次工作分支。只提交属于当前任务的文件。

```text
git push -u origin 当前工作分支
git rev-parse HEAD
```

复制 `assets/handoff.example.json` 到本地临时位置（例如 `.git/handoff-T01.json`），填写真实工作、剩余事项、下一步和运行记录。模板中的示意内容必须替换。然后：

同时填写模板中的 `upload_review`、`work_completeness`、`arrival_notice`：明确审核覆盖、实际验收依据、不完整项和接手提醒。现有脚本保存这些扩展字段，规范要求 agent 必填；脚本不自动验证它们是否完整或真实。

```text
python .agents/skills/steam-relay/scripts/relay.py pause T01 --member m1 --token 当前token --checkpoint 完整SHA --handoff .git/handoff-T01.json
```

该命令确认：token 仍有效、检查点已是本次远端分支的准确 tip、保留领取起点、相对当前 main 的变更在声明范围内。成功后保存交接并释放领取权。

执行后用 `status --task T01` 读回远端，核对检查点和审核/完整性/提醒记录，再报告交接成功。

明确受阻时改用 `block`，额外加 `--reason`。解除障碍后：

```text
python .agents/skills/steam-relay/scripts/relay.py unblock T01 --member m2 --reason 实际解决方式
```

它只解除状态，不替你补齐仍不满足的版本和依赖。

## 提交与审查

所有验收项完成，交接记录的 `remaining` 为空，检查真实通过。创建 GitHub PR，保留普通 merge 方式。

```text
python .agents/skills/steam-relay/scripts/relay.py submit T01 --member m1 --token 当前token --checkpoint 完整SHA --handoff .git/handoff-T01.json --pr 实际PR地址
python .agents/skills/steam-relay/scripts/relay.py begin-review T01 --member m2
```

审查者必须是另一成员，并且没有另一个占用中的任务。审查领取也返回新的 token。检查准确 SHA 的差异，在干净工作区实际运行验证，再填写 evidence：

```json
{
  "target_sha": "本次实际检查的完整SHA",
  "summary": "真实审查范围与结论",
  "acceptance": "逐项解释验收条件如何满足",
  "checks": [{"command": "实际运行的命令或manual核对事项", "exit_code": 0, "result": "实际结果"}]
}
```

```text
python .agents/skills/steam-relay/scripts/relay.py approve T01 --member m2 --token 审查token --evidence .git/review-T01.json
```

批准后回到 `review`，保留绑定 SHA 的批准，等合并。没有时间继续审查时执行 `release-review`，附 `--token` 与 `--reason`。需要修改时执行 `request-changes`，附审查 token 和结构化 `--handoff`；任务变为 `paused`，任何成员都可重新领取。

PR 地址是可追溯位置，脚本不访问 GitHub API，也不自动确认 GitHub 页面上的审查状态或 CI。实际平台证据需要审查者获取并记录；仓库已配置的平台门禁仍须遵守。

## 合并与完成

确认当前 PR tip 与获批 SHA 一致。使用普通 merge/fast-forward；本版本不支持 squash 或 rebase，因为它验证原检查点是否进入 `main`。

若有冲突，先回到修改流程解决并重新审查；不要让未经检查的冲突解决直接进入 main。合并和发布后，在对应远端 main SHA 上运行检查，证据 `target_sha` 填 main 的准确 SHA：

```text
python .agents/skills/steam-relay/scripts/relay.py complete T01 --member m2 --evidence .git/postmerge-T01.json
```

工具确认有效同伴批准、代码分支未改变、检查点已进入远端 main、输入/依赖版本有效、合并后证据结构与 SHA 正确，然后登记 `done` 并发布本任务 `produces` 版本。它不能证明证据中所写的命令真的执行过。

`complete` 返回的 `downstream` 列出直接依赖该任务或消费其产出键的卡片，包含等待的上游和版本缺口。也可用 `status --task T01` 随时查询。根据实际交付选择接续、`revise` 或登记短探查。

合并后验证失败时保留失败记录，不执行 complete。可以重新领取审查并退回修改，或登记明确修复任务；受影响依赖不应继续开展。原批准与提交仍可在状态分支历史追溯。

## 任务规格与版本

`add --spec 文件` 读取 JSON；至少包含 id、title、deps、scopes、deliverables、acceptance、estimate_minutes，输入与产出版本可以为空映射。

- `scopes`：具体相对文件，或以 `/` 结尾的目录；`**` 表示全仓范围。普通通配符不支持。
- `inputs`：本任务依赖的共同版本，例如 `{"dataset":"v1","evaluation":"v1"}`。
- `produces`：通过验收后发布的版本，例如 `{"evaluation":"v2"}`；在 complete 的同一次状态提交里发布。
- 依赖须已存在且无环。只有当前仍有效的 done 依赖才能开展。
- 如果旧结果因版本变更失效，保留 done 的历史，`effective_done` 会变为 false。新的迁移/重跑任务用明确输入声明旧资料来源，不将必然过期的旧版本任务作为必须当前有效的前置依赖。

未被占用、未完成的任务可以调整规格：

```text
python .agents/skills/steam-relay/scripts/relay.py revise --member m2 --spec 更新后的任务文件 --reason 变更原因
```

`revise` 读取完整规格，填写时保留仍有效的字段。暂停任务会接续已有检查点，接手时要核对旧改动能否用于新范围。目标改到无法接续时另建任务。已有 `done` 记录保留供追溯。方向待决时可按 [探查卡模板](../assets/task-probe.example.json) 改写并登记，先换成唯一 ID、真实问题、依赖和文件范围。

## 网络异常与显式恢复

推送状态结果不确定时，按错误输出的操作 ID 查询：

```text
python .agents/skills/steam-relay/scripts/relay.py status --operation 操作ID
python .agents/skills/steam-relay/scripts/relay.py status --task T01
```

确认原执行已停止后才能恢复，不按“多久没更新”自动夺取：

```text
python .agents/skills/steam-relay/scripts/relay.py recover T01 --member m2 --expected-token 当前记录中的旧token --confirmed-stopped --reason 实际原因 --handoff .git/recovery-T01.json
```

开发恢复取旧会话已推送的分支 tip（或已知起点）；未推送到远端的内容无法凭空恢复。恢复审查时 handoff 参数可省略。恢复后重新领取会生成新 token 和新分支。

本工具假定可信四人按协议使用。成员 ID/token 不是访问控制；远端写权限、GitHub 规则和实际人工核对不能由这份 skill 替代。
