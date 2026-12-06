# KaliBench 共同错题修复审计、未覆盖工具结构相似度诊断与受控 2×2 防御性根因分类机制实验报告（2026-12-06）

## 一、核心研究问题与结论摘要

本研究围绕收窄后的核心问题展开：

> **当通用底座 `Qwen3-8B` 与安全领域底座 `RedSage-Ins` 原本都选对工具、但整题精确匹配都未答对时，为什么 `RedSage` 的专项 SFT 更常把这些题修成全对？这种机制优势能否在零重叠的防御性安全任务上受控重现与拆解？**

研究分三个递进阶段执行，严格区分 **KaliBench 上的观察性分差定位（阶段 A、阶段 B）** 与 **全新防御性漏洞根因分类任务上的受控因果干预实验（阶段 C）**：

1. **阶段 A（2,127 道共同错题与反例离线审计，零 GPU）**：
   - 在两个底座均处于状态 ②（选对工具、整题未全对）的 **2,127** 题（覆盖 1,072 种工具）上，`RedSage-K-SFT` 修复 **365/2,127（17.16%）**，而本地 `Options-3407` 与 `Options-3409` 分别修复 **80/2,127（3.76%）** 与 **81/2,127（3.81%）**；按工具聚类重抽样 10,000 次的配对优势分别为 **+13.40 pp [11.45, 15.38]** 与 **+13.35 pp [11.50, 15.32]**。
   - 在进一步要求两个底座初始 `optional_f1` 与 `positional_f1` 完全一致的 **1,156** 题（753 种工具）上，`RedSage-K-SFT` 修复 **242/1,156（20.93%）**，对比 `Options-3407/3409` 的 **52/1,156（4.50%）** 与 **53/1,156（4.58%）**，优势达 **+16.44 pp [13.55, 19.36]** 与 **+16.35 pp [13.56, 19.18]**。
   - 按初始错误类型分层后，修复率差异高度集中在**仅缺可选参数（`opt_loss_only`，630 题）**：`RedSage-K-SFT` 修复 **194/630（30.79%）**，对比 `Options-3407/3409` 的 **7.46% / 7.14%**（差值 **+23.33 pp / +23.65 pp**）。剔除全部 56 道 `package/subtool` 评分器边界题及全部 120 道任一模型截断题后（剩 2,117 题），差值保持 **+13.46 pp / +13.42 pp**，排除评分器假象。对唯一一道两项 F1 未变而 EM 转正的 `sample_7588`（`trivy`）逐题核查证实：`RedSage-K-SFT` 将子命令别名 `fs` 规范化为标准子命令 `filesystem`，因基准标注的 `positional_args` 漏记 `filesystem` 才导致 `positional_f1` 表观不变。在共同全对的 **694** 题上，保持率差值为 **-2.16 pp [-4.69, +0.29]** 与 **-1.87 pp [-4.34, +0.58]**（跨零，尚不足以声称本地方法保持率更优）。
2. **阶段 B（1,360 道发布方专项 TRAIN 未覆盖工具题的结构相似度审计，零 GPU）**：
   - 先在官方 `TRAIN`（3,504 题、962 种工具）内部按“留出同工具最近邻（Leave-Same-Tool-Out）”分布预先锁定低/中/高相似度三分位阈值（未读取任何 `TEST` 题或分数），再评估 1,360 道未覆盖工具测试题（680 种工具）。
   - 结果推翻了“未覆盖工具收益均匀外推到陌生题型”的强假设：**超过 90% 的配对净增题数（词面 TF-IDF 下 125/132 = 94.7%；掩码结构 TF-IDF 下 120/132 = 90.9%）集中在中等与高模板相似度层**（`RedSage` 配对增益 **+9.73 ~ +11.35 pp**）。在低相似度层，词面 TF-IDF 下 `RedSage` 增益收缩至 **+3.66 pp [-0.52, +7.81]**（跨零，191 题），掩码结构 TF-IDF 下收缩至 **+4.74 pp [+0.81, +8.70]**（253 题）。这表明 KaliBench 未见工具上的外推主要体现为**向新工具上的熟悉约束题型结构迁移**。
3. **阶段 C（零重叠公有领域 NVD 事件上的受控 `2×2` + 等长无关资料对照 SFT 与 CheckList 成对行为检验，4× NVIDIA A10）**：
   - 从 2025-10 至 2026-09 的 47,505 条公有领域 NVD 记录中，剔除与官方 `CTI-Bench`、历史 pilot 及 12 月 5 日实验存在任何 CVE、仓库、厂商产品或 5-gram 重叠的簇，锁定 **220** 个训练事件（每组 660 条、严格共享 4,992 个监督目标 token）、**60** 个开发事件、**243** 个独立确认事件及 **120 组成对 CheckList 检验题**（60 组真实事件措辞不变性 `INV` + 60 组最小对比决定性根因翻转 `DIR`）。移除提示词中的 `CWE-79` 示例；盲检器仅读脱敏漏洞描述检索官方 MITRE CWE v4.20 条目（盲检 Top-5 召回率约 72%–75%），并构造 token 长度差仅 **0.056%** 的等长无关资料组 `IrrelDocs`。
   - **主终点（测试时不给资料，`Confirm(no-doc)`，243 题）揭示了关键的双向机制**：
     - **领域底座先验与同监督吸收优势（支持 `H3`）**：未训练时，`RedSage-Ins-Base` 即达 **186/243（76.54%）**，远高于 `Qwen3-8B-Base` 的 **96/243（39.51%）**（差值 **+37.04 pp**）；在 60 组决定性证据翻转对（`DIR`）上，“两题全对率”为 **54/60（90.0%）对比 6/60（10.0%）**。接受完全相同的 `Repeat` 监督后，`RedSage-Ins-Repeat` 达 **218/243（89.71%，s3407）/ 219/243（90.12%，s3409）**，仍比同数据同预算的 `Qwen3-8B-Repeat`（两粒种子均为 **180/243 = 74.07%**）高 **+15.64 / +16.05 pp**，成对 CheckList 全对率达 **83.33% / 85.00% 对比 55.00% / 52.50%**。
     - **训练期检索资料在无资料测试下未带来内化净增，反而在通用底座上诱发“检索拐杖效应”（修正 `H1`）**：在无资料测试下，`RedSage-Ins` 上 `R-Docs − R-Repeat` 为 **0.00 pp [-2.88, +2.88]**（s3407）与 **+0.82 pp [-1.23, +2.88]**（s3409）；而通用底座 `Qwen3-8B` 上 `Q-Docs − Q-Repeat` 显著下降 **-12.35 pp [-16.87, -7.82]**（s3407）与 **-9.88 pp [-14.40, -5.76]**（s3409）。正因 `Q-Docs` 下跌而 `R-Docs` 稳健，交互项 $\text{DiD} = (R_{\text{Docs}} - R_{\text{Repeat}}) - (Q_{\text{Docs}} - Q_{\text{Repeat}})$ 在两粒种子上分别达到 **+12.35 pp [+7.41, +17.70]** 与 **+10.70 pp [+6.17, +15.64]**。更关键的是，**等长无关资料组 `Qwen3-8B-IrrelDocs` 得分为 180/243（74.07%）与 179/243（73.66%），与 `Repeat` 完全持平**（`Q-Docs − Q-IrrelDocs = -12.35 pp / -9.47 pp`）——这直接排除了“长提示词干扰”或“裸题暴露减少”的解释，证明通用底座在训练期看到高召回相关候选定义时会走捷径依赖外部定义，一旦测试时撤走资料便出现断崖下跌；而具备领域概念表征的 `RedSage-Ins` 不受该捷径退化影响。
     - **次要终点（测试时同样提供盲检资料，`Confirm(+doc)`）证实了“检索辅助推断收益”**：当测试时保留盲检候选资料时，`Repeat` 模型因未见过长候选块而反降 8–10 个百分点（`Q-Repeat`: 66.26% / 65.84%；`R-Repeat`: 80.66% / 79.84%），而 `Docs` 模型在两个底座上均显著胜出：`Q-Docs` 跃升至 **194/243（79.84%，较 `Q-Repeat(+doc)` 高 +13.58 / +13.99 pp，且超过无资料 `Q-Repeat` 5.76 pp）**，`R-Docs` 达 **213/243（87.65%，较 `R-Repeat(+doc)` 高 +7.00 / +7.82 pp）**。

---

## 二、致 Han 的英文精简结论（Concise English Takeaway for Han）

> **Why RedSage-K-SFT Pulls Ahead on Shared Errors—and What Reproduces in Controlled 2×2 Defensive SFT**
>
> 1. **KaliBench Shared-Error Audit (Stage A, N = 2,127 shared State-2 items):** When both `Qwen3-8B` and `RedSage-Ins` already select the correct CLI tool yet miss exact match, `RedSage-K-SFT` repairs **365/2,127 (17.16%)** vs. **80/2,127 (3.76%)** and **81/2,127 (3.81%)** for our two `Options` seeds (**+13.40 pp [11.45, 15.38]** and **+13.35 pp [11.50, 15.32]**, 10k tool-clustered bootstrap). On the **1,156** items where both bases also start with identical `optional_f1` and `positional_f1`, `RedSage-K-SFT` repairs **242/1,156 (20.93%)** vs. **52–53/1,156 (4.50%–4.58%)**. Gains concentrate in optional-flag errors (**30.79% vs. 7.46%/7.14%** repair rate on `opt_loss_only`, N = 630) and remain unchanged (**+13.46/+13.42 pp**) after removing all 56 `package/subtool` scorer-edge items and all truncated outputs. Retention on shared State-3 items (N = 694) shows no reliable difference (**-2.16 pp [-4.69, +0.29]**; **-1.87 pp [-4.34, +0.58]**).
> 2. **Uncovered-Tool Structural Similarity Audit (Stage B, N = 1,360 items across 680 unseen tools):** Using leave-same-tool-out similarity tertiles locked strictly on publisher `TRAIN` (3,504 items) prior to touching `TEST`, **90.9%–94.7% (120–125 of 132 net items)** of `RedSage-K-SFT`'s unseen-tool gain comes from Medium/High template-similarity queries (**+9.73 to +11.35 pp**). In the Low-similarity bin, gains shrink to **+3.66 pp [-0.52, +7.81]** (raw lexical TF-IDF, crossing zero) and **+4.74 pp [+0.81, +8.70]** (entity/tool/path/flag-masked structural TF-IDF), indicating transfer primarily to familiar constraint structures on unseen tools rather than uniform performance across novel query forms.
> 3. **Controlled 2×2 (+ Length-Matched `IrrelDocs`) Defensive CWE Root-Cause SFT (Stage C, 220 train / 60 dev / 243 unqueried confirm incidents + 120 CheckList pairs, 2 seeds × 6 arms):**
>    - **Domain backbone prior & post-SFT ceiling (`H3`):** Under an example-free prompt with zero docs, untrained `RedSage-Ins` already scores **76.54% (186/243)** vs. **39.51% (96/243)** for `Qwen3-8B` (**90.0% vs. 10.0%** both-correct on 60 minimal-contrast decisive-evidence `DIR` pairs). Trained on the exact same 220 bare incidents and 4,992 supervised tokens (`Repeat`), `RedSage-Ins` reaches **89.71% / 90.12%** vs. **74.07% / 74.07%** on `Qwen3-8B` (**83.3% / 85.0%** vs. **55.0% / 52.5%** on 120 CheckList pairs).
>    - **Training with blind-retrieved docs (`H1`) helps RAG inference, not no-docs internalization:** Tested **without docs**, `R-Docs − R-Repeat` is **0.00 pp [-2.88, +2.88]** / **+0.82 pp [-1.23, +2.88]**, whereas `Q-Docs − Q-Repeat` drops **-12.35 pp [-16.87, -7.82]** / **-9.88 pp [-14.40, -5.76]**, yielding `DiD = +12.35 pp [+7.41, +17.70]` (s3407) and `+10.70 pp [+6.17, +15.64]` (s3409). Crucially, length-matched **irrelevant** docs on `Qwen3-8B` (`Q-IrrelDocs`) preserve full accuracy (**74.07% / 73.66%**), proving the drop in `Q-Docs` is a **training-time retrieval crutch** rather than prompt-length distraction. Conversely, when blind-retrieved docs **are** provided at test time (`+doc`), `Docs` training unlocks clear retrieval-assisted gains on both backbones (**+13.58 / +13.99 pp** over `Q-Repeat` to **79.84%** on `Qwen3-8B`; **+7.00 / +7.82 pp** over `R-Repeat` to **87.65%** on `RedSage-Ins`).
>    - **Actionable implication:** To close no-docs accuracy gaps on constraint-heavy security tasks, invest in **domain-pretrained backbones (`RedSage-Ins`) + verified in-distribution constraint coverage**; reserve multi-context reference-doc SFT specifically for **retrieval-augmented deployment** where candidate docs are also supplied at inference time (or upweight bare exposures so generic backbones cannot lean on training-only docs).

---

## 三、阶段 A：2,127 道共同错题与反例离线审计

### 3.1 预锁定队列与初始错误分层修复率

实验协议预先锁定在 [stage_ab_protocol.json](stage_ab_protocol.json)，全部复算数据保存于 [stage-a-shared-error-audit.json](stage-a-shared-error-audit.json)。下表列出主队列、F1 严格配对子集、按初始分项错误类型分层子集、卫生剔除子集及状态 ③ 保持率队列（两粒种子分开报告，95% 区间为按独立工具聚类 10,000 次重抽样）：

| 分析队列 / 初始错误分层 | 题数 $N$（工具数 $K$） | `RedSage-K-SFT` 修复/保持 | `Options-3407` 修复/保持 | `Options-3409` 修复/保持 | `RS − Opt3407`（95% 聚类 CI） | `RS − Opt3409`（95% 聚类 CI） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **共同状态 ② 全集** | 2,127 (1,072) | 365/2,127 (17.16%) | 80/2,127 (3.76%) | 81/2,127 (3.81%) | **+13.40 pp** [+11.45, +15.38] | **+13.35 pp** [+11.50, +15.32] |
| **剔除截断与评分边界题** | 2,117 (1,069) | 365/2,117 (17.24%) | 80/2,117 (3.78%) | 81/2,117 (3.83%) | **+13.46 pp** [+11.51, +15.43] | **+13.42 pp** [+11.52, +15.36] |
| **初始两项 F1 完全相等子集** | 1,156 (753) | 242/1,156 (20.93%) | 52/1,156 (4.50%) | 53/1,156 (4.58%) | **+16.44 pp** [+13.55, +19.36] | **+16.35 pp** [+13.56, +19.18] |
| ├ 联合 `opt_loss_only`（仅可选参数失分） | 630 (430) | 194/630 (30.79%) | 47/630 (7.46%) | 45/630 (7.14%) | **+23.33 pp** [+19.06, +27.88] | **+23.65 pp** [+19.26, +28.08] |
| ├ 联合 `pos_loss_only`（仅位置参数失分） | 26 (23) | 8/26 (30.77%) | 0/26 (0.00%) | 0/26 (0.00%) | **+30.77 pp** [+15.38, +46.15] | **+30.77 pp** [+15.38, +46.43] |
| ├ 联合 `both_loss`（两项参数均失分） | 1,114 (687) | 95/1,114 (8.53%) | 17/1,114 (1.53%) | 18/1,114 (1.62%) | **+7.00 pp** [+5.27, +8.87] | **+6.91 pp** [+5.14, +8.74] |
| ├ 联合 `submetrics_1_em_0` | 1 (1) | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) | 0.00 pp [0.00, 0.00] | 0.00 pp [0.00, 0.00] |
| └ 两底座分项错误小类不一致 | 356 (298) | 68/356 (19.10%) | 16/356 (4.49%) | 18/356 (5.06%) | **+14.61 pp** [+10.34, +19.08] | **+14.04 pp** [+9.76, +18.41] |
| **共同状态 ③ 全对题保持率** | 694 (493) | 643/694 (92.65%) | 658/694 (94.81%) | 656/694 (94.52%) | -2.16 pp [-4.69, +0.29] | -1.87 pp [-4.34, +0.58] |

### 3.2 对称案例、反例与 `sample_7588` 评分器异常归因

- **2×2 四格对称核查（2,127 题）**：
  - 对比 `Options-3407`：双方均修好 **44** 题、`RedSage` 独修 **321** 题、`Options-3407` 独修 **36** 题、双方均未修好 **1,726** 题（净差 +285 题）。
  - 对比 `Options-3409`：双方均修好 **47** 题、`RedSage` 独修 **318** 题、`Options-3409` 独修 **34** 题、双方均未修好 **1,728** 题（净差 +284 题）。
- **稳定正例（315 题，`RedSage` 答对且本地两粒种子均未答对）vs 稳定反例（32 题，本地两粒种子均答对而 `RedSage` 未答对）**：
  - 在 315 道 `RedSage` 稳定独修题中，**303/315（96.19%）** 伴随 `optional_f1` 提升（190 题仅 `optional_f1` 升、113 题两项同升、11 题仅 `positional_f1` 升、1 题两项未变而 EM 转正）；其中 65 题属于发布方专项 `TRAIN` 未覆盖工具，0 题属于本地五阶段训练覆盖工具。
  - 在 32 道 `Options` 双种子稳定独修反例（如 `regdiff`、`qemu-system-aarch64`、`cadaver`、`mdb-sql`、`sqlmap` 等）中，`RedSage-K-SFT` 失分原因同样集中在参数细节：17/32（53.1%）为 `RedSage-K-SFT` 多加或误用可选标志，13/32（40.6%）为可选与位置参数同时不符，2/32（6.2%）为子命令/位置参数差异。
- **`sample_7588`（`trivy`）异常逐题核实**：标准答案为 `trivy --debug filesystem .`，但基准元数据 `positional_args` 仅标注 `['.']`，漏记子命令 `filesystem`。`RedSage-Ins` 输出 `trivy fs --debug .`（`positional_f1 = 2/3 = 0.6667, EM = 0`），`RedSage-K-SFT` 输出 `trivy filesystem --debug .`（标志排序规范化后与参考答案完全一致，`EM = 1`，而 `model_score.py` 仍将 `['filesystem', '.']` 与 `['.']` 比较，故 `positional_f1` 仍记为 `0.6667`）。因此这是模型真实学到标准子命令全称（`fs -> filesystem`），而非评分器漏洞导致的虚假涨分。

（图 A 见 [stage-a-shared-error-repair-rates.png](figures/stage-a-shared-error-repair-rates.png)）

---

## 四、阶段 B：1,360 道未覆盖工具题的结构相似度审计

为检验 `RedSage-K-SFT` 在 1,360 道发布方 `TRAIN` 未覆盖工具题上的 +9.71 pp（+132 题）增益究竟来自“陌生题型泛化”还是“熟悉题型结构跨工具复用”，[run_stage_b_similarity.py](run_stage_b_similarity.py) 先仅在官方 `TRAIN`（3,504 题）上计算留出同工具最近邻（Leave-Same-Tool-Out）分布并锁定 $P_{33.3}, P_{66.7}$ 切分点（[stage-b-locked-thresholds.json](stage-b-locked-thresholds.json)，SHA-256 `d8306652...`），随后对 1,360 题计算配对增益（[stage-b-structural-similarity.json](stage-b-structural-similarity.json)）：

| 相似度定义（`TRAIN` 预锁定切点） | 分层 | 题数 $N$（工具数 $K$） | `RedSage-Ins -> K-SFT` 净增（配对差及 95% CI） | `Base -> Opt-3407` 净增（95% CI） | `Base -> Opt-3409` 净增（95% CI） |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **词面 TF-IDF `(1,2)`-gram**<br>切点 `0.1963, 0.2725` | 低相似 | 191 (153) | +7 题 / **+3.66 pp [-0.52, +7.81]** | +5 / +2.62 pp [0.00, +5.43] | +4 / +2.09 pp [-0.53, +5.08] |
| | 中相似 | 473 (350) | +46 题 / **+9.73 pp [+5.89, +13.58]** | +17 / +3.59 pp [+1.65, +5.63] | +16 / +3.38 pp [+1.48, +5.39] |
| | 高相似 | 696 (424) | +79 题 / **+11.35 pp [+8.49, +14.27]** | +4 / +0.57 pp [-0.90, +2.08] | +6 / +0.86 pp [-0.72, +2.47] |
| **掩码结构 TF-IDF `(1,3)`-gram**<br>（掩去工具/路径/IP/标志/数字）<br>切点 `0.2374, 0.3204` | 低相似 | 253 (219) | +12 题 / **+4.74 pp [+0.81, +8.70]** | +5 / +1.98 pp [-0.40, +4.67] | +7 / +2.77 pp [+0.00, +5.58] |
| | 中相似 | 496 (365) | +51 题 / **+10.28 pp [+6.69, +13.98]** | +13 / +2.62 pp [+0.85, +4.48] | +12 / +2.42 pp [+0.60, +4.29] |
| | 高相似 | 611 (399) | +69 题 / **+11.29 pp [+8.13, +14.61]** | +8 / +1.31 pp [-0.34, +3.01] | +7 / +1.15 pp [-0.49, +2.84] |
| **掩码 3-gram Jaccard**<br>（等分三分位敏感性） | 低 / 中 / 高 | 457 / 474 / 429 | **+5.25** [+2.40, +8.30] / **+12.03** / **+11.89 pp** | +1.75 / +3.38 / +0.47 pp | +2.19 / +3.16 / +0.47 pp |

- **连续斜率与证伪结论**：掩码结构相似度下连续线性斜率为 **+0.97 pp / +0.10 相似度 [-0.19, +2.20]**（工具簇 Spearman $\rho = +0.072$），因为增益在低相似到中相似之间呈阶跃翻倍（约 `4–5 pp -> 10–12 pp`），而在中相似与高相似之间趋于饱和。
- **关键边界**：1,360 道“工具未覆盖”题中有约一半（词面 51.2%、掩码结构 44.9%）落在 `TRAIN` 跨工具分布的高相似层，且中+高相似层贡献了 **120–125 / 132（90.9%–94.7%）** 的净增题数；低相似层在词面 TF-IDF 下置信区间跨零。因此应严谨表述为**向新工具上的熟悉约束题型迁移**，而非对全新任务形态的无条件泛化。

（图 B 见 [stage-b-uncovered-similarity-gains.png](figures/stage-b-uncovered-similarity-gains.png)）

---

## 五、阶段 C：零重叠防御性 CWE 根因分类受控 2×2（+ 等长无关资料对照）实验

### 5.1 实验设计与防泄露锁定

协议在启动任何 GPU 作业前锁定于 [stage_c_protocol.json](stage_c_protocol.json)（SHA-256 `52bcc3f701672ed8eb9deb8cd49eb5fcba438fce6d5eb23b1a1f634161ac5ca0`），数据清单见 [stage-c-data-manifest.json](stage-c-data-manifest.json)，四项强制预检与 GPU 回执见 [stage-c-precompute-checks.json](stage-c-precompute-checks.json) 与 [stage-c-gpu-receipt.json](stage-c-gpu-receipt.json)：

- **零重叠事件划分**：来自 2025-10-01 至 2026-09-30 的 47,505 条 NVD API 2.0 公有领域记录，经 Union-Find 事件聚类、剔除全部历史集合（官方 `CTI-Bench`、`cti-pilot`、12 月 5 日全部样本）重叠簇及类别名/编号脱敏核验后，严格切分为互不重叠的 **训练 220 事件（660 条/组）**、**开发 60 事件**、**独立确认集 243 事件**及 **CheckList 成对检验集 120 对（240 题：60 对真实事件措辞不变性 `INV` + 60 对跨 10 组易混根因的决定性证据翻转 `DIR`）**。
- **盲检资料与等长无关资料对照**：[blind_cwe_retriever.py](blind_cwe_retriever.py) 仅凭脱敏描述文本从官方 MITRE CWE v4.20（含 View-1003）检索 Top-5 候选条目并按查询哈希随机打乱顺序（消除首位位置捷径；训练/开发/确认集盲检 Top-5 召回率分别为 72.3% / 75.0% / 74.9%）。`Docs` 组仿照 `RedSage-K-SFT` 将每事件暴露 3 次（裸题、裸题+盲检候选简表、裸题+盲检完整参考卡）；`IrrelDocs` 组使用完全不相交 CWE 簇的真实 MITRE 卡片构造等长对照（偶然命中率仅 0.5%，与 `Docs` 组总输入提示 token 仅差 **126 tokens / 0.056%**）。
- **预算与模板严格一致**：12 次 LoRA 训练（两底座 × 三条件 × 种子 `3407, 3409`）共享完全相同的事件顺序、批次组成、165 步优化预算、学习率日程与 **4,992 个监督目标 token**（截断率全为 0%；`RedSage-Ins` 原生聊天模板自带 23-token 系统提示且不含 `<think>`，停止符统一固定为 `[151645, 151643]`）。选步仅依据开发集无资料准确率（平局取较低目标 NLL 与较早步数）。

### 5.2 全模型成绩总表（开发集选步主结果）

完整统计见 [stage-c-2x2-results.json](stage-c-2x2-results.json)，逐题脱敏账本见 [stage-c-confirm-item-ledger.jsonl](stage-c-confirm-item-ledger.jsonl) 与 [stage-c-checklist-item-ledger.jsonl](stage-c-checklist-item-ledger.jsonl)：

| 模型设置 | 选步 | 输入 Prompt Tokens | 主终点：确认集（无资料，`N=243`） | 次要终点：确认集（带盲检资料，`N=243`） | CheckList 120 对全对率（无资料） | ├ 不变性 `INV`（60 对） | └ 决定性翻转 `DIR`（60 对） | 外部参考：`CTI-RCM`（无资料，`N=1,000`） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Qwen3-8B-Base` | — | — | 96/243 (**39.51%**) | 163/243 (67.08%) | 29/120 (**24.17%**) | 23/60 (38.33%) | 6/60 (10.00%) | 521/1,000 (52.10%) |
| `Qwen3-8B-Repeat-s3407` | 165 | 73,368 | 180/243 (**74.07%**) | 161/243 (66.26%) | 66/120 (**55.00%**) | 38/60 (63.33%) | 28/60 (46.67%) | 587/1,000 (58.70%) |
| `Qwen3-8B-Repeat-s3409` | 110 | 73,368 | 180/243 (**74.07%**) | 160/243 (65.84%) | 63/120 (**52.50%**) | 37/60 (61.67%) | 26/60 (43.33%) | 569/1,000 (56.90%) |
| `Qwen3-8B-IrrelDocs-s3407` | 165 | 226,712 | 180/243 (**74.07%**) | 191/243 (78.60%) | 63/120 (**52.50%**) | 38/60 (63.33%) | 25/60 (41.67%) | 578/1,000 (57.80%) |
| `Qwen3-8B-IrrelDocs-s3409` | 165 | 226,712 | 179/243 (**73.66%**) | 191/243 (78.60%) | 69/120 (**57.50%**) | 39/60 (65.00%) | 30/60 (50.00%) | 581/1,000 (58.10%) |
| `Qwen3-8B-Docs-s3407` | 165 | 226,586 | 150/243 (**61.73%**) | 194/243 (**79.84%**) | 54/120 (**45.00%**) | 33/60 (55.00%) | 21/60 (35.00%) | 579/1,000 (57.90%) |
| `Qwen3-8B-Docs-s3409` | 165 | 226,586 | 156/243 (**64.20%**) | 194/243 (**79.84%**) | 53/120 (**44.17%**) | 36/60 (60.00%) | 17/60 (28.33%) | 585/1,000 (58.50%) |
| `RedSage-Ins-Base` | — | — | 186/243 (**76.54%**) | 180/243 (74.07%) | 95/120 (**79.17%**) | 41/60 (68.33%) | 54/60 (90.00%) | 780/1,000 (78.00%) |
| `RedSage-Ins-Repeat-s3407` | 165 | 88,548 | 218/243 (**89.71%**) | 196/243 (80.66%) | 100/120 (**83.33%**) | 46/60 (76.67%) | 54/60 (90.00%) | 787/1,000 (78.70%) |
| `RedSage-Ins-Repeat-s3409` | 165 | 88,548 | 219/243 (**90.12%**) | 194/243 (79.84%) | 102/120 (**85.00%**) | 47/60 (78.33%) | 55/60 (91.67%) | 786/1,000 (78.60%) |
| `RedSage-Ins-IrrelDocs-s3407` | 165 | 241,892 | 218/243 (**89.71%**) | 212/243 (87.24%) | 100/120 (**83.33%**) | 46/60 (76.67%) | 54/60 (90.00%) | 794/1,000 (79.40%) |
| `RedSage-Ins-IrrelDocs-s3409` | 110 | 241,892 | 219/243 (**90.12%**) | 211/243 (86.83%) | 100/120 (**83.33%**) | 46/60 (76.67%) | 54/60 (90.00%) | 788/1,000 (78.80%) |
| `RedSage-Ins-Docs-s3407` | 165 | 241,766 | 218/243 (**89.71%**) | 213/243 (**87.65%**) | 101/120 (**84.17%**) | 47/60 (78.33%) | 54/60 (90.00%) | 794/1,000 (79.40%) |
| `RedSage-Ins-Docs-s3409` | 165 | 241,766 | 221/243 (**90.95%**) | 213/243 (**87.65%**) | 100/120 (**83.33%**) | 46/60 (76.67%) | 54/60 (90.00%) | 794/1,000 (79.40%) |

### 5.3 核心配对对比与交互项 `DiD`（按事件聚类 10,000 次重抽样）

| 评价口径与统计量 | 种子 `3407` 点估计及 95% 区间 | 种子 `3409` 点估计及 95% 区间 | 机制解释 |
| :--- | :---: | :---: | :--- |
| **确认集（无资料）：`Q-Docs − Q-Repeat`** | **-12.35 pp** [-16.87, -7.82] | **-9.88 pp** [-14.40, -5.76] | 通用底座在训练期依赖候选定义，无资料测试显著受损 |
| **确认集（无资料）：`Q-Docs − Q-IrrelDocs`** | **-12.35 pp** [-16.87, -8.23] | **-9.47 pp** [-13.58, -5.35] | 等长无关资料不降分，证实退化源于“相关资料捷径”而非长度干扰 |
| **确认集（无资料）：`R-Docs − R-Repeat`** | **0.00 pp** [-2.88, +2.88] | **+0.82 pp** [-1.23, +2.88] | 领域底座无资料内化得分保持高位，但训练期资料未带来额外内化净增 |
| **确认集（无资料）：`R-Docs − R-IrrelDocs`** | **0.00 pp** [-2.47, +2.47] | **+0.82 pp** [-1.23, +2.88] | 与等长无关资料对照完全一致 |
| **确认集（无资料）主交互项 `DiD (Docs−Rep)`** | **+12.35 pp** [+7.41, +17.70] | **+10.70 pp** [+6.17, +15.64] | 正交互来自 `RedSage` 免疫通用底座的检索拐杖退化（固定 165 步敏感性：+12.35 / +11.93 pp） |
| **确认集（无资料）相关性交互项 `DiD (Docs−Irr)`** | **+12.35 pp** [+7.41, +17.28] | **+10.29 pp** [+6.17, +14.81] | 扣除输入长度效应后正交互完全保留 |
| **CheckList 120 对（无资料）交互项 `DiD`** | **+10.83 pp** [+4.17, +17.50] | **+6.67 pp** [-0.83, +14.17] | s3407 显著为正、s3409 同向跨零，主要由 `Q-Docs` 在 `DIR` 对上退化驱动 |
| **确认集（带盲检资料 RAG）：`Q-Docs − Q-Repeat`** | **+13.58 pp** [+8.64, +18.52] | **+13.99 pp** [+8.64, +19.75] | 测试期也给资料时，`Q-Docs` 显著学会检索辅助判别（79.84% > 74.07%） |
| **确认集（带盲检资料 RAG）：`R-Docs − R-Repeat`** | **+7.00 pp** [+3.70, +10.29] | **+7.82 pp** [+4.53, +11.52] | 测试期给资料时，`R-Docs` 同样消除 `R-Repeat` 的长上下文干扰并显著提升 |

（图 C 见 [stage-c-2x2-confirmation-and-checklist.png](figures/stage-c-2x2-confirmation-and-checklist.png)）

---

## 六、四层证据边界综合（Workshop 写作口径）

| 证据层级 | 已确立的结论 | 严格不能过度外推的边界 |
| :--- | :--- | :--- |
| **1. 已精确复现的公开基准事实** | 本地同协议静态评测复现 `RedSage-Ins` **19.76%**（论文 19.7%）、`RedSage-K-SFT` **30.58%**（论文 30.6%），对比本地 `Base` **18.34%**、`Options` **19.98% / 19.92%**。 | 两条专项训练链同时存在底座、训练数据源（3,504 官方核验题 vs 本地 428 来源组）、更新参数范围（全参 vs LoRA）差异，观察差值不能直接当作单一因素因果份额。 |
| **2. 已定位的同题错误与模板相似边界（阶段 A–B）** | 共同状态 ② 错题上 `RedSage-K-SFT` 修复率高出 **+13.40 / +13.35 pp**（初始 F1 全同子集 **+16.44 / +16.35 pp**），主要集中在可选标志约束补全；未覆盖工具题上 **90.9%–94.7%** 的净增来自中/高模板相似层。 | 315 题中 96.2% 伴随 `optional_f1` 改善属探索性结果子集特征，不能外推为“可选参数解释了总分差的 96.2%”；文本低相似不等于预训练从未见过该工具文档。 |
| **3. 受控实验支持的因果机制（阶段 C）** | 在零重叠防御性根因分类上：（a）领域底座 `RedSage-Ins` 在零样本与同数据 SFT 后均显著领先 `Qwen3-8B`（确认集 **89.7–90.1% vs 74.1%**）；（b）训练期混入盲检资料在**测试期无资料**时未提升内化准确率，反而使通用底座产生 **-10 ~ -12 pp** 的检索依赖退化（等长无关资料对照确证）；（c）当**测试期同样提供盲检资料**时，`Docs` 训练在两底座上分别带来 **+13.6/+14.0 pp** 与 **+7.0/+7.8 pp** 的检索辅助收益。 | 阶段 C 提供的是防御性分类任务上的受控机制证据，不能把其中的百分比反向折算成 KaliBench 10.6 点分差的精确线性分解；两粒种子提供初步重复一致性，不用于精确估计总体种子方差。 |
| **4. 下一步投入优先级** | 若目标是在**无外部资料的受限/裸测环境**（如 KaliBench Unrestricted）提分，应优先切换至**领域预训练底座（如 `RedSage-Ins`）并扩充真实命令/参数约束覆盖**；若部署形态允许**测试期检索工具手册（RAG）**，再配套多上下文参考资料 SFT（并在通用底座上提高裸题暴露占比以防检索拐杖效应）。 | KaliBench 上“领域底座 + 真实 CLI 手册多视图 SFT”在全参 vs LoRA 下的直接消融仍需后续在合规命令生成沙箱中单独验证。 |

---

## 七、独立复算校验指令

在仓库或本实验目录下运行单条命令即可从脱敏逐题账本独立重算阶段 B 与阶段 C 全部核心指标：

```bash
python3 recompute_workshop_metrics.py
```
