# 辨识参数分组统计接口

状态：Approved；用户在 Specify 交接后回复“批准”，随 [spec.md](spec.md) 整体批准。下列项目接口已实现，正式 Verify 通过；已有 PyTorch API 单独标记。

## CLI：`main(argv: list[str] | None = None) -> int`

用途：发现结果文件、执行统计并打印文本。argv 默认 None 时使用进程命令行。

| 输入 | 类型/默认 | 约束和含义 |
| --- | --- | --- |
| `--task` | str / `Isaac-Pace-Anymal-D-v0` | 去除命名空间后非空，作为单个任务目录名，禁止 `/`、`\\`、`.`、`..` |
| `--folder_name` | str / None | None 选择最新有效目录；显式值为非空任务内相对路径，禁止绝对路径和 `..` 段 |
| `--joint_groups` | list[str]，nargs `+` / `HAA HFE KFE WHEEL` | 至少一个非空字面后缀，区分大小写；去重保持顺序 |
| `PACE_ROOT` | 环境变量 / 脚本所在项目根目录 | 路径展开 `~`；影响当前/历史日志根目录 |

成功打印 S4 文本，返回 0；预期的 CLI、加载、校验和数值错误转换为 argparse 错误，退出码 2。`--help` 正常退出 0。不接受遗留复制代码中未声明的 mean/result/plot/robot 参数。~~不增加 CSV/JSON 导出选项。~~（已于 2026-12-09 被文末获批的“演进接口契约”取代。）

文档示例（已由实施自检的等价默认后缀命令执行）：

```sh
.venv/bin/python scripts/pace/compute_statics.py \
  --task Isaac-Pace-Sevnce-X3mini-v0 --folder_name best_results \
  --joint_groups HAA HFE KFE WHEEL
```

## 项目函数：`compute_statistics(paths: Sequence[Path], joint_groups: Sequence[str]) -> dict[str, Any]`

用途：作为可直接 CPU 测试的统计入口，读取指定文件并生成完整报告，不打印、不修改输入文件。paths 为非空且无重复的文件路径序列，按调用方给定顺序处理；目录发现由 CLI 私有辅助函数承担。joint_groups 使用上述后缀约束。

输出为普通字典，字段如下：

| 字段 | 类型/形状 | 含义 |
| --- | --- | --- |
| `files` | list[str]，长度 F ≥ 1 | 按处理顺序保留输入路径的字符串形式 |
| `statistics` | dict[str, dict[str, dict[str, int \| float]]] | 外层为去重后后缀，内层为实际参数名，末层为统计项 |
| `skipped_shared_parameters` | list[str] | 已出现但跳过的共享参数名，排序去重；当前格式允许 `[]` 或 `["delay"]` |

每项统计字典包含且仅包含 `count: int`（≥1）、`mean: float`、`variance: float`（≥0）、`max: float`、`min: float`，均有限；单位、坐标、等权与总体方差约定见 S4。后缀插入顺序为请求顺序，参数插入顺序为字母序。

失败不返回部分报告；文件读取失败以 OSError 或带路径上下文的 ValueError 报告；反序列化失败转换为带路径的 ValueError；数据、后缀、集合差异、非有限归约结果以 ValueError 报告。调用者可以捕获这两类预期异常；不吞掉 KeyboardInterrupt、SystemExit 或资源耗尽错误。

兼容性：新项目函数，不为独立绘图/回放模块新增依赖；无需引入类、数据框或配置对象。目录/加载/打印私有辅助函数可按实现需要拆分，但不得改变此公开契约。

## 输入记录契约（现有字段，项目新增消费约束）

- `schema_version: int`，严格为 2 或 3，不将 bool 视为版本号。
- `parameter_names: list[str] | tuple[str, ...]`，长度 P ≥ 1，唯一且格式合法。
- `params: torch.Tensor`，shape `(P,)`，浮点、全部有限；以索引与 parameter_names 一一对应，原始精度不限于 float32。归约提升至 CPU float64，不宣称恢复原输入已经损失的精度。
- `<参数>:<关节>` 格式恰一个冒号，字段非空；参数原始值/单位/参考系不变。`delay` 允许但跳过。其他字段不参与校验和统计。
- 跨文件仅比较入选的完整参数名称集合，顺序无关；缺少或新增入选项必须指出差异。未入选项仍须满足单文件基础格式及有限性校验。

## 已有第三方 API

`torch.load(path, map_location="cpu", weights_only=True)`、`torch.var_mean(values, correction=0)`、张量极值与有限性检查均为已安装 PyTorch API，不是项目新增接口；证据见 [research.md](research.md)。统计向量 shape `(N,)`，dtype float64，device CPU。项目负责在调用归约前排除空输入并检查输出有限性。

## 状态分类

已确认：本文件全部接口随整体规格批准并已实施，正式 Verify 通过。假设：输入实例具有相同辨识语义。开放：无新增接口问题；验收记录见 verification.md。

---

## 演进接口契约：可选 CSV 导出（Approved，2026-12-09）

状态：Approved（Specify 于 2026-12-09 随 [spec.md](spec.md) 演进规格 S6–S8 获用户“批准”）。以下契约扩展既有 CLI 并新增项目导出函数，**不改变** `compute_statistics(paths, joint_groups)` 及输入记录契约。

### CLI 扩展：`main(argv: list[str] | None = None) -> int`

保留既有 `--task`、`--folder_name`、`--joint_groups` 与 `PACE_ROOT` 全部契约，新增 1 个可选参数：

| 输入 | 类型 / 默认 | 约束和含义 |
| --- | --- | --- |
| `--output` | `str \| None` / `None` | 可选输出 `.csv` 文件路径。按当前工作目录解析并展开 `~`（独立于 `PACE_ROOT` 与选中运行目录）。拒绝空字符串、以 `/` 或 `\` 结尾、非 `.csv` 扩展名（不区分大小写）或裸 `.csv`；目标路径已存在（文件、目录或符号链接含悬空链接）时报错拒绝。缺失父目录在计算全部通过后自动创建。 |

- **输出与退出行为**：
  - 未传 `--output`（`None`）：完全保持原有 S4 完整终端文本输出，返回 `0`（向后兼容）。
  - 传入 `--output` 且写入成功：写出目标 `.csv` 后，stdout **仅输出单行** `Saved CSV: <output_path>`（`<output_path>` 为展开 `~` 后的路径字符串），不输出原有完整文本报告，返回 `0`。
  - 任何路径校验、目标已存在、父目录创建失败、文件写入失败或既有输入/统计错误（`OSError`、`ValueError`）：统一转为 `parser.error(str(exc))` 写入 stderr，stdout 为空，退出码 `2`。
- **文档示例（待实现后验证并同步 README）**：

```sh
.venv/bin/python scripts/pace/compute_statics.py \
  --task Isaac-Pace-Sevnce-X3mini-v0 --folder_name best_results \
  --joint_groups HAA HFE KFE WHEEL \
  --output logs/pace-sim2real/Isaac-Pace-Sevnce-X3mini-v0/best_results/statistics.csv
```

### 项目新增函数：`write_statistics_csv(output_path: Path, run_folder: Path, report: dict[str, Any]) -> Path`

- **用途**：将 `compute_statistics()` 生成的统计报告与运行目录元信息以 Excel 友好格式独占写入目标 `.csv` 文件，作为可独立 CPU 测试的导出入口。
- **输入**：
  - `output_path: Path`：目标 `.csv` 路径（内部执行 `expanduser()`；非 `.csv` 后缀或裸 `.csv` 抛 `ValueError`；`os.path.lexists(path)` 为真抛 `FileExistsError`）。
  - `run_folder: Path`：本次统计对应的运行目录路径，写入 `run` 元信息行。
  - `report: dict[str, Any]`：`compute_statistics()` 返回的字典（包含 `files`、`statistics`、`skipped_shared_parameters`）。
- **输出**：返回已写入的展开后 `Path`。
- **副作用与原子保护**：先在内存缓冲完成全部 CSV 序列化，再执行 `output_path.parent.mkdir(parents=True, exist_ok=True)`，最后以 `output_path.open("x", encoding="utf-8-sig", newline="")` 独占写入。仅当 `open("x")` 成功且后续写入异常时调用 `output_path.unlink(missing_ok=True)` 并重新抛出异常，确保不破坏已存在文件或并发写入方文件。
- **兼容性**：新增项目公开函数；`compute_statistics(paths, joint_groups)` 签名、纯计算行为、返回值与异常契约零变更。不新增第三方依赖、类或配置对象。

### 数据文件契约：导出 `.csv` 文件格式（项目新增）

- **编码与方言**：UTF-8 with BOM（`utf-8-sig`）、`newline=""`、RFC-4180 / Excel 兼容逗号分隔（Python 标准库 `csv` 默认 `excel` 方言：`,` 分隔、`"` 引号、`QUOTE_MINIMAL`、`\r\n` 行尾）。
- **结构（固定 5 行元信息 + 1 空行 + 统计表）**：

| 行号（1 起） | 列数 | 内容与类型 | 单位与语义 |
| --- | --- | --- | --- |
| 1 | 2 | `run`, `<str(run_folder)>` | 运行目录路径 |
| 2 | 2 | `file_count`, `<int>` | 参与统计的文件数（`len(report["files"])` ≥ 1，无量纲） |
| 3 | 2 | `files`, `<", ".join(basename)>` | 按输入处理顺序的文件名列表，多文件含逗号由 `csv.writer` 自动加引号 |
| 4 | 2 | `variance_definition`, `population (divide by N)` | 固定总体方差说明 |
| 5 | 2 | `skipped_shared_parameters`, `<", ".join(sorted_names)>` | 跳过的共享参数列表；无跳过项时值列为空字符串 `""`，保留该行 |
| 6 | 0 | 空行 | 分隔元信息区块与统计表 |
| 7 | 7 | `group,parameter,count,mean,variance,max,min` | 统计表固定表头 |
| 8+ | 7 | `<group>,<parameter>,<int>,<float>,<float>,<float>,<float>` | 后缀按请求去重顺序、参数按字母序；保留原始参数单位、符号和参考系；`count` 无量纲，`mean`/`max`/`min` 为原单位，`variance` 为原单位平方；浮点值按 Python `float` 完整 float64 精度写出 |

- **下游兼容说明**：Excel 双击直接打开无乱码且数值列保持数值类型；如后续以 `pandas.read_csv(path, skiprows=6)` 读取，因前 6 行行数恒定，可直接获得 7 列统计 DataFrame。

### 新增依赖的已有标准库 API（非项目新增接口）

- Python 3.12.16 标准库 `csv.writer(..., dialect="excel")`、`io.StringIO`、`os.path.lexists`、`Path.mkdir(parents=True, exist_ok=True)`、`Path.open("x", encoding="utf-8-sig", newline="")`（本地版本与方言验证见 [research.md](research.md)）。

### 演进影响清单

批准并进入后续阶段后，将影响以下文件（当前均未修改）：
- [scripts/pace/compute_statics.py](../../scripts/pace/compute_statics.py)：新增 `--output` 参数、路径校验与 `write_statistics_csv()`。
- [tests/test_compute_statics.py](../../tests/test_compute_statics.py)：保留全部 44 项既有测试，新增 A7–A10 对应的 CSV 导出与边界回归测试。
- [README.md](../../README.md)：在“跨机器人实例统计辨识参数”小节补充 `--output` 示例及 Excel 友好 CSV/防覆盖说明。

### 演进状态分类

已确认：基础需求 R7–R12、Research 方案选择、本节 CLI `--output` 扩展、`write_statistics_csv` 契约、6 行固定元信息+空行+统计表 CSV 格式与 A7–A10 验收条件均已获批（2026-12-09）。开放：无。
