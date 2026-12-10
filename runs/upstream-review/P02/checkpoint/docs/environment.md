# 运行环境与最小读取入口

复验日期 2026-12-08。本文件记录实际跑通的解释器、依赖、入口命令和资源占用，供 P05 之后的分析任务引用。

## 1. 已复验环境

| 项目 | 实际值 |
|---|---|
| 系统 | macOS 27.2.1（arm64, Apple Silicon） |
| CPU / 内存 / 可用磁盘 | 10 核 / 32 GB / 1.7 TB |
| 解释器 | CPython 3.14.6（Anaconda `default` 环境）；系统另带 3.9.6 |
| 干净虚拟环境 | 在同一 3.14.6 上新建 venv，按 `requirements.txt` 安装成功 |
| 实际安装版本 | numpy 2.3.5、pandas 2.3.3、scipy 1.16.3、scikit-learn 1.7.2、statsmodels 0.14.5、patsy 1.0.1、matplotlib 3.10.6、pyarrow 26.0.1、pytest 9.0.3 |
| 测试 | 干净 venv 内 `python -m pytest -q`：47 项通过 |

## 2. 干净环境安装

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

安装必须使用 `requirements.txt` 中带环境标记的两行：

```
pyarrow==21.0.0; python_version < "3.14"
pyarrow>=23; python_version >= "3.14"
```

原因已实测：pyarrow 21.0.0 没有 cp314 wheel，在 Python 3.14 上会退化为源码编译并以 `cmake` 缺失失败；改成 3.14 使用 23 及以上后安装一次成功。numpy、pandas、scipy、scikit-learn 的固定版本都有 cp314 wheel，不需要放宽。

本机没有 3.11–3.13 解释器，因此“3.11–3.13 + 原始固定版本”这条路径未在本机复跑；README 中原写的 3.13.9 属于上一位成员的环境记录。

## 3. 最小读取入口

P02 的独立提交 `f6c6d93` 支持用 CSV 做最小读取。将实际数据集的 CSV 或带完整表头的样本放到下列输入路径，从仓库根目录运行，输出选用新的本地目录。

```sh
python -m steam_project.import_2021 --input data/raw/steam2021/steam_reviews.csv --out data/private/p02-smoke --max-source-rows 100
```

下方 Parquet 审计入口随 P01 提交 `32d18b3` 引入。在包含该提交的主分支上运行。复验时指定新的输出目录，可保留仓库中已经提交的汇总表。

```sh
python -m steam_project.audit steam2021 --input data/raw/steam2021 --out data/private/p02-parquet-audit
```

实测（全量 17 个分片、21,747,371 行、4,578,317,191 字节）：

- 耗时约 25 秒，峰值常驻内存 **4.9 GB**（Anaconda 3.14 环境实测，`/usr/bin/time -l` 的 maximum resident set size；干净 venv 内只跑过单分片，见下）
- 输出 6 个文件：`audit.json`、`apps.csv`、`playtime_bins.csv`、`years.csv`、`languages.csv`、`files.csv`
- 单个分片（约 29 万行）在干净 venv 内同样可读；该次运行的峰值内存统计只覆盖进程本身，未单独留档

分析入口（P05 之后使用）：

```sh
python -m steam_project.analysis --input <分析表.csv> --out <运行目录>
python -m steam_project.association --input <分析表.csv> --out <运行目录>
```

## 4. 资源与已知限制

- 全量审计需要 **至少 8 GB 空闲内存**；低于该值时应分片运行，不要一次 `read_table` 全部分片。
- 数据本身占 4.58 GB（parquet）或 7.77 GB（原始 zip）；分析表与运行目录另计。
- 本机 `~/.matplotlib` 不可写，matplotlib 会退化到临时缓存目录。需要出图时设置 `MPLCONFIGDIR`，例如 `export MPLCONFIGDIR=/tmp/mpl`。
- pip 的默认缓存目录在本机也不可写，安装时加 `--cache-dir /tmp/pipcache` 可避免告警。
- 12 月 9 日在 Windows x64、CPython 3.12.14 的新建 venv 中从 PyPI 安装项目依赖，`python -m pip check` 通过，pyarrow 21.0.0、pytest 9.2.0。P02 独立提交的 47 项测试全部通过。用完整的真实 CSV 前缀文件另跑一次，不加行数上限时读入 101 条，输出 101 条。Linux 环境待复验。
