# 练习数据格式

每课一个 `exercises/<课号>.yaml`。课文 Markdown 里在练习的位置写 `<!-- EXERCISES -->`，构建时由 `tools/exercises.py` 生成三样东西：PDF 练习节、书末答案（含解析）、交互页数据。练习只在 YAML 里写一次。

## 公共字段

| 字段 | 说明 |
|---|---|
| `id` | 本课内唯一，如 `e1` |
| `type` | 题型，见下 |
| `task` | 题目要求（中文） |
| `why` | 解析：为什么用这个形式、容易错在哪里 |
| `items` | 小题列表 |

第一、二册的俄语标重音，第三册起按 CLAUDE.md（练习里的俄语不标，生词表标）。判定答案时忽略重音符号、ё/е 差别、大小写、标点和破折号，所以 `accept` 里不需要为这些差别重复列出。

## 题型

**`picture_qa` 看图问答**　`items[].image`（`img/<课号>/` 下的 SVG）、`qword`（Кто / Что）、`answer`（可接受答句列表）；`example` 为作例题的小题序号。

**`choice` 选择或填空**　`items[].stem`（空位写 `___`）、`options`、`answer`。

**`fill` 填写词形**　`items[].stem`（空位写 `___`）、`hint`（括号里给的原形）、`accept`（可接受答案列表）。

**`rewrite` 改写**　`example: {cue, answer}`；`items[].cue`、`accept`。

**`translate` 翻译**　`items[].zh`、`accept`（完全正确的参考译文，全部列出）、`rubric`（判卷要点：本题必须用对的语法和词）。答案与 `accept` 之一一致时直接判对，否则交给 Claude 按 `rubric` 批改。

**`open` 开放题**（缩写、作文、情景对话）　`items[].prompt`、`length`（字数范围）、`model`（参考范文）、`rubric`（必须包含的信息、本课要用的语法）、`notes`（范文的结构和写作要点，进答案附录）。一律交给 Claude 批改。

## 测试页的分值

期中、期末和入册复习测试的每道大题可加 `points`（每小题分值），构建时自动在题目要求后写出“（每小题 2 分，共 20 分）”；只有一个小题的大题写成“（共 15 分）”。

## 答题空间

开放题按 `length` 上限留横线（手写俄语约每行 8 词，至少 6 行）；翻译题题目超过 25 字留两行，否则一行（普通课的翻译题留 1 行）。需要别的行数时，在小题里写 `lines: N`（如俄译汉按汉字算，可直接指定）。

## 试卷册（exams/K*.yaml）

试卷考的是用学过的词和语法处理新材料，不是复述课文：全卷不用教材人物和课文情节，不照搬课文、教材练习、练习册里的句子；阅读、完形、语法填空都是新文章；完形填空要读懂全文才能做好，单项选择是词汇、语法、搭配、交际用语的混合。

《第一册试卷》每套一个文件，`lesson` 写卷号（`K03`），卷级字段另有 `range`（考试范围，如 `L01-L29`）、`total`（满分）、`minutes`（时限）。题型同上：

- 单项选择、完形填空、阅读理解用 `choice`；完形填空和阅读的文章写在 `passage`，参考译文写在 `passage_zh`。阅读的几篇各占一个题组，`task` 写成“阅读理解（一）：……”“阅读理解（二）：……”，排版时合为一道大题。
- 人名、地名可以随意取，卷首写 `names: [Серёжа, Ната́ша, Новосиби́рск]`（含会用到的变格形式所在的原形即可），`check.py` 不把它们当生词。
- 阅读和完形的文章里偶尔可以用没学过的词，在题组里加 `glossary: [{ru: тролле́йбус, pos: m, zh: 无轨电车}]`，排在文章下面作注（`pos` 必要时才写）；`check.py` 把注过的词算作已学。不要用注释代替该考的词。
- 猜词题要考的生词、故意写错的干扰形式（*[спаю́]{.ru}）、参考答案里的其他说法，在题组里写 `known: [жа́рко]`：不印出来，`check.py` 当作已学。
- 语法填空用 `fill` 加 `passage`：空和括号里的提示词都写在文章里（`(1) []{.blank} (жить)`），小题只写 `accept`。
- 汉译俄用 `translate`，补全对话、便条、续写用 `open`。

写完按 `docs/试卷审题标准.md` 逐题、逐套审一遍（这是判断卷子好坏的依据）；程序检查只作参考：运行 `python3 tools/check.py exams/K03.yaml`（只许用 range 末课及以前学过的词）、`python3 tools/exam.py --balance K03`（正确答案均匀分到 A B C D）、`python3 tools/exam.py --check`（查重复题干），排版 `python3 tools/exam.py` → `dist/第一册试卷.pdf`。

## 期中期末测试（exams/M*.yaml、F*.yaml）

《第一册期中期末测试》每套一个文件：期中 `M01`–`M10`（考第 1–50 课），期末 `F01`–`F10`（考第 1–100 课）。全部客观题（仿托福、GRE），网页版自动判分；结构、题量、难度递进、命题原则见 `docs/第一册期中期末测试设计.md`，题干问法见 `docs/试卷题目用语.md`，样卷 `exams/M01.yaml`。

卷级字段：`id`（卷号 `M03`，与文件名相同）、`title`（“期中测试（三）”“期末测试（三）”）、`range`（`L01-L50` 或 `L01-L100`；检查脚本只许用到末课为止的词）、`minutes`（各部分之和）、`names`（题里用到的人名、地名，检查脚本不当作生词）。下面是 `sections`，顺序固定：

```yaml
sections:
  - key: short                 # 一、短文与日常材料
    title: 短文与日常材料
    minutes: 15
    parts:
      - type: forms            # 词形变化
        items:
          - id: M03-f1
            title: Как я провёл суббо́ту      # 可省
            text: |            # 整段是俄语，不包 [..]{.ru}；空写成 {应填的形式|原形}，两种都对时 {фо́рма / фо́рма2|原形}
              В суббо́ту я {встал|встать} в де́сять часо́в ...
            passage_zh: ...
            why: 第 1 空：……第 2 空：……
            lessons: [L17, L44]
      - type: daily            # 日常材料
        items:
          - id: M03-d1
            realia: |          # ::: {.realia kind="note"} 块（kind：note 便条、notice 告示、timetable 时刻表、menu 菜单、sms 短信、email 邮件、ad 广告），里面可写表格
              ::: {.realia kind="note"}
              ...
              :::
            realia_zh: |
              ...
            glossary: [{ru: тролле́йбус, zh: 无轨电车}]     # 可选
            questions:         # 2–3 道四选一，题干、选项用俄语
              - {stem: ..., options: [...], answer: 1, why: ..., lessons: [L28]}
  - key: reading               # 二、阅读
    title: 阅读
    minutes: 30
    passages:
      - id: M03-r1
        title: Но́вый сосе́д   # 可省
        genre: 记叙            # 记叙、说明、书信、邮件、对话、聊天、通知（只给编者看，页面上不显示）
        text: |                # 段落之间空行，构建时自动编段号；对话写成 ::: {.dialogue lang="ru"} 块，每个话轮一行 [А́нна]{.sp} ……，每个话轮算一段
          ...
        glossary: [...]        # 可选：超出考试范围的词给汉语意思；每篇期中最多 3 个、期末最多 5 个
        passage_zh: |
          ...
        lessons: [L24]         # 本篇各题的默认课号，题里可再写
        questions: [...]       # 见下
  - key: structure             # 三、词汇与语法
    title: 词汇与语法
    minutes: 35
    parts: [choice, cloze, completion, equivalence, errors, build 各一组，顺序如此]
```

每道题都写 `why`（为什么对、其他选项错在哪里、对应哪一课；阅读题指出依据句）和 `lessons`。`answer` 是 0 起的下标。解析里提到选项时写选项的内容，不写字母（`--balance` 会重排选项）。分值由题型决定，不写 `points`。俄语一律标重音、写出 ё；`why`、`passage_zh` 等汉语字段里的俄语放在 `[…]{.ru}` 里。

- **`forms` 词形变化**：空写成 `{应填的形式|原形}`，如 `{живёт|жить}` 印成“(1) ＿＿＿ (жить)”。每空 1 分，判分忽略重音、ё/е、大小写、标点。
- **`daily` 日常材料**：`realia` 写成 `::: {.realia kind="…"}` 块；`questions` 每题 `stem`、4 个 `options`、`answer`。
- **阅读的 `questions`**：每题写 `qtype`。
  - `fact`、`negative`、`inference`、`purpose`：`stem`、4 个 `options`、`answer`。
  - `vocab`、`reference`：另写 `highlight`（文中被考的词，要在该段原样出现）和 `paragraph`（第几段，1 起）；印刷版加阴影，网页做这道题时高亮。
  - `insert`：文中写四个位置 `[■A]` `[■B]` `[■C]` `[■D]`（各一个）；题里写 `sentence`（要插入的句子）、`answer`（字母）。不写 `stem`、`options`。
  - `select`（M04 起）：`paragraph`、`stem`（如 [Како́е предложе́ние говори́т, почему́ Ни́на опозда́ла?]{.ru}）、`answer`（该段第几句，0 起；句子按 . ? ! … 切分，说话人和插入标记不算）。
  - `summary`（M08 起）：`intro`（导语，俄语）、6 个 `options`、`answer` 是 3 个下标；2 分（选对 2 项得 1 分）。
  - `table`（M08 起）：`categories`（2–3 个类别，俄语）、`statements`（5–7 条，俄语）、`answer` 是每条的类别下标，`-1` 表示“都不是”；2 分（错 1 条得 1 分）。
  - M08 起每篇阅读必有一道 `summary` 或 `table`。
- **`choice` 单项选择**：`stem` 里的空位写 `___`，4 个 `options`。
- **`cloze` 完形填空**：可选 `title`；`text` 里的空位依次写 `{{1}}` `{{2}}`……；`blanks` 每空一组 4 个选项，`answer` 每空一个下标；`passage_zh`；`why` 逐空写“第 N 空：……”。
- **`completion` 文本填空**：`text` 里的空位依次写 `(i)` `(ii)` `(iii)`；`blanks` 每空一组选项（单空期中 4 个、期末 5 个；双空、三空每空 3 个），`answer` 每空一个下标；全部选对才得 1 分。
- **`equivalence` 句子等价**：`text` 里一个空位 `___`，6 个 `options`，`answer` 恰好是 2 个下标。
- **`errors` 语法改错**：`text` 里四处画线写成 `[[…]]`（按顺序为 A–D），恰好一处有错；`answer` 是 0–3，`fix` 写改正后的形式（进解析；检查脚本查词汇时把错的那处换成 `fix`）。
- **`build` 语序**：`context`（情境，俄语）、`tiles`（打乱后的词块，5–8 个）、`answer`（tiles 下标组成的正确顺序）、可选 `accept`（其他自然的顺序，每个是一个完整排列）、`zh`（整句意思）。

写完运行 `python3 tools/check.py exams/M03.yaml`（词汇、书写、字段完整性），`python3 tools/exam.py --balance M03`（重排选项使答案均匀），`python3 tools/exam.py --check`（照搬句子：与课文、教材练习、练习册、K 卷、其他各套连续 8 个词相同；各题型答案分布），排版 `python3 tools/exam.py --midfinal M03`（样稿放 `build/`）；网页 `python3 tools/exam_web.py`。
