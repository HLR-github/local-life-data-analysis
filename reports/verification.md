# 验收与复现记录

> 验收日期：2026-12-20（Asia/Shanghai）。
> 项目定位：个人独立完成的**合成数据**分析作品，不是美团、滴滴、快手或任何真实企业的内部数据，也不代表真实经营收益。
> 验收范围：本地 Windows 环境的代码、数据、SQL、实验、Notebook、看板和文档；未创建远程仓库、未推送、未在 GitHub 托管环境运行。

## 1. 验收环境

| 项目 | 实际使用版本 / 环境 |
|---|---|
| 操作系统 | Windows 11，`Windows-11-10.0.26300-SP0` |
| Python | 3.12.4 |
| DuckDB | 1.5.6 |
| Pandas / NumPy | 3.1.2 / 2.5.5 |
| Matplotlib / Seaborn | 3.11.2 / 0.13.2 |
| Streamlit | 1.68.0 |
| SciPy / statsmodels | 1.18.1 / 0.15.0 |
| pytest | 9.2.0 |
| Git | 2.54.0.windows.1 |

依赖版本在 [requirements.txt](../requirements.txt)；用于重拍浏览器截图的 Playwright 在独立的 [requirements-dev.txt](../requirements-dev.txt) 中，运行看板、测试和复现分析不需要它。

## 2. 端到端复现结果

在仓库根目录执行：

```powershell
python scripts/run_pipeline.py
```

最终一次端到端运行退出码为 0，最后输出 `Pipeline completed successfully.`。该入口依次执行：生成数据 → 清洗与质量检查 → 创建 DuckDB → 执行 SQL → A/B 实验 → SQL / Pandas 交叉验证 → 画静态图 → 执行并保存 Notebook → 运行测试。各环节证据如下。

### 2.1 固定种子数据生成

- 固定种子：`20250630`；日期窗：`2025-01-01` 至 `2025-06-30`，共 181 天。
- 原始行数：users **12,000**、merchants **240**、products **1,200**、orders **54,688**、order_items **103,625**、delivery **51,528**、marketing_campaigns **4**。
- 实验辅助表：experiments **1**、experiment_assignments **4,976**。
- 生成清单 `data/raw/_generation_manifest.json` 记录每份原始 CSV 的 SHA-256；DuckDB 建库后的 `data/database_manifest.json` 记录表行数及处理层文件哈希，可用于核对复现数据是否一致。这些生成产物被 `.gitignore` 排除，按 README 重建即可。

### 2.2 清洗与数据质量

- 原始层质量报告 [data_quality.csv](../data/processed/data_quality.csv) 共 **83** 条规则，状态 **PASS 83 / 83**；`tests/test_data_quality.py` 同时覆盖主键、外键、必填、枚举、日期范围、金额守恒、明细汇总和退款 / 取消语义。
- 清洗过程可解释、可追溯；不通过随意删除真实业务样本来“美化”指标，规则与处理见 [README](../README.md)、[数据字典](../data/data_dictionary.md) 和 [清洗脚本](../scripts/clean_data.py)。

### 2.3 数据库与 SQL

- 成功创建 `data/local_life.duckdb`，基表、视图、行数和来源见数据库清单。
- `python scripts/run_sql.py` 实际执行 5 个 SQL 文件、共 **42** 个分析查询，结果全部写入 `reports/sql_results/`。
- 模块覆盖：平台整体经营、用户、商家、履约、营销；查询包含多表 JOIN、CTE、窗口函数、日期处理、`CASE WHEN`、条件聚合、排名和分组。
- 验收中修复了 `sql/delivery_analysis.sql` 的 `delivery_by_merchant`：显式列出配送聚合字段，避免与商家字段同名导致重复列；最终结果 **235 行 × 12 列**。修复后重新执行了完整流水线。

### 2.4 SQL 与 Pandas 交叉验证

```powershell
python -m src.analysis.validation
```

最终输出：`Cross-validation checks: 72, passed: 72`。逐项数值、容差和是否通过见 [cross_validation.csv](tables/cross_validation.csv)。GMV、实付、订单数、AOV、取消率、用户留存 / 复购、商家与营销等关键指标均有 SQL / Pandas 对照；含 GMV 和实付金额不能互相替代、明细 JOIN 不得重复放大订单金额等口径校验。

### 2.5 测试

```powershell
python -m pytest -q -p no:cacheprovider
```

最终结果：**30 passed in 6.69s**。覆盖数据质量、指标、A/B 实验、交叉验证、看板数据和 Streamlit AppTest 交互。测试使用手工小样本 fixture 验证公式，再用完整合成数据检查关联、守恒和边界。

### 2.6 A/B 实验

- 随机化单位是合格受邀用户；按历史价值与活跃度形成 8 个层，层内 1:1 随机分配。实验组 **2,489**、对照组 **2,487**，SRM 比例卡方检验 p = **0.977**，未发现分组比例异常。
- 实验组每笔支付订单享“折后满 20 元减 15%（单笔封顶 8 元）”优惠券；对照组无券。转化率、人均指标按 ITT（保留全部受邀用户，含未下单者）计算，9 个指标同时做 Holm 校正。
- 下单转化率：对照 **79.25%** → 实验 **85.13%**，+**5.88pp**，95% CI **[3.76, 8.00]pp**，双侧 p **< 0.001**，Holm 后仍显著。
- 受邀用户人均贡献利润：对照 **15.82 元** → 实验 **1.75 元**，-**14.07 元**，95% CI **[-14.81, -13.33] 元**，Holm 后仍显著。
- 订单级客单价（实付 / 支付订单量）：对照 **61.56 元** → 实验 **53.79 元**，-**7.77 元**。
- 业务判断：优惠带来显著转化与 GMV 增量，但在本项目简化的贡献利润口径下补贴成本超过增量贡献，**不建议按当前力度直接全量扩量**；可先缩减小额试验券额、提高门槛或做更精准人群定向，再以随机实验验证。该结果是合成实验的方法演示，不是真实企业结论。
- 明细见 [A/B 报告](ab_test_report.md)、[指标与检验表](tables/ab_test_results.csv)、[分组结果](tables/experiment_group_metrics.csv) 和 [随机化与功效信息](tables/experiment_randomization.json)。

### 2.7 图表与 Notebook

- [reports/figures/](../reports/figures/) 中 **7** 张静态图已实际生成并人工查看；检查并修复了标题 / 副标题遮挡和数字重叠，中文可读。
- **5** 本 Notebook 已由 nbclient 重新执行并保存输出，无 error；结果是真实运行输出，不是仅粘贴截图。
- 图表中文环境依赖 Windows 常见中文字体（如微软雅黑）；相关设置集中在可视化模块。

### 2.8 Streamlit 看板

- 使用真实本地 Streamlit 服务在 `http://localhost:8501` 启动，headless Chromium 真实交互、筛选和截图；五个模块均可打开，控制台无错误。**6** 张截图保存于 [reports/screenshots/](../reports/screenshots/)：封面经营总览、用户、商家、履约、营销及 A/B 实验。
- 覆盖经营总览、用户、商家、履约、营销活动与 A/B 五页；日期、商家城市、品类等筛选可用，实验结论不受页面筛选影响。
- Streamlit AppTest 自动交互测试通过；真实浏览器截图脚本见 [scripts/capture_screenshots.py](../scripts/capture_screenshots.py)，依赖说明见 README。验收用临时浏览器与看板进程已在清理阶段停止，不随交付物保留。
- 看板的 GMV、支付订单量、实付、客单价、取消率、留存、复购、商家集中度、履约与实验数值读取同一处理层数据，并由指标 / 交叉验证 / 看板数据测试核对。

### 2.9 文档、可复现性与清理

- 已在最终流水线和测试后核对 README 中的目录、命令与产物：生成、清洗、建库、SQL、实验、图、Notebook、测试、看板及可选的截图命令均对应真实文件。
- 最终运行后扫描本地 Markdown 相对链接，**0 个失效链接**；人工检查了文档中的指标数字、GMV 与实付口径和模拟声明。
- Git 候选发布内容约 **120** 个文件、**约 5 MB**，最大单文件约 **0.43 MB**；不包含 `.venv`、下载的浏览器、生成的大型 CSV / DuckDB、缓存或密钥。原始 CSV 与 DuckDB 可按 README 重建，经过聚合的报告 CSV、图片、Notebook 输出与文档保留用于展示。
- 项目内没有 `.env`、API Key、Token 或数据库密码需求；发布前的凭据关键词检查和暂存内容检查见 [docs/PUBLISHING.md](../docs/PUBLISHING.md)。

## 3. 开发过程中被测试拦截并修复的问题

| 问题 | 修复与验证 |
|---|---|
| RFM 映射结果索引错位、分层覆盖不全 | 显式对齐 `user_id` 索引；加入手工 fixture 与全量 SQL / Pandas 对照。 |
| 手写“等频四分”把余数全部放入最后一桶，与 DuckDB `NTILE` 边界不一致 | 按 `divmod` 将余数分散到前几个桶；新增 NTILE 一致性测试。 |
| 门店标签字段在数据字典 / SQL / Python 间不一致 | 统一字段命名并补充质量规则。 |
| 看板曾把实付口径写成“退款后”，与底层字段不符 | 改为“实付合计·已扣优惠、退款前”，并明确退款订单实付；报告同步。 |
| 营销 A/B 的可变成本 / 手续费 / 贡献利润口径不一致 | 在生成数据和分析中统一按实付金额的支付手续费、每支付订单可变服务成本、各商家佣金率与实际承担补贴计算，并在报告披露简化边界。 |
| SQL 配送商家结果出现重复同名列 | 显式列出配送聚合列，重跑 SQL 输出与流水线。 |
| 静态图副标题压住标题、RFM 数字与柱线重叠 | 调整布局与标签位置，重新生成并逐张人工检查。 |

## 4. 诚实边界与未执行事项

1. 所有业务数据、用户、商家、订单、活动与 A/B 结果均为合成，仅用于演示分析方法。不能把这些数值写成真实企业成果，也不能据此推断任何真实平台的因果效果。
2. 贡献利润是简化口径，不含固定成本、税费、长期复购、口碑与 LTV；历史活动前 / 中 / 后比较是描述性窗口对比，不能当作活动增量或真实 ROI。
3. 地区只代表商家所在城市，没有用户轨迹、曝光点击、骑手路网等数据；留存是月度回访活跃而不是连续订阅留存。
4. 仅完成本地 Windows 验收；未配置 GitHub Actions，未在公网托管环境验证。macOS / Linux 预期可运行但不在本次实测声明范围内。
5. 本地 Git 仓库已准备并提交（提交号用 `git log -1` 查看）；没有 remote、没有 push、没有创建 GitHub 仓库。按用户要求，公开前须由用户检查并明确确认，发布步骤见 [docs/PUBLISHING.md](../docs/PUBLISHING.md)。

## 5. 从零复现的最短路径

在新克隆（或解压后的）项目根目录：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\run_pipeline.py
.\.venv\Scripts\python.exe -m streamlit run dashboard\app.py
```

若 `py` 启动器不可用，改用已安装的 `python`。完整命令、前置条件、筛选说明和发布流程见 [README](../README.md) 与 [发布指南](../docs/PUBLISHING.md)。
