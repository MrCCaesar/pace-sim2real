# Issue #23 · 优化 fit 时的显存占用

状态：**Approved**（用户于 2026-12-09 确认全部 4 项需求边界并批准进入 Research 阶段）。来源：[Issue #23](https://github.com/MrCCaesar/pace-sim2real/issues/23)（状态：OPEN，读取时无标签、无评论）。

## 已确认的事实

### 1. Issue 原始描述
- 报告现象：
  - 命令 A（PhysX 后端）：
    `uv run python scripts/pace/fit.py --task Isaac-Pace-Sevnce-X3mini-v0 physics=isaacsim_physx --num_envs 4096 env.sim2real.data_dir=motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt env.sim2real.cmaes.max_iteration=400`
    显存占用超过 24 GB，导致无法使用 `isaacsim_physx` 运行 4096 环境辨识。
  - 命令 B（默认后端 `newton_mjwarp`）：
    `uv run python scripts/pace/fit.py --task Isaac-Pace-Sevnce-X3mini-v0 --num_envs 4096 env.sim2real.data_dir=motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt env.sim2real.cmaes.max_iteration=400`
    显存占用约 22 GB。
- Issue 具体需求：
  1. 不改变现有接口和功能。
  2. 降低 `fit.py` 辨识过程的显存占用。

### 2. 本机环境与数据事实（已核实）
- GPU：NVIDIA RTX A5000，总显存 `24564 MiB`（约 24 GiB），核查时可用显存 `23087 MiB`（系统/其他进程约占用 1.5 GiB）。
- 参考数据 `data/Isaac-Pace-Sevnce-X3mini-v0/motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt`（CPU 读取确认）：
  - 样本步数：`9999`（`time: (9999,) float64`）
  - 位置跟踪关节（腿关节）：`dof_pos` / `des_dof_pos: (9999, 12) float32`
  - 速度跟踪关节（轮关节）：`dof_vel` / `des_dof_vel: (9999, 4) float32`

### 3. 仓库任务与既有契约事实（静态代码与 ADR 核实）
- 任务 `Isaac-Pace-Sevnce-X3mini-v0`（`src/pace_sim2real/tasks/pace/config/x3mini/env_cfg.py`）：12 个腿关节 + 4 个轮关节（共 16 关节），`sim.dt = 0.002`（500 Hz），`decimation = 1`，默认 `separate_dynamic_friction = True`（在 `NewtonCfg` 后端会被 `validate_config()` 自动关闭）。
- 共享基类 `PaceSim2realEnvCfg`（`src/pace_sim2real/tasks/pace/pace_sim2real_env_cfg.py`）：默认物理预设为 `newton_mjwarp`，同时支持 `isaacsim_physx`、`ovphysx`、`physx`、`newton_kamino`。仓库还包含纯腿（`anymal_d`）、腿轮混合（`x5`）、模板任务及部分关节子集拟合能力（`SubsetControl`）。
- 既有已批准决策（必须保持兼容）：
  - `adr/0007-scaled-mixed-response-objective.md`：按组缩放并加权混合响应均方误差目标函数，并输出原单位 RMSE。
  - `adr/0010-paired-evaluated-fit-results.md`：保存全程已评估最佳候选及其匹配仿真响应（`best_result.pt`），均值文件（`mean_XXX.pt`）作诊断。
  - `adr/0013-partial-fit-result-version.md`：保留 v2 全量与 v3 部分/纯速度拟合结果契约。

## 用户已确认的需求与验收边界（Approved）

- **R1（接口与功能保持）**：不改变现有对外接口与功能行为，涵盖：`fit.py` CLI 参数与 Hydra 覆盖、`fit_reference` 与 `CMAESOptimizer` 公开接口、既有物理与目标函数语义（ADR 0007/0010/0013），以及全部既有输出产物（`config.pt`、含匹配仿真轨迹 `sim_dof_pos`/`sim_dof_vel` 的 `best_result.pt`、`mean_XXX.pt`、TensorBoard 日志、可选 `save_optimization_process=True` 的 `progress.pt` 及视频录制）。
- **R2（24 GB 显卡稳定运行）**：降低 `scripts/pace/fit.py` 辨识过程的 GPU 峰值显存占用，使 Issue #23 两条 4096 环境命令（`physics=isaacsim_physx` 与默认 `newton_mjwarp`）均可在 24 GB 显卡上稳定运行，不发生 OOM。
- **R3（数值等价性）**：保持双精度误差计算语义与目标函数数学定义不变；在相同任务、数据、物理后端与随机种子下，允许因等价计算顺序带来的双精度浮点舍入级极小差异；不得通过减少 `num_envs`、截断/降采样参考轨迹或跳过有限性检查来换取显存下降。
- **R4（吞吐约束）**：期望不牺牲现有吞吐（单代/总运行耗时不应出现退化）。
- **R5（通用覆盖范围）**：通用覆盖仓库内全部 PACE 辨识任务（纯腿、腿轮混合、部分关节子集）以及 `isaacsim_physx` / `newton_mjwarp` 两个主要物理后端，并以 Issue #23 两条 X3mini 4096 环境命令作为核心基准场景。
- **R6（受控实测验证边界）**：在 Research 与 Verify 阶段采用完整 9999 步、少量代数（如 1–3 代）的受控运行安全测得 4096 环境峰值显存与单代耗时基线及优化后对比数据（不执行 400 代全量耗时拟合）。

## 延后决策（在 Research / Specify 阶段推进）

- 4096 环境下峰值显存的逐项组成拆解（物理引擎/仿真场景 vs `fit.py` / `CMAESOptimizer` 张量缓冲 vs 临时中间张量 vs CUDA 分配器缓存）。
- 具体显存优化技术路线（张量生命周期、流式/分块累加、最佳候选轨迹获取策略、后端配置项评估等）。
- 内部模块结构调整、具体回归测试与验收脚本设计。
