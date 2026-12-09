# 复建正式分析表

从仓库根目录运行下列命令。使用 `requirements.txt` 中的依赖，把 17 个源分片放入 `data/raw/steam2021/`。分片的文件名、大小和 SHA-256 应逐一对应[审计清单](../../../docs/data/steam2021/files.csv)。

```sh
python -m steam_project.formal_import --write-csv
python -m pytest -q
```

| 本地输出 | 用途 |
|---|---|
| `data/processed/steam2021-curated/reviews.parquet` | 21,586,790 条正式分析记录。 |
| `data/processed/steam2021-curated/reviews.csv` | 加上 `--write-csv` 时生成。与完整 Parquet 有相同的行序和 16 个字段；CSV 读取方应把各 ID 列指定为字符串。 |
| `data/processed/steam2021-curated-model/reviews.parquet` | 使用既定评论编号哈希规则选出的 4,315,814 条建模记录。 |

上述文件含评论者标识，留在本地。仓库中的 [source_files.csv](source_files.csv) 记录实际读取的分片、SHA-256 和各片计数。[import_manifest.json](import_manifest.json) 记录输入范围、输出字段、文件位置和配置指纹。原始配置文件的字节指纹可能随 Git 换行设置变化；规范化 JSON 的指纹可用于跨系统核对配置内容。

## 2026 年 12 月 9 日复验

Windows x64、CPython 3.12.14、pandas 2.3.3、PyArrow 21.0.0。输入的 21,747,371 条记录中，时长筛选排除 25,682 条，去重再排除 134,899 个副本，余下 21,586,790 条。程序识别的冲突行数为 0。[逐步计数](flow.csv)

旧版覆盖表为跨分片游戏保留了首次出现分片的中位数。新版汇集各游戏全部纳入记录后计算。独立核对 315 款游戏，15 个中位数得到更正。例如，Garry's Mod 从 4,100 分钟改为 4,112 分钟。对应游戏的评论数和推荐数一致。[游戏覆盖](coverage.csv)

合成回归样例覆盖了同一游戏跨两个分片的情况，整套测试通过 50 项。正式数据复验中，逐批按 Parquet 字段类型读回 CSV，21,586,790 行、16 列逐值一致。修复前后的正式和建模 Parquet 在同一环境中分别按 SHA-256 比较一致。7 个已发布的固定时长区间计数和 7 组四象限计数均可复算。分析结论的适用总体和时间口径见[数据契约](../../../docs/DATA_CONTRACT.md)。
