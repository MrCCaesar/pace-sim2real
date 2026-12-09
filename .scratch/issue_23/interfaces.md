# Issue #23 · Interfaces：契约与边界定义

状态：**Approved**（用户于 2026-12-09 批准 Specify，作为 Implement 权威契约）。
依据：[spec.md](spec.md)、[ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md)（Accepted）、既有契约 [.scratch/issue_4/interfaces.md](../issue_4/interfaces.md)。

---

## 1. 公开接口兼容性声明（Zero Breaking Changes）

本次显存优化**不改变任何公开 CLI、Hydra 配置键、Python 函数/类签名、输入/输出张量语义或持久化文件格式**。下表逐项锁定维持不变的对外契约及内部内存契约变更。

---

## 2. 项目公开接口契约

### 2.1 `scripts/pace/fit.py`

| 接口 | 签名与输入 | 输出 / 副作用 | 单位与坐标系 | 约束与错误处理 | 兼容与变更说明 |
| --- | --- | --- | --- | --- | --- |
| `main(argv: list[str] \| None = None)` | CLI 参数与 Hydra 覆盖（与现有完全一致：`--task`、`--num_envs`、`--device`、`--visualizer`、`physics=...`、`env.sim2real.*` 等） | 启动仿真，创建 `CMAESOptimizer`，执行 `fit_reference`，输出至 `logs/pace-sim2real/<task>/<timestamp>/` | 遵循任务配置与 `GLOSSARY.md` | 无效配置退出 `SystemExit`；要求 `decimation == 1`、`dt > 0` | **对外完全不变** |
| `fit_reference(env, data, opt, *, control=None)` | `env`: Isaac Lab 环境（或具兼容属性的包装器）；`data`: `load_reference_data` 返回字典（CPU 张量，`time[T]` `float64` 秒，`dof_pos`/`des_dof_pos` `[T, L]` `float32` rad，`dof_vel`/`des_dof_vel` `[T, W]` `float32` rad/s）；`opt`: `CMAESOptimizer`；`control`: 可选 `SubsetControl` | 返回 `opt.get_best_sim_params()`（`[K]` `float32`，位于 `opt.device`）；每代落盘 `best_result.pt` / `mean_XXX.pt` / TensorBoard | 位置 rad（输入物理量、保存测量系 `q - bias`）；速度 rad/s；时间 s | `use_newton_actuators=True` 或 `decimation!=1` 抛 `ValueError`；时钟偏差抛 `ValueError`；仿真关闭、环境终止/重置（即时中断）、任何关节瞬态或终态非有限抛 `RuntimeError`，且均不触发 `opt.evolve()` | **签名与可观测行为不变**；内部 rollout 缓冲由全轨迹 `(T+1, P, J)` 改为定长分块 `(chunk_steps, P, J)`（默认上限 `64 MiB`），最后余数块在终态有限性校验后提交 `opt.tell()` |

### 2.2 `src/pace_sim2real/optim/cma_es.py` · `CMAESOptimizer`

| 方法 / 属性 | 签名与输入类型/形状 | 输出 / 行为 | 约束与错误行为 | 兼容与变更说明 |
| --- | --- | --- | --- | --- |
| `__init__(bounds, population_size, log_dir, joint_order, max_iteration, data, device, epsilon=None, sigma=0.5, save_interval=10, save_optimization_process=False, separate_dynamic_friction=False, *, leg_order=None, wheel_order=None, position_error_scale=1.0, velocity_error_scale=1.0, position_weight=1.0, velocity_weight=1.0, reference_settings=None)` | 与现有完全一致：`bounds[K, 2]`、`population_size >= 2`、`max_iteration >= 1`、`data["time"]` 长度 `T >= 2` | 初始化 CMA、TensorBoard `SummaryWriter`、写入 `config.pt`，并在 `self.device` 预分配内部缓冲 | 非法参数/边界/数据抛 `ValueError` | **公开签名与校验不变**；内部 `sim_dof_pos_buffer` / `sim_dof_vel_buffer` 仍位于 `self.device`，但形状由 `(P, T, L/W)` 改为时间优先 `(T, P, L/W)`（内部实现细节，非公开契约） |
| `tell(sim_dof_pos, real_dof_pos, *, sim_dof_vel=None, real_dof_vel=None)` | 2D `[P, L]`/`[P, W]`（单步）或 3D `[P, C, L]`/`[P, C, W]`（任意分块 `1 <= C <= T - scores_counter`），位于 `self.device`；缺失组传 `None` 或空张量；`sim_dof_pos` 为物理关节角（rad），`real_dof_pos` 为测量坐标参考（rad），`*_vel` 为轮角速度（rad/s） | 无返回值；扣除一次腿关节编码器偏置后写入内部轨迹缓冲并累加 `float64` 逐关节平方误差；**不修改调用方传入张量** | 原子校验：维度、组存在性、形状、设备、样本总数超界或任意非有限值均抛 `ValueError`，失败时不改动 `scores_counter`、`squared_errors` 或内部轨迹缓冲 | **公开签名、异常与数学定义不变**；内部按 `_TELL_MAX_ELEMENTS`（`4 Mi` 元素，`fp64` 上限 `32 MiB`）分片校验与原地 `fp64` 归约；对 `stride(1)==0` 的共享参考视图仅校验单行 |
| `evolve()` | 无输入 | 要求 `scores_counter == num_samples`；按 ADR 0007 计算加权缩放目标与原单位 RMSE；若刷新历史最佳则按 ADR 0010 原子保存 `best_result.pt`；更新 CMA、写 TensorBoard 与按间隔写 `mean_XXX.pt`；清零 `scores_counter` 与 `squared_errors` 并采样下代种群 | 未满 `num_samples` 或目标非有限抛 `ValueError` | **行为不变**；`_result()` 从 `[T, P, L/W]` 切片 `[:, index].detach().cpu().clone()`，产出与原先完全相同的 `(T, L)` / `(T, W)` CPU `float32` 张量 |
| `update_simulator(...)`、`get_best_sim_params()`、`finished()`、`close()`、`save_reference_settings(...)`、`dynamic_friction()`、`scores_buffer` | 与现有完全一致 | 与现有完全一致 | 与现有完全一致 | **完全不变** |

---

## 3. 持久化数据产物契约（保持不变）

- **`config.pt`**：`schema_version`（2 或 3）、`leg_order`、`wheel_order`、参考数据与 `settings`——不变。
- **`best_result.pt`**（ADR 0010 / 0013，v2 与 v3）：包含 `params`、`parameter_names`、`leg_order`、`wheel_order`、`generation`、`candidate_index`、`time`、`original_time`、`reference`、`score`、`position_rmse`、`velocity_rmse`、`settings`、`delay_candidate`、`delay_steps`、`delay_seconds` 及有效组的 `sim_dof_pos`（CPU `float32[T, L]`，已减偏置）与 `sim_dof_vel`（CPU `float32[T, W]`）——格式与 `scripts/pace/plot_trajectory.py:load_result()` / `src/pace_sim2real/utils/fit_replay.py` 100% 兼容。
- **`mean_XXX.pt`**、**`progress.pt`**（含 `scores_buffer[G, P]` 与 `sim_params_buffer`）、**TensorBoard 事件文件**——不变。

---

## 4. 内部实现常量（非公开 API，不暴露为 CLI/Cfg）

| 符号 | 所在模块 | 默认值 | 含义与约束 |
| --- | --- | --- | --- |
| `_ROLLOUT_CHUNK_ELEMENTS` | `scripts/pace/fit.py` | `8 * 1024 * 1024`（`8,388,608`） | `fit_reference` 单个 `float32` rollout 分块缓冲元素预算（`32 MiB`/张量，`pos+vel` 共 `64 MiB`）；测试可通过 monkeypatch 缩小以验证多分块边界 |
| `_TELL_MAX_ELEMENTS` | `src/pace_sim2real/optim/cma_es.py` | `4 * 1024 * 1024`（`4,194,304`） | `CMAESOptimizer.tell()` 单次微批元素预算（`float64` 临时缓冲上限 `32 MiB`）；测试可通过 monkeypatch 缩小以验证多微批边界 |

---

## 5. 依赖的既有库 API 与项目 API 区分

- **既有第三方/框架库 API（不修改）**：
  - PyTorch (`torch 2.11.0+cu130`)：`Tensor.index_select`、`Tensor.transpose`、`Tensor.copy_`、`Tensor.to(dtype=torch.float64, copy=True)`、`Tensor.sub_`（支持 `fp32 -> fp64` 原地提升）、`Tensor.square_`、`Tensor.stride`、`torch.isfinite`、`torch.inference_mode`。
  - Isaac Lab (`45.1.0`) / Warp (`1.17.0`)：`ManagerBasedRLEnv.step/reset`、`ActionManager` CUDA Graph 捕获（`_replay_joint_actions`）、`Articulation.data.joint_pos.torch` / `joint_vel.torch`。
- **项目自身 API（本次在内部实现层优化，公开契约维持不变）**：
  - `scripts/pace/fit.py`: `fit_reference`、`main`
  - `src/pace_sim2real/optim/cma_es.py`: `CMAESOptimizer`
  - 下游消费者（不改动，用于回归验收）：`scripts/pace/plot_trajectory.py:load_result`、`src/pace_sim2real/utils/fit_replay.py`。
