# 接手 P08 与补登记：给下一位成员的说明（2026-12-11）

这份文件写给下一位接手的人，以及他/她的 agent。照着做即可，不需要理解每一步的原理。

## 0. 一句话现状

- 代码和结果都已经在 main：数据审计、契约、分析表、描述与四象限、逻辑回归基线、答辩 PPT。
- 还差：P08b2 随机森林、RQ4 稳健性、报告。
- relay 登记落后：只有 P00/P01/P02 进过流程（都在 review），P03 之后没登记。
- P08a 的“划分与评分入口”已经在 2026-12-11 补齐，见第 3 节。

## 1. 先修凭据（必须人工在终端做一次，agent 不能替）

症状：登记时 agent 报 `fatal: could not read Username for 'https://github.com': terminal prompts disabled`。
原因：仓库是 HTTPS 克隆、本机没有 GitHub 写入凭据，agent 里无法弹窗输入。

做法（在普通“终端”窗口里执行，不要在 agent 里执行）：

    1. 打开 https://github.com/settings/tokens/new
    2. Note 填 steam-relay；Expiration 选 7 days；只勾 repo
    3. Generate token，复制 ghp_ 开头的那串
    4. 在终端执行：

        cd <你的 data_mining_group_project 目录>
        git config --global credential.helper osxkeychain
        printf 'protocol=https\nhost=github.com\n\n' | git credential-osxkeychain erase
        git push origin HEAD:refs/heads/cred-check
        # 提示 Username 填 GitHub 用户名，Password 粘贴刚才的 token
        git push origin --delete cred-check

看到删除成功即可。之后 agent 里的 push 就能正常工作了。

## 2. 补登记（P00 / P01 / P02）

顺序很重要：先 P00，再 P01、P02。**approve 的人不能是提交者**，所以：

| 任务 | 提交者 | 谁能审 |
|---|---|---|
| P00 | kryptomere | 你、zuoqing098、qianchen060816-crypto |
| P01 | zheruizhang1018 | 你、kryptomere、qianchen060816-crypto |
| P02 | zheruizhang1018 | 同上 |

### 2.1 P00（先合并 PR #6）

    1. 打开 https://github.com/zuoqing098/data_mining_group_project/pull/6
    2. 点 Merge pull request -> Confirm merge（普通 merge，不要 squash）
    3. 回终端：

        git pull --ff-only
        python3 .agents/skills/steam-relay/scripts/relay.py begin-review P00 --member <你的ID>
        # 写 .git/review-P00.json，target_sha 填 665155bbe04924996f6e4c7d7681cc640cedf868
        python3 .agents/skills/steam-relay/scripts/relay.py approve P00 --member <你的ID> --token <上一步返回的token> --evidence .git/review-P00.json
        # 写 .git/postmerge-P00.json，target_sha 填 git rev-parse origin/main
        python3 .agents/skills/steam-relay/scripts/relay.py complete P00 --member <你的ID> --evidence .git/postmerge-P00.json

### 2.2 P01 与 P02（代码早已合并，只需审 + 登记）

    git pull --ff-only
    python3 .agents/skills/steam-relay/scripts/relay.py begin-review P01 --member <你的ID>
    # 核对 PR #2 与 docs/data/steam2021/audit.json，写 .git/review-P01.json
    #   target_sha = 32d18b31dcc42d0ac99308e561736250bc7efde4
    python3 .agents/skills/steam-relay/scripts/relay.py approve P01 --member <你的ID> --token <token> --evidence .git/review-P01.json
    python3 .agents/skills/steam-relay/scripts/relay.py complete P01 --member <你的ID> --evidence .git/postmerge-P01.json

P02 同 P01，把 P01 换成 P02，检查点换成 f6c6d938c6b2c83eb67827a5780aeebe58949ea5，PR 换成 #3。

### 2.3 evidence 文件长什么样

approve 用的 .git/review-XX.json：

    {
      "target_sha": "被审查的那个完整 SHA",
      "summary": "你实际检查了什么",
      "acceptance": "逐条说明验收条件如何满足",
      "checks": [{"command": "你实际跑的命令", "exit_code": 0, "result": "实际输出"}],
      "limitations": []
    }

complete 用的 .git/postmerge-XX.json：同样的结构，但 target_sha 必须是当时的 origin/main（用 git rev-parse origin/main 取）。

## 3. P08a 已经补齐，不用再做

2026-12-11 已新增 steam_project/formal_evaluation.py 与 tests/test_formal_evaluation.py，并在真实建模数据上生成了 reports/formal/evaluation/split.json：

    seed 20261202，按 user_id 分组 60/20/20
    train 2,590,060 / validation 863,264 / test 862,490
    reviewer 重叠：0 / 0 / 0（no_reviewer_leak = true）
    总指纹：434f9dfd66816a9aebc5241641857389
    各分区指纹见 split.json

复验命令：

    python3 -m steam_project.formal_evaluation --input data/processed/steam2021-curated-model/reviews.parquet --out reports/formal/evaluation

输出里的 fingerprint 必须还是 434f9dfd66816a9aebc5241641857389；否则说明数据或种子变了，停下来先查。

## 4. P08b2 随机森林怎么做

### 4.1 数据

文件：data/processed/steam2021-curated-model/reviews.parquet（107 MB，4,315,814 行）。
找 zheruizhang1018 要（他桌面 ~/Desktop/steam2021-model-data/ 里有一份，附 SHA256）。
校验：行数必须是 4315814，sha256 必须是 eaedaf8c52d12b301908bbf39cc5f66458b8f012af601241ed0d65251cceafa9。
不要自己重新抽样，否则和已发布基线不可比。

### 4.2 代码

新建 steam_project/formal_model.py，核心就四步：

    import pandas as pd
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.preprocessing import OrdinalEncoder
    from steam_project.analysis import validate_curated
    from steam_project.formal_evaluation import build_split, score

    df = pd.read_parquet(PATH)
    df = validate_curated(df)              # 生成 playtime_hours
    split = build_split(df)                # 与 P08a 完全相同的划分
    X = pd.DataFrame({"playtime_hours": df["playtime_hours"],
                      "game_id": OrdinalEncoder().fit_transform(df[["game_id"]]).ravel()})
    y = df["recommended"].to_numpy()
    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=200, n_jobs=-1, random_state=20261202)
    rf.fit(X.iloc[split["indices"]["train"]], y[split["indices"]["train"]])
    proba = rf.predict_proba(X.iloc[split["indices"]["test"]])[:, 1]
    print(score(y[split["indices"]["test"]], proba))

注意事项：

- 不要改 seeds；不要先过滤行再切分（行位置会变，指纹就对不上）。
- game_id 用 Ordinal 编码，不要 one-hot（315 列 × 430 万行跑不动）。
- 调参只能在 validation 上做，test 只用一次。

### 4.3 产出与验收

结果写到 reports/formal/course-model/：

- metrics.csv：模型名、log loss、Brier、不推荐类 AP、AUC、测试集行数
- params.json：参数、特征、随机种子、运行命令
- split_fingerprint.txt：必须等于 434f9dfd66816a9aebc5241641857389
- feature_importance.csv（可选）

对照基线（结果不应明显更差）：仅游戏 log_loss 0.3116 / AUC 0.792；游戏+时长样条 0.3021 / AUC 0.811。
如果 RF 更差，也是可以写进报告的结论（说明游戏身份已解释大部分信号），不要为了好看去调测试集。

### 4.4 提交

    git checkout -b work/P08b2-<你的ID>
    git add steam_project/formal_model.py tests/test_formal_model.py reports/formal/course-model/
    git commit -m "Add the random-forest course model on the shared split"
    git push -u origin work/P08b2-<你的ID>

然后开 PR，PR 里贴指标与指纹。

## 5. 常见错误对照

| 报错 | 含义 | 处理 |
|---|---|---|
| could not read Username | 没有 GitHub 写入凭据 | 回到第 1 节 |
| State push rejected or outcome uncertain | relay 状态分支被抢先更新 | 先 git fetch，重跑 relay.py status 再定 |
| Member already holds task X | 一人同时只能持有一个任务 | 先把手上的 complete 或 pause |
| Task needs a valid peer approval | 还没人 approve | 找非提交者审 |
| Approved checkpoint is not in published main | PR 还没合并 | 先合并再 complete |
| claim 报 waiting_on | 前置任务没完成 | 先完成前置，或先本地做 |
