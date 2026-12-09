# 辨识参数分组统计正式验收

状态：Verify 完成，A1–A6 全部通过。用户在 Implement 交接后回复“批准”，授权正式验收。

验收依据为批准的 [spec.md](spec.md) A1–A6 和 [interfaces.md](interfaces.md)。本阶段核对最终源码、既有测试和真实数据证据，补查 CLI 错误出口和真实单后缀选择；未修改生产实现或测试文件。

## 验收矩阵

| ID | 结果 | 证据 |
| --- | --- | --- |
| A1 | 通过 | `test_cli_filters_files_and_prints_complete_report`、`test_root_precedence_and_latest_matching_run`、`test_expanduser_and_default_task_and_groups` 覆盖筛选、优先级、历史回退、最新目录、命名空间、PACE_ROOT 和默认值；最终源码与之相符 |
| A2 | 通过 | `test_pool_all_instances_and_joints_despite_different_orders`、`test_parameters_suffixes_shared_delay_and_singletons`、`test_float64_reduction_and_overflow` 核对跨实例跨关节合并、乱序、总体方差、单值组和 float64 归约 |
| A3 | 通过 | 后缀/共享参数专项测试与实际 CLI 输出确认 friction_ratio 入选、WHEEL 无 encoder_bias、delay 跳过提示、重复后缀去重和重叠匹配；本轮真实 WHEEL-only 命令得到 4 行、各 12 值 |
| A4 | 通过 | 原有输入校验及 CLI 测试，加本轮 10 类 CLI 拒绝用例：无文件、空后缀、无匹配后缀、损坏文件、无效版本、非法名称、错误形状、非有限值、参数集合差异、统计溢出；均退出 2，带原因且 stdout 为空 |
| A5 | 通过 | 实施阶段独立标准库复算 19 行、各 12 值通过；本轮真实 WHEEL 子集与复算证据逐行一致，三文件 SHA-256 与实施阶段及本轮运行前后完全相同 |
| A6 | 通过 | README 给出指定任务命令、统计口径及限制；工具调用与源码均为 CPU；现有用户改动未编辑，未启动仿真 |

上述测试位于 [tests/test_compute_statics.py](../../tests/test_compute_statics.py)；真实数据及一次性检查的关键证据已归并至下文。用户要求清理中间文件后，删除重复 JSON、文本输出和临时探针。

## 精确命令及结果

最终生产脚本和测试在上一阶段最后一次检查后未改动，按批准计划引用有效结果，不重复整个专项测试集：

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short tests/test_compute_statics.py
.venv/bin/python -m ruff check scripts/pace/compute_statics.py tests/test_compute_statics.py
.venv/bin/python -m ruff format --check scripts/pace/compute_statics.py tests/test_compute_statics.py
```

结果：pytest 退出 0，44 passed in 4.21s；Ruff 检查和格式检查均退出 0。实施首轮为 42 通过、2 失败：浮点方差精确相等断言、有效样例误用整型张量。修正测试容差及样例 dtype 后，第二轮 44 通过（4.17 秒），最终变量命名调整后 44 通过（4.21 秒）。首次 Ruff 发现 4 处行长/格式问题，经格式化后通过。

本轮执行过的一次性验收命令（探针在用户要求清理中间文件后移除）：

```sh
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python .scratch/compute_statics/verify_cases.py
```

结果：退出 0；10 个 CLI 拒绝案例全部通过；实际子进程运行以下命令，退出 0、stderr 为空、输出四项 WHEEL 参数各 12 值：

```sh
.venv/bin/python scripts/pace/compute_statics.py --task Isaac-Pace-Sevnce-X3mini-v0 --folder_name best_results --joint_groups WHEEL
```

探针固定 `PACE_ROOT` 为当前仓库，`OMP_NUM_THREADS=1`、`MKL_NUM_THREADS=1`；每个子进程超时 30 秒。10 个拒绝用例均为退出码 2、stdout 为空，并检查对应的文件名、后缀或错误原因。关键输入及交付文件哈希归并如下。

## 变更范围与限制

- 交付：统计脚本、专项测试、README 说明，及 `.gitignore` 的单个测试例外；本目录保存各阶段文档和复核材料。Verify 交接时未提交、暂存或推送，未创建/修改 Issue；随后用户明确授权清理和本地提交，未授权推送。
- 本次 Verify 只新增验收脚本/证据并同步阶段文档，没有改变生产代码。
- 同型号、同辨识流程和可比较单位仍为输入假设；只校验参数，不核验完整轨迹配对或所有 settings 一致性。这与批准范围一致。
- 未运行全库测试、仿真或训练。可选 Pyright 在实施阶段因未安装而未执行，不将 Ruff 结果视为类型检查通过。
- 无未解决验收失败、开放设计问题或需推迟的实现任务。下一步可直接按 README 命令使用；不需要额外实施阶段。

## 输入与证据摘要

环境为 torch 2.11.0+cu130。三份结果均为 v2，params 为 shape (77,) 的 float32 张量，名称唯一且数值有限；每文件 HAA/HFE/KFE 各四个关节、五类参数，WHEEL 四个关节、四类参数，另有共享 delay。

实施阶段执行过 `OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python .scratch/compute_statics/check_real_data.py`（一次性探针已清理），调用默认后缀的真实 CLI，得到 19 行、各 12 值。逐项与标准库 mean/pvariance/min/max 比较，内部结果容差 rtol=1e-12、atol=1e-12，CLI 容差 rtol=1e-9、atol=1e-12；全部通过，退出 0。输入 SHA-256 在实施前后及 Verify 前后相同：

| 文件 | SHA-256 |
| --- | --- |
| `best_result_x3_001.pt` | `5a2ee1fd2aab927fbb5765097def690c68cdafe00ec826a1fad1e787d9800452` |
| `best_result_x3_002.pt` | `f7374bba82546afe34a0445ec3d0124d483885eae68aeca6bddd3c60b2885923` |
| `best_result_x3_003.pt` | `a3a3ef0a08133d1606cb948f35578ef0b40ca7dcbcf5d56dfdb0f4d418aef98c` |

Verify 的 WHEEL-only 实际输出：

```text
group parameter count mean variance max min
WHEEL armature 12 0.01975761633 5.164093484e-06 0.02377461083 0.01704251207
WHEEL damping 12 0.03766171883 0.00132826578 0.100423485 0.0001892149448
WHEEL friction 12 0.5174059371 0.02571760895 0.9718858004 0.3101617098
WHEEL friction_ratio 12 0.9462933987 0.003722054368 0.988766551 0.7606960535
```

验收版本的生产脚本与测试哈希（清理时再次核对未改变）：

- `scripts/pace/compute_statics.py`：`1102ee39b2facd73382bf343078ed1ff4ed22da055a1bce34b575f0209d333a2`
- `tests/test_compute_statics.py`：`f0e0020bab35373db44ba9782020da334b786a8c4dce0df11c58ba91dc85276a`
- `README.md`：`e37bf3ed34405711387f24b7e52d66bdfd4debd068936db936b1c53cda83cd1b`
- `.gitignore`：`6fef8a4879c7794e2d61c9c4becf8b6de47848d76808d926f3ab793bb2465f12`

## 清理与提交授权

用户明确要求“清理中间文件，规范化提交本次代码修改”。保留 requirements、research、spec、interfaces、plan、status、verification 七份阶段记录；实施记录、三份 JSON、一次文本输出和两份探针的必要证据合并到本文后清理。统计脚本、测试及 README 内容未因清理改变。额外清理本任务生成的 Python 缓存及 `/tmp/compute_statics-before-implementation.py` 备份。

## 提交前检查

本次完整 pre-commit 首轮仅 Flake8 SIM904 失败，原因是测试先构造字典再赋动态键；已改为字典内直接赋值，测试含义及生产实现不变。复跑以下命令均退出 0：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -m pytest -q -p no:cacheprovider --tb=short tests/test_compute_statics.py
.venv/bin/pre-commit run --files .gitignore README.md scripts/pace/compute_statics.py tests/test_compute_statics.py .scratch/compute_statics/requirements.md .scratch/compute_statics/research.md .scratch/compute_statics/spec.md .scratch/compute_statics/interfaces.md .scratch/compute_statics/plan.md .scratch/compute_statics/status.md .scratch/compute_statics/verification.md
```

专项测试 44 passed in 4.10s。适用的全部提交检查通过，包括任务组织、Ruff、Black、Flake8、许可证、空白/文件结束、合并冲突、大小写冲突、大文件、私钥、调试语句、pyupgrade、codespell；无适用文件的检查明确 skipped。

等价规范化后的测试 SHA-256：`fc59425d8c6ac8f872c1595a180635b05c87e162fd190887a8a56c54fa48ab40`；上文 Verify 时的哈希作为历史记录保留。生产脚本哈希未变化。

---

## 演进正式验收：将统计结果保存至指定 CSV 文件（2026-12-09）

状态：Verify 完成，**A7–A10 全部通过**（同时保持既有 A1–A6 零回归）。用户在 Implement 交接后回复“进入”，授权正式验收。

验收依据为已批准的演进规格 [spec.md](spec.md)（S6–S8、A7–A10）与演进接口契约 [interfaces.md](interfaces.md)。本阶段核对最终差异、引用 T6 后未再改动的全量专项测试与 Ruff 检查结果，并执行独立标准库复算及真实数据 CSV 导出子进程探针；本阶段未修改生产脚本、测试或 README。

### 演进验收矩阵（A7–A10）

| ID | 结果 | 证据 |
| --- | --- | --- |
| A7 | 通过 | 既有 44 项 CPU 回归测试全部通过，合计 58 passed；`test_cli_subprocess_success_failure_and_help` 确认 `--help` 包含 `--output`；本轮真实数据无 `--output` 子进程命令（WHEEL 子集）输出既有 9 行完整终端文本报告；最终 diff 确认 `_load_parameters`、`compute_statistics`、`_result_files`、`_resolve_run` 零改动 |
| A8 | 通过 | `test_cli_output_csv_format_precision_metadata_and_parent_creation`、`test_write_statistics_csv_without_skipped_shared_and_expanduser` 与 `test_cli_subprocess_output_csv_success_and_no_overwrite` 覆盖 UTF-8 BOM、`\r\n` 行尾、多文件逗号引号转义、非 ASCII/中文路径、空/非空 `skipped_shared_parameters`、多级缺失父目录自动创建、`.CSV` 大小写不敏感、`~` 展开、>12 位有效数字的完整 float64 精度及单行 `Saved CSV: <path>` stdout 提示 |
| A9 | 通过 | `test_cli_output_invalid_path_rejected_without_writing`（8 类非法路径：空串、`out.csv/`、`out.csv\`、`out.txt`、`out.pt`、`.csv`、`sub/.csv`、`.CSV`）、`test_cli_output_existing_file_dir_symlink_and_blocked_parent_refused`（已存在文件/目录/有效符号链接/悬空符号链接/被普通文件阻塞的父路径）、`test_cli_output_input_failure_does_not_create_parent_or_csv`、`test_write_statistics_csv_cleans_up_partial_file_on_write_error` 及本轮真实数据二次写入同路径探针均退出码 `2`、空 stdout、原文件字节不变且不残留目录或半成品 |
| A10 | 通过 | 本轮独立 CPU 探针对 `logs/pace-sim2real/Isaac-Pace-Sevnce-X3mini-v0/best_results` 三份真实文件导出全组（26 行 = 5 元信息 + 1 空行 + 1 表头 + 19 行 `count=12`，`skipped_shared_parameters=delay`）与 WHEEL-only（11 行）CSV；所有 19 行统计值与独立标准库 `statistics.mean` / `statistics.pvariance` / `max` / `min` 在 `rtol=1e-12, atol=1e-12` 内完全一致；输入文件前后 SHA-256 不变；[README.md](../../README.md) 已同步补充 `--output` 用法；全部验证仅在 CPU 运行，工作区无关改动未触碰 |

### 精确命令及结果

最终生产脚本与测试自实施自检后未改动（仅 1 行测试格式化调整后重跑全量通过），引用有效精确命令及结果：

```sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short tests/test_compute_statics.py
.venv/bin/python -m ruff check scripts/pace/compute_statics.py tests/test_compute_statics.py
.venv/bin/python -m ruff format --check scripts/pace/compute_statics.py tests/test_compute_statics.py
git diff --check
```

- `pytest`：退出码 `0`，**58 passed in 5.92s**（44 项基线 + 14 项新增/参数化用例）。
- `ruff check`：退出码 `0`，`All checks passed!`。
- `ruff format --check`：退出码 `0`，`2 files already formatted`。
- `git diff --check`：退出码 `0`，无问题。

本轮 Verify 独立 CPU 探针（内联 `OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python`，导出至 `tempfile.TemporaryDirectory`，不残留临时文件）：

- 退出码 `0`，输出 `VERIFY_PROBE_OK`。
- 核对真实目录 `logs/pace-sim2real/Isaac-Pace-Sevnce-X3mini-v0/best_results` 中 3 个文件导出 26 行全量 CSV 与 11 行 WHEEL CSV、二次同路径拒写（退出码 2、原字节不变）、无 `--output` 回归 9 行终端报告、以及独立标准库 `statistics.mean`/`pvariance`/`max`/`min` 逐行复算（`rel_tol=1e-12, abs_tol=1e-12`）。

### 输入与交付文件 SHA-256

三份真实输入文件运行前后 SHA-256 完全一致（注：当前本地 `best_results/` 中的输入文件名为 `best_result_001.pt`–`best_result_003.pt`，与早期基线时的 `best_result_x3_*.pt` 不同）：

| 文件 | SHA-256 |
| --- | --- |
| `best_result_001.pt` | `34b0e2d42ccfaa775253ad1432d8688d77ecd8e1655a2f44169c5f151413550a` |
| `best_result_002.pt` | `981da3b1b630867f4be54e9739a5a8e1bd1c02f6dc972cc51fec484c38d46b4b` |
| `best_result_003.pt` | `29c192aa80045767aedb192089f5dd5daf9ab76be6228cf2c3956844315157fc` |

验收版本交付文件 SHA-256：

- `scripts/pace/compute_statics.py`：`e8d798f08acf05b57525a98360c6d5cd89ec11b2f32d336540c6fee2fbe79b6f`
- `tests/test_compute_statics.py`：`225e585b4db80146aad899dd33512f1df8f58793004fa5df33aee66bdd6bb707`
- `README.md`：`5368ba6950d14c9e8cb1022779c8b9705f65228063ecbe7058eb0ed9c5caf08f`

### 范围与限制

- 变更限定于 `scripts/pace/compute_statics.py`（+58 / -1）、`tests/test_compute_statics.py`（+198）、`README.md`（+11）及 `.scratch/compute_statics/` 阶段文档；工作区原有其他未提交改动均未触碰。
- 未在当前无界面 Linux 环境实际启动 Microsoft Excel 客户端打开 CSV（已通过 UTF-8 BOM、`csv.excel` CRLF 与 RFC-4180 引号转义的字节级与解析级校验验证 Excel 兼容性）；未运行全仓库测试或 Isaac Lab 仿真。
- 无未解决验收失败、偏差或遗留任务。

### 演进提交前检查

用户明确授权“运行 pre-commit 并仅提交本次相关文件并推送到远程”。对本次 10 个相关文件运行：

```sh
.venv/bin/pre-commit run --files README.md scripts/pace/compute_statics.py tests/test_compute_statics.py .scratch/compute_statics/requirements.md .scratch/compute_statics/research.md .scratch/compute_statics/spec.md .scratch/compute_statics/interfaces.md .scratch/compute_statics/plan.md .scratch/compute_statics/status.md .scratch/compute_statics/verification.md
```

全部适用检查一次性通过（退出码 `0`）：Isaac Lab task organization、Ruff、Check source license notice、black、flake8、trim trailing whitespace、detect destroyed symlinks、check for added large files、check for merge conflicts、check for case conflicts、fix end of files、check that scripts with shebangs are executable、detect private key、debug statements (python)、pyupgrade、codespell；无适用文件的检查均显示 Skipped。生产脚本、测试与 README 的 SHA-256 与上文验收版本一致。
