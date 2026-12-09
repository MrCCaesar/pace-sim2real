# Issue #23 阶段状态

- 当前阶段：**Verify 完成（Passed）**——全流程 Explore → Research → Specify → Plan → Implement → Verify 已闭环。
- 各阶段完成记录：
  - **Explore（Approved）**：[requirements.md](requirements.md)（R1–R6）。
  - **Research（Approved）**：[research.md](research.md)；[ADR 0022](../../adr/0022-bounded-chunked-fit-scoring.md)（Accepted，A1+B3 GPU 轨迹缓冲）。
  - **Specify（Approved）**：[spec.md](spec.md)、[interfaces.md](interfaces.md)。
  - **Plan（Approved）**：[plan.md](plan.md)（T1–T5，V1–V5）。
  - **Implement（Completed）**：修改 `src/pace_sim2real/optim/cma_es.py`、`scripts/pace/fit.py`、`tests/test_mixed_collection_fit.py`、`docs/usage.md`。
  - **Verify（Passed）**：详见 [verification.md](verification.md)。
    - V1（A1/A2/A6/A7）：Ruff 0 errors、task lint 0 violations、`tests/test_mixed_collection_fit.py` **50 passed**（全库 321 passed, 8 skipped, 2 既有无关 `sample_period.py` 失败）。
    - V2（A5）：原始 CLI `scripts/pace/fit.py` `--num_envs 2`（含 `save_optimization_process=True`）退出 0，`best_result.pt`/`progress.pt`/`mean_000.pt`/`config.pt`/TensorBoard 全部通过校验。
    - V3（A4）：生产 `fit.py` 在 `newton_mjwarp` 4096 环境 2 代无 OOM 退出 0，进程显存 **`4,510 MiB`（4.40 GiB，-80.4%）**，PyTorch 保留 `2,696 MiB`，单代耗时 `39.11 s` / `39.32 s`（快于基线 `42.13 s`），Gen 0 得分 `0.32402033` 与基线一致。
    - V4（A3）：生产 `fit.py` 在 `isaacsim_physx` 4096 环境 2 代无 OOM 退出 0，进程显存 **`6,330 MiB`（6.18 GiB，余量 `16.36 GiB`）**，PyTorch 保留 `2,704 MiB`，单代耗时 `67.42 s` / `63.39 s`，所有产物通过校验。
- 尚未提交 Git commit、push 或评论/关闭 GitHub Issue #23（遵守工程规则，待用户明确指令）。
