# Issue #23 · Specify：fit.py 显存优化技术规格

状态：**Approved**（用户于 2026-12-09 批准 Specify 并进入 Plan）。
依据：[requirements.md](requirements.md)（Approved，R1–R6）、[research.md](research.md)（Approved）、[ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md)（Accepted，选定 **A1+B3：GPU 轨迹缓冲**）。

---

## 1. 架构与模块职责

本变更严格限定在现有拟合主链路的两个模块与一处配套文档内，不新增外部包、不引入新 CLI 参数、不改动物理引擎预设或仿真环境配置：

| 文件 | 职责划分 | 变更性质 |
| --- | --- | --- |
| `src/pace_sim2real/optim/cma_es.py` | 负责优化器内部时间优先 `[T, P, J]` GPU 轨迹缓冲管理、微批原子有限性校验、原地双精度平方误差归约及 `_result()` 单候选切片读取 | 内部实现重构，公开签名与持久化契约完全不变 |
| `scripts/pace/fit.py` | 负责 `fit_reference` 的固定预算可复用分块 rollout 缓冲、按块向 `opt.tell()` 推送响应、终态有限性先验校验与最后余数分块提交 | 内部实现重构，CLI/Hydra 与 `fit_reference` 签名完全不变 |
| `docs/usage.md` | 同步更新“Mixed position/velocity identification”中关于拟合状态缓冲大小与分块评分的文档描述 | 文档同步（取代旧 `8*(samples+1)*population*robot_joints` 描述） |
| `tests/test_mixed_collection_fit.py` | 新增分块边界、微批数值等价性、输入张量不可变性、瞬态/终态非有限拒绝与子集/纯速度场景的自动化回归测试 | 测试补充 |

明确**不在范围**的模块：`scripts/pace/data_collection.py`、`scripts/pace/replay.py`、`src/pace_sim2real/utils/trajectory_simulation.py`、`src/pace_sim2real/utils/subset_control.py`、`src/pace_sim2real/utils/collection_contracts.py`、`src/pace_sim2real/tasks/**`（物理预设与任务配置均保持原样）。

---

## 2. 核心设计细节（D1–D5）

### D1 · `fit_reference` 固定元素预算分块 Rollout 缓冲（对应 R2、R4、R5）

- 在 `scripts/pace/fit.py` 定义模块级内部常量：
  - `_ROLLOUT_CHUNK_ELEMENTS = 8 * 1024 * 1024`（`8,388,608` 个 `float32` 元素 = 每个缓冲 `32 MiB`，`positions` + `velocities` 合计 `64 MiB`）。
- 依据当前任务的 `batch = base.num_envs`、`robot.num_joints` 与轨迹长度 `count = len(timestamps)` 计算单次分块步数：
  ```python
  chunk_steps = min(count, max(1, _ROLLOUT_CHUNK_ELEMENTS // max(1, batch * robot.num_joints)))
  ```
  - X3mini `4096` 环境、`16` 关节、`9999` 步：`chunk_steps = 128`，缓冲固定为 `64 MiB`（原为 `5,000 MiB`，下降 `98.7%`）。
  - 小规模测试（如 `2` 环境、`16` 关节、`40` 步）：`chunk_steps = 40`，整条轨迹在 1 块内完成。
- 预分配可跨代复用的定长缓冲与关节索引张量：
  - `positions = torch.empty((chunk_steps, batch, robot.num_joints), device=base.device)`
  - `velocities = torch.empty_like(positions)`
  - `leg_ids_t = torch.tensor(leg_ids, dtype=torch.long, device=base.device) if legs else None`
  - `wheel_ids_t = torch.tensor(wheel_ids, dtype=torch.long, device=base.device) if wheels else None`
- 内层每步循环保持与既有代码完全相同的 2 次连续 `copy_`（`positions[slot].copy_(robot.data.joint_pos.torch)`、`velocities[slot].copy_(robot.data.joint_vel.torch)`），保留 `env.step(actions[step])` 与 `_replay_joint_actions(base)` CUDA Graph 路径，以及终止/重置即时中断检查。

### D2 · 终态有限性先验校验与最后余数块延迟提交（对应 R1、R3、R5）

- 在每代 rollout 内部维护 `chunk_start = 0`、`slot = 0`：
  - 每步记录后 `slot += 1`；
  - 仅当 `slot == chunk_steps and step + 1 < count` 时执行一次分块刷新 `flush_chunk(chunk_start, slot)`，并将 `chunk_start += slot; slot = 0`；
  - **最后一个分块**（长度为 `1 <= slot <= chunk_steps`，涵盖最后 `slot` 步，含 `count` 为 `chunk_steps` 整倍数及 `count <= chunk_steps` 的所有情况）**绝不在循环内部刷新**。
- 循环结束后、调用 `opt.evolve()` 之前，按严格顺序执行：
  1. 校验 post-step 终态有限性：
     `if not (torch.isfinite(robot.data.joint_pos.torch).all() & torch.isfinite(robot.data.joint_vel.torch).all()): raise RuntimeError("Nonfinite fitting state")`
  2. 刷新最后一个分块 `flush_chunk(chunk_start, slot)`（校验最后一块全部关节位置/速度有限性后调用 `opt.tell(...)`）。
  3. 调用 `opt.evolve()`。
- **单块刷新 `flush_chunk(chunk_start, length)`**：
  1. 校验全关节有限性（覆盖未选中保持关节）：`if not (torch.isfinite(positions[:length]).all() & torch.isfinite(velocities[:length]).all()): raise RuntimeError("Nonfinite fitting state")`；
  2. 按记录分组切片并转置为 `[P, length, J_group]` 零拷贝视图：
     - `sim_pos = positions[:length].index_select(2, leg_ids_t).transpose(0, 1) if leg_ids_t is not None else None`
     - `sim_vel = velocities[:length].index_select(2, wheel_ids_t).transpose(0, 1) if wheel_ids_t is not None else None`
  3. 调用 `opt.tell(sim_pos, measured_positions[:, chunk_start:end] if legs else None, sim_dof_vel=sim_vel, real_dof_vel=measured_velocities[:, chunk_start:end] if wheels else None)`。
- **不变量保证**：
  - 任何瞬态非有限（全部关节，含未记录的保持关节）在对应块刷新时即抛出 `RuntimeError`，不会进入 `opt.evolve()`；
  - 任何终态非有限在最后一块提交前即抛出 `RuntimeError`，此时必有 `opt.scores_counter < opt.num_samples`，即使外部捕获异常误调 `opt.evolve()` 也会被 `CMAESOptimizer.evolve()` 拒绝；
  - 短轨迹（`count <= chunk_steps`）在调用一次 `opt.tell()` 之前即完成全部状态与终态校验，与既有短测行为完全等价；
  - `SubsetControl` 路径（纯腿、纯速度、任意子集）通过 `legs`/`wheels` 判空传递 `None`，无需特殊分支。

### D3 · `CMAESOptimizer` 时间优先 GPU 轨迹缓冲（已批准 B3，对应 R1、R2、R4）

- 在 `CMAESOptimizer.__init__` 中，内部候选响应缓冲保持在 `self.device`，但布局改为时间优先：
  - `self.sim_dof_pos_buffer = torch.empty((self.num_samples, population_size, num_legs), device=self.device)`
  - `self.sim_dof_vel_buffer = torch.empty((self.num_samples, population_size, len(self.wheel_order)), device=self.device)`
- 空间复杂度：`4 * T * P * (L + W)` 字节（X3mini `4096×9999×16` 为 `2,499.7 MiB` = `2.44 GiB`），零额外 CPU 内存占用。
- 在 `CMAESOptimizer._result(index, means, score)` 中按单候选切片并转移至 CPU：
  - `result["sim_dof_pos"] = self.sim_dof_pos_buffer[:, index].detach().cpu().clone()`（形状 `(T, L)`，CPU `float32`）
  - `result["sim_dof_vel"] = self.sim_dof_vel_buffer[:, index].detach().cpu().clone()`（形状 `(T, W)`，CPU `float32`）
- 保持 `self.scores_buffer`（`(max_iteration, population_size)`，`6.25 MiB`）不变以维持测试与 `progress.pt` 兼容性。

### D4 · `CMAESOptimizer.tell()` 固定元素预算微批原子校验与原地 `fp64` 归约（对应 R1、R2、R3、R4）

- 在 `src/pace_sim2real/optim/cma_es.py` 定义模块级内部常量：
  - `_TELL_MAX_ELEMENTS = 4 * 1024 * 1024`（`4,194,304` 个元素 = `float64` 下单份临时张量上限 `32 MiB`）。
- 保留全部既有前置结构校验（维度 `2`/`3`、`count >= 1`、`scores_counter + count <= num_samples`、组存在性互斥检查、形状匹配、设备匹配）及错误类型与消息。
- **Pass 1：低内存原子有限性校验（不修改任何状态）**：
  - 将每组 `(simulated, measured, width)` 以零拷贝视图转为时间优先 `[count, population, width]`：`sim_t = simulated.transpose(0, 1) if batched else simulated.unsqueeze(0)`，`meas_t = measured.transpose(0, 1) if batched else measured.unsqueeze(0)`。
  - 初始化设备标量 `finite = torch.ones((), dtype=torch.bool, device=self.device)`。
  - 按 `step = max(1, _TELL_MAX_ELEMENTS // max(1, population * width))` 分片累加 `finite &= torch.isfinite(sim_t[s : s + step]).all()`。
  - 对 `meas_t`：
    - 若 `meas_t.stride(1) == 0`（如 `expand` 产生的零步长共享参考张量），按 `ref_step = max(1, _TELL_MAX_ELEMENTS // max(1, width))` 仅校验 `meas_t[:, 0, :]`，数学上与校验全部 `population` 行完全等价且避免物化巨型 `bool` 掩码；
    - 否则按 `step` 分片校验 `meas_t[s : s + step]`。
  - 仅在 Pass 1 末尾同步一次：`if not finite.item(): raise ValueError("Nonfinite response")`。若失败，`scores_counter`、`squared_errors` 与 `sim_dof_*_buffer` 均零改动。
- **Pass 2：微批偏置减法、连续缓冲写入与原地双精度平方误差归约**：
  - 记 `base_t = self.scores_counter`。
  - 位置组（`num_legs > 0`）：`bias = self.sim_params[:, self.bias_idx]`，按 `step = max(1, _TELL_MAX_ELEMENTS // max(1, population * num_legs))` 遍历 `[s:e]`：
    ```python
    q_sub = sim_t[s:e] - bias
    self.sim_dof_pos_buffer[base_t + s : base_t + e].copy_(q_sub)
    diff = q_sub.to(dtype=torch.float64, copy=True)
    diff.sub_(meas_t[s:e])
    diff.square_()
    self.squared_errors[:, :num_legs] += diff.sum(dim=0)
    ```
  - 速度组（`num_wheels > 0`）：按 `step = max(1, _TELL_MAX_ELEMENTS // max(1, population * num_wheels))` 遍历 `[s:e]`：
    ```python
    v_sub = sim_t[s:e]
    self.sim_dof_vel_buffer[base_t + s : base_t + e].copy_(v_sub)
    diff = v_sub.to(dtype=torch.float64, copy=True)
    diff.sub_(meas_t[s:e])
    diff.square_()
    self.squared_errors[:, num_legs:] += diff.sum(dim=0)
    ```
  - 更新 `self.scores_counter += count`。
- **关键正确性不变量**：
  1. `copy=True` 保证即使外部调用方直接传入 `float64` 张量（尤其是无偏置减法的 `sim_dof_vel`），`diff.sub_()` 与 `diff.square_()` 绝不会原地污染调用方输入张量。
  2. 位置偏置减法先于 `float64` 转换且在写入 `sim_dof_pos_buffer` 之前完成，保证 `squared_errors` 严格由落盘的测量系 `sim_dof_pos`（`float32`）提升双精度后算得，与 `scripts/pace/plot_trajectory.py:result_errors()` 的复算定义完全一致。
  3. `diff.sub_(meas_t[s:e])` 在 `meas_t` 为 `float32` 或 `float64` 时均不额外分配全尺寸 `float64` 拷贝（PyTorch 元素级核函数寄存器内自动提升）。
  4. 无论 `opt.tell()` 由 `fit_reference` 按块调用，还是由外部调用方一次性传入全轨迹 `[P, T, J]` 或逐步传入 `[P, J]`，均自动享受 `<= 32 MiB` 的临时显存上界。

### D5 · 文档与注释同步（对应 R1）

- 更新 `docs/usage.md` 第 147 行附近的拟合缓冲描述，去除过时的 `8*(samples+1)*population*robot_joints` 全状态缓冲说明，准确说明定长分块 rollout 缓冲、微批双精度评分与优化器响应缓冲占用。
- 更新 `scripts/pace/fit.py` 中 `fit_reference` 的 docstring/注释以匹配分块实现。

---

## 3. 需求追溯矩阵

| 需求 ID | 设计项 | 对应验收标准 |
| --- | --- | --- |
| R1（接口与功能保持） | D2, D3, D4, D5 | A1, A2, A6, A7 |
| R2（24 GB 显卡稳定运行） | D1, D3, D4 | A3, A4 |
| R3（数值等价性） | D2, D4 | A1, A2, A3, A4 |
| R4（不牺牲现有吞吐） | D1, D3, D4 | A3, A4 |
| R5（通用覆盖全部 PACE 任务与双后端） | D1, D2, D4 | A1, A2, A3, A4, A5 |
| R6（受控实测验证） | — | A3, A4, A5 |

---

## 4. 可量化验收标准（Acceptance Criteria）

- **A1（既有回归与静态检查全通过）**：
  - `uv run pytest` 全套现有 CPU/契约测试全部通过，零退化；
  - `uv run ruff check` 与项目 task-organization lint（如适用）无新增错误。
- **A2（新增单元测试覆盖全部边界与数值等价）**：
  - 覆盖以下新增测试并通过：
    1. **分块与微批数值等价**：在多组 `(P, T, L, W)`（跨越 `_TELL_MAX_ELEMENTS` / `_ROLLOUT_CHUNK_ELEMENTS` 边界，包括整除、余数、单步 2D、整轨迹 3D）下，`squared_errors`、`score`、`position_rmse`、`velocity_rmse` 与逐元素参考双精度公式误差 `<= 1e-12`（相对/绝对），且 `best_result.pt` 的 `sim_dof_pos`/`sim_dof_vel` 逐位一致并通过 `plot_trajectory.load_result()` 校验。
    2. **调用方输入不可变性**：传入 `float64` 的 `sim_dof_pos`/`sim_dof_vel` 后，调用方原始张量在 `opt.tell()` 后逐位不变。
    3. **原子校验与非有限拒绝**：跨分块的中间块非有限、最后一块非有限、终态（post-step）非有限（含未选中保持关节）均在 `opt.evolve()` 前报错；`opt.tell()` 遇到后段微批含 `NaN` 时 `scores_counter`、`squared_errors` 和既有 `best_result.pt` 均不被修改。
    4. **全任务分组覆盖**：纯腿（`wheel_order=[]`）、腿轮混合、纯速度子集（`leg_order=[]`）与 `SubsetControl` 跨分块拟合全部通过，且 `expand` 零步长参考与非零步长参考均行为一致。
- **A3（核心基准 1：`isaacsim_physx` 4096 环境受控实测）**：
  - 运行 Issue #23 命令 A（受控 `max_iteration=2`，完整 `9999` 步，`--num_envs 4096`）：
    - 在本机 24 GB RTX A5000 上无 OOM 稳定完成全部 2 代（退出码 0）；
    - 进程峰值显存 `<= 8.0 GiB`（预期 `~6.2 GiB`，24 GB 显卡留余 `> 15 GiB`），PyTorch 峰值保留显存 `<= 3.0 GiB`；
    - 落盘的 `best_result.pt` 通过 `scripts/pace/plot_trajectory.py:load_result()` 校验，`config.pt`、`mean_000.pt`、TensorBoard 事件文件均正常生成。
- **A4（核心基准 2：`newton_mjwarp` 4096 环境受控实测）**：
  - 运行 Issue #23 命令 B（受控 `max_iteration=2`，完整 `9999` 步，`--num_envs 4096`）：
    - 无 OOM 稳定完成全部 2 代（退出码 0，消除基线 Gen 1 Warp OOM）；
    - 进程峰值显存 `<= 6.0 GiB`（预期 `~4.4 GiB`，较基线 `22.51 GiB` 下降 `>= 75%`），PyTorch 峰值保留显存 `<= 3.0 GiB`；
    - 单代稳态耗时不超过基线 Gen 0 耗时 `42.13 s`（不牺牲吞吐，预期 `~40 s`）；
    - Gen 0 得分与基线实测 `0.32402` 误差 `< 1e-5`，落盘 `best_result.pt` 通过 `plot_trajectory.load_result()` 校验。
- **A5（小规模多任务 / 资源安全端到端冒烟）**：
  - 以 `--num_envs 2`（符合 AGENTS.md 第 6 节资源安全）或有界后端契约测试验证纯腿/混合配置与 `save_optimization_process=True`（生成有效 `progress.pt`）均正常工作。
- **A6（公开接口与产物零破坏）**：
  - CLI 参数解析、Hydra 覆盖、`fit_reference` 签名、`CMAESOptimizer` 公开方法/属性（含 `scores_buffer`）及 `best_result.pt` v2/v3、`config.pt`、`mean_XXX.pt`、`progress.pt`、TensorBoard tags 均与现有契约完全一致。
- **A7（文档一致性）**：
  - `docs/usage.md`、ADR 0022 及 `.scratch/issue_23/` 记录与最终实现一致。
