# GitHub 发布指南

> **先确认，再公开。** 创建公开仓库、把本地历史推送到任何远程，都是对外可见的发布动作。本项目只在本地准备 Git 仓库；项目所有者检查 `git status`、提交历史和文件清单并明确确认后，再执行以下任一发布路径。不要把 Token、密码、`.env` 或私钥写入文件、命令历史或聊天。

## 当前环境与认证检查（2026-12-20）

- 以下所有 Git 命令都在你本机克隆或解压后的仓库根目录运行；文档不记录维护者的本机绝对路径。
- Git 可执行；`gh` 命令不在 PATH 中，没有可用的 GitHub CLI 登录态可被本项目调用。
- 因此**没有创建远程仓库、没有推送、没有伪造发布成功**。发布前需要项目所有者自行登录 GitHub CLI 或在网页创建空仓库。
- 本地仓库使用 `main` 分支。发布前的文件、凭据、测试和大型产物检查见仓库根 `git status`、`git ls-files`，以及 `reports/verification.md`。

## 发布前最后检查

在仓库根目录的 PowerShell 中执行：

```powershell
git status --short --branch
git log --oneline --decorate -5
git ls-files
python scripts/run_pipeline.py
python -m pytest -q
```

人工检查：

1. `git ls-files` 中不应出现 `.venv/`、`.cache/`、`.tmp/`、`.playwright-browsers/`、`data/raw/*.csv`、`data/processed/*.csv`、`data/local_life.duckdb`、`node_modules/`、`__pycache__/`、`.pytest_cache/`。
2. 在源码与文档中搜索 `ghp_`、`github_pat_`、`sk-`、`api_key`、`password` 等；除忽略规则和说明外不应命中真实凭据。本项目不需要 API Key 或数据库密码。
3. `git diff --cached --stat` 不应有异常大文件；报告图片、Notebook 输出与 CSV 汇总应保留。
4. README 的相对链接、运行命令、数字与 `reports/verification.md` 一致。
5. 所有模拟声明仍在；未声称已经发布或已获得真实业务收益。

如尚未提交：

```powershell
git add .
git diff --cached --stat
git commit -m "feat: complete local life analytics portfolio project"
```

## 路径 A：使用 GitHub CLI（在已安装并登录后）

先确认 `gh --version` 与 `gh auth status` 成功。以下命令会在**用户已确认发布**后创建公开仓库并推送：

```powershell
gh auth status
# 如未登录：gh auth login
gh repo create local-life-data-analysis --public --source . --remote origin --push --description "Local Life Order Analytics & User Growth Analysis"
gh repo view --web
```

若先创建了空仓库再推送，或 `gh repo create` 时不带 `--push`：

```powershell
gh repo create local-life-data-analysis --public --source . --remote origin --description "Local Life Order Analytics & User Growth Analysis"
git push -u origin main
```

## 路径 B：不使用 GitHub CLI（网页创建 + Git HTTPS / SSH）

1. 登录 GitHub，点击 **New repository**；Repository name 填 `local-life-data-analysis`，Visibility 选 **Public**，Description 填 `Local Life Order Analytics & User Growth Analysis`。
2. 空仓库初始化选项保持为空：不要勾选添加 README、`.gitignore` 或 License，本项目已有这些文件。
3. 将 `<your-github-username>` 换成自己的 GitHub 用户名。HTTPS 在首次推送时由 Git Credential Manager 弹出浏览器授权，或使用已配置的 SSH：

```powershell
git remote add origin https://github.com/<your-github-username>/local-life-data-analysis.git
git push -u origin main
```

若 SSH：

```powershell
git remote add origin git@github.com:<your-github-username>/local-life-data-analysis.git
git push -u origin main
```

4. 打开 `https://github.com/<your-github-username>/local-life-data-analysis`，确认代码、README、7 张报告图、6 张截图与 License 显示正常。

仓库中如还没有任何 remote：

```powershell
git remote -v
```

应为空。请勿在未确认的情况下执行 `gh repo create` 或 `git push`。发布完成后可在仓库 **About** 中填写简介、Topics（`data-analysis`、`sql`、`pandas`、`ab-testing`、`streamlit`、`portfolio-project`）。

## 发布内容边界

- **可以公开**：源码、SQL、Notebook、文档、图表、截图、聚合结果、测试；它们均使用合成数据，且报告与图片已含合成声明。
- **不纳入版本控制**：`.venv/`、`.cache/`、`.tmp/`、`.playwright-browsers/`、`node_modules/`、`__pycache__/`、`*.pyc`、`.pytest_cache/`、密钥 / 本地环境文件。
- **默认排除的大型生成数据**：`data/raw/*.csv`、`data/processed/*.csv`、`data/raw/_generation_manifest.json`、`data/processed/data_quality.csv`（如该路径属于生成输出则保持忽略）、`data/local_life.duckdb*`、`data/database_manifest.json`。使用者按 README 一次命令即可重建。
- **必须保留**：`data/data_dictionary.md`、`reports/` 中的文档 / 图片 / 聚合 CSV、Notebook 输出、测试和 `requirements.txt`；不提交 `reports/sql_results/rfm_scores.csv` 这类逐用户长表（`.gitignore` 已排除）。
- **个人作品声明**：对外介绍必须写明“个人独立模拟项目”。不要把项目推给别人运营，也不要公开声称它是真实商家数据。

## 推送后核验

```powershell
git status --short --branch
git remote -v
git log -1 --stat
```

在浏览器匿名访问仓库，检查：

- README 首屏正常展示项目名、合成数据声明、看板截图与核心价值；
- 图片和文档相对链接正确；
- 仓库 About 的描述与主题准确；
- 没有个人路径、Token、`.venv` 或大型二进制数据；
- 发布后若对 README 或代码做更新，先本地测试，再 `git add`、`git commit`、`git push`。

若要撤回公开，立即在 GitHub 仓库 **Settings → Danger Zone** 调整可见性或删除仓库；删除前确认没有需要保留的远程更改。
