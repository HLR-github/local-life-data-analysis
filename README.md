# 本地生活平台订单经营与用户增长分析系统

**Local Life Order Analytics & User Growth Analysis**

> 一个从合成业务数据、SQL 提取、Pandas 交叉验证、随机对照实验到 Streamlit 交互看板的端到端数据分析项目。面向数据分析 / 数据运营 / 商业分析实习岗位的作品集，而非课程作业合集。

> [!IMPORTANT]
> **本项目全部为 synthetic data（合成数据）**，由固定随机种子生成，仅用于展示分析流程和方法。项目是独立的模拟业务练习，不隶属于、不代表也不使用美团、滴滴、快手或其他真实企业的内部数据与经营结论。

![经营总览看板](reports/screenshots/01_overview.png)

## 为什么值得看

很多练习停在“画了几张图”或“跑通了一段 SQL”。这个项目围绕一个本地生活平台的经营问题，把**指标口径 → 明细验证 → 多维分析 → 因果实验 → 业务取舍**串成闭环：

- **数据不是各自独立的随机数**：用户注册时间、城市与活跃倾向，商家品类与商圈，商品价格、订单时段、配送距离、营销定向、实验资格相互关联；生成脚本记录随机种子和 SHA-256。
- **先统一口径再分析**：支付订单才计入 GMV 与实付；退款单计入支付订单但单独扣减；取消单不构成付费；订单金额永不因 JOIN 商品明细而被重复汇总。SQL 和 Pandas 对关键指标逐项交叉验证。
- **SQL 不是透视表拼盘**：5 个业务模块使用多表 JOIN、CTE、窗口函数、条件聚合、日期粒度、留存自连接、异常规则和实验汇总；每个结果都落盘为可检查的 CSV。
- **A/B 测试有真正的决策含义**：随机实验显示转化率显著上升，但受邀用户人均贡献利润显著下降。项目没有把“显著”写成“应扩量”，而是拆解补贴、佣金、服务成本后给出“不以当前力度全量扩量”的业务判断。
- **看板是运行中的真实应用**：5 个分析页面、日期 / 城市 / 品类 / 商家 / 用户画像筛选；所有数字来自 DuckDB → Pandas 查询与实时聚合，不是截图拼接。应用还通过 Streamlit AppTest 自动验证了筛选交互。

## 1. 项目简介与业务背景

假设“我”是虚构本地生活平台的分析实习生。平台连接用户与餐饮、饮品、生鲜、夜宵等商家，订单包含优惠、取消、退款与配送。2025 H1 业务快速增长，团队需要回答：

1. 平台增长由订单量、客单价还是用户规模驱动？取消、退款、补贴是否在侵蚀增长质量？
2. 新增用户是否活跃、留存、复购？哪些用户贡献主要价值？运营资源应如何分层？
3. 哪些品类、城市、商家贡献增长？头部集中是否意味着经营效率更高？
4. 哪些时段与城市履约压力最大？哪些异常订单值得优先排查？
5. 历史营销活动是否“有效”？优惠力度与订单价值的关系是什么？能不能扩大优惠券规模？

本项目通过可复现的数据与分析回答这些问题。**全篇数值仅描述这个模拟平台；所有业务建议均为练习用分析输出，不是对真实公司的建议或结论。**

## 2. 技术栈

| 层 | 技术 | 用途 |
|---|---|---|
| 数据处理 | Python 3.11+、Pandas、NumPy | 生成、清洗、分析、交叉验证 |
| 分析数据库 | DuckDB、SQL | 9 张表、视图、5 个业务 SQL 模块 |
| 统计 | SciPy、statsmodels | 双比例 z 检验、Welch t、聚类 delta、Holm |
| 可视化 | Matplotlib、Seaborn、Altair | 报告静态图、交互看板图 |
| 看板 | Streamlit | 多页面、真实筛选与实时聚合 |
| 复现与质量 | Git、pytest、nbclient | 版本管理、测试、Notebook 可执行验证 |

Windows 11、Python 3.12.4 实测。项目只依赖 Python 与普通 pip 包，不需要数据库服务、外部 API、真实数据下载或 API Key。

## 3. 数据模型与数据来源

**来源**：Python 程序化合成；未使用任何真实企业数据。生成脚本为 [`scripts/generate_data.py`](scripts/generate_data.py)，固定种子 `20250630`，周期 2025-01-01 至 2025-06-30（181 天）。完整字段、类型、约束、编码与业务规则见 [`data/data_dictionary.md`](data/data_dictionary.md)。

| 表 / 视图 | 行数 | 粒度与关键关联 |
|---|---:|---|
| `users` | 12,000 | 用户；PK `user_id` |
| `merchants` | 240 | 商家；PK `merchant_id`，含品类、城市、商圈、评分、佣金率 |
| `products` | 1,200 | 商品；PK `product_id`，FK `merchant_id`，每商家 5 个商品 |
| `orders` | 54,688 | 订单主表；PK `order_id`，FK 用户 / 商家 / 可空活动；金额与状态在此表一次成型 |
| `order_items` | 103,625 | 订单明细；PK `order_item_id`，FK 订单 / 商品；`SUM(line_amount)` 回验订单原价 |
| `delivery` | 51,528 | 支付订单的配送；PK `delivery_id`，FK `order_id`，含距离、承诺 / 实际分钟 |
| `marketing_campaigns` | 4 | 历史活动；PK `campaign_id`，含定向、时间窗、优惠规则、预算 |
| `experiments` | 1 | 优惠券实验定义；PK `experiment_id` |
| `experiment_assignments` | 4,976 | 实验分组；`(experiment_id, user_id)` 唯一，含 group、城市分层 |
| `vw_paid_orders` / `vw_order_delivery` | 视图 | 支付口径订单、支付订单与配送宽表，供 SQL 分析与校验复用 |

**关联与业务逻辑**：同城用户与商家更高概率匹配；用户有消费倾向与价格敏感度，商家有受欢迎度、评分、取消 / 退款 / 延迟倾向；订单时段、品类、价格、满减、活动定向与实验资格相互影响。不是“给每张表独立随机抽样再随便 JOIN”。

**生成规模**：54,688 总订单 = 50,915 完成 + 613 退款 + 3,160 取消；支付订单 51,528；配送记录 51,528。原始数据、清洗后 CSV 和 DuckDB 文件体积较大，已在 `.gitignore` 中排除，运行脚本即可重建。报告中的聚合结果、图、表和 Notebook 输出保留在仓库中。

## 4. 核心指标口径

单一口径来源：[`src/config.py`](src/config.py) 与 [`data/data_dictionary.md`](data/data_dictionary.md)。

| 指标 | 本项目定义 | 容易犯的错误 |
|---|---|---|
| 支付订单 | `status IN ('completed','refunded')` | 以为只有 completed 才算支付；取消单计入支付 |
| GMV | 支付订单 `original_amount` 合计，**优惠前、退款前** | GMV 与实付混用；未过滤取消；明细 JOIN 后重复 SUM |
| 实付金额 `paid_amount` | 支付订单原价 − 商家优惠 − 平台活动补贴 − 实验补贴，**退款前** | 把 GMV 当实付；忽略商家优惠 |
| 净实收 `net_paid_amount` | 实付 − 退款 | 把净实收叫 GMV |
| AOV 客单价 | 实付金额 ÷ 支付订单量 | 用总订单量作分母；与 ARPPU 混淆 |
| 用户取消率 | 取消订单量 ÷ 全部创建订单量 | 把退款单归入取消 |
| 用户留存 M_k | 首购月队列中，首购后第 k 个自然月仍有 ≥1 笔支付订单的去重用户 ÷ **首购月队列人数** | 用次月活跃人数当分母；把未观测月份当 0；把活跃留存当连续留存 |
| 复购率（本 H1） | ≥2 笔支付订单的用户 ÷ ≥1 笔支付订单的用户 | 用注册用户或全部活跃用户当分母 |
| 履约超时 | 实际配送分钟 > 承诺分钟，仅支付且有配送记录订单 | 用平均实际 > 平均承诺替代逐单判断 |
| 严重超时 | 实际分钟 − 承诺分钟 ≥ 15 分钟 | 把轻微超时混入严重超时 |
| 贡献利润（分析假设） | 商家佣金收入 − 平台补贴 − 实验补贴 − ¥2/支付订单可变服务成本 − 0.6% 支付手续费 | 称为净利润；漏掉平台补贴；忽略假设性质 |

**防重复汇总**：订单是金额事实表的唯一粒度。商品明细仅用于品类 / 商品分析；涉及订单金额时先用订单聚合校验 `SUM(order_items.line_amount) = orders.original_amount`，或直接从 `orders` 聚合后再与维度 LEFT JOIN。本项目 SQL 与 Python 对 54,688 笔订单和 51,528 笔支付订单的关键结果一致。

## 5. SQL 分析能力

5 个模块化 SQL 文件共输出 42 张分析结果表；每段以 `-- @query: name` 标注，由 [`scripts/run_sql.py`](scripts/run_sql.py) 执行并写入 `reports/sql_results/`。

| SQL 文件 | 主要分析 | 体现的 SQL 能力 |
|---|---|---|
| [`sql/business_overview.sql`](sql/business_overview.sql) | 总览 KPI、支付 / 取消 / 退款结构、日 / 周 / 月趋势、品类与城市、取消原因 | 多表 JOIN、条件聚合 `FILTER`、日期 `DATE_TRUNC` / `DATEDIFF`、窗口占比 |
| [`sql/user_analysis.sql`](sql/user_analysis.sql) | 新增、月活跃、复购、首购队列留存、生命周期、RFM、高价值名单 | 自连接、生成月度 spine、`NTILE(4)`、累计窗口、分母固定的留存、分组占比 |
| [`sql/merchant_analysis.sql`](sql/merchant_analysis.sql) | 商家排名、GMV / 订单 / AOV / 取消率、帕累托、四层经营表现 | 与订单 / 商品 / 配送 / 用户关联、`RANK` / `PERCENT_RANK`、累计窗口、`NTILE` |
| [`sql/delivery_analysis.sql`](sql/delivery_analysis.sql) | 分时、分城市、分距离、分商家履约、P90 / P95、超时原因探索、异常规则 | 条件聚合、分位数、HOUR、多维分组、异常 UNION 后去重 |
| [`sql/marketing_analysis.sql`](sql/marketing_analysis.sql) | 活动参与、预算使用、前后窗日均、优惠与订单关系、实验组汇总与分层交叉验证 | 多表 JOIN、CTE、窗口滚动、活动前中后映射、条件聚合、统计分母对齐 |

报告与关键输出：

- [`reports/business_analysis.md`](reports/business_analysis.md)：经营、品类城市、商家、履约、营销描述性分析；
- [`reports/user_analysis.md`](reports/user_analysis.md)：活跃、留存、生命周期、RFM；
- [`reports/ab_test_report.md`](reports/ab_test_report.md)：实验设计与统计结果；
- `reports/sql_results/platform_kpi.csv`、`monthly_trend.csv`、`cohort_retention.csv`、`rfm_segment_summary.csv`、`merchant_tier_summary.csv`、`delivery_kpis.csv`、`campaign_summary.csv`、`experiment_overview.csv` 等。

## 6. Python 分析与验证

Pandas 分析复用核心函数于 [`src/metrics/core.py`](src/metrics/core.py)，可视化在 [`src/visualization/charts.py`](src/visualization/charts.py)，验证在 [`src/analysis/validation.py`](src/analysis/validation.py)。每个 Notebook 都包含分析目标、处理步骤、核心代码、指标、图、结论与业务建议：

| Notebook | 内容 |
|---|---|
| [`notebooks/01_data_cleaning.ipynb`](notebooks/01_data_cleaning.ipynb) | 数据读取与数据质量：缺失 / 重复 / 非法值 / 金额守恒 / 外键与行数，清洗前后核对 |
| [`notebooks/02_business_analysis.ipynb`](notebooks/02_business_analysis.ipynb) | 订单趋势、总量指标、月度与品类表现，Pandas 与 SQL 交叉验证 |
| [`notebooks/03_user_analysis.ipynb`](notebooks/03_user_analysis.ipynb) | 活跃、留存热力图、生命周期、RFM 与高价值用户 |
| [`notebooks/04_delivery_analysis.ipynb`](notebooks/04_delivery_analysis.ipynb) | 配送时长、超时、时段 / 城市、异常订单 |
| [`notebooks/05_ab_testing.ipynb`](notebooks/05_ab_testing.ipynb) | 实验指标、假设检验、CI、Holm、效应量与业务判断 |

**数据清洗策略**：自动化规则对原始层做完整性和业务逻辑验证（83 条数据质量检查全部 PASS）；清洗只做可解释、无损的规范化（统一空白 / 空值标记、移除完全重复行），不随意填补取消原因、不删除合法的长尾高额订单，不以“处理异常”为由篡改金额。Pandas 不重复解析并覆盖 DuckDB 主口径；两者独立计算后核对。

**静态图**（由 `scripts/make_figures.py` 重新生成，全部使用实际数据）：

| 经营与用户 | 商家与履约 |
|---|---|
| ![月度 GMV](reports/figures/01_monthly_gmv_trend.png) | ![商家帕累托](reports/figures/04_merchant_pareto.png) |
| ![队列留存](reports/figures/02_cohort_retention.png) | ![分时履约](reports/figures/05_fulfillment_hourly.png) |
| ![RFM](reports/figures/03_rfm_value_segments.png) | ![活动窗口](reports/figures/06_campaign_windows.png) |

## 7. A/B 测试：统计显著，不等于商业上应扩量

![A/B 实验](reports/figures/07_ab_experiment_effect.png)

**设计**：合成实验 `EXP-2025-05`，2025-05-12 至 2025-06-08；资格为 2025-04-30 前注册且 2025-03-13 至 2025-05-11 至少 1 笔支付订单。4,976 名用户按 8 个城市分层后进行 1:1 用户级随机分配（2,489 实验 / 2,487 对照）。实验组支付订单享折后满 20 元减 15%（单笔封顶 8 元），对照组无券。主要指标为实验期支付转化率；所有指标采用 ITT，保留未下单受邀用户。

| 指标 | 实验组 | 对照组 | 实验 − 对照 [95% CI] | 结论 |
|---|---:|---:|---:|---|
| 支付转化率 | 85.13% | 79.25% | **+5.88pp** [3.76, 8.00] pp，p < 0.001 | 显著提升 |
| 受邀用户人均实付 | ¥122.51 | ¥113.07 | +¥9.44 [3.22, 15.66] | 显著提升 |
| 订单级 AOV | ¥53.79 | ¥61.56 | −¥7.77 [−9.23, −6.31] | 显著下降 |
| 受邀用户人均贡献利润 | **¥1.75** | **¥15.82** | **−¥14.07** [−14.81, −13.33] | **显著下降，护栏失败** |

检验：转化率双侧双比例 z 检验；用户级连续指标 Welch t 检验；订单级 AOV 用按用户聚类的 delta 方法，避免重复订单导致 CI 过窄；9 项报告指标 Holm 多重比较校正。SRM 卡方 p≈0.977；实验前 3 个协变量标准化均值差绝对值均 <0.03。按观测控制组转化率做**事后近似**，每组 2,488 人、双侧 α=0.05 时 80% 功效可检测约 3.22pp 的提升。

**业务判断**：实验组 GMV 与转化上升，但补贴成本 ¥36,713.56 及新增订单服务成本使贡献利润大幅下降；**不建议按当前补贴力度全量扩量**。建议测试更低券面额、更高门槛或更精准人群，并以“受邀用户人均增量贡献利润”为主要决策指标、预注册主要与护栏指标。详细假设、成本拆解、口径边界、Holm p 值与建议见 [`reports/ab_test_report.md`](reports/ab_test_report.md)。

## 8. Streamlit 数据看板

![A/B 实验页面](reports/screenshots/06_ab_test.png)

真实启动的看板位于 [`dashboard/app.py`](dashboard/app.py)，数据访问层 [`dashboard/data.py`](dashboard/data.py)，图表 [`dashboard/charts.py`](dashboard/charts.py)。界面采用深蓝绿 + 留白 + 指标卡 / 图形 / 明细表，接近内部 BI 工作台：

1. **经营总览**：GMV、支付订单、实付、AOV、取消率、日趋势、月度明细与经营解读。
2. **用户分析**：新增、活跃、复购、M1 留存、买方人均实付、队列留存热力图、RFM 与生命周期。
3. **商家分析**：商家 GMV / 订单排名、取消率、规模 × 客单 × 风险气泡、四层表现表。
4. **履约分析**：平均 / P90 时长、超时率、时段柱线图、地区与商家超时、异常订单清单。
5. **营销活动 & A/B 实验**：历史活动参与、补贴、GMV/补贴、事件窗口；独立随机实验区（使用全部分组受邀用户，不受页面日期 / 商家筛选影响）显示组间对比、9 项检验表与业务判断。

筛选支持日期闭区间、商家城市、品类、多选指定商家、用户画像（年龄 / 收入 / 获客渠道）与历史活动；营销实验与历史活动明确分区，避免把描述性活动窗口误当因果。看板数据经同一 DuckDB 数据库实时重算；无数据支撑的指标不会作为结论展示。**页面筛选不影响随机实验估计**——实验组已随机分配，后筛选会破坏可比性，因此实验卡片区保持全量样本并明示。

**真实运行检查**：看板以 `streamlit run dashboard/app.py` 启动后，通过真实 Chrome/Playwright 逐页访问并保存了 [`reports/screenshots/`](reports/screenshots/) 下 6 张截图；`tests/test_dashboard_app.py` 另用 Streamlit AppTest 改变日期、城市、品类和页面并断言关键数字变化，不只是检查代码存在。

## 9. 项目结论（合成数据内部）

| 主题 | 数据集中的发现 | 建议方向与边界 |
|---|---|---|
| 规模增长 | 月度 GMV 从 1 月 4.17 万增至 6 月 134.24 万元；月订单 665→20,431 单；AOV 56.8～60.1 稳定 | 增长主要来自规模与频次；不能将爬坡因果归于单一策略 |
| 用户价值 | 支付用户 10,102；复购率 81.89%；复购者贡献 96.5% 实付；高价值 26.47% 用户贡献 54.15% 实付 | 分层权益 / 留存与低成本唤醒实验；合成复购偏高，不是行业基准 |
| 留存 | 首购队列 M1 活跃留存约 77%～85%；6 月队列仅观测 M0 | 监控队列随时间表现；不能将右截断当未来留存 |
| 商家 | GMV 前 10% 商家贡献约 29.63%；T1 实付贡献 54.31% | 结合 AOV、取消、履约、补贴评估，不能只看 GMV |
| 履约与取消 | 超时率 22.92%；17–20 点加权超时约 23.9%；取消原因中用户主动 39.2%、配送慢 25.0% | 高峰前置排班、动态承诺、定向改善；基于观察性关系，仍需实验证明 |
| 营销历史活动 | 活动期日均实付相对前后窗抬升，但无同期随机对照；补贴/GMV 比不是 ROI | 只作为线索；因果判断来自随机实验而非历史窗口 |
| A/B 实验 | 转化 +5.88pp（显著）；受邀用户人均贡献利润 −¥14.07（显著且经济意义大） | **不按当前力度全量扩量**；优化优惠设计并进行下一轮小流量实验 |

## 10. 项目运行与复现

**前置**：Windows 10/11，Python 3.11 或 3.12；首次安装依赖需可访问 PyPI。建议从空虚拟环境开始。

### Windows PowerShell 一键复现

```powershell
# 1) 在仓库根目录创建并激活虚拟环境
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2) 安装依赖
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 3) 从零生成数据、校验、建库、跑 SQL、实验、交叉验证、图与 Notebook，并执行测试
python scripts/run_pipeline.py

# 4) 启动看板
streamlit run dashboard/app.py
```

浏览器打开终端显示的地址（通常 <http://localhost:8501>）。若 PowerShell 的执行策略不允许激活脚本，可跳过激活，将命令中的 `python` 换为 `.\.venv\Scripts\python.exe`，最后用 `.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py`。**所有命令均在仓库根目录运行。**

只想快速重建数据、数据库、SQL、实验与图（不执行 Notebook / 测试）：

```powershell
python scripts/run_pipeline.py --skip-notebooks --skip-tests
```

### 分步运行

```powershell
python scripts/generate_data.py      # 生成 data/raw/*.csv 与 SHA-256 manifest
python scripts/clean_data.py         # 原始层 83 条质量规则；清洗并输出 data/processed
python scripts/build_database.py     # 建 data/local_life.duckdb，表 + 视图 + manifest
python scripts/run_sql.py            # 执行 5 个 SQL 模块并写 reports/sql_results
python scripts/run_experiment.py     # A/B：指标、检验、平衡性、Holm、功效近似
python -m src.analysis.validation    # SQL vs Pandas 关键指标交叉验证
python scripts/make_figures.py       # reports/figures/*.png
python scripts/execute_notebooks.py  # 执行 5 个 notebook 并保留输出
python -m pytest -q                  # 全部测试
```

**从零验收的最小证据**：固定种子 `20250630`；重新生成后 `data/raw/_generation_manifest.json` 与 `data/database_manifest.json` 记录表行数与 CSV SHA-256；`reports/tables/cross_validation.csv` 逐项给出 SQL 与 Pandas 的指标值、绝对差与一致性；`data/processed/data_quality.csv` 的 83 条规则全部 PASS。Notebook 执行器会把 Jupyter 临时配置限制在工作区 `.cache/jupyter`，不会写入用户主目录（Jupyter 的警告为无害提示）。

**可选开发工具**：真实浏览器截图还需要 `python -m pip install -r requirements-dev.txt` 后再执行 `python -m playwright install chromium`。运行项目、测试和看板不依赖 Playwright；看板集成测试使用 Streamlit 自带 AppTest。`requirements-dev.txt` 只用于重新生成仓库截图。启动看板后，在另一个终端从仓库根目录执行下方命令；脚本会依次打开五个模块并将六张 PNG 写到 `reports/screenshots/`（如 Chromium 已安装在其他位置，可追加 `--executable "<浏览器可执行文件路径>"`）。

```powershell
python scripts/capture_screenshots.py
```

## 11. 项目结构

```text
local-life-data-analysis/
├── README.md                    # 本文件
├── requirements.txt             # 运行与复现依赖（含测试、Notebook）
├── requirements-dev.txt         # 可选：浏览器截图工具
├── LICENSE                      # MIT
├── .gitignore                   # 忽略虚拟环境、缓存、大型生成数据与密钥
├── data/
│   ├── raw/                     # 运行后生成原始 CSV + manifest（不入库）
│   ├── processed/               # 清洗数据、质量报告（不入库）
│   ├── local_life.duckdb        # 运行后生成 DuckDB（不入库）
│   └── data_dictionary.md       # 字段、类型、关系、口径
├── scripts/
│   ├── generate_data.py         # 固定种子业务模拟
│   ├── clean_data.py            # 质量规则 + 可解释清洗
│   ├── build_database.py        # DuckDB 建表 / 视图 / manifest
│   ├── run_sql.py               # 模块化 SQL 执行器
│   ├── run_experiment.py        # A/B 报告落盘
│   ├── run_pipeline.py          # 端到端复现入口
│   ├── make_figures.py          # Matplotlib / Seaborn 图
│   ├── make_notebooks.py        # 生成教学 Notebook 源码
│   ├── execute_notebooks.py     # 执行并保存输出
│   └── capture_screenshots.py   # 可选：从运行中的看板重拍六张截图
├── sql/                         # 5 个业务 SQL 模块
├── notebooks/                   # 5 个已执行 Notebook（保留输出）
├── src/
│   ├── config.py                # 种子、时间窗、实验参数、口径标签
│   ├── database.py              # DuckDB 连接与加载
│   ├── metrics/core.py          # Pandas 经营 / 用户指标
│   ├── analysis/ab_test.py      # ITT 指标与假设检验
│   ├── analysis/validation.py   # SQL vs Pandas 交叉验证
│   └── visualization/           # 静态图样式与图表函数
├── dashboard/
│   ├── app.py                   # Streamlit 5 模块看板
│   ├── data.py                  # 查询、缓存、筛选与看板指标
│   ├── charts.py                # Altair 图表
│   └── labels.py                # 中文显示标签与配色
├── reports/
│   ├── business_analysis.md     # 经营分析报告
│   ├── user_analysis.md         # 用户分析报告
│   ├── ab_test_report.md        # A/B 测试报告
│   ├── figures/                 # 7 张分析图
│   ├── screenshots/             # 6 张真实看板截图
│   ├── sql_results/             # SQL 结果 CSV
│   └── tables/                  # A/B 明细与交叉验证 CSV
├── docs/PUBLISHING.md           # GitHub 发布前检查与命令
└── tests/                       # 质量、指标、A/B、看板数据、UI 测试
```

## 12. 测试与质量保证

- **数据质量测试** [`tests/test_data_quality.py`](tests/test_data_quality.py)：必填、唯一、外键、枚举、日期范围、金额守恒、退款 / 取消语义、明细汇总、活动 / 实验关联、配送覆盖；同时检查 83 条规则报告全 PASS。
- **指标测试** [`tests/test_metrics.py`](tests/test_metrics.py)：以手算小 fixture 验证 GMV / 实付 / 取消率 / AOV / 活跃 / 留存 / RFM；并验证 RFM 的等频分箱与 DuckDB `NTILE` 一致到边界桶。
- **A/B 测试** [`tests/test_ab_testing.py`](tests/test_ab_testing.py)：随机化完整性、已知效应、CI 方向、Holm 单调性、ITT 分母、补贴 / 利润守恒、功效近似等。
- **交叉验证** [`tests/test_cross_validation.py`](tests/test_cross_validation.py)：重算并核对 SQL vs Pandas 各关键指标差异在容差内。
- **看板数据** [`tests/test_dashboard_data.py`](tests/test_dashboard_data.py)：筛选、日期边界、分子分母、地区 / 品类、活动参与去重、实验独立于页面筛选。
- **真实应用交互** [`tests/test_dashboard_app.py`](tests/test_dashboard_app.py)：AppTest 启动看板、修改日期 / 城市 / 品类 / 页面，检查文本与指标随筛选变化。
- **Notebook**：5 个 Notebook 均实际执行无 error，输出保存在文件中。

项目维护过程中修复过的典型问题也说明了检查为何重要：RFM 映射索引错位导致分层不一致；简单等频公式将余数全塞入最后桶与 `NTILE` 不符；门店标签字段名在字典 / SQL / Python 不一致；看板“退款前 / 退款后”脚注与底层 `paid_amount` 不符；静态图标题与副标题遮挡。这些问题均由测试或人工图检发现并修复。最终测试结果：**30 passed**；端到端运行、SQL 实际执行、交叉验证、截图、环境版本与未执行事项详见 [验收与复现记录](reports/verification.md)。

## 13. 项目局限与边界

1. **数据是合成的**：用户行为、商家集中度、营销提升与实验结果由规则模拟，数值不能代表真实行业，所有“显著”只用于方法演练。合成复购率偏高、月度爬坡明显，不代表真实平台生命周期。
2. **缺少真实商业成本与长期价值**：没有真实利润表、固定成本、税费、渠道投放成本、LTV、实验后的长期留存与口碑；“贡献利润”是简化分析口径，不是财务会计结论。
3. **观察性分析的因果限制**：历史活动窗口、渠道复购差异、履约与退款关系均未控制全部混杂，也未使用准实验识别策略；只能提出行动假设，因果判断以随机实验为主，且实验本身是模拟。
4. **用户与空间粒度有限**：地区为商家所在城市，没有真实用户位置、骑手轨迹或路网；没有商品曝光、点击、注册→首购完整漏斗；不能声称计算了真实渠道 ROI 或 CTR。
5. **仅 6 个月、截断与阈值敏感**：RFM 和生命周期阈值按截止日样本分位 / 规则定义，换周期需重算；队列 M1 后受右截断，留存定义是月度回访活跃而非连续订阅留存。
6. **统计功效与多重比较**：功效是事后近似，实验并非在事前按本项目流程完成样本量设计；虽然有 Holm 校正，仍不替代预注册和独立复验。
7. **模拟数据不可作为真实企业经历**：对外展示时必须明确写“个人独立模拟项目”，不得表述为在美团 / 滴滴等企业实习、不得声称实现了真实业务收益。这些边界同样写入了报告与看板脚注。

## 14. 发布与许可

本地仓库、提交内容与发布前检查见 [`docs/PUBLISHING.md`](docs/PUBLISHING.md)。创建公开仓库或推送前须由项目所有者检查并明确确认；本项目不会自动公开上传。代码采用 [`MIT License`](LICENSE)。数据为合成数据，可随项目复现；报告与图表仅作学习作品展示。
