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
