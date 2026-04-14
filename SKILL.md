---
name: ppt-generator
description: "专业 PPT 生成工作流技能，用于将 NotebookLM、Obsidian、Google Docs、本地文件等多来源内容，通过 NotebookLM Slide Deck 引擎生成高信息密度的专业演示文稿。支持多种输入源、分章节并行生成、PDF 合并、局部修订等完整工作流。触发词：PPT、幻灯片、演示文稿、slide deck、presentation、notebooklm slides、生成PPT、制作PPT。"
version: "1.0.0"
---

# PPT Generator Skill

本技能封装了从内容源到最终 PDF/PPTX 演示文稿的完整工程化工作流，避免重蹈覆辙（页数压缩、内容糊化、空白页合并等问题）。

---

## 快速决策树

```
用户提出 PPT 需求
│
├─► 确认输入源类型
│   ├─ NotebookLM 已有 notebook → 直接使用
│   ├─ Obsidian 笔记 → 导出为 .md 文件
│   ├─ Google Doc/Slides → 获取 doc_id
│   └─ 本地文件（.md / .pdf / .txt）→ 准备文件路径
│
├─► 确认目标页数
│   ├─ ≤ 10 页 → 单次生成（见 Phase A）
│   └─ > 10 页 → 分章节并行生成 + PDF合并（见 Phase B）
│
└─► 确认是否需要局部修改（见 Phase C）
```

---

## Phase A：≤ 10 页单次生成

### Step 1：准备内容源

**支持的输入源类型：**

| 来源 | 操作 |
|------|------|
| NotebookLM 已有 notebook | 记录 `notebook_id`，直接用 |
| **Obsidian 个人知识库** | 用 `obsidian` CLI 搜索/读取 vault 内容，提取为文本后 `source_add(text)` 上传（见下方 Obsidian 接入说明）|
| Google Doc | 用 `source_add(drive, document_id)` |
| Google Slides | 用 `source_add(drive, document_id, doc_type="slides")` |
| 本地 Markdown / PDF | 用 `source_add(file, file_path)` |
| URL | 用 `source_add(url, url="https://...")` |

#### Obsidian 个人知识库接入说明

> **前提**：Obsidian Desktop 必须处于运行状态，且已在 Settings → General → Advanced 中启用 Command Line Interface。

**Step 1：搜索相关笔记**

```bash
# 在 vault 中搜索关键词，返回 JSON 格式（便于解析）
obsidian search query="<主题关键词>" vault="<VaultName>" format=json

# 列出最近修改的笔记
obsidian files sort=modified limit=20
```

**Step 2：读取具体笔记内容**

```bash
# 读取当前打开的笔记
obsidian read

# 通过 eval 读取指定路径笔记
obsidian eval "app.vault.adapter.read('<relative/path/to/note.md>')"
```

**Step 3：将提取的内容上传到 NLM**

```python
# 将搜索到的笔记内容合并为文本，上传为 NLM source
source_add(
    notebook_id=<nb_id>,
    source_type="text",
    text=<obsidian_extracted_content>,
    title="Obsidian Knowledge: <主题名>"
)
```

**完整示例（提取 AI Engineering 相关笔记）：**

```bash
# 1. 搜索相关笔记
obsidian search query="AI Engineering Harness" format=json > /tmp/obsidian_results.json

# 2. 读取具体笔记（替换为实际路径）
obsidian eval "app.vault.adapter.read('20 Notes/projects/ai-coding/AI Engineering 实践报告.md')" > /tmp/note_content.txt

# 3. 将内容用 nlm CLI 上传
nlm source add <nb_id> --text "$(cat /tmp/note_content.txt)" --title "AI Engineering 实践报告"
```

### Step 2：编写需求文档（**关键步骤，必须执行**）

在生成之前，必须编写一份 `.md` 格式的 **幻灯片需求文档（Slide Script）**，文件保存至本地（例如 `PPT_需求_<主题>.md`）。

**需求文档格式规范：**

```markdown
# PPT 生成需求 — <主题名称>

## 生成指令
请严格按照以下 Slide 1 至 Slide N，每个编号对应一张独立幻灯片，
总计恰好 N 张，不得合并任何两个相邻标题。
语言：简体中文。风格：专业严谨，信息密度高，避免口语化表达。

---
## Slide 1 — <标题>
<该页的详细内容，包含所有要展示的要点、数据、结构>

## Slide 2 — <标题>
<详细内容>

...（每个 Slide 必须有具体内容，不能只写标题）
```

> ⚠️ **关键规则**：每个 Slide 必须有独立编号（`Slide 1`、`Slide 2`...），且内容足够完整，NLM 才不会合并相邻页面。

### Step 2.5：风格与统一性 Linter 校验（**必须执行的预检**）

在将需求文档传入 NLM 前，**必须作为 Linter 角色进行风格严格扫描和打回重写**，确保所有生成的幻灯片草稿在投入生产前符合以下清单：

**Linter 校验清单（自动化思维验证）：**
- [ ] **统一性审查**：多个章节（如果是分章生成）之间的用词、格式、颗粒度必须完全一致。
- [ ] **结构合规审查**：必须包含连续的 `## Slide N — <标题>`，且页面数量严格对齐目标要求。
- [ ] **夸大词汇过滤器**：剔除所有感叹号、情绪词和营销话术（"超级"、"彻底"、"大幅"等统统干掉，换成客观数据或技术陈述）。
- [ ] **信息密度检查**：不能只留干瘪的大标题，每页必须有详细支撑点（列表、步骤或表格），否则被 NLM 渲染后内容会糊或被合并。

> **如果 Linter 校验发现任何不合规项，不可前往 Step 3，必须原地修改直到 100% 达标。**

### Step 3：上传需求文档到 NLM

```python
source_add(
    notebook_id=<nb_id>,
    source_type="file",
    file_path="<需求文档路径>",
    wait=True
)
```

### Step 4：生成幻灯片

```python
studio_create(
    artifact_type="slide_deck",
    notebook_id=<nb_id>,
    slide_format="detailed_deck",
    language="zh-CN",
    focus_prompt="""请严格按照来源《<需求文档名>.md》中标注的 Slide 1 至 Slide N，
每个编号对应且仅对应一张独立幻灯片，总计恰好 N 张，不得合并。
风格：专业严谨，信息密度高，简体中文。""",
    source_ids=[<需求文档source_id>],  # 仅指向需求文档，隔离其他来源
    confirm=True
)
```

> ⚠️ **source_ids 隔离原则**：`source_ids` 仅包含需求文档的 source_id，避免 NLM 混合其他来源自行"总结"，导致内容稀释。

### Step 5：下载结果

```bash
# 等待完成（约 10-15 分钟）
nlm studio status <nb_id>

# 下载 PDF（推荐，内容完整无损）
nlm download slide-deck <nb_id> --id <artifact_id> --format pdf --output <output.pdf> --no-progress

# 或下载 PPTX（注意：合并多个 PPTX 时会出现空白页，见 Phase B）
nlm download slide-deck <nb_id> --id <artifact_id> --format pptx --output <output.pptx> --no-progress
```

---

## Phase B：> 10 页分章节并行生成

NotebookLM 的 Slide Deck 引擎存在**硬性页数上限（约 15-20 页）**，无论指令如何，均会压缩至约 20 页。

**解法：将大纲拆分为多个章节，每个章节独立生成，最后合并为 PDF。**

### Step 1：拆分章节

按主题将总大纲拆分为多个章节文件（每章 5-10 页），命名规范：

```
PPT_Ch1_<主题>.md
PPT_Ch2_<主题>.md
...
PPT_ChN_<主题>.md
```

每个章节文件独立包含完整的生成指令和 Slide 内容（格式同 Phase A Step 2）。

### Step 2：并行上传 + 并行生成

```python
# 并行上传各章节源文件
source_ids = []
for ch_file in chapter_files:
    result = source_add(notebook_id=nb_id, source_type="file", file_path=ch_file, wait=True)
    source_ids.append(result["source_id"])

# 并行触发各章节生成（每章仅指定自己的 source_id）
artifact_ids = []
for i, sid in enumerate(source_ids):
    result = studio_create(
        artifact_type="slide_deck",
        notebook_id=nb_id,
        slide_format="detailed_deck",
        language="zh-CN",
        focus_prompt=f"请严格仅使用《Ch{i+1}_*.md》中的 Slide 编号，每页一张，不得合并，简体中文，专业严谨。",
        source_ids=[sid],
        confirm=True
    )
    artifact_ids.append(result["artifact_id"])
```

### Step 3：等待并下载为 PDF

> ⚠️ **必须下载为 PDF，不能用 PPTX 合并**。
> PPTX 文件内嵌的图片/主题关系无法通过 python-pptx 复制，合并后后续页面全为空白。

```bash
for id in <artifact_id_1> <artifact_id_2> ...; do
  nlm download slide-deck <nb_id> --id "$id" --format pdf --output "chapters/Ch_${id:0:8}.pdf" --no-progress
done
```

### Step 4：用 pypdf 合并 PDF

```python
from pypdf import PdfWriter

files = ["chapters/Ch1.pdf", "chapters/Ch2.pdf", ...]  # 按顺序排列
writer = PdfWriter()
for f in files:
    writer.append(f)
with open("output_merged.pdf", "wb") as fp:
    writer.write(fp)
print(f"合并完成：{len(writer.pages)} 页")
```

```bash
pip3 install pypdf -q
```

---

## Phase C：局部幻灯片修订

NLM 的 `studio_revise` 功能仅支持修改已有幻灯片的内容，**不支持新增或删除页面**。

```python
studio_revise(
    notebook_id=<nb_id>,
    artifact_id=<existing_artifact_id>,
    slide_instructions=[
        {"slide": 3, "instruction": "将第三页的案例背景部分替换为：...具体内容..."},
        {"slide": 7, "instruction": "增加一个 Harness 四要素对比表格"},
    ],
    confirm=True
)
```

> ⚠️ `studio_revise` 会创建一个**新 artifact**，原 artifact 不变。修订完成后需重新下载新版本。

**局部修订适用场景：**
- 修改某页的措辞或数据
- 在某页增加图表描述
- 调整某页的标题或层次结构

**不适用场景（需重新生成该章节）：**
- 新增幻灯片页面
- 删除幻灯片页面
- 调整多页的整体逻辑顺序

---

## 校验规则（内容质量控制）

在编写需求文档时，必须遵守以下规则：

### 1. 尊重原文原则
- 所有核心论点、案例数据、技术细节必须来自用户提供的原始材料（报告、笔记、讲稿等）
- 禁止 AI 自行"扩充"未经原文证实的内容

### 2. 准确性验证
在提炼关键技术论点时，须验证以下内容的准确性：
- **技术名词**：是否与原文定义一致（如 Harness 四要素的精确名称）
- **因果关系**：是否忠实反映原文逻辑（不能简化、反转或臆测因果）
- **引用来源**：说"某项目"时，是否确认来自哪个具体案例

### 3. 澄清机制
如发现原文存在以下情况，**必须在写需求文档之前与用户确认**：
- 模糊表述（"有效提升了效率"→ 效率具体是什么？提升了多少？）
- 可能夸大的表述（删除或换为保守措辞）
- 与技术常识不符的说法（需核实）

### 4. 语言风格规范
| 禁止 | 替换为 |
|------|--------|
| "效率大幅提升" | "扩展了单人可并发承载的技术栈宽度" |
| "彻底解决了问题" | "显著降低了...的工程成本" |
| "AI 时代已经来临" | "AI 能力的评价维度正在从...迁移至..." |
| "超级 AI 助手" | "具备持久记忆与工具调用能力的 Agent 运行时" |
| 感叹号、情绪词 | 去掉，改为陈述事实 |

---

## 风格模板

### 技术汇报型（默认）
- 字体风格：正式、无衬线
- 每页：标题 + 结构化要点（表格/对比列表优先）
- 信息密度：高（每页 4-8 个信息点）
- NLM 参数：`slide_format="detailed_deck"`

### 会议汇报型（精简）
- 每页：1-2 个核心论点 + 支撑数据
- NLM 参数：`slide_format="presenter_slides"`，`slide_length="short"`

---

## 常见坑与解决方案

| 问题 | 原因 | 解决方案 |
|------|------|---------|
| 只生成 15 页（要求 N 页） | NLM 引擎存在硬性页数上限 | 拆分为多章节，每章 ≤ 10 页（Phase B） |
| 后续页面全为空白 | PPTX 合并时图片/主题关系丢失 | 改用 PDF 下载 + pypdf 合并 |
| 内容被大幅压缩/稀释 | 需求文档内容过于简略 | 在需求文档中直接写明每页的完整内容，不要只写标题 |
| NLM 混合多个知识源自行发挥 | `source_ids` 未隔离 | `source_ids` 仅指定当前章节的需求文档 ID |
| 生成内容与原文不符 | 原文解读有误 | 先与用户确认原文核心论点，再写需求文档 |
| `studio_revise` 后页面变少 | NLM 在修订时二次压缩 | 修订指令越精确越好；整章重大改动应重新生成 |

---

## 典型完整工作流示例

```
用户：帮我把这份 AI Engineering 报告做成 35 页 PPT

Step 1: 读取原始来源（报告 .md）→ source_add
Step 2: 确认总大纲 → 与用户对齐章节划分
Step 3: 编写 5 个章节需求文档（Ch1-Ch5，每章 7-8 页）
Step 4: 并行上传 5 个需求文档 → 并行触发 5 个 studio_create
Step 5: 等待生成完成（10-15 分钟）
Step 6: 并行下载 5 个 PDF → pypdf 合并为单一 PDF
Step 7: 打开确认，如有局部问题 → studio_revise 定点修訂
```

---

## 工具参数速查

```python
# 生成幻灯片
studio_create(
    artifact_type="slide_deck",
    notebook_id=str,          # 必填
    slide_format="detailed_deck",  # detailed_deck | presenter_slides
    language="zh-CN",
    focus_prompt=str,         # 关键！注明 Slide 编号范围和要求
    source_ids=[str],         # 仅指定当前章节的需求文档
    confirm=True              # 必填
)

# 修订幻灯片（局部）
studio_revise(
    notebook_id=str,
    artifact_id=str,
    slide_instructions=[{"slide": int, "instruction": str}],
    confirm=True
)

# 下载 PDF（推荐格式）
nlm download slide-deck <nb_id> --id <artifact_id> --format pdf -o <out.pdf> --no-progress

# pypdf 合并
from pypdf import PdfWriter
w = PdfWriter()
for f in files: w.append(f)
with open("merged.pdf", "wb") as fp: w.write(fp)
```
