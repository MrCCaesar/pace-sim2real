# Issue #23 · Research：fit.py 显存拆解与可行优化方案对比

状态：**Approved**（用户于 2026-12-09 选定 **候选 1（A1+B3，GPU 轨迹缓冲）**、批准 [ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md) 并授权进入 Specify）。
依据：[requirements.md](requirements.md)（Approved，R1–R6）。

---

## 1. 已确认的实验环境与工具版本

- **硬件**：NVIDIA RTX A5000（总显存 `24564 MiB` ≈ 24 GiB，桌面空闲约 `23.0–23.5 GiB`）；主机内存 `30 GiB`（实验期间可用约 `17 GiB`）。
- **软件栈**：`torch 2.11.0+cu130`、`warp 1.17.0`、`isaaclab 45.1.0`、NVIDIA Driver `595.99.02`（CUDA 13.2）。
- **基准工作负载**（来自 Issue #23）：
  - 任务：`Isaac-Pace-Sevnce-X3mini-v0`（`num_envs=4096`，12 个位置跟踪腿关节 + 4 个速度跟踪轮关节 = 16 关节，`dt=0.002 s`，`decimation=1`）。
  - 数据：`data/Isaac-Pace-Sevnce-X3mini-v0/motor_test_x3_003/motor_test_0.1_4_pd_250_10/chirp_data_filtered.pt`（`T=9999` 步，`dof_pos/des_dof_pos: (9999, 12) float32`，`dof_vel/des_dof_vel: (9999, 4) float32`，`time: (9999,) float64`）。
  - 受控实测预算（按 R6）：完整 `9999` 步、`max_iteration=2`（2 代 CMA-ES），无可视化器（headless），临时日志写 `/tmp`。
- **实验脚本（仅用于 Research 阶段临时测量，未修改任何仓库源码，验收交付前已清理）**：
  - `profile_vram.py`：分阶段测量 `env_only` 与基线 `full_fit` 的显存与耗时。
  - `bench_options.py`：对比两个主要候选方案（GPU 轨迹缓冲 vs CPU 轨迹缓冲）在两个后端上的 4096 环境实测结果，并调用 `scripts/pace/plot_trajectory.py:load_result()` 校验落盘 `best_result.pt`。

---

## 2. 显存占用根因拆解（Confirmed Facts & Empirical Evidence）

### 2.1 纯仿真环境基线（`env_only`，无 `fit.py` / `CMAESOptimizer` 轨迹缓冲）

| 物理后端 | `num_envs` | 进程显存 (`pid_nvml`) | 整卡已用 (`device_used`) | PyTorch 峰值已分配 / 已保留 | CPU 峰值 RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| `newton_mjwarp` | 2 | 582 MiB (0.57 GiB) | 2,230 MiB | 0.0 / 2.0 MiB | 1,704 MiB |
| `isaacsim_physx` | 2 | 2,346 MiB (2.29 GiB) | 4,173 MiB | 0.0 / 2.0 MiB | 3,755 MiB |
| `newton_mjwarp` | 4096 | **1,822 MiB (1.78 GiB)** | 3,071 MiB | 16.7 / 28.0 MiB | 2,865 MiB |
| `isaacsim_physx` | 4096 | **3,654 MiB (3.57 GiB)** | 4,648 MiB | 16.8 / 30.0 MiB | 7,181 MiB |

**核心结论 1**：在 4096 环境下，物理仿真器自身显存占用非常低——`newton_mjwarp` 仅 **1.78 GiB**，`isaacsim_physx`（含 Kit headless 与 PhysX）仅 **3.57 GiB**（两者差值约 **1.79 GiB**）。Issue #23 报告的 22 GB / >24 GB 显存占用中，**超过 19–21 GiB（约 85%–91%）完全来自 `scripts/pace/fit.py` 与 `src/pace_sim2real/optim/cma_es.py` 的 PyTorch 张量**。

### 2.2 现行 `fit.py` + `CMAESOptimizer` 基线逐阶段显存拆解（`newton_mjwarp`, `num_envs=4096`, `T=9999`）

| 阶段 | 进程显存 (`pid_nvml`) | 整卡已用 | PyTorch 活跃 (`alloc`) | PyTorch 保留 (`reserved`) | PyTorch 峰值 (`peak_alloc` / `peak_res`) | 增量来源（理论精确公式与实测一致） |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `0_before_launch` | 204 MiB | 1,213 MiB | 0 MiB | 0 MiB | 0 / 0 MiB | CUDA 上下文 |
| `2_after_gym_make` | 1,460 MiB | 2,468 MiB | 3.7 MiB | 6 MiB | 5.9 / 6 MiB | Newton 4096 环境构建（+1,256 MiB） |
| `3_after_cmaes_init` | 3,966 MiB | 4,976 MiB | **2,505.9 MiB** | 2,512 MiB | 2,508.8 / 2,512 MiB | **来源 #3（+2,502 MiB）**：`sim_dof_pos_buffer` `(4096,9999,12) fp32`（1,874.8 MiB）+ `sim_dof_vel_buffer` `(4096,9999,4) fp32`（624.9 MiB）+ `scores_buffer`（6.25 MiB） |
| `4_after_fit_buffers` | 8,966 MiB | 9,976 MiB | **7,509.0 MiB** | 7,512 MiB | 7,509.0 / 7,512 MiB | **来源 #2（+5,003 MiB）**：`fit_reference` 预分配全轨迹 `positions` + `velocities` 各 `(10000,4096,16) fp32`（各 2,500 MiB） |
| `6_gen0_after_rollout` | 9,354 MiB | 10,362 MiB | 7,518.7 MiB | 7,540 MiB | 7,522.0 / 7,540 MiB | Warp CUDA Graph 捕获（+360 MiB） |
| **`7_gen0_after_tell`** | **22,980 MiB** | **23,988 MiB** | 7,518.7 MiB | **21,294 MiB** | **19,393.5 / 21,294 MiB** | **来源 #1（+13,754 MiB 尖峰！）**：见下方明细 |
| Gen 1 `env.step()` | **23,052 MiB → OOM** | **24,062 MiB**（仅剩 123 MiB） | — | **21,302 MiB** | 19,393.5 / 21,302 MiB | PyTorch 缓存分配器在 `tell()` 后持续锁定 `21,294 MiB` 保留显存，导致 Gen 1 时 Warp CUDA Graph 启动报 `Warp CUDA error 2: out of memory` |

**来源 #1（`opt.tell()` 内部 `+11,875 MiB` 活跃尖峰 + `+1,900 MiB` 分配器缓存碎片 = `+13,754 MiB`）精确分解**：
1. `fit.py:286,288` 高级索引复制：`positions[:-1, :, leg_ids]`（`1,875 MiB`）+ `velocities[:-1, :, wheel_ids]`（`625 MiB`）= **`+2,500 MiB`** 同时作为实参存活。
2. `cma_es.py:217` 有限性检查：`torch.isfinite(simulated)`（`469 MiB` bool）与对 `expand` 零步长视图调用 `torch.isfinite(measured)` 物化出的 `469 MiB` bool 张量。
3. `cma_es.py:223` 编码器偏置减法：`q = q - self.sim_params[:, None, self.bias_idx]` 新分配 `(4096, 9999, 12) fp32` = **`+1,875 MiB`**。
4. `cma_es.py:225` 双精度平方误差一次性物化：`(q.double() - measured_q.double()).square().sum(dim=1)` 中：
   - `q.double()` 分配 `(4096, 9999, 12) fp64` = **`3,750 MiB`**；
   - 减法输出分配 `fp64` = **`3,750 MiB`**（与 `q.double()` 同时存活 = **`7,500 MiB`**）；
   - `.square()` 再分配 `fp64` = **`3,750 MiB`**（与差值同时存活 = **`7,500 MiB`**）。
   - 理论瞬时总活跃：`7,509 + 2,500 + 1,875 + 7,500 = 19,384 MiB`，与实测 `torch_peak_alloc_mib = 19,393.5 MiB` 误差不足 `0.05%`！
5. **为何 `isaacsim_physx` 必然超过 24 GB**：仅仿真器本身多 `1,832 MiB`（`3,654` vs `1,822 MiB`），叠加 PyTorch `21,294 MiB` 保留显存后总需求约 `25.0+ GiB`，在 24 GB 显卡上必然 OOM。

### 2.3 其他相关组件核实（非瓶颈 / 不在范围）
- `PaceDCMotor`（`pace_actuator.py`）：`DelayBuffer(11, 4096, 16) * 3` 仅约 `8.25 MiB`；`encoder_bias` 约 `0.25 MiB`。
- `SubsetControl`（`subset_control.py`）：`initial_q` / `initial_v` 共约 `0.5 MiB`。
- `scores_buffer`（`cma_es.py`）：`(400, 4096) fp32` 仅 `6.25 MiB`（已有单测 `test_mixed_collection_fit.py:434` 访问该属性）。
- `data_collection.py` / `replay.py`（`trajectory_simulation.py`）：默认 `--num_envs 1`，缓冲仅约 `1.2 MiB`，且不在 Issue #23（`fit.py`）范围内。
- `CMAESOptimizer.sim_dof_pos_buffer` / `sim_dof_vel_buffer`：全库 `grep` 及 `.scratch/issue_4/interfaces.md` 均确认二者为 `cma_es.py` 内部实现缓冲，非公开接口或测试访问属性。
- **历史提交核实（`b76b06d`、`94a6d85`）**：此前之所以改为全轨迹缓冲再一次 `tell()`，是为了消除逐步 `tell()` 时每步约 20 次小核函数与 4 次主机同步开销。同时 `docs/usage.md:147` 曾记录了旧公式 `8*(samples+1)*population*robot_joints` 字节，后续需同步更新文档。

---

## 3. 可行优化方案分析与对比

可将问题拆解为两个正交部分：
- **部分 A（消除来源 #1 的 `+13.8 GiB` 与来源 #2 的 `+5.0 GiB`，合计 `18.8 GiB`）**：
  - **A1（推荐基础机制）：固定元素预算的分块 rollout 缓冲 + `CMAESOptimizer.tell()` 内部微批双精度归约**
    - `fit_reference` 将全长 `(T+1, P, J)` 缓冲改为定长可复用分块缓冲 `(chunk_steps, P, J)`（例如按 `64 MiB` 预算，4096×16 时 `chunk_steps=128`；短轨迹自动取 `min(T, chunk_steps)`）。内层每步仍是完全相同的 2 次连续 `copy_`，仅每 `chunk_steps` 步（9999 步约 78 次）批量校验有限性并调用 `opt.tell()`；最后一个余数分块延迟到校验完终态（post-step final state）有限性后再调用 `opt.tell()`，确保任意瞬态或终态非有限都不会形成完整 rollout 或触发 `evolve()`。
    - `CMAESOptimizer.tell()` 自身也按固定元素预算（如 `4M` 元素 → `fp64` 仅 `32 MiB`）对输入分片处理：
      - 保持原子校验语义（Pass 1 先按分片校验所有组有限性，遇到 `NaN` 立即抛 `ValueError` 且不修改 `scores_counter`/`squared_errors`/缓冲；对 `expand` 零步长参考视图只检查单行，避免 4096 倍重复检查与 469 MiB bool 物化）。
      - Pass 2 先在 `float32` 减编码器偏置（与 `plot_trajectory.py` 复算语义一致），再转 `float64` 并用原地 `diff.sub_(meas_sub)`（PyTorch 内核寄存器自动提升 `fp32→fp64`，零临时拷贝）与 `diff.square_()`，累加至 `squared_errors`。
      - 即使外部调用方直接向 `opt.tell()` 传入完整 3D `[P, T, J]` 张量，也能获得同等 `O(1)` 中间显存保护。
    - `sim_dof_pos_buffer` / `sim_dof_vel_buffer` 内部布局改为时间优先 `[T, P, J]`，使分块写入成为 100% 连续批量拷贝（`buf[t0:t1].copy_(q_sub)`），取最优个体轨迹时仅切片单列 `[:, index]`（`0.61 MiB`）。
  - **A2（不推荐）：逐步流式累加（零分块缓冲）**
    - 比 A1 仅多省 `~64 MiB`（占 24 GB 的 0.26%），但每步增加约 12–15 次 PyTorch 小核与索引调用（9999 步增加约 15 万次内核启动），与 `b76b06d` 的吞吐优化方向冲突。
  - **A3（不推荐）：仅分块 `tell()`，保留 `fit_reference` 的 `5.0 GiB` 全轨迹缓冲**
    - 仍占用 `7.5 GiB` 持久显存且随轨迹长度 `T` 线性膨胀（768 KiB/步），全面劣于 A1。

- **部分 B（处理来源 #3：`sim_dof_pos_buffer` + `sim_dof_vel_buffer` 的 `2.44 GiB`）**：
  为满足 ADR 0010（每代刷新最佳时立即原子落盘精确配对的 `best_result.pt` 且支持无仿真器的独立 `CMAESOptimizer`），在完成整条轨迹前无法预知哪个候选胜出，因此本代所有候选的响应需暂存或重算：
  - **B1（CPU 内存暂存，`A1+B1`）**：将时间优先 `[T, P, J]` 的 `sim_dof_*_buffer` 放在 CPU 内存，每个分块在 `tell()` 中做连续 D2H 拷贝。GPU 显存与轨迹长度 `T` **严格无关（O(1)）**，额外占用 `2.44 GiB` 主机内存与每代约 `+0.32 s` 传输耗时。
  - **B3（GPU 显存暂存，`A1+B3`）**：将时间优先 `[T, P, J]` 的 `sim_dof_*_buffer` 留在 GPU 显存。GPU 显存占用 `2.44 GiB`（仍远低于 24 GB 上限，PhysX 总计仅 `6.18 GiB`），**零额外主机内存**、**零 D2H 传输耗时**。
  - **B2（不推荐/否决）：丢弃轨迹缓冲，出现新最优时重放仿真器**
    - CMA-ES 前中期几乎每代都刷新最优，重放 4096 环境 9999 步会让总耗时翻倍（违反 R4）；若延后到全部迭代结束才重放，则会破坏中途落盘 `best_result.pt` 与独立 `CMAESOptimizer` 接口（违反 R1 与 ADR 0010），且 PhysX 默认非增强确定性下重放轨迹可能与评估得分产生微小偏差。
  - **后端配置调优（不推荐）**：修改 `PhysxCfg`（如 `gpu_max_rigid_patch_count`）或场景配置收益极小（`env_only` 仅 3.57 GiB），却可能在其他任务/接触场景引发 PhysX GPU 缓冲溢出，且违背不改变物理配置边界的原则。

---

## 4. 受控原型实测对比（`Isaac-Pace-Sevnce-X3mini-v0`, `num_envs=4096`, `T=9999`, `max_iteration=2`）

| 方案 | 物理后端 | 进程显存峰值 (`pid_nvml`) | 整卡已用峰值 | PyTorch 峰值 (`alloc` / `reserved`) | CPU 峰值 RSS | 单代总耗时 (Gen 0 / Gen 1) | `tell` 耗时 (Gen 0 / Gen 1) | 数值与产物校验 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **基线（现行代码）** | `newton_mjwarp` | **23,052 MiB (22.51 GiB)** | 24,062 MiB | 19,393.5 / 21,302 MiB | 2,882 MiB | `42.13 s` / **Gen 1 OOM** | `0.136 s` / OOM | Gen 0 score=`0.32402` |
| **基线（Issue #23）** | `isaacsim_physx` | **>24,564 MiB (OOM)** | OOM | >24 GiB | — | OOM | OOM | 无法运行 |
| **候选 1（`A1+B3`：GPU 轨迹缓冲）** | `newton_mjwarp` | **4,512 MiB (4.41 GiB)**（**-80.4%**） | 5,520 MiB（剩 18.6 GiB） | 2,671.1 / 2,698 MiB | **2,884 MiB**（+1 MiB） | **`39.87 s` / `39.97 s`**（**更快 2.2 s**） | `0.212 s` / `0.157 s` | Gen 0=`0.32402` 完全一致；`load_result` 通过 |
| **候选 2（`A1+B1`：CPU 轨迹缓冲）** | `newton_mjwarp` | **2,010 MiB (1.96 GiB)**（**-91.3%**） | 3,020 MiB（剩 21.1 GiB） | **171.4 / 196 MiB**（**-99.1%**） | 4,991 MiB（+2.1 GiB） | **`40.76 s` / `40.36 s`**（**更快 1.8 s**） | `1.214 s` / `0.476 s` | Gen 0=`0.32402` 完全一致；Gen 1 与候选 1 12 位有效数字一致；`load_result` 通过 |
| **候选 1（`A1+B3`：GPU 轨迹缓冲）** | `isaacsim_physx` | **6,330 MiB (6.18 GiB)** | 7,353 MiB（剩 16.8 GiB） | 2,672.0 / 2,704 MiB | **7,745 MiB**（+0.56 GiB） | **`65.15 s` / `65.27 s`** | `0.219 s` / `0.166 s` | Gen 1 score=`0.03309543773`；`load_result` 通过 |
| **候选 2（`A1+B1`：CPU 轨迹缓冲）** | `isaacsim_physx` | **3,828 MiB (3.74 GiB)** | 5,108 MiB（剩 19.0 GiB） | **172.3 / 202 MiB** | 10,282 MiB（+3.1 GiB） | **`70.02 s` / `64.12 s`** | `1.340 s` / `0.485 s` | Gen 1 score=`0.03309543773` 与候选 1 12 位一致；`load_result` 通过 |

**重要实测发现**：
1. **显存降幅远超需求**：两种候选方案都将 `isaacsim_physx` 4096 环境的进程显存从 **>24 GiB OOM** 降至 **6.18 GiB（候选 1）** 或 **3.74 GiB（候选 2）**，24 GB 显卡上剩余显存达 **16.8–19.0 GiB**；`newton_mjwarp` 从 **22.51 GiB（且 Gen 1 OOM）** 降至 **4.41 GiB（候选 1）** 或 **1.96 GiB（候选 2）**。
2. **吞吐不仅未退化，反而略微提升**：在 `newton_mjwarp` 上，两种方案单代耗时（`39.97 s` / `40.36 s`）均**快于现行基线 `42.13 s`**——原因是写入 64 MiB 紧凑分块缓冲比顺序写入 5,000 MiB 全轨迹缓冲具有更好的 GPU 缓存/显存带宽局部性。
3. **数值等价且产物校验通过**：候选 1 与候选 2 在两个后端上所得 Gen 0/Gen 1 `score`、`position_rmse`、`velocity_rmse`、`candidate_index` 均一致，且落盘 `best_result.pt` 全部通过 `scripts/pace/plot_trajectory.py:load_result()` 的配对复算校验。

---

## 5. 风险、权衡与待确认决策

### 候选 1（`A1+B3`，GPU 轨迹缓冲）vs 候选 2（`A1+B1`，CPU 轨迹缓冲）核心取舍

| 维度 | 候选 1（`A1+B3`：GPU 轨迹缓冲） | 候选 2（`A1+B1`：CPU 轨迹缓冲） |
| --- | --- | --- |
| 4096×9999 进程显存（Newton / PhysX） | `4.41 GiB` / `6.18 GiB` | **`1.96 GiB` / `3.74 GiB`** |
| GPU 显存随轨迹长度 `T` 扩展性 | 线性增长（4096×16 约 `256 KiB/步`；`T=40,000` 时 PhysX 约 `13.5 GiB`） | **严格 O(1)**（无论 `T=10k` 或 `50k`，PyTorch 显存均约 `200 MiB`） |
| 额外主机 CPU 内存 | **0 GiB**（PhysX RSS `7.56 GiB`） | `+2.44 GiB`（PhysX RSS `10.04 GiB`，对 16 GB 主机内存较紧，30+ GB 主机内存宽裕） |
| 稳态每代耗时差异 | 最优（`tell ≈ 0.16 s`；无首代缺页开销） | 比候选 1 慢约 `+0.32 s/代`（`<0.8%`），首代多约 `0.8 s` CPU 内存初次分配缺页；仍快于基线 |

### 其他需在 Specify 明确的风险点
- **部分关节 / 纯腿 / 纯速度任务兼容**：需确保 `SubsetControl` 路径（`legs=()` 或 `wheels=()`）在分块 `fit_reference` 与 `tell()` 中行为不变。
- **非有限状态拒绝时机**：将最后一个余数分块的 `opt.tell()` 置于终态（post-step final state）有限性检查之后，保证终态或瞬态 `NaN` 均在 `opt.evolve()` 前抛出 `RuntimeError` 且 `scores_counter < num_samples`。
- **文档与测试同步**：`docs/usage.md:147` 记录了旧的 `8*(samples+1)*population*robot_joints` 缓冲说明，需在实施时同步更新；需新增针对大/中分块边界、瞬态/终态非有限、纯腿/纯速度/混合及与旧公式数值等价性的回归测试。

### 推荐意见（待用户确认）
- **核心路线**：采用 **A1（定长分块 `fit_reference` + 微批 `CMAESOptimizer.tell()` + 时间优先 `[T, P, J]` 内部轨迹缓冲）**，并形成 [ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md)（Proposed）。
- **关于轨迹缓冲驻留位置（B1 vs B3）的建议**：
  - **首选推荐候选 2（`A1+B1`，CPU 轨迹缓冲）**：将 GPU 显存压至接近仿真器理论下限（`3.74 GiB` PhysX / `1.96 GiB` Newton，相对 `env_only` 仅多 `~180 MiB`），且 GPU 显存严格 O(1) 不随轨迹长度增长，同时稳态速度仍快于基线（仅比 GPU 缓冲多 `<0.8%`），在 30+ GB 主机内存工作站上收益最大。
  - 若您更看重**零额外 CPU 内存占用**（例如兼容 16 GB 主机内存机器）或极致 `tell` 耗时，**候选 1（`A1+B3`，GPU 轨迹缓冲）** 同样可在 24 GB 显卡上留出 `16.8 GiB` 以上余量（PhysX `6.18 GiB`），也是非常稳健的备选。
