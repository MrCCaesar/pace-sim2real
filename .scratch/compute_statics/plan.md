# 辨识参数分组统计实施计划

状态：Approved；用户在 Plan 交接后回复“批准”，批准 T1–T3 并授权 Implement。Verify 仍需另行批准。

## 已确认事实与边界

- 按已批准的 R1–R6、S1–S5、A1–A6 执行，不更改统计口径或公开契约。
- 生产修改限定于 `scripts/pace/compute_statics.py`，新增 `tests/test_compute_statics.py`，补充 README；工作记录保存在本目录。
- 保留所有无关已有修改，包括 X3mini 配置、sample_period、CSV 测试及记录、`scripts/newton_sim.py`。不提交、推送或操作 GitHub Issue。
- 顺序执行 T1 → T2 → T3；本计划不要求并行代理。

## 有界任务

| 任务 | 工作与完成标准 | 文件 | 依赖 / 验收 |
| --- | --- | --- | --- |
| T1 参数统计入口 | 移除统计脚本内不再使用的绘图/单结果复制逻辑；完成已批准 `compute_statistics` 接口及逐文件 CPU 加载、格式/有限性/集合校验、后缀聚合、float64 总体统计和共享 delay 报告；提供有意义的函数级测试 | `scripts/pace/compute_statics.py`、`tests/test_compute_statics.py` | 无；A2、A3、A4 的数据路径 |
| T2 CLI 与目录选择 | 实现既定参数、当前/历史路径优先级、最新有效目录、文件筛选及排序、完整成功表格与错误退出；用临时目录和子进程覆盖实际 CLI 行为 | 同上 | T1；A1、A3、A4 |
| T3 文档与实施自检 | 在 README 离线诊断附近补充用法、方差及跳过 delay 的说明；执行专项测试和静态检查，运行用户指定真实数据命令并独立核对结果；同步实施证据和阶段状态 | `README.md`、本目录的 `implementation.md`、`status.md` | T2；A5、A6；汇总 A1–A4 |

### T1 的测试义务

- 使用两份文件、每份两个同后缀关节，值 `[1, 3]` 和 `[5, 7]`；断言合并结果为 count=4、mean=4、variance=5、max=7、min=1，且乱序名称不改变结果。覆盖单值方差 0。
- 覆盖多个参数/后缀、可选 friction_ratio、轮关节没有 encoder_bias、delay 跳过、重复/重叠后缀以及大小写敏感匹配。
- 用参数化用例覆盖 v2/v3、无效 schema（包括 bool）、重复/非法名称、长度与维度错误、非浮点/非有限输入、入选集合缺少/新增、空路径列表/重复路径/空后缀/无匹配后缀及非有限归约结果。
- 断言错误包含文件或后缀；未入选参数集合差异不影响有效统计，但无效未入选字段仍被校验。使用合成数据避免绑定私有日志。

### T2 的测试义务

- 临时目录包含匹配文件、`best_result.pt`、无关文件、嵌套文件及伪装为 `.pt` 的目录，核对只选择直接匹配的文件。
- 覆盖当前根优先、历史回退、显式目录、最新目录与并列时间、PACE_ROOT、命名空间、非法路径以及选定文件无效时不回退。
- 检查输出列名、顺序、count、总体方差提示、delay 提示、返回码；错误运行不输出部分表格。
- 至少通过真实子进程执行一次成功 CLI、一次失败 CLI 及 `--help`；不会导入仿真或启动图形。

### T3 的检查命令（待 Implement 执行）

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short tests/test_compute_statics.py
.venv/bin/python -m ruff check scripts/pace/compute_statics.py tests/test_compute_statics.py
.venv/bin/python -m ruff format --check scripts/pace/compute_statics.py tests/test_compute_statics.py
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python scripts/pace/compute_statics.py --task Isaac-Pace-Sevnce-X3mini-v0 --folder_name best_results
git diff --check
```

专项测试同时覆盖脚本导入与独立 CLI，不为仅删除本脚本内重复代码而扩大到仿真测试。若发现跨模块影响，再记录原因并追加必要检查。

实际数据自检使用独立标准库 `statistics.mean`、`statistics.pvariance`、`min`、`max` 对原始值复算，核对报告和 CLI 表格的 19 行、每行 12 值。内部结果比较容差为 rtol=1e-12、atol=1e-12；CLI 十位有效数字比较容差为 rtol=1e-9、atol=1e-12。用运行前后 SHA-256 核对三个输入文件未变化。上述容差仅具体化 S4 输出精度与 A5，不更改计算定义。

`implementation.md` 在 Implement 开始时创建，记录精确命令、退出状态、测试数量、失败与修复，以及真实数据复算结果；本阶段不预填通过结果。

## Verify 交接（需另行批准）

T1–T3 完成后先报告实施自检和剩余风险，等待用户明确批准 Verify。进入 Verify 后创建 `verification.md`：

1. 核对最终变更范围和批准契约，逐项映射 A1–A6。
2. 复核专项测试与静态检查；最终版本有变化时重新执行受影响检查，否则引用已记录的精确命令与结果。
3. 复核真实 CLI、独立数值比较及输入哈希，必要时重跑短程 CPU 检查。
4. 如实报告失败或偏差；不自行变更契约以使验收通过。

## 假设、开放问题与建议

- 假设 `.venv` 中已安装的 torch、pytest、ruff 可用；如缺少开发工具，先报告环境限制，不扩大依赖或启动仿真。
- 实际数据来自本地日志，不作为仓库测试必需附件；合成测试提供可重复的回归覆盖。
- 无新的设计决策待定；T1–T3 的任务划分及上述实施顺序已批准。
- 按批准计划进入 Implement；不会将该批准解释为 Verify、提交或推送授权。

## 交付后清理

用户在 Verify 通过后授权清理并本地提交。计划中 implementation.md 的实施记录已并入 verification.md；一次性探针及重复输出在保留关键证据后删除，不改变批准的任务或接口。

---

## 演进实施计划：将统计结果保存至指定 CSV 文件（Approved，2026-12-09）

状态：Approved（用户在 Plan 交接后回复“授权进入 Implement”，批准 T4–T6 并授权 Implement；Verify 仍需另行批准）。

### 已确认事实与边界

- 严格按已批准的 S6–S8 与演进接口契约实施；不修改 `_load_parameters`、`compute_statistics`、`_result_files`、`_resolve_run` 的输入读取、校验与统计计算逻辑。
- 生产修改限定于 `scripts/pace/compute_statics.py`，测试修改限定于 `tests/test_compute_statics.py`，文档修改限定于 `README.md`；阶段记录保存在本目录。
- 不触碰工作区中已有的无关未提交改动（`.scratch/csv_reference_selection/*`、`x3mini/env_cfg.py`、`sample_period.py`、`test_csv_data_converter.py`、`scripts/newton_sim.py`）；不自动提交、推送或操作 GitHub Issue。
- 按顺序执行 `T4 → T5 → T6`，无需并行代理。

### 有界任务（T4–T6）

| 任务 | 工作与完成标准 | 文件 | 依赖 / 验收 |
| --- | --- | --- | --- |
| T4 CSV 路径校验、导出函数与 CLI 集成 | 仅使用标准库 `csv`、`io`，新增 `_validate_output_path`（拒绝空串、尾 `/` 或 `\`、非 `.csv` 扩展名、裸 `.csv` 及 `os.path.lexists` 已存在路径）、`write_statistics_csv`（UTF-8 BOM + `csv.excel` + 固定 5 行元信息 + 空行 + 7 列完整 float64 统计表、先内存序列化再 `mkdir(parents=True, exist_ok=True)`、再 `open("x")` 独占写入并在写失败时仅清理本次新建文件），并在 `main()` 集成 `--output` 与单行 `Saved CSV: <path>` 提示，未传时完全保留原 stdout | `scripts/pace/compute_statics.py` | 无；A7、A8、A9 核心实现 |
| T5 CPU 回归与边界单元测试 | 保留全部既有 44 项测试零删减；新增面向 A7–A9 的函数级、CLI 级及子进程级 CPU 测试，覆盖 Excel 兼容编码/换行/引号转义、完整 float64 精度、空/非空跳过共享参数、多级自动建目录、已存在文件/目录/符号链接防覆盖、非法路径、统计失败不建目录不落盘及中途写失败清理半成品 | `tests/test_compute_statics.py` | T4；A7、A8、A9 |
| T6 文档同步与实施自检 | 在 `README.md` 统计小节补充 `--output` 用法与 CSV/防覆盖说明；在 CPU 上运行全量专项测试、Ruff 检查、真实三份结果文件临时目录导出核验（26 行、输入 SHA-256 不变）与 `git diff --check`；同步 `status.md` 交接等待 Verify 批准 | `README.md`、`.scratch/compute_statics/status.md` | T5；A10；汇总 A7–A9 |

### T5 的测试义务

- **CSV 格式与内容（A8）**：
  - 核对输出原始字节以 UTF-8 BOM（`b"\xef\xbb\xbf"`）开头、行尾为 `\r\n`；
  - 经 `encoding="utf-8-sig", newline=""` 用 `csv.reader` 解析：前 5 行依次为 `run`、`file_count`、`files`、`variance_definition`、`skipped_shared_parameters`，第 6 行为 `[]`，第 7 行为 `["group", "parameter", "count", "mean", "variance", "max", "min"]`，第 8+ 行与 `compute_statistics()` 输出逐项一致；
  - 覆盖多文件 `files` 字段含逗号时的引号转义（`csv.reader` 解析后仍为单列）、含非 ASCII/中文路径、`skipped_shared_parameters` 非空与为空两种情况（为空时保留第 5 行且值列为 `""`）；
  - 构造需超过 10 位有效数字的 float64 统计结果（如三分之一方差/均值），验证 CSV 写出完整 float64 精度且未经 `.10g` 截断；
  - 覆盖自动创建多级不存在父目录、大小写不敏感 `.CSV` 后缀与 `~` 展开；
  - 覆盖成功保存时 stdout 严格等于 `Saved CSV: <output_path>\n`（不含旧版 `Run:`/`Files`/`Variance:`/统计表文本），未传 `--output` 时既有 44 项测试全部通过（A7）。
- **防覆盖与错误边界（A9）**：
  - 目标路径已存在普通文件（确认返回码 2、空 stdout、stderr 含错误信息且原文件内容字节未变）；
  - 目标路径为已存在同名目录、已存在符号链接及悬空符号链接（确认报错且不创建悬空目标）；
  - 参数化非法 `--output`：`""`、`out.csv/`、`out.csv\\`、`out.txt`、`out.pt`、`.csv`；
  - 父路径被已有普通文件阻塞（如 `blocker/out.csv`）；
  - 输入文件缺失/校验失败/参数集合不一致时，指定的缺失父目录不会被创建、目标 CSV 不会被写出；
  - 模拟 `open("x")` 成功后写入抛 `OSError`，确认清理了本次新建半成品文件且错误向上传播（CLI 返回 2、空 stdout）。
- **真实子进程 CLI（A7–A9）**：
  - 子进程执行 `--output <tmp>/nested/stats.csv` 返回 0，验证单行 stdout 与 CSV 内容；
  - 对同一路径再次执行子进程返回 2，验证空 stdout、stderr 报错且已有 CSV 内容不变；
  - `--help` 输出包含 `--output`。

### T6 的检查命令（待 Implement 批准后执行）

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short tests/test_compute_statics.py
.venv/bin/python -m ruff check scripts/pace/compute_statics.py tests/test_compute_statics.py
.venv/bin/python -m ruff format --check scripts/pace/compute_statics.py tests/test_compute_statics.py
git diff --check
```

以及针对 `logs/pace-sim2real/Isaac-Pace-Sevnce-X3mini-v0/best_results` 三份真实文件的短程 CPU 导出核验：导出至临时目录（不写入仓库工作树），校验 26 行结构（5 元信息 + 1 空行 + 1 表头 + 19 行 `count=12` 数据、`skipped_shared_parameters=delay`）、与 `compute_statistics()` 全精度一致，并核对输入文件前后 SHA-256 不变。

### Verify 交接（需另行批准）

T4–T6 完成后汇报实施结果、精确命令输出与剩余风险，等待用户明确批准 **Verify** 后再复核并追加正式验收记录至 `verification.md`。

### 假设与开放问题

- 假设 `.venv` 中既有 `torch`、`pytest`、`ruff` 与真实测试数据目录仍可用；若缺失则如实报告。
- 无开放设计或计划问题；待用户批准 T4–T6 后进入 Implement（此批准不包含 Verify、提交或推送授权）。
