# Issue #23 · Verification：正式验收报告

状态：**Passed**（全部适用验收标准 A1–A7 均通过实测与核查；全库 pytest 中 2 项既有无关失败已单独标注，确认源于先于本任务的未提交改动）。
依据：[requirements.md](requirements.md)（Approved）、[spec.md](spec.md)（Approved）、[interfaces.md](interfaces.md)（Approved）、[plan.md](plan.md)（Approved）、[ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md)（Accepted，A1+B3）。

---

## 1. 验收环境与改动范围确认

- **硬件与软件**：NVIDIA RTX A5000（`24564 MiB`，测试前空闲 `23078 MiB`）、主机内存 `30 GiB`（测试前可用 `18 GiB`）、`torch 2.11.0+cu130`、`warp 1.17.0`、`isaaclab 45.1.0`。
- **Issue #23 改动文件**（`git diff --stat`）：
  - `src/pace_sim2real/optim/cma_es.py`（`+53 / -22`）
  - `scripts/pace/fit.py`（`+35 / -15`）
  - `tests/test_mixed_collection_fit.py`（`+386 / -0`）
  - `docs/usage.md`（`+1 / -1`）
  - `adr/0022-bounded-chunked-fit-scoring.md`（新增，Accepted）
  - 工作树中先于本任务存在的未提交改动（`src/pace_sim2real/utils/sample_period.py`、`src/pace_sim2real/tasks/pace/config/x3mini/env_cfg.py`、`.scratch/csv_reference_selection/*`）保持未触碰。

---

## 2. 验收标准逐项核验（A1–A7）

| 验收项 | 执行顺序 | 实测命令与结果 | 判定 |
| --- | --- | --- | --- |
| **A1（既有回归与静态检查）** | V1 | - `uv run ruff check scripts/pace/fit.py src/pace_sim2real/optim/cma_es.py tests/test_mixed_collection_fit.py` → `All checks passed!`（退出码 0）<br>- `uv run ruff format --check scripts/pace/fit.py src/pace_sim2real/optim/cma_es.py` → `2 files already formatted`（退出码 0）<br>- `uv run python -m isaaclab_task_lint` → `registrations=4 environments=5 components=36 violations=0 unresolved=0 missing_rules=0`（退出码 0）<br>- `uv run pytest tests/test_mixed_collection_fit.py` → **`50 passed`**（退出码 0）<br>- 全库 `uv run pytest` → `321 passed, 8 skipped, 2 failed`（2 项失败为 `tests/test_csv_data_converter.py::test_grid` 与 `test_feasible_grid_with_endpoint_jitter`，系工作树中既有未提交改动 `src/pace_sim2real/utils/sample_period.py` 所致，与 Issue #23 无关） | **PASS**（本变更零退化；既有无关失败见第 4 节说明） |
| **A2（新增边界与数值等价测试）** | V1 | 新增 6 项测试全部在 `tests/test_mixed_collection_fit.py` 中通过：<br>- `test_optimizer_microbatched_tell_matches_exact_objective_and_preserves_inputs`（4 组参数化：混合广播、混合分块、纯腿逐步、纯速度子集，跨 `_TELL_MAX_ELEMENTS=10` 边界，`rtol=1e-12, atol=1e-12` 校验、`float64` 输入不可变性校验、`plot_trajectory.load_result()` 校验）<br>- `test_optimizer_microbatched_tell_rejects_late_nonfinite_atomically`（后段微批 `NaN` 与 `stride(1)==0` 共享参考 `inf` 原子拒绝，不改动状态与既落盘 `best_result.pt`）<br>- `test_chunked_fit_reference_matches_objective_and_rejects_faults_across_chunks`（跨 `_ROLLOUT_CHUNK_ELEMENTS=8` 分块 `T=5`/`T=4` 校验、早块/末块/终态 `NaN` 且确认 `scores_counter < num_samples`、终止即时中断、子集纯速度与保持关节 `NaN` 拒绝） | **PASS** |
| **A3（`isaacsim_physx` 4096 环境受控实测）** | V4 | 命令：`OMNI_KIT_ACCEPT_EULA=YES uv run python .scratch/issue_23/verify_run.py --task Isaac-Pace-Sevnce-X3mini-v0 physics=isaacsim_physx --num_envs 4096 env.sim2real.data_dir=motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt env.sim2real.cmaes.max_iteration=2`（调用未改动生产 `scripts/pace/fit.py:main()`）：<br>- 退出码：`0`（24 GB 显卡无 OOM 完成全部 2 代 9999 步）<br>- 进程峰值显存：`6,330.0 MiB`（**`6.18 GiB`** `<= 8.0 GiB`；24 GB 显卡余量 **`16.36 GiB`**）<br>- PyTorch 峰值保留 / 活跃：`2,704.0 MiB`（**`2.64 GiB`** `<= 3.0 GiB`） / `2,672.0 MiB`<br>- CPU 峰值 RSS：`7,778.1 MiB`（`7.60 GiB`，零额外轨迹缓冲）<br>- 单代耗时：Gen 0 `67.422 s` / Gen 1 `63.389 s`<br>- 产物校验：`best_result.pt`（v2，Gen 1 idx=1168，score=`0.03309543773`，`sim_dof_pos [9999,12]`，`sim_dof_vel [9999,4]`）通过 `plot_trajectory.load_result()`；`config.pt`、`mean_000.pt`、TensorBoard 事件齐全 | **PASS** |
| **A4（`newton_mjwarp` 4096 环境受控实测）** | V3 | 命令：`uv run python .scratch/issue_23/verify_run.py --task Isaac-Pace-Sevnce-X3mini-v0 --num_envs 4096 env.sim2real.data_dir=motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt env.sim2real.cmaes.max_iteration=2`（调用未改动生产 `scripts/pace/fit.py:main()`）：<br>- 退出码：`0`（无 OOM 完成全部 2 代 9999 步，消除基线 Gen 1 Warp OOM）<br>- 进程峰值显存：`4,510.0 MiB`（**`4.40 GiB`** `<= 6.0 GiB`，较基线 `23,052 MiB` 下降 **`80.4%`**；余量 **`18.14 GiB`**）<br>- PyTorch 峰值保留 / 活跃：`2,696.0 MiB`（**`2.63 GiB`** `<= 3.0 GiB`） / `2,671.1 MiB`<br>- CPU 峰值 RSS：`2,884.3 MiB`（与基线 `2,882.4 MiB` 一致）<br>- 单代耗时：Gen 0 **`39.113 s`** / Gen 1 **`39.319 s`**（快于基线 Gen 0 `42.125 s`，不牺牲吞吐）<br>- 数值一致性：Gen 0 score=`0.32402033`（与基线 `0.32402` 误差 `< 1e-6`）；Gen 1 score=`0.158442000814`（idx=1760）<br>- 产物校验：`best_result.pt` 通过 `plot_trajectory.load_result()`；`config.pt`、`mean_000.pt`、TensorBoard 事件齐全 | **PASS** |
| **A5（小规模 CLI 端到端冒烟）** | V2 | 直接运行原始 CLI `uv run python scripts/pace/fit.py --task Isaac-Pace-Sevnce-X3mini-v0 --num_envs 2 env.sim2real.data_dir=motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt env.sim2real.cmaes.max_iteration=2 env.sim2real.cmaes.save_optimization_process=True`（临时 cwd 隔离日志）：<br>- 退出码：`0`（耗时 31 s）<br>- 验证通过：`best_result.pt`（v2，score=`0.4536385`，经 `load_result()` 校验）、`progress.pt`（`scores_buffer (2, 2)`、`sim_params_buffer` 长度 2）、`mean_000.pt (61,)`、`config.pt (dt=0.002)`、TensorBoard 事件（1 个） | **PASS** |
| **A6（公开接口与产物零破坏）** | V1–V4 | CLI 参数、Hydra 覆盖、`fit_reference`、`CMAESOptimizer` 公开方法与 `scores_buffer` 及所有持久化产物格式均经 V1–V4 端到端核验，无任何破坏性变更 | **PASS** |
| **A7（文档一致性）** | V1 | `docs/usage.md` 第 147 行已更新为定长分块缓冲（`~64 MiB`）、微批双精度评分与优化器响应缓冲 `4*samples*population*(legs+wheels)` 字节；`adr/0022-bounded-chunked-fit-scoring.md` 与 `.scratch/issue_23/*` 已同步 | **PASS** |

---

## 3. 优化前后核心指标汇总（`Isaac-Pace-Sevnce-X3mini-v0`, `num_envs=4096`, `9999` 步）

| 后端 | 指标 | 优化前（基线） | 优化后（生产代码实测） | 变化 |
| --- | --- | ---: | ---: | --- |
| `newton_mjwarp` | 进程峰值显存 | `23,052 MiB`（22.51 GiB，Gen 1 OOM） | **`4,510 MiB`（4.40 GiB）** | **`-18,542 MiB`（-80.4%）** |
| `newton_mjwarp` | PyTorch 峰值保留 | `21,302 MiB`（20.80 GiB） | **`2,696 MiB`（2.63 GiB）** | **`-18,606 MiB`（-87.3%）** |
| `newton_mjwarp` | 单代总耗时 | `42.13 s`（Gen 0） | **`39.11 s` / `39.32 s`** | **更快约 2.8 s/代（-6.7%）** |
| `newton_mjwarp` | CPU 峰值 RSS | `2,882 MiB` | **`2,884 MiB`** | 基本不变（+2 MiB） |
| `isaacsim_physx` | 进程峰值显存 | **`>24,564 MiB`（OOM 无法运行）** | **`6,330 MiB`（6.18 GiB）** | **24 GB 显卡留余 `16.36 GiB`** |
| `isaacsim_physx` | PyTorch 峰值保留 | >24 GiB OOM | **`2,704 MiB`（2.64 GiB）** | 稳定低于 3.0 GiB |
| `isaacsim_physx` | 单代总耗时 | 无法运行 | **`67.42 s` / `63.39 s`** | 稳定完成 2 代 |
| `isaacsim_physx` | CPU 峰值 RSS | `7,181 MiB`（`env_only`） | **`7,778 MiB`** | 零额外 CPU 轨迹缓冲 |

---

## 4. 未执行项与剩余说明

- **受控实测边界（按已批准 R6）**：4096 环境实测采用完整 `9999` 步 × `2` 代受控验证，未执行 400 代全量长时拟合；两代实测已确认 PyTorch 显存在第 1 代后完全收敛且无跨代增长（Gen 0 后与 Gen 1 后峰值持平）。
- **既有无关测试失败**：全库 `uv run pytest` 中 `tests/test_csv_data_converter.py` 的 2 项失败由工作树中先于 Issue #23 的未提交改动 `src/pace_sim2real/utils/sample_period.py` 引起，本任务未修改该文件。
- **扩展边界**：按已批准 A1+B3（ADR 0022），优化器内部 GPU 轨迹缓冲仍占用 `4 * T * P * (L + W)` 字节（4096×16 约 `256 KiB/步`，`9999` 步占 `2.44 GiB`）；在 24 GB 显卡上即使轨迹增至 4 倍长度（`40,000` 步），PhysX 总显存也仅约 `13.5 GiB`，仍有充足余量。
