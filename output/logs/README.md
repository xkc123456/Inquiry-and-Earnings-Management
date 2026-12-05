# output/logs

这里保存的是两次运行（`03_calc_da_and_did.do`、`04_event_study_and_psm.do`）的完整 Stata console 日志，包含每一条命令、每一张回归表、匹配平衡性检验与导出记录。

**关于中文乱码**：日志中的 Stata 注释显示为 `鑷姩妫€娴?` 之类的乱码，原因是中文 Windows 下 Stata 默认按 GBK 解析 UTF-8 保存的 `.do` 文件。这只影响注释文本，**不影响任何命令、回归结果与统计量**。若要消除乱码，见 README 第 8.3 节。

核对结果时请看这些锚点：

| 日志 | 行内锚点 | 期望值 |
|---|---|---|
| `03_calc_da_and_did.log` | `estpost summarize` | N = 40,619 |
| `03_calc_da_and_did.log` | `eststo m3` | `Inquiry = .00246`，t = 2.12 |
| `04_event_study_and_psm.log` | `test pre3 pre2` | F(2, 4965) = 3.26，p = 0.0385 |
| `04_event_study_and_psm.log` | `eststo psm_did` | `Inquiry = .0010019`，t = 0.61 |
