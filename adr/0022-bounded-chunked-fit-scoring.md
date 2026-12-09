# 使用定长分块轨迹缓冲与微批双精度评分降低拟合显存

状态：**Accepted**（用户于 2026-12-09 明确选定 **A1+B3（GPU 轨迹缓冲）** 并批准本 ADR）。

## 背景与问题

在 `Isaac-Pace-Sevnce-X3mini-v0`（`num_envs=4096`、`9999` 步、16 关节）拟合场景下，实测纯仿真环境仅占 `1.78 GiB`（`newton_mjwarp`）或 `3.57 GiB`（`isaacsim_physx`）显存，但现行 `scripts/pace/fit.py` 与 `src/pace_sim2real/optim/cma_es.py` 产生了 `19.4 GiB` PyTorch 活跃峰值与 `21.3 GiB` 保留显存：
1. `fit_reference` 预分配全轨迹 `positions`/`velocities` `(T+1, P, J)` 占 `5.0 GiB`；
2. `CMAESOptimizer` 预分配全种群 `sim_dof_pos_buffer`/`sim_dof_vel_buffer` `(P, T, J)` 占 `2.5 GiB`；
3. `opt.tell()` 一次性对全轨迹做索引拷贝、偏置减法与双精度平方差产生 `+13.8 GiB` 瞬时峰值及缓存滞留。

总显存因此在 `newton_mjwarp` 达 `22.5 GiB`（并在第 2 代触发 Warp OOM），在 `isaacsim_physx` 超过 `24 GiB` 无法运行。

## 备选方案

1. **A1+B3（已选定：定长分块 `fit_reference` + 微批 `tell()` + GPU 时间优先轨迹缓冲）**：`fit_reference` 仅保留定长可复用 GPU 分块缓冲（约 `64 MiB`）；`CMAESOptimizer.tell()` 按固定元素预算（约 `32 MiB` `float64`）分片执行原子有限性检查、偏置减法与原地双精度平方误差归约；`sim_dof_pos_buffer` / `sim_dof_vel_buffer` 保持在优化器设备（GPU）并改为时间优先 `[T, P, J]` 连续布局。
2. **A1+B1（未选定：同 A1，轨迹缓冲移至 CPU 内存）**：进一步减少 `2.44 GiB` GPU 显存，但增加等量主机 CPU 内存与每代约 `+0.32 s` D2H 拷贝及首代缺页开销。
3. **仅分块 `tell()`（A3）**：保留 `fit_reference` 的 `5.0 GiB` 全轨迹缓冲，显存仍随轨迹长度以 `8*P*J` 字节/步线性膨胀，全面劣于 A1。
4. **逐步流式累加（A2）**：每步零缓冲直接评分，仅比 A1 少 `~64 MiB`，但每步新增十余次核函数与索引开销，回退既有吞吐优化。
5. **取消轨迹缓冲、出现新最优时重放仿真器（B2）**：每代刷新最优均需重跑 4096 环境全轨迹，严重牺牲吞吐；若延后至结束再重放，则破坏中途落盘 `best_result.pt` 与独立 `CMAESOptimizer` 契约（ADR 0010）。
6. **缩减物理引擎 GPU 缓冲配置**：纯仿真显存本就极小，修改预设收益微弱且带来其他任务缓冲溢出风险。

## 决策与理由

采用 **A1+B3**（定长分块 rollout 缓冲 + 微批原子校验与原地 `fp64` 归约 + GPU 时间优先 `[T, P, J]` 内部轨迹缓冲）：
- 不改变 `fit.py` CLI/Hydra、`fit_reference`、`CMAESOptimizer` 公开接口及 ADR 0007/0010/0013 输出契约；
- 保持 `float32` 偏置减法与双精度平方误差归约语义不变；
- 消除 `5.0 GiB` 全轨迹 rollout 缓冲与 `+13.8 GiB` `tell()` 尖峰，将 4096×9999 进程显存降至 `4.41 GiB`（Newton）/ `6.18 GiB`（PhysX），在 24 GB 显卡上留出 `16.8–18.6 GiB` 充足余量；
- 轨迹缓冲保留在 GPU 带来**零额外主机 CPU 内存开销**与**最优稳态吞吐**（无 D2H 拷贝与 CPU 首代缺页），且单代总耗时在 Newton 上快于基线；
- 将最后余数分块的 `tell()` 安排在终态有限性校验之后，保留“仅完整有效 rollout 可进化”的不变量。

## 影响与权衡

- 4096×9999 进程显存：`newton_mjwarp` `22.51 GiB → 4.41 GiB`（-80.4%），`isaacsim_physx` `>24 GiB OOM → 6.18 GiB`；CPU 峰值 RSS 无额外增长。
- 优化器内部 `sim_dof_pos_buffer` / `sim_dof_vel_buffer` 仍占用 `4 * T * P * (L + W)` 字节 GPU 显存（4096×16 约 `256 KiB/步`，`T=40,000` 时约 `9.8 GiB`，仍在 24 GB 显卡安全范围内）。
- 同步更新 `docs/usage.md` 中旧全轨迹缓冲字节公式（取代原 `8*(N+1)*P*J` 描述），并补充边界、输入不变性与数值等价性回归测试。

## 证据

受控原型实测（RTX A5000 24 GB，X3mini 4096 环境，9999 步，2 代）完整记录见 [research.md](../.scratch/issue_23/research.md)：
- `newton_mjwarp`：基线 `23,052 MiB`（Gen 1 OOM，Gen 0 `42.13 s`）→ `A1+B3` `4,512 MiB`（Gen 0 `39.87 s` / Gen 1 `39.97 s`，`tell = 0.157 s`）。
- `isaacsim_physx`：基线 `>24 GB` OOM → `A1+B3` `6,330 MiB`（Gen 0 `65.15 s` / Gen 1 `65.27 s`，`tell = 0.166 s`）。
- Gen 0/Gen 1 得分与 RMSE 与基线一致，且落盘 `best_result.pt` 通过 `plot_trajectory.py:load_result()` 复算校验。

## 审批引用

用户于 2026-12-09 明确答复：“1. 选择A1+B3,GPU轨迹缓冲，批准ADR_0022；2. 批准进入specify”。
