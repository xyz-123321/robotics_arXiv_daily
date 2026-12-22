# Robotics arXiv Daily

自动汇集具身智能与机器人论文，按研究方向和任务／机器人形态提供交叉索引。

## Topics

这些是本站的自定义专题，**不是 arXiv 官方学科分类**。同一篇论文可以进入多个专题，例如 Agentic Robotics + VLA + Manipulation。

| Research topic | Scope |
| --- | --- |
| Agentic Robotics | 任务规划、代码控制、工具与技能调用、记忆、闭环反馈和错误恢复 |
| VLA and Robot Policies | 视觉语言动作模型、通用机器人策略、Diffusion / Flow Policy |
| Robot-Free Data for Robot Learning | 第一视角人类演示、手部／身体动作、手套触觉与力、可穿戴多模态数据，用于机器人预训练、共训练或技能迁移 |
| Robot RL and Adaptation | 强化学习、后训练、在线适应、自我改进与蒸馏 |
| Embodied Perception and Reasoning | 面向机器人的 VLM、空间推理、可供性与视觉指令落地 |

Manipulation、Humanoid、Dexterous 保留为任务／形态标签。原有 `#vla`、`#vlm`、`#manipulation`、`#humanoid`、`#dexterous` 链接继续有效。

分类由标题、摘要中的关键词自动匹配，是供阅读筛选的候选索引；提到某个方法并不一定意味着该论文的主要贡献属于这个方向。Agent 与 VLA 可以协作，也有 Agent 直接生成控制代码或动作的路线。

### Robot-Free Data for Robot Learning

新增专题的稳定入口是 `#robot-free-data`，位于 VLA 后面。“Robot-free” 指**数据采集不依赖机器人本体**，不是人体没有本体，也不是训练全程必须零机器人数据。范围包括：

- 人类第一视角／ego 演示、手部与物体交互、人体动作记录用于机器人策略学习。
- 触觉手套、力／接触记录、动作捕捉、可穿戴 EMG 等多模态人类数据用于预训练、共训练、重定向和人到机器人技能迁移。
- 手持或 UMI 类接口采集的数据，用于机器人学习。

不是泛互联网视频栏目，也不恢复通用 Data and Evaluation 栏目。仅有 `egocentric`、`glove` 或 `human demonstration` 关键词不够：同时检查人类／便携采集来源及机器人学习用途。纯动作／手势识别、只描述潜在机器人应用的感知研究、医疗监测、纯遥操作机器人记录，以及只在背景中提到人类数据的论文不因此收录。与机器人数据共训练可以收录，智能驾驶仍统一排除。

新抓取使用宽检索词加本地用途校验；首次回看 30 天，之后按常规 14 天窗口更新。`seed_ids` 从 arXiv 按 ID 补入少量经核对、超出时间窗的代表论文，例如 [OSMO](https://arxiv.org/abs/2512.08920)、[VisTacAlign](https://arxiv.org/abs/2609.30959)。历史内容从现有归档和已缓存摘要生成交叉索引，不搬走或删除原栏目中的论文；旧记录缺少摘要时，只有标题提供足够证据才收录，因此可能遗漏。新栏目沿用每页 50 篇、最多两个机构及英文机构栏。

## Usage

### Automatic updates

- **Run Arxiv Papers Daily** 计划在北京时间 **08:17** 抓取。**12:37、17:37、22:37** 各检查一次，若本轮尚未成功抓取就补跑。每轮从北京时间 08:17 开始，延迟至次日凌晨的任务不会挡住早上的更新。
- 定时任务先检查主分支 `docs/update-status.json` 中的成功时间。已成功时会跳过抓取、提交和部署。手动运行或修改主分支上的分类配置、抓取代码、调度逻辑、依赖、测试或日更工作流时仍会执行抓取。
- **Run Update Paper Links Weekly**：每周日北京时间 **08:47**（UTC `47 0 * * 0`），重新检查缺失的项目／代码链接。
- 两个工作流都保留 **Run workflow** 手动入口，并共享写锁，避免同时提交生成文件。GitHub 的定时任务可能延迟。

成功抓取后，工作流提交数据并显式请求 GitHub Pages 构建，因为 `GITHUB_TOKEN` 推送本身不会触发基于分支的 Pages 构建。工作流使用仓库自带的令牌（`contents: write` 和 `pages: write`），不需要 LLM API key。

Pages 发布源应为 **Deploy from a branch → main → /docs**。Fork 后请检查 Actions 是否启用，并将工作流和配置中的仓库用户名改为自己的账号；`push.branches` 默认是 `main`。

### Fetching and coverage

1. 在 `cs.RO` 中检索；对于 `cs.AI`、`cs.CV`、`cs.LG`、`cs.MA`，额外要求标题或摘要包含机器人／具身相关词。
2. 专题词仅匹配标题和摘要，使用带引号的词组和显式 `AND` / `OR`。收到结果后再次进行本地词组校验，兼容连字符和复数，避免 arXiv 词干搜索将普通 agent 误当作 agentic。
3. 已有专题默认回看 **14 天**，新专题首次回看 **30 天**，自动分页。若距上次成功抓取超过回看窗口，会从上次成功日期前一天补抓。
4. `max_results: 2000` 是每个专题每次查询的保护上限。超过上限会报错，而不会静默截断。
5. 任一专题抓取失败，整次更新报错，不写入部分抓取结果，也不刷新成功时间。
6. 以去掉版本号的 arXiv ID 去重；新抓取行的日期是首次提交日期，修订日期另存于元数据。
7. `exclude_driving: true` 对所有栏目统一排除智能驾驶／自动驾驶相关论文：新抓取时不加入列表，历史页面在计算总数和分页前应用同一规则。README、首页、各历史分页及每周补链接后的重渲染都保持一致。

历史论文的原始 JSON 记录和已知代码链接均保留；驾驶论文从展示列表中过滤，不物理删除原始归档。尚未重新抓取的历史行可能仍显示旧脚本使用的修订日期。`paper-metadata.json` 从本次升级开始积累，不代表全部历史论文已经补齐摘要。

驾驶排除依据标题中的明确领域词、摘要中的研究／评测证据，以及 `driving_excluded_ids` 中经 arXiv 摘要人工核对的少量历史记录。标题模糊且缺少摘要的旧记录无法保证全部识别。不会仅因 `drive/driven`、普通机器人导航、汽车制造中的机器人操作或 `self-driving laboratories` 而排除；摘要里孤立的背景举例也不会直接触发。机器人与驾驶都进行了实质研究／评测的混合领域论文仍会被过滤。自动规则可能有遗漏或误判，证据通过日志输出；将 `exclude_driving` 改为 `false` 后重渲染可恢复历史列表，无须重新抓取。

页面显示的是最近一次**成功抓取论文**的时间。每周补链接和离线重渲染不会将这个时间伪装成一次新的论文抓取。

### Institutions

论文表格使用机构栏，不再把最后一位作者显示为“某某 Team”。展示时先移除院系、附属实验室、城市、邮编等冗余信息，合并同一大学／机构的重复署名，再按原文顺序**最多展示两个不同机构**。长名称若自带明确缩写，可显示该缩写，例如 BIGAI；保留 arXiv 来源链接，不是按知名度挑选，也不代表贡献排名。完整提取结果仍保存在机构缓存中，完整署名请查看来源。这不是作者目前任职单位的推断，也不使用作者姓名、邮箱域名、代码仓库所有者或摘要中的机构名称猜测所属单位。无法可靠分离的长段落不作为一个“机构名称”整段显示。

优先使用 arXiv API 提供的作者 affiliation；缺失时，读取论文 HTML 的作者／机构区。自动抽取可能不全，机构缩写保留原文。机构栏统一使用英文界面：表头为“Institutions”，来源链接为“Source”。没有 HTML、署名结构无法可靠识别、请求失败或尚未处理的论文显示“Unconfirmed”，不伪造机构，也不影响论文继续收录。PDF 中有而 HTML 中缺失的机构，当前不会自动补出。

每日在论文抓取成功后补充机构，默认最多查询 150 篇、用时约 10 分钟以内；优先较新的未处理论文，按 arXiv ID 缓存，跨栏目不重复请求。历史页面立即改用机构栏，历史机构信息分批回填，而不是一次性下载整个历史库。请求间隔至少 3 秒，遇到 403／429 暂停本轮补充；查不到信息的结果缓存 30 天，网络失败至少间隔 1 天重试，已有机构信息不因请求失败丢失。

代码推送触发的运行仍抓取论文，但复用机构缓存、不额外执行 HTML 历史回填；定时和手动运行执行完整的限额机构补充。

机构补充不会改变 VLA 等专题的关键词、分类、回看窗口或论文集合。旧 JSON 归档中的作者列保留用于兼容，网页和 README 渲染时统一从机构缓存生成该列；新抓取论文的完整作者名单继续保存在元数据里。

### 阅读记录

首页每个分类和对应的分页共享一份独立记录。点击论文日期下方的“读到这里”，即可标记该栏的阅读位置。下次点“继续阅读”会按 arXiv 编号定位到该论文，即使日更后页码发生变化。点击标记的论文标题可直接打开 arXiv 原文页。

每栏可以另外填写备注，输入时自动保存。更换或清除标记会保留备注。记录只保存在当前浏览器的本地存储中，不上传到仓库，也不跨设备同步。清除网站数据或关闭无痕会话可能会丢失记录。关闭 JavaScript 时仍可正常浏览论文和翻页。

### Website pagination

网页每个栏目默认每页 **50 篇**。首页展示各栏目的第 1 页，并保留 `#vla` 等旧锚点；点击“进入栏目”、页码、上一页或下一页即可浏览完整历史列表。页码包含第一页和末页入口。

分页是独立的静态 HTML 页面，不需要 JavaScript，也不会先下载全部论文再隐藏。所有历史论文仍保存在原 JSON 归档中，README 展示过滤后的完整列表。机构显示上限同时应用于首页、各分页和 README。

`web_page_size` 控制每页条数。日常抓取、每周补链接以及 `--render_only` 都会重新生成 `docs/papers/<topic>/page-N.md`。只清理带生成器标记的过期分页，不删除论文归档或手写文档。

### Local commands

使用 Python **3.11 或更新版本**（线上工作流与本地验证均使用 **3.13**），以支持 arxiv.py 的作者机构字段。

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python daily_arxiv.py
python daily_arxiv.py --lookback_days 30
python daily_arxiv.py --render_only
python daily_arxiv.py --update_paper_links
python daily_arxiv.py --update_affiliations --affiliation_limit 150
```

`--lookback_days` 可以扩大回看范围以补抓。新专题的 `bootstrap_days` 和较早的成功时间仍会扩大实际窗口。若查询超过保护上限，请提高 `max_results`，或同时调整窗口、首次回看天数与状态后分批补抓。

### Configuration and files

- `config.yaml`：`keywords` 的键是稳定专题 ID；`label` 控制显示名称，`group` 控制目录分组，`description` 解释收录范围，`filters` 设置检索词。Agentic Robotics 放在首位。仅抓取和展示配置中的专题；移除专题后保留其历史 JSON 归档，但不再显示栏目或为该专题检索新论文。
- `daily_arxiv.py`：检索、归档和 Markdown 渲染。
- `paper_filters.py`：新抓取与历史页面共享的智能驾驶排除规则；仅过滤展示视图，不改写原始归档。
- `robot_free_data.py`：无机器人本体采集数据的来源／用途筛选，以及非破坏性历史交叉索引。
- `paper_affiliations.py`：机构署名提取、限速、缓存和机构列渲染。
- `institution_display.py`：从已有署名中识别简洁机构名、合并院系与去重；不改动原始机构缓存。
- `paper_pagination.py`：静态分页、页码导航和过期生成页面清理。
- `docs/cv-arxiv-daily.json`、`docs/cv-arxiv-daily-web.json`：保留原来的按专题归档格式，兼容历史记录。
- `docs/paper-metadata.json`：以 arXiv ID 为键保存新抓取论文的标题、摘要、作者、提交／修订时间、官方学科分类、链接、多个本站专题标签和实际匹配词。
- `docs/paper-affiliations.json`：论文署名机构、来源地址、提取方式、检查时间，以及未找到／网络失败状态。只补机构可运行 `--update_affiliations`，不会重新抓取论文或刷新论文成功时间。`--render_only` 不联网。
- `docs/update-status.json`：最近成功抓取时间、各专题的回看起点和返回篇数。
- `README.md`、`docs/index.md`、`docs/papers/*/page-*.md`：生成文件，请通过修改脚本／配置后重新生成。

每周链接更新仅使用论文作者在 arXiv 摘要或评论中公开的地址，优先保留 GitHub 仓库链接，再使用项目页；不会克隆或修改论文代码仓库。

### References

- [arXiv official subject taxonomy](https://arxiv.org/category_taxonomy)
- [arXiv API query syntax](https://info.arxiv.org/help/api/user-manual.html)
- [GitHub Pages publishing sources and automatic-build limitations](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

Based on the original [cv-arxiv-daily](https://github.com/Vincentqyw/cv-arxiv-daily) project and its robotics adaptations.

