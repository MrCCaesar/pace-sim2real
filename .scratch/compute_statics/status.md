# 辨识参数分组统计状态

- 当前阶段：**演进任务（CSV 导出）Verify 已完成，A7–A10 全部通过（既有 A1–A6 零回归）**；正式验收与提交前 pre-commit 检查记录已追加至 `verification.md`。用户已授权运行 pre-commit、仅提交本次相关文件并推送至远程；工作区其他无关改动保持未暂存。
- 实施与自检摘要（2026-12-09）：
  - T4：[compute_statics.py](../../scripts/pace/compute_statics.py) 保持 `_load_parameters`、`compute_statistics`、`_result_files`、`_resolve_run` 零改动，仅以标准库 `csv`/`io` 新增 `_validate_output_path`、`write_statistics_csv` 与 CLI `--output` 集成（UTF-8 BOM + `csv.excel` + 固定 5 行元信息 + 空行 + 7 列全精度统计表、后置自动建父目录、`open("x")` 独占写入与写失败清理、成功仅输出单行 `Saved CSV: <path>`）。
  - T5：[test_compute_statics.py](../../tests/test_compute_statics.py) 保留全部既有 44 项回归测试，新增 14 项（含参数化）覆盖 A7–A9 的函数/CLI/子进程 CPU 测试，合计 **58 项全部通过（5.92s）**。
  - T6：[README.md](../../README.md) 已补充 `--output` 用法与说明；`ruff check` 与 `ruff format --check` 通过；`git diff --check` 无告警；三份真实结果文件（`Isaac-Pace-Sevnce-X3mini-v0/best_results`：`best_result_001.pt`、`best_result_002.pt`、`best_result_003.pt`）临时路径导出核验通过（26 行 = 5 元信息 + 1 空行 + 1 表头 + 19 行 `count=12` 全精度一致，`skipped_shared_parameters=delay`，输入文件前后 SHA-256 不变）。工作区无关改动保持未触碰。
- 演进范围（2026-12-09）：免 Issue 方式，继续在 `.scratch/compute_statics/` 记录演进；不改变现有统计计算与输入功能，新增可选的 `.csv` 文件保存能力；指定保存 `.csv` 且成功时终端不保留原有完整文本输出、仅打印已写入文件路径作为简短提示；CSV 同时保存元信息与统计结果并面向 Excel 打开；目标文件已存在则报错，父目录不存在时自动创建。
- 既有基线状态（commit `03c1395`）：原任务 Verify 已完成，A1–A6 全部通过。用户在 Implement 交接后回复“批准”，授权正式验收；正式记录见 `verification.md`。
- 用户明确豁免本任务的 Issue 关联与新建要求，工作文档保存在 `.scratch/compute_statics/`。
- 已确认跨机器人实例、跨同后缀关节合并参数的统计口径，详见 `requirements.md`。
- Explore 时已定位脚本和指定目录中的三个结果文件；脚本当时是用户原有的未完成状态。
- Explore 阶段仅新增需求和状态文档，未修改生产代码，未加载结果文件，未运行测试或仿真。
- Research：已在 CPU 上依次读取三个结果文件，检查结论已归并至 `verification.md`；均为 v2、77 个有限浮点参数且名称唯一。共有 19 类“后缀 × 参数”，各合并 12 个值；每文件另有一个共享 `delay`。
- Research 源码及方案核对完成，见 `research.md`。用户明确批准总体方差（除以 N）、共享 delay 跳过并提示、输出后缀/参数/count 及四项统计；其余建议转为 Specify 提案。
- Specify 已批准：`spec.md`、`interfaces.md` 标记 Approved，包含参数专用 CPU 校验、入选参数集合一致性、空组/无文件/无效数据报错、重复后缀去重、重叠后缀分别统计、路径/CLI/输出细节及 A1–A6 验收。
- Plan 已批准并执行：`plan.md` 的 T1 参数统计入口、T2 CLI 与目录选择、T3 文档与实施自检全部完成；每项含测试义务和验收映射。
- T1–T3 已实施并完成自检：统计脚本、44 项 CPU 专项测试和 README 用法已交付。真实文件输出 19 行、各 12 值，四项统计与独立标准库复算一致，输入 SHA-256 未改变。Ruff 和差异空白检查通过；附加 pyright 因未安装未能执行。详情见 `verification.md`。
- Verify 正式复核完成：引用最终版本 44 项测试及 Ruff 通过记录；补查 10 类 CLI 错误出口与真实 WHEEL-only 运行，均通过。三个输入文件 SHA-256 与实施阶段和本轮前后一致。证据已归并至 `verification.md`。
- 没有创建或改动 Issue。用户随后明确授权清理中间文件和本地规范化提交，未授权推送；当前无开放问题或剩余实现任务。
- 已为新专项测试在 `.gitignore` 添加单文件例外，避免测试被现有 `/tests/*` 隐藏。Verify 时的最终专项测试 44 通过（4.21 秒）。
- 只读核查成功：三文件均能用 `torch.load(..., map_location="cpu", weights_only=True)` 读取；元数据计数脚本确认参数顺序相同、19 行各 12 值、总计 228 值。首次检查打印完整 settings 时出现 Tensor JSON 序列化错误，改为元数据后成功；不是输入文件失败。

- 交付清理：保留七份阶段记录，将实施/输入核查/真实数据/验收探针的关键证据归并到 verification.md；删除重复记录、一次性脚本及本任务缓存。本次本地提交仅包含本功能相关文件，原有其他用户改动保持未暂存。

- 提交整理完成：Flake8 要求的测试字典初始化已等价规范化；44 项专项测试再次通过（4.10 秒），适用的全部 pre-commit 检查通过。本地提交标题为 `feat(pace): summarize identified parameters across robot instances`；不推送。
