# 辨识参数分组统计研究

状态：研究阶段已审阅批准；用户授权进入 Specify。明确获批的建议为总体方差、共享 delay 跳过提示、输出后缀/参数/count 和四项统计；其余建议仍为 Proposed，以随后批准的规格为准。不构成 Plan 或实现授权。

## 已确认事实

以下源码观察为实施前的研究快照；原脚本的问题已在后续实施修复，原行号仅作历史定位。

- R1–R4 要求汇总目标目录全部 `best_result_*.pt`，将各实例、各后缀匹配关节的原始参数值合并后统计，不先求实例均值。[需求](requirements.md)
- 产出端按 `parameter_names` 与一维 `params` 一一对应保存；机械参数为 `armature:<joint>`、`damping:<joint>`、`friction:<joint>`，仅腿关节有 `encoder_bias:<joint>`；启用独立动态摩擦时还有 `friction_ratio:<joint>`。共享参数名为裸字符串 `delay`。[产出代码](../../src/pace_sim2real/optim/cma_es.py)（`_result`，337–368 行）
- `delay` 是候选延迟，实际应用 `floor(delay)` 个物理步，秒值再乘 `settings["dt"]`；不能把候选值当秒数，也不能复制到每个关节组。[产出代码](../../src/pace_sim2real/optim/cma_es.py)（339、359–361、446 行）
- 主结果保存为已评估最佳候选 `best_result.pt`，不是优化分布均值；本任务读取的带实例后缀文件是用户指定输入，不需要改动生产端命名。[产出代码](../../src/pace_sim2real/optim/cma_es.py)（263–278、463–465 行）、[ADR 0010](../../adr/0010-paired-evaluated-fit-results.md)
- 已有 v2 表示全量结果，v3 承载部分关节或纯速度结果；统计功能不需要改变结果 schema。[ADR 0013](../../adr/0013-partial-fit-result-version.md)
- 当前统计脚本仍是未完成代码：295 行循环无函数体；读取未定义 CLI 属性（`mean_name` 等）；`multi_bots_group_values` 未定义；嵌套列表未初始化；对 `delay` 无条件 `split(":")` 会失败。以上为静态阅读发现，未运行该脚本。[统计脚本](../../scripts/pace/compute_statics.py)（263–320 行）
- 现有 `_resolve_run` 优先 `logs/pace-sim2real/<task>`，再回退 `logs/pace/<task>`；支持 `PACE_ROOT` 和去除 task 命名空间；无目录参数时按目录修改时间选择满足条件的最新目录。但条件是具体文件名存在，直接沿用 `best_result.pt` 条件不满足 R1 的通配输入契约。[统计脚本](../../scripts/pace/compute_statics.py)（212–233、287–292 行）、[绘图入口](../../scripts/pace/plot_trajectory.py)（212–233、263–281 行）
- 统计脚本现有 `load_result` 与绘图入口均在 CPU 上加载 v2/v3，并校验时间、轨迹、参数、误差等。它不是只读参数的加载器；校验完整名称重复和参数完整集合的先例在回放工具中，但回放校验还依赖任务/后端语义。[统计脚本](../../scripts/pace/compute_statics.py)（112–182 行）、[回放工具](../../src/pace_sim2real/utils/fit_replay.py)（149–180 行）
- 现有绘图测试覆盖当前/历史目录、命名空间、无效配对结果和 v3 纯速度结果；搜索未找到统计脚本专用测试。现有测试不能证明新统计正确。[测试源码](../../tests/test_mixed_collection_fit.py)（942–1020、1077–1107 行）

## 真实输入检查

主代理顺序执行 CPU 只读检查，证据见 [输入核查记录](verification.md#输入与证据摘要)。未执行统计功能验收。

| 输入 | schema / 参数张量 | 关节参数布局 |
| --- | --- | --- |
| `best_result_x3_001.pt`、`best_result_x3_002.pt`、`best_result_x3_003.pt` | 均为 v2、float32、shape `(77,)`，值有限且名称唯一 | 每文件 HAA/HFE/KFE 各 4 个关节 × 5 类参数；WHEEL 4 个关节 × 4 类参数；另有 1 个共享 delay |

因此默认四个后缀合并后应有 **19 个“后缀 × 参数”组合，每组合 12 个原始值，共 228 个关节参数值**；没有 WHEEL × encoder_bias。这个计数由实际输入布局推导，尚未验证最终统计输出。[检查证据](verification.md#输入与证据摘要)

可在仓库根目录用以下短命令复核关键布局（与已完成检查同样采用 CPU、单线程、逐文件加载；此摘录不是生产实现）：

```sh
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python - <<'PY'
from collections import Counter
from pathlib import Path
import torch
folder = Path("logs/pace-sim2real/Isaac-Pace-Sevnce-X3mini-v0/best_results")
for path in sorted(folder.glob("best_result_*.pt")):
    result = torch.load(path, map_location="cpu", weights_only=True)
    names, values = result["parameter_names"], result["params"]
    counts = Counter()
    for name in names:
        kind, sep, joint = name.partition(":")
        for suffix in ("HAA", "HFE", "KFE", "WHEEL"):
            if sep and joint.endswith(suffix):
                counts[suffix, kind] += 1
    print(path.name, result["schema_version"], tuple(values.shape), values.dtype,
          bool(torch.isfinite(values).all()), len(set(names)) == len(names), dict(counts))
    print("shared:", [name for name in names if ":" not in name])
    del result, values
PY
```

首次检查输出尝试直接 JSON 序列化完整 `settings`，因其中含 Tensor 而失败；调整为元数据输出后成功。这是检查输出工具的问题，不是结果文件无效的证据。

## 已安装 API 证据与统计口径

- 本地安装版本为 `torch 2.11.0+cu130`。[本地版本源码](../../.venv/lib/python3.12/site-packages/torch/version.py)（4 行）、[运行时检查](verification.md#输入与证据摘要)
- `torch.load(path, map_location="cpu", weights_only=True)` 明确将张量加载到 CPU；`weights_only` 支持张量、基本类型和字典。无需启动 Isaac Lab 或 CUDA 仿真。[本地序列化源码](../../.venv/lib/python3.12/site-packages/torch/serialization.py)（1316–1394 行）
- `torch.var` / `torch.var_mean` 默认 `correction=1`，分母为 `N-1`；`correction=0` 对应分母 `N`。`var_mean` 返回顺序是 `(var, mean)`。应显式指定批准的口径，不能依赖默认值。[本地 API 文档源码](../../.venv/lib/python3.12/site-packages/torch/_torch_docs.py)（12034–12126 行）
- `torch.mean` 空输入返回 NaN，`torch.aminmax` 空维度抛 RuntimeError 且传播 NaN。因此需要在归约前决定空组和非有限值处理；样本方差还需明确单值组行为。[本地 API 文档源码](../../.venv/lib/python3.12/site-packages/torch/_torch_docs.py)（6876–6890、7411–7445、12043–12048 行）

## 可行方案与建议（研究时提出；批准范围见文首）

| 决策 | 可行备选与取舍 | 研究建议 |
| --- | --- | --- |
| 加载校验范围 | 保留脚本现有完整 `load_result`：维持配对检查，但依赖无关轨迹且有额外 CPU 运算；参数专用校验：职责更窄，但需另定验证契约 | 建议本统计入口使用参数专用校验（版本、名称、形状、重复、有限值），在 Specify 明确其不证明轨迹配对；无需抽取公共架构或改绘图/回放模块 |
| 聚合 | 直接将每个匹配值追加至“后缀 × 参数”；也可分文件收集后展平，但不能对实例均值再做统计 | 在现有脚本内直接累计；按参数名称发现实际字段，支持 friction_ratio，跳过不存在的轮编码器偏置 |
| 方差 | 总体方差描述当前所收集值；样本方差使用 N−1 校正 | 建议总体方差用于本次描述性汇总，但必须由用户明确批准 |
| 目录发现 | 指定目录内通配筛选；保留当前/历史根目录及最新目录选择，改为至少存在一个匹配文件 | 保留现有路径习惯，按 `best_result_*.pt` 实际文件筛选，排序保证输出可复核；不额外要求 `best_result.pt` |
| 输出与资源 | 文本逐行即可；无需数据框、图形、仿真或新增依赖 | 建议显示后缀、参数、count、mean、variance、max、min；逐文件加载，仅保留参数值，以 float64 归约，避免额外 float32 累积舍入 |

以上建议依据 R1–R5、真实字段和已有 API；不涉及物理模型或结果 schema 变更，暂未形成需接受的新 ADR。

## 假设与 Specify 开放决策

- 假设：同型号、同辨识流程的参数具有可比较单位与物理语义，来自已确认 R2；本次元数据检查未证明所有后端/配置完全一致。不自动更换单位、按左右侧翻转符号或把编码器偏置当扫频中心。
- 研究时待确认的方差和共享参数问题已解决：用户批准总体方差，delay 跳过并提示。
- 待确认：无文件、无匹配后缀、损坏文件、非法名称、重复名称、非有限值、不同文件缺少参数时，整体报错还是允许带明确数量提示的部分结果；不应静默补零。
- 待确认：重叠后缀是否分别计入各匹配组、重复后缀如何处理；输出顺序/精度、默认后缀、目录省略行为及校验范围。
- 后续验收建议：用独立已知数字核对合并、四项统计和错误情况，再在三份真实文件上核对 19 行、每行 12 值；测试须待相应阶段批准后执行。

## 本阶段执行边界

本 Research 阶段仅阅读仓库和已安装库源码、检查三份真实文件并记录元数据；未执行生产脚本、测试、仿真或实验，未修改生产代码。阶段交接时等待用户审阅；随后用户已批准进入 Specify，详见 `status.md`。研究建议的历史内容保留，后续具体契约见 `spec.md` 和 `interfaces.md`。

---

## 演进研究：将统计结果保存至指定 CSV 文件（Approved，2026-12-09）

状态：Approved（Research 于 2026-12-09 获用户“同意以上推荐方案，批准进入speicfy”批准）。已确认按推荐项进入 Specify 定案：方案 A 布局、`--output` 选项、完整 float64 精度、强制 `.csv` 扩展名、`utf-8-sig` + 标准 `csv.excel` 方言、独占写入与后置建目录；具体契约见 [spec.md](spec.md) 与 [interfaces.md](interfaces.md)。

### 已确认事实与仓库证据

- **已批准演进需求**：依据 [requirements.md](requirements.md) R7–R12，不改动现有统计计算与输入能力；CSV 导出为可选功能；写入成功时终端仅打印已写入文件路径作为简短提示；CSV 同时保存元信息与分组统计表，面向 Excel 直接打开；目标文件已存在时报错，父目录不存在时自动创建。
- **统计脚本现有结构**：[compute_statics.py](../../scripts/pace/compute_statics.py)（130–134、165–193 行）中，`compute_statistics(paths, joint_groups)` 返回 `{"files": [...], "statistics": {...}, "skipped_shared_parameters": [...]}`，不打印也不写文件；运行目录 `folder` 由 `_resolve_run()` 在 `main()` 中返回；预期 `(OSError, ValueError)` 统一通过 `parser.error(str(exc))` 写 stderr 并以退出码 `2` 终止。
- **仓库 CLI 输出选项先例**：同目录下全部支持指定输出文件的 PACE 脚本均采用 `--output`（类型为 `Path`）：
  - [csv_data_converter.py](../../scripts/pace/csv_data_converter.py)（118 行）：`parser.add_argument("--output", type=Path)`
  - [filter_chirp_data.py](../../scripts/pace/filter_chirp_data.py)（213 行）：`parser.add_argument("--output", type=Path, ...)`
  - [replay.py](../../scripts/pace/replay.py)（41 行）：`parser.add_argument("--output", type=Path, ...)`
  - 其中 `filter_chirp_data.py` 与 `replay.py` 将 `--output` 按当前工作目录直接作为路径使用；`csv_data_converter.py` 因有位置输入 CSV 文件而相对于输入文件目录解析。`compute_statics.py` 无位置输入文件，按当前工作目录解析（并展开 `~`，与 `PACE_ROOT` 习惯一致）更符合常规 CLI 预期。
- **仓库防覆盖与安全写入先例**：
  - [filter_chirp_data.py](../../scripts/pace/filter_chirp_data.py)（64–73、235–236 行）：在计算前使用 `os.path.lexists(output)` 快速检查（可覆盖普通文件、目录及悬空符号链接），最终使用独占创建模式 `path.open("x...")` 写入；仅在 `open("x...")` 成功后捕获异常并 `unlink(missing_ok=True)`，因此绝不会误删已存在文件或并发写入方的文件。
  - [csv_data_converter.py](../../scripts/pace/csv_data_converter.py)（104–112 行）：通过 `tempfile.NamedTemporaryFile` + `os.link` 防覆盖，但 `os.link` 依赖文件系统硬链接支持（部分网络/共享/FAT 文件系统不支持）；对本脚本仅几十行的纯文本 CSV，先在内存中经 `io.StringIO` 生成完整内容，再以 `open("x", ...)` 独占写入并保留异常清理，跨文件系统更稳健且无需临时文件。
- **Python 标准库 `csv` 运行时核实**：
  - 本地 `.venv/bin/python` 版本为 `Python 3.12.16`，标准库路径 `/home/sevnce-mr/.local/share/uv/python/cpython-3.12.16-linux-x86_64-gnu/lib/python3.12/csv.py`。
  - 默认 `excel` 方言实测：`delimiter=','`、`quotechar='"'`、`lineterminator='\r\n'`、`quoting=csv.QUOTE_MINIMAL (0)`。无需引入 `pandas` 等新依赖。
  - 仓库已有 UTF-8 BOM 使用先例：[csv_data_converter.py](../../scripts/pace/csv_data_converter.py)（60 行）使用 `open(..., encoding="utf-8-sig", newline="")`。

### 可行方案对比与研究建议（Proposed）

| 维度 | 可行备选与取舍 | 研究建议（待 Specify 确认） |
| --- | --- | --- |
| CSV 元信息布局（面向 Excel） | **A. 前导 2 列元信息键值区块 + 1 空行 + 7 列统计表**（`run`、`file_count`、`files`、`variance_definition`、`skipped_shared_parameters`，固定 5 行，无跳过参数时值为空）：Excel 打开版面清晰，数值列独立可排序/作图，逗号分隔文件名由 `csv.writer` 自动加引号不串列；固定行数也便于脚本按固定 `skiprows` 读取。<br>**B. 单表重复元信息列**（每行统计值后重复附带路径与文件列表）：满足严格二维矩形表与首行直接自动筛选，但长路径与文件列表在 Excel 中重复 19+ 行，极度冗长影响阅读。<br>**C. `#` 注释行 + 统计表**：Excel 不识别 `#` 注释，含逗号的文件列表会错误拆列，且键值挤在 A 列。 | 推荐 **方案 A**（固定前导元信息键值区 + 空行 + 统计表），最契合 Excel 直接阅读；若更偏好首行直接筛选/透视表，可在 Specify 改选方案 B。 |
| 编码与换行 | **UTF-8 with BOM (`utf-8-sig`) + `newline=""` + `csv.excel` (`\r\n`)**：Excel 双击打开可自动识别 UTF-8，即使路径或文件名含中文/非 ASCII 字符也不乱码；Python `utf-8-sig` 与 `pandas` 均可无痛读取。<br>**纯 `utf-8`**：纯 ASCII 路径时表现相同，但一旦路径含中文，Windows/macOS Excel 直接打开会乱码。 | 推荐 **`utf-8-sig` + `newline=""` + 标准 `csv.writer`（`excel` 方言）**。 |
| 数值精度 | **原始 float64 字符串**（直接把 Python `float` 交给 `csv.writer`，保留最短可逆浮点表示，约 15–17 位有效数字）：Excel 内部按双精度浮点存储（15 位有效数字），不人为损失 float64 归约精度，便于后续在 Excel 中继续计算。<br>**`.10g` 截断格式**（与终端 stdout 文本一致）：原始文本较短，但丢弃后 5 位有效数字。 | 推荐 **保留完整 float64 精度**（`count` 为整数，四项统计直接写 Python `float`）；若要求与终端显示逐字符完全一致，可在 Specify 选择 `.10g`。 |
| CLI 选项名与路径校验 | **`--output`**：与同目录 `csv_data_converter.py`、`filter_chirp_data.py`、`replay.py` 保持一致。<br>**`--output_csv`**：语义更明确限定 CSV，且与本脚本 `--folder_name`/`--joint_groups` 风格贴近。<br>路径校验：展开 `~`、拒绝空字符串与非 `.csv` 扩展名（大小写不敏感，防止误指 `.pt` 或目录路径）。 | 推荐 **`--output`（或 `--output_csv`，待用户在 Specify 二选一）**，按当前工作目录解析并展开 `~`，要求非空且扩展名为 `.csv`（不区分大小写）。 |
| 防覆盖与父目录创建时机 | **先校验与计算，最后建目录并独占写入**：先做路径格式校验与 `os.path.lexists(path)` 预检（避免已存在时白算或建目录）→ 执行 `_resolve_run` 与 `compute_statistics` → 在内存中经 `io.StringIO` 构建完整 CSV 文本 → `path.parent.mkdir(parents=True, exist_ok=True)` → `path.open("x", encoding="utf-8-sig", newline="")` 写入，仅在 `open("x")` 后写入失败时 `unlink(missing_ok=True)`。 | 推荐该四步顺序：既满足“文件存在报错、父目录不存在自动创建”，又能保证输入/统计报错时不留下多余空目录或残缺文件，且避免并发竞态误删已有文件。 |
| 模块职责边界 | 保持 `compute_statistics(paths, joint_groups)` 纯计算签名与返回结构不变，新增独立 CSV 序列化/写入函数供 `main()` 调用和单测覆盖。 | 推荐保持 `compute_statistics()` 零变更，严格遵守 R7 与既有 44 项测试契约。 |

### ADR 评估

本次演进仅使用 Python 标准库 `csv` 为离线统计脚本增加可选文件导出，不涉及物理模型、辨识结果 schema 或跨模块架构变更，**无需新建 ADR**。

### 假设与待 Specify 定案的问题

- 假设：目标 `.csv` 路径的相对路径以进程当前工作目录为基准（而非 `PACE_ROOT` 或运行日志目录）；符号链接（含悬空链接）与同名目录均按“路径已存在”报错拒绝。
- 待用户在进入 Specify 时一并确认/倾向的细节（未指定则按上述研究建议起草 `spec.md` / `interfaces.md`）：
  1. CSV 布局：采用 **方案 A（顶部元信息键值区 + 空行 + 统计表）** 还是 **方案 B（每行重复元信息列的单表）**？
  2. CLI 选项名：采用 **`--output`**（与同目录其他 PACE 脚本一致）还是 **`--output_csv`**？
  3. 数值精度：CSV 保留 **完整 float64 精度** 还是沿用终端的 **`.10g`**？
  4. 是否强制要求输出路径后缀为 `.csv`（不区分大小写）？

### 演进研究执行边界

本轮 Research 仅静态阅读仓库现有 PACE 脚本，并在 `.venv/bin/python` 上执行 1 条只读标准库 `csv.get_dialect('excel')` 核查命令；未修改任何生产代码、测试或 `README.md`，未运行 pytest 或任何仿真。
