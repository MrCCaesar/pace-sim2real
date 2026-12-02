# CSV 参考关节筛选需求

状态：Approved（R1–R7）；详细接口与性能验收方法见已批准 Specify 规格。

## 授权与记录位置

本次承接用户明确的无 Issue 临时任务，记录独立保存在 `.scratch/csv_reference_selection/`，不创建或修改 GitHub Issue，不归入已关闭 Issue #4。用户依次授权 Research、Specify、Plan、Implement，随后明确“授权进入正式 Verify”。正式验收已完成，见 verification.md。

## 已确认需求

- R1：修改 `scripts/pace/csv_data_converter.py`，仅从 CSV 提取 `env.sim2real.reference_leg_order` 和 `env.sim2real.reference_wheel_order` 声明的关节，保存为现有 `.pt` 格式。
- R2：每组 `None` 表示任务该组全部关节，`[]` 表示该组不输出，非空列表按声明顺序输出。用户答复：“是，沿用这个语义。”
- R3：声明的关节在 CSV 中缺失时直接报错。用户答复：“是，配置声明的关节在 CSV 中缺失时，直接报错。”
- R4：在上述明确选择规则变更之外，保持原有功能和性能；不扩大到拟合器、滤波器或机器人配置重构。
- R5：未选中的合法任务关节不参与信号、反馈检查及有效区间裁剪。用户在 Research 交接后明确“同意以上建议”。
- R6：保留未知任务关节、重复表头、整行结构错误的拒绝行为。选择空组不使该组合法 CSV 关节变成未知关节。同上批准引用。
- R7：CSV 四个信号后缀由 `q`、`dq`、`q_des`、`dq_des` 改为 `joint_q`、`joint_dq`、`joint_q_des`、`joint_dq_des`。用户明确指定替换并答复“同意上述规格，接口和ADR”；不添加旧字段自动回退。`feedback_valid`、`time_s` 及 PT 字段名不变。

## 已确认现状

转换入口读取 `--task` 注册配置；当前按完整任务分组与 CSV 表头的交集输出。拟合加载器已经使用参考分组语义。源码与兼容性证据见 [research.md](research.md)。

## 已批准方向与验证限制

- 保留未知任务关节拒绝、时间校验、已有文件不覆盖、输出字段类型及 CLI 参数。
- 有效反馈和数值检查只作用于选中关节；未选关节不参与有效区间裁剪。整行结构与表头合法性仍检查。
- 两组均空、重复关节或声明了错误组别的关节，沿用参考分组解析器的拒绝行为。
- “性能不变”需要在相同输入、相同选择、相同输出下比较；不能仅凭源码推断作出实测保证。

## Specify 批准与后续

用户明确“同意上述规格，接口和ADR”，同时指定 R7 列名替换；已同步 [spec.md](spec.md) / [interfaces.md](interfaces.md)，并将 ADR 0021 标为 Accepted，保留 ADR 0018 历史原文。随后批准 [plan.md](plan.md) 并授权 Implement，实施及自检见 [验收及实施记录](verification.md)。
