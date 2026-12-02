# CSV 参考关节筛选正式验收

状态：Verify 完成，A1–A7 通过（下述验证范围内）。用户明确授权：“授权进入正式 Verify”。依据为已批准 spec.md、interfaces.md、ADR 0021 和 plan.md；未修改验收标准。

## 最终版本与检查范围

本轮未修改生产代码、测试或 README；对 Implement 交付的最终文件做复核。源码、测试、README 及证据工具的 SHA-256 见 本报告下方的正式复核收据。转换脚本摘要为 `57d9fe5134046c6b50906300614834ef390cb7c392df65f347ffc56410bfc0a7`，与性能测量时相同。

交付涉及 `scripts/pace/csv_data_converter.py`、`tests/test_csv_data_converter.py`、README 和本任务文档。用户原有 X3mini 配置修改保持不动，SHA-256 与实施前相同。未修改实机原始数据、未启动 Isaac Lab 仿真、未提交/推送或写入 GitHub。

## 正式执行命令与结果

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 MPLBACKEND=Agg OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 .venv/bin/python -m pytest -q --tb=short tests/test_csv_data_converter.py tests/test_filter_chirp_data.py
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 .venv/bin/python .scratch/csv_reference_selection/verify_checks.py
.venv/bin/ruff check scripts/pace/csv_data_converter.py tests/test_csv_data_converter.py
.venv/bin/ruff format --check scripts/pace/csv_data_converter.py tests/test_csv_data_converter.py
git diff --check
```

- 最终专项：**91 passed、1 skipped**，35 条已有 `torch.jit.script` 弃用警告，20.24 s，退出 0。输出保存在 verify-tests.log。跳过用例为 `test_supplied_sample`，依赖的历史 X5 路径 CSV 不存在。
- 独立复核：退出 0；新增三个轮速缺必需字段探针均返回 1 且不生成输出；性能样本/哈希/源码结构核对通过。结果在 verify-checks.json / verify-checks.log。
- Ruff lint 通过；format 检查 2 files already formatted；`git diff --check` 退出 0。后者不检查未跟踪的新文档，未将其当作全部 Markdown 的格式验证。

## A1–A7 结果

| 标准 | 结论 | 证据与边界 |
| --- | --- | --- |
| A1 选择、顺序及值 | 通过 | 最终专项覆盖 `None`、`[]`、逆序子集、纯位置/纯速度/混合，核对列值、形状、dtype、打印声明和拟合加载；原变值测试覆盖不同时间行。审查实机连续片段 1500×12 的独立 CSV 比对证据。 |
| A2 缺失拒绝 | 通过 | 六种位置缺列/缺关节用例及声明顺序诊断用例通过；正式复核补充分别缺 `joint_dq`、`joint_dq_des`、轮反馈列的三次 main 调用，均具名报错且无输出。 |
| A3 未选关节与全局校验 | 通过 | 未选关节无效反馈、缺口、非法值和缺信号不影响所选结果；所选关节仍按原规则检查/裁剪。未知前缀、重复表头、错误行宽保留拒绝，原逐行循环 AST 与基线完全一致。 |
| A4 原有契约 | 通过 | 非法参考配置、时间网格、有限值、真实任务 CLI 路径、防覆盖、竞争写入及失败清理测试通过；`_number`、`_save` AST 与基线相同。 |
| A5 配置入口与文档 | 通过 | 参考声明经 `main` 配置入口控制选择；真实注册任务默认组的子进程 CLI 用例通过；同配置加载 PT 通过。README 已解释转换前配置、新字段、无旧列回退及轮数据示例前提，未新增 Hydra 支持。 |
| A6 性能 | 通过 | 校验最终脚本与测量脚本一致，审查计时边界与工作量，核对 7 对交替原始样本及每对张量摘要，独立复算两个中位数比值均 <= 1.05，详见下表。未重新执行不变版本的性能测量。 |
| A7 新列名 | 通过 | 新列映射至原 PT 字段；只有旧列时拒绝；新旧列值不同且并存时只读新列。时间与反馈列保持原名。实机归档的两套列并存案例也按新信号独立比对。 |

## 性能证据复算

复用了已批准 Implement 阶段执行的 本报告下方保留的七对测量收据，未删样本或扩大容限。审查 benchmark.py 确认：每侧预热一次，7 对独立进程串行交替，全量 10000 行/16 关节；数据行相同，仅四类信号表头按契约变化；解析、时间校验和保存计时，导入/准备/清理排除；进程 RSS 包含解释器和依赖。

| 指标 | 基线中位数 | 新实现中位数 | 独立复算比值 | 获批上限 |
| --- | --- | --- | --- | --- |
| 转换耗时 | 0.112803741 s | 0.112982306 s | 1.001582971 | 1.05 |
| 峰值 RSS | 802696 KiB | 803480 KiB | 1.000976708 | 1.05 |

耗时 MAD 为 0.000395 / 0.000697 s；单次波动已完整保留，不把中位数的约 0.16% 差异解释为显著退化或提升。此结论仅覆盖所定义转换工作量，不外推到 Python 启动、仿真吞吐或任意 CSV 规模。

## 实机证据及剩余边界

复核了 本报告下方的实机收据 和 real_csv_check.py，并核对源 ZIP 哈希未变。生产脚本仍与该次检查版本相同，未无理由重复读取/转换原始数据。

- 完整 `motor_test_1796196021210.zip` 中 CSV 共 16503 帧，第 1503 行存在内部反馈缺口，转换按原规则返回 1。这是预期拒绝，不声称整段转换成功。
- 缺口前另建的临时连续片段保留 1500 帧，位置实测/期望均为 `[1500,12]`，无轮速字段；直接与现有 `joint_q/joint_q_des` 列逐值相等，并通过相同配置的拟合加载器。归档含新旧信号两套列，未将旧列强行重命名或替代新值。
- 历史可选 CSV 用例仍跳过；对应的必需行为有合成测试与不同实机片段覆盖，未将跳过项记为通过。
- 未运行整段拟合、Isaac Lab 仿真或全仓无关测试。任务要求的离线转换契约与性能验收已完成，无未解决的实现偏差。

验收后用户已明确授权清理、提交及推送，发布记录见下文。

## 清理与发布记录

用户在正式验收后明确要求清理本次中间文件、规范化提交并推送。保留需求、研究、规格、接口、计划、验收及状态文档和 ADR；实施记录要点与原始测量收据归并到本报告。已删除一次性基线脚本、基准/核对脚本、重复 JSON、过程日志和本目录 Python 缓存。上文所列脚本命令为历史实际执行命令，清理后不再是可直接运行的入口；原始实现基线仍可从已记录 Git 提交恢复。

### 基线及实施收据

- 基线提交：`8c513e204d6a52535096b703b0019bfe05ee445b`；转换脚本 SHA-256：`ac9a96070058a765b06e16ee7975561194ba3b43bc39e76e0491897753edf4bf`。
- Python：`3.12.16 (main, Oct 26 2026, 14:08:45) [Clang 23.1.3 ]`；PyTorch：`2.11.0+cu130`。
- 用户 X3mini 配置 SHA-256：`5c171823ead133feab0602b20517419715997c11c6ab79dd87fdfb1f3367884c`（实施前后相同，保持本地未提交）。
- 实施基线专项 70 passed / 1 skipped（20.29 s）；实现专项 90 passed / 1 skipped（20.72 s），补充排序测试 1 passed（2.53 s）；正式验收统一重跑为 91 passed / 1 skipped（20.24 s）。均为同一组 35 条已有 PyTorch JIT 警告。
- 初次 Ruff 导入/行长诊断已修正。实机检查准备时曾发现归档新旧列并存，取消重命名并使用原始字节；后发现反馈缺口，明确拆分完整文件拒绝与连续片段成功两项证据。未调整生产校验规则。

### 七对性能原始测量

固定 2 个 OMP/MKL 线程、CPU 串行独立进程。行数据 SHA-256：`9735b676280a4ca64195a5acf4f786a59f3ae7a1094dd79b7bef9c153ba0ad1f`。基线/当前 CSV 的差异仅为已批准的新信号后缀。下表保留全部预热及样本，单位为秒和 KiB；RSS 包含解释器/依赖。

| 轮次 | 顺序 | 基线耗时 | 当前耗时 | 基线峰值 RSS | 当前峰值 RSS |
| --- | --- | --- | --- | --- | --- |
| 预热 | baseline → current | 0.132363653043 | 0.113304900005 | 803232 | 803416 |
| 1 | baseline → current | 0.112851802027 | 0.112851709942 | 803336 | 803036 |
| 2 | current → baseline | 0.112229235005 | 0.113679161994 | 802408 | 802884 |
| 3 | baseline → current | 0.112964892993 | 0.112982306047 | 802304 | 802948 |
| 4 | current → baseline | 0.115994403022 | 0.114752891008 | 802696 | 803744 |
| 5 | baseline → current | 0.112803741009 | 0.112808516016 | 802200 | 803624 |
| 6 | current → baseline | 0.112058956991 | 0.118297665962 | 803364 | 803480 |
| 7 | baseline → current | 0.112409216934 | 0.112266316079 | 803428 | 803568 |

### 实机与最终文件摘要

- 原始 ZIP SHA-256：`d903186f2483be67631957121f8759aa5d3f284064a1f3bfb7da15a56d5e725a`；归档内 CSV SHA-256：`d08acccb71b63be4c252f9ee389eed152f043622f0556f4073bcf5ea48369a70`。完整文件 16503 帧，第 1503 行反馈缺口退出 1；前缀测试输入 1501 帧、保留 1500 帧。
- 独立正式复核检查了 7 对次序和输出张量摘要、中位数比值、用户配置/ZIP 哈希以及逐行循环、`_number`、`_save` 的 AST 不变；3 个轮速必需字段缺失探针全部退出 1 且无输出。
- 验收时 `scripts/pace/csv_data_converter.py` SHA-256：`57d9fe5134046c6b50906300614834ef390cb7c392df65f347ffc56410bfc0a7`。
- 验收时 `tests/test_csv_data_converter.py` SHA-256：`6d0d04cb84e433ff0743442281fdc20f1cd615215d0d64dde5de760f42b5fe6d`。
- 验收时 `README.md` SHA-256：`d214e067efd5b375e68b5c78e7ba8006e115a1b9c6680937c262d64c811dafd0`。

### 提交前隔离检查

用户新增的本地修改不属于本次交付：X3mini 刚度/参考组配置，以及 sample_period.py 的绝对时间容差 `1e-4 → 1e-3`。两者保持原样、不暂存。隔离工作树以原 HEAD 加本次暂存补丁构成，设置其 src 为 PYTHONPATH，链接本地数据和未跟踪 USD 资产，仅用于只读检查。

- 隔离快照专项 pytest：91 passed / 1 skipped，35 条已有警告，20.30 s。采用上文相同 pytest 命令，增加隔离 src 的 PYTHONPATH；运行的时间容差来自待提交快照。
- 按 CONTRIBUTING.md 执行 `pre-commit run --all-files`；所有适用 hook 通过，broken-symlinks 因无适用文件跳过。首轮缺失隔离目录资产已通过指向现有资产的临时链接解决；Black 的两处测试格式调整已应用，独立 AST 比较相等，未改变测试逻辑。
- 发布采用仓库 hook 指定的 Black 格式；之前 Ruff format 结果作为历史验收记录保留，不要求两个格式化器互相覆盖。转换器生产文件与性能验收版本逐字节一致。
- 本文是提交内的发布前收据；最终 commit SHA 和远程更新以 Git 历史及本轮回复为准。
- 发布时测试文件 SHA-256（Black 格式化后）：`c3fdb05d58797c0aff39c80fad8f6d08f0723f5a40ff3d1a3f53fb1e6154dddd`。
