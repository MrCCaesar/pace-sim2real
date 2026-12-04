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
