# Issue #23 · Plan：实施任务拆分与验证顺序

状态：**Approved**（用户于 2026-12-09 批准计划并授权进入 Implement）。
依据：[requirements.md](requirements.md)（Approved）、[spec.md](spec.md)（Approved）、[interfaces.md](interfaces.md)（Approved）、[ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md)（Accepted，A1+B3）。

---

## 1. 任务拆分与依赖（T1–T5）

```text
T1 (cma_es.py) ──▶ T2 (fit.py) ──┬──▶ T3 (tests/test_mixed_collection_fit.py) ──┐
                                 └──▶ T4 (docs/usage.md)                       ├──▶ T5 (Implement 静态与小规模自检)
                                                                               ┘
```

| 任务 ID | 目标文件 | 实施内容（对应设计项与契约） | 依赖 | 任务级自检 |
| --- | --- | --- | --- | --- |
| **T1** | `src/pace_sim2real/optim/cma_es.py` | 落地 **D3、D4**：定义 `_TELL_MAX_ELEMENTS = 4 * 1024 * 1024`；将 `sim_dof_pos_buffer` / `sim_dof_vel_buffer` 保持在 `self.device` 并改为时间优先 `(num_samples, population_size, width)`；`_result()` 改为切片 `[:, index].detach().cpu().clone()`；重构 `tell()` 为 Pass 1 原子微批有限性校验（含 `stride(1) == 0` 单行快速路径）+ Pass 2 `float32` 偏置减法、连续写入与 `to(dtype=torch.float64, copy=True)` 原地 `sub_`/`square_` 归约。保持全部公开签名与校验异常不变。 | 无 | `uv run pytest tests/test_mixed_collection_fit.py` |
| **T2** | `scripts/pace/fit.py` | 落地 **D1、D2**（及 `fit_reference` docstring 同步）：定义 `_ROLLOUT_CHUNK_ELEMENTS = 8 * 1024 * 1024`；按 `chunk_steps = min(count, max(1, _ROLLOUT_CHUNK_ELEMENTS // max(1, batch * robot.num_joints)))` 预分配可复用 `(chunk_steps, batch, robot.num_joints)` 的 `positions`/`velocities` 及设备索引 `leg_ids_t`/`wheel_ids_t`；实现 `flush_chunk`（全关节有限性校验 + `index_select` + `transpose(0, 1)` + `opt.tell()`）；循环内仅刷新非末尾满块，循环结束后先验 post-step 终态有限性，再刷新最后余数块，再调用 `opt.evolve()`。保留 `_replay_joint_actions`、时钟/终止检查与 `SubsetControl` 路径。 | T1 | `uv run pytest tests/test_mixed_collection_fit.py` |
| **T3** | `tests/test_mixed_collection_fit.py` | 补齐 **A2** 回归测试（CPU 毫秒级运行，通过 monkeypatch 缩小 `_TELL_MAX_ELEMENTS` / `_ROLLOUT_CHUNK_ELEMENTS` 强制跨块）：<br>1. 跨分块/微批数值等价（`<= 1e-12`，覆盖整除、余数、2D 单步、3D 整轨、纯腿、混合、纯速度子集及 `plot_trajectory.load_result()` 复算校验）；<br>2. 外部传入 `float64` `sim_dof_pos`/`sim_dof_vel` 时调用方原张量不可变；<br>3. `tell()` 后段微批非有限原子拒绝（不改 `scores_counter`、`squared_errors`、`best_result.pt`）与 `expand` 零步长参考非有限校验；<br>4. 多分块 `fit_reference` 故障拒绝（早块瞬态 `NaN`、末块瞬态 `NaN`、post-step 终态 `NaN` 且确认 `scores_counter < num_samples`、子集保持关节 `NaN` 及即时终止中断）。 | T1, T2 | `uv run pytest` |
| **T4** | `docs/usage.md` | 落地 **D5**：更新第 147 行附近拟合缓冲说明，替换旧的 `8*(samples+1)*population*robot_joints` 全状态缓冲描述，准确说明定长分块 rollout 缓冲、微批双精度评分与 GPU 优化器响应缓冲（`4*samples*population*(legs+wheels)` 字节）。 | T1, T2 | 检查文档措辞与 `spec.md` / `ADR 0022` 一致 |
| **T5** | 无生产改动（仅更新 `.scratch/issue_23/status.md`） | Implement 阶段收尾自检：运行全套 `uv run pytest`、代码静态检查（`uv run ruff check` 及适用 lint），确保无遗留破坏且工作树原有未提交改动不受干扰；准备进入正式 **Verify**。 | T1–T4 | 记录完整命令与结果，等待用户授权进入 Verify |

---

## 2. Verify 阶段验收顺序（待 Implement 完成并获授权后执行）

遵循 `AGENTS.md` 第 6 节资源安全规范：每次仿真前后核查 `nvidia-smi` 与 `free -h`，严格串行运行单个仿真进程，绝不并发启动多个仿真器。

1. **V1（对应 A1、A2、A6、A7）**：运行全套 CPU 单元测试 `uv run pytest` 与代码检查（`uv run ruff check`、`isaaclab-task-lint` 如适用），核对 `docs/usage.md` 与契约一致性。
2. **V2（对应 A5，资源安全小规模冒烟）**：使用 `--num_envs 2`（headless）运行实际 `scripts/pace/fit.py`（含 `env.sim2real.cmaes.save_optimization_process=True`），验证 `config.pt`、`best_result.pt`（经 `plot_trajectory.load_result()` 校验）、`mean_000.pt`、`progress.pt` 与 TensorBoard 事件生成。
3. **V3（对应 A4：`newton_mjwarp` 4096 环境受控实测）**：直接运行 Issue #23 命令 B（仅将 `max_iteration` 设为 `2`，外部监控峰值显存与单代耗时，临时输出或验证后清理生成日志），核验：
   - 正常退出 0（无 Gen 1 OOM）；
   - 进程峰值显存 `<= 6.0 GiB`、PyTorch 保留 `<= 3.0 GiB`；
   - 单代稳态耗时 `<= 42.13 s`；
   - Gen 0 得分与基线 `0.32402` 误差 `< 1e-5`；`best_result.pt` 通过 `load_result()`。
4. **V4（对应 A3：`isaacsim_physx` 4096 环境受控实测）**：直接运行 Issue #23 命令 A（仅将 `max_iteration` 设为 `2`），核验：
   - 在 24 GB 显卡上无 OOM 稳定完成 2 代（退出码 0）；
   - 进程峰值显存 `<= 8.0 GiB`、PyTorch 保留 `<= 3.0 GiB`；
   - `best_result.pt` 通过 `load_result()`，`config.pt`、`mean_000.pt`、TensorBoard 完整。
5. **V5**：汇总所有实测数据、命令与退出状态至 `.scratch/issue_23/verification.md` 与 `status.md`。

---

## 3. 范围与风险控制

- **不触碰无关文件**：工作树中先于 Issue #23 存在的未提交改动（`.scratch/csv_reference_selection/*`、`src/pace_sim2real/tasks/pace/config/x3mini/env_cfg.py`、`src/pace_sim2real/utils/sample_period.py`）保持原样，不修改、不回退。
- **不自动提交/推送/操作 GitHub Issue**。
- **零外部依赖变化**：不改动 `pyproject.toml`、`uv.lock` 或环境依赖。
