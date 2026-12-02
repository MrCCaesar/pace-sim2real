# CSV 参考关节筛选接口

状态：Approved；用户明确“同意上述规格，接口和ADR”，并指定 I3 的新 CSV 信号列名。I1/I2/I5 与 PT 格式沿用现有契约，I3 CSV 列名和 I4 私有接口已按后续 Implement 授权实现；不新增公共类或第三方 API。

## I1 配置与共享解析（现有，复用不修改）

- 输入 `cfg.sim2real`：完整组由 `leg_order`、`wheel_order`、`joint_order` 按已有 `resolve_joint_groups(cfg)` 解释；保留旧纯腿任务兼容行为。
- `reference_leg_order` / `reference_wheel_order`：配置类型 `list[str] | None`，基础默认值 `None`，各任务可覆盖；解析器也沿用既有 tuple 接受行为。`None` 取该完整组，`[]` 为空，非空列表必须唯一且属于对应完整组。
- `reference_groups(cfg) -> tuple[tuple[str, ...], tuple[str, ...]]`：返回位置和速度参考列序，无单位；非法类型、重复、跨组/未知名称、两组均空抛 `ValueError`。调用方不修改返回组或 cfg。
- 现有函数见 [collection_contracts.py](../../src/pace_sim2real/utils/collection_contracts.py)。本项目 API，不是 Isaac Lab API。

## I2 命令入口（现有参数保持）

`main(argv: list[str] | None = None)`：`None` 读取进程参数；输入位置参数 `csv: Path`、必需 `--task: str`、可选 `--output: Path`。返回成功为 `None`，参数错误沿用 argparse；转换错误按现有捕获范围向 stderr 打印并 `SystemExit(1)`。不新增参数、默认值或 Hydra 解析。

`load_recording_task(task)` 为项目现有包装器，返回已注册环境配置，不启动仿真；其内部 Isaac Lab 注册 API 不变。通过该配置的参考字段选择列。输出默认为 CSV 目录 `chirp_data.pt`；相对输出相对 CSV 目录，绝对输出使用原路径。保存后打印两组 JSON 名称、样本统计、周期及必要差异提示。

## I3 CSV 与 PT 数据契约

CSV 使用 UTF-8 BOM 兼容读取。`time_s` 为秒；点号前缀是完整关节名称；位置选中关节必需 `<name>.joint_q` / `<name>.joint_q_des` / `<name>.feedback_valid`，速度组选中关节必需 `<name>.joint_dq` / `<name>.joint_dq_des` / `<name>.feedback_valid`。选中关节的反馈值为字符串 `0` 或 `1`。

新列与 PT 对应：`joint_q → dof_pos`、`joint_q_des → des_dof_pos`、`joint_dq → dof_vel`、`joint_dq_des → des_dof_vel`。旧信号后缀不作自动回退；缺新必需列时报错需包含完整新字段名。新旧列并存时旧列仅为额外字段，不参与信号解析。

| PT 字段 | 类型、形状 | 单位及含义 |
| --- | --- | --- |
| `time` | CPU float64 `[T]`，T >= 2 | CSV 原始时间，秒；严格递增，保留固定周期判定规则。 |
| `dof_pos` / `des_dof_pos` | CPU float32 `[T,L]`，仅 L > 0 时成对出现 | 实测/期望位置，rad；列序为解析后位置参考组。 |
| `dof_vel` / `des_dof_vel` | CPU float32 `[T,W]`，仅 W > 0 时成对出现 | 实测/期望角速度，rad/s；列序为解析后速度参考组。 |

L + W > 0。使用源 CSV 所表达的关节局部量和符号；不变换坐标、不加减偏置、不做单位转换。数据无嵌入关节名称；使用者须以同一配置解释。空组字段完全缺席，不能写 `[T,0]` 占位来替代。`_save` 和采样周期 API 不修改。

## I4 私有列映射与读取接口（已实现）

`_columns(header, legs, wheels, *, task_groups)`

- `header: list[str]` 为 CSV 表头；`legs, wheels: list[str] | tuple[str, ...]` 是已由 `reference_groups` 校验的所选组；`task_groups: tuple[tuple[str, ...], tuple[str, ...]]` 是完整任务位置/速度组，由 `resolve_joint_groups` 提供。
- `task_groups` 为必填关键字参数，无隐式默认；区分完整组与选择组，避免调用者误把合法未选关节当未知。
- 返回 `(groups, signals, flags)`；`groups: list[list[str]]` 固定长度 2，保持所选组序；`signals: dict[str, list[int]]` 将 PT 字段名映射到 CSV 列索引，仅选中组建项；`flags: dict[str,int]` 将所选关节映射到反馈列索引。索引从 0 开始、无单位。
- 前提：所选组已通过共享解析器校验。此私有函数负责 CSV 结构和列存在性，避免复制配置验证。读取/调用方不应传入未经校验的生产配置。
- 校验顺序：原有表头结构及全任务未知前缀检查 → 缺少声明关节 → 缺少必需字段。新增诊断内容和排序见 S2；抛 `ValueError`。不读取数据行、不创建输出文件。

`_read(path, legs, wheels, *, task_groups)`

- `path: Path` 为输入 CSV；其他参数同 `_columns`。调用 `_columns` 一次，原逐行循环只遍历生成的信号/反馈索引。
- 返回现有四项 `(data, groups, lines, counts)`：`data: dict[str, torch.Tensor]` 遵循 I3；`groups` 同上；`lines: list[int]` 为保留帧对应 `csv.reader.line_num`；`counts: tuple[int,int,int]` 为数据行总数、首端裁剪数、末端裁剪数。
- 反馈缺口、数值/时间非法、行宽或 CSV 格式错误、文件读取错误沿用现有行为及异常；不在此函数写盘或修改输入。
- 两个函数均为脚本私有 API。更新现有直接调用测试，不为旧三参数调用保留静默自动选择子集的兼容分支。

## I5 不变的保存与时间接口

现有 `resolve_sample_period(time, task_dt, csv_lines)` 输入 float 时间张量 `[T]`、正有限秒值和可选行号，输出可行固定周期（秒），无解抛 `ValueError`。仍由 `cfg.sim.dt * cfg.decimation` 给出任务周期，既有容差不变。

现有 `_save(path, data)` 输入目标 `Path` 与 I3 字典，无返回；只在目标不存在时发布序列化文件，存在则 `ValueError`；其他 IO 异常沿用现有处理，临时文件由上下文清理。保留原有硬链接排他发布，不改变符号链接、同名目标或竞争写入规则。

## 状态与追踪

I1/I4 支撑 S1–S3 和 A1–A3；I2/I3/I5 支撑 S4 和 A4–A5；I4 的读取前解析支持 S5/A6，I3 新列名支持 R7/A7。不存在待核实的新第三方调用。I4 参数变更与 S2 诊断契约已批准并实施；性能口径以 spec 为准。实施自检见 verification.md；用户后续授权的正式 Verify 已通过，见 verification.md。
