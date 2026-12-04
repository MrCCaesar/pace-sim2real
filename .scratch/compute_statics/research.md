# 辨识参数分组统计研究

状态：研究阶段已审阅批准；用户授权进入 Specify。明确获批的建议为总体方差、共享 delay 跳过提示、输出后缀/参数/count 和四项统计；其余建议仍为 Proposed，以随后批准的规格为准。不构成 Plan 或实现授权。

## 已确认事实

以下源码观察为实施前的研究快照；原脚本的问题已在后续实施修复，原行号仅作历史定位。

- R1–R4 要求汇总目标目录全部 `best_result_*.pt`，将各实例、各后缀匹配关节的原始参数值合并后统计，不先求实例均值。[需求](requirements.md)
- 产出端按 `parameter_names` 与一维 `params` 一一对应保存；机械参数为 `armature:<joint>`、`damping:<joint>`、`friction:<joint>`，仅腿关节有 `encoder_bias:<joint>`；启用独立动态摩擦时还有 `friction_ratio:<joint>`。共享参数名为裸字符串 `delay`。[产出代码](../../src/pace_sim2real/optim/cma_es.py)（`_result`，337–368 行）
- `delay` 是候选延迟，实际应用 `floor(delay)` 个物理步，秒值再乘 `settings["dt"]`；不能把候选值当秒数，也不能复制到每个关节组。[产出代码](../../src/pace_sim2real/optim/cma_es.py)（339、359–361、446 行）
- 主结果保存为已评估最佳候选 `best_result.pt`，不是优化分布均值；本任务读取的带实例后缀文件是用户指定输入，不需要改动生产端命名。[产出代码](../../src/pace_sim2real/optim/cma_es.py)（263–278、463–465 行）、[ADR 0010](../../adr/0010-paired-evaluated-fit-results.md)
- 已有 v2 表示全量结果，v3 承载部分关节或纯速度结果；统计功能不需要改变结果 schema。[ADR 0013](../../adr/0013-partial-fit-result-version.md)
- 当前统计脚本仍是未完成代码：295 行循环无函数体；读取未定义 CLI 属性（`mean_name` 等）；`multi_bots_group_values` 未定义；嵌套列表未初始化；对 `delay` 无条件 `split(":")` 会失败。以上为静态阅读发现，未运行该脚本。[统计脚本](../../scripts/pace/compute_statics.py)（263–320 行）
- 现有 `_resolve_run` 优先 `logs/pace-sim2real/<task>`，再回退 `logs/pace/<task>`；支持 `PACE_ROOT` 和去除 task 命名空间；无目录参数时按目录修改时间选择满足条件的最新目录。但条件是具体文件名存在，直接沿用 `best_result.pt` 条件不满足 R1 的通配输入契约。[统计脚本](../../scripts/pace/compute_statics.py)（212–233、287–292 行）、[绘图入口](../../scripts/pace/plot_trajectory.py)（212–233、263–281 行）
- 统计脚本现有 `load_result` 与绘图入口均在 CPU 上加载 v2/v3，并校验时间、轨迹、参数、误差等。它不是只读参数的加载器；校验完整名称重复和参数完整集合的先例在回放工具中，但回放校验还依赖任务/后端语义。[统计脚本](../../scripts/pace/compute_statics.py)（112–182 行）、[回放工具](../../src/pace_sim2real/utils/fit_replay.py)（149–180 行）
- 现有绘图测试覆盖当前/历史目录、命名空间、无效配对结果和 v3 纯速度结果；搜索未找到统计脚本专用测试。现有测试不能证明新统计正确。[测试源码](../../tests/test_mixed_collection_fit.py)（942–1020、1077–1107 行）

## 真实输入检查

主代理顺序执行 CPU 只读检查，证据见 [输入核查记录](verification.md#输入与证据摘要)。未执行统计功能验收。

| 输入 | schema / 参数张量 | 关节参数布局 |
| --- | --- | --- |
| `best_result_x3_001.pt`、`best_result_x3_002.pt`、`best_result_x3_003.pt` | 均为 v2、float32、shape `(77,)`，值有限且名称唯一 | 每文件 HAA/HFE/KFE 各 4 个关节 × 5 类参数；WHEEL 4 个关节 × 4 类参数；另有 1 个共享 delay |

因此默认四个后缀合并后应有 **19 个“后缀 × 参数”组合，每组合 12 个原始值，共 228 个关节参数值**；没有 WHEEL × encoder_bias。这个计数由实际输入布局推导，尚未验证最终统计输出。[检查证据](verification.md#输入与证据摘要)

可在仓库根目录用以下短命令复核关键布局（与已完成检查同样采用 CPU、单线程、逐文件加载；此摘录不是生产实现）：

```sh
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 .venv/bin/python - <<'PY'
from collections import Counter
from pathlib import Path
import torch
folder = Path("logs/pace-sim2real/Isaac-Pace-Sevnce-X3mini-v0/best_results")
for path in sorted(folder.glob("best_result_*.pt")):
    result = torch.load(path, map_location="cpu", weights_only=True)
    names, values = result["parameter_names"], result["params"]
    counts = Counter()
    for name in names:
        kind, sep, joint = name.partition(":")
        for suffix in ("HAA", "HFE", "KFE", "WHEEL"):
            if sep and joint.endswith(suffix):
                counts[suffix, kind] += 1
    print(path.name, result["schema_version"], tuple(values.shape), values.dtype,
          bool(torch.isfinite(values).all()), len(set(names)) == len(names), dict(counts))
    print("shared:", [name for name in names if ":" not in name])
    del result, values
PY
```

首次检查输出尝试直接 JSON 序列化完整 `settings`，因其中含 Tensor 而失败；调整为元数据输出后成功。这是检查输出工具的问题，不是结果文件无效的证据。

## 已安装 API 证据与统计口径

- 本地安装版本为 `torch 2.11.0+cu130`。[本地版本源码](../../.venv/lib/python3.12/site-packages/torch/version.py)（4 行）、[运行时检查](verification.md#输入与证据摘要)
- `torch.load(path, map_location="cpu", weights_only=True)` 明确将张量加载到 CPU；`weights_only` 支持张量、基本类型和字典。无需启动 Isaac Lab 或 CUDA 仿真。[本地序列化源码](../../.venv/lib/python3.12/site-packages/torch/serialization.py)（1316–1394 行）
- `torch.var` / `torch.var_mean` 默认 `correction=1`，分母为 `N-1`；`correction=0` 对应分母 `N`。`var_mean` 返回顺序是 `(var, mean)`。应显式指定批准的口径，不能依赖默认值。[本地 API 文档源码](../../.venv/lib/python3.12/site-packages/torch/_torch_docs.py)（12034–12126 行）
- `torch.mean` 空输入返回 NaN，`torch.aminmax` 空维度抛 RuntimeError 且传播 NaN。因此需要在归约前决定空组和非有限值处理；样本方差还需明确单值组行为。[本地 API 文档源码](../../.venv/lib/python3.12/site-packages/torch/_torch_docs.py)（6876–6890、7411–7445、12043–12048 行）

## 可行方案与建议（研究时提出；批准范围见文首）

| 决策 | 可行备选与取舍 | 研究建议 |
| --- | --- | --- |
| 加载校验范围 | 保留脚本现有完整 `load_result`：维持配对检查，但依赖无关轨迹且有额外 CPU 运算；参数专用校验：职责更窄，但需另定验证契约 | 建议本统计入口使用参数专用校验（版本、名称、形状、重复、有限值），在 Specify 明确其不证明轨迹配对；无需抽取公共架构或改绘图/回放模块 |
| 聚合 | 直接将每个匹配值追加至“后缀 × 参数”；也可分文件收集后展平，但不能对实例均值再做统计 | 在现有脚本内直接累计；按参数名称发现实际字段，支持 friction_ratio，跳过不存在的轮编码器偏置 |
| 方差 | 总体方差描述当前所收集值；样本方差使用 N−1 校正 | 建议总体方差用于本次描述性汇总，但必须由用户明确批准 |
| 目录发现 | 指定目录内通配筛选；保留当前/历史根目录及最新目录选择，改为至少存在一个匹配文件 | 保留现有路径习惯，按 `best_result_*.pt` 实际文件筛选，排序保证输出可复核；不额外要求 `best_result.pt` |
| 输出与资源 | 文本逐行即可；无需数据框、图形、仿真或新增依赖 | 建议显示后缀、参数、count、mean、variance、max、min；逐文件加载，仅保留参数值，以 float64 归约，避免额外 float32 累积舍入 |

以上建议依据 R1–R5、真实字段和已有 API；不涉及物理模型或结果 schema 变更，暂未形成需接受的新 ADR。

## 假设与 Specify 开放决策

- 假设：同型号、同辨识流程的参数具有可比较单位与物理语义，来自已确认 R2；本次元数据检查未证明所有后端/配置完全一致。不自动更换单位、按左右侧翻转符号或把编码器偏置当扫频中心。
- 研究时待确认的方差和共享参数问题已解决：用户批准总体方差，delay 跳过并提示。
- 待确认：无文件、无匹配后缀、损坏文件、非法名称、重复名称、非有限值、不同文件缺少参数时，整体报错还是允许带明确数量提示的部分结果；不应静默补零。
- 待确认：重叠后缀是否分别计入各匹配组、重复后缀如何处理；输出顺序/精度、默认后缀、目录省略行为及校验范围。
- 后续验收建议：用独立已知数字核对合并、四项统计和错误情况，再在三份真实文件上核对 19 行、每行 12 值；测试须待相应阶段批准后执行。

## 本阶段执行边界

本 Research 阶段仅阅读仓库和已安装库源码、检查三份真实文件并记录元数据；未执行生产脚本、测试、仿真或实验，未修改生产代码。阶段交接时等待用户审阅；随后用户已批准进入 Specify，详见 `status.md`。研究建议的历史内容保留，后续具体契约见 `spec.md` 和 `interfaces.md`。
