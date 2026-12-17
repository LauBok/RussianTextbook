# 俄语教程 编写规范

一套四册、仿《新概念英语》结构的俄语自学教材，供中文母语者从零学到 C1。读者是自学者，没有老师批改，所以答案、解析和范文都要完整。

四册大纲在 `docs/` 下，是选题、语法顺序和课文内容的依据。编写任何一课之前，先读该册大纲和前面各课，确认本课只用已学的词和语法。

## 目录

| 路径 | 内容 |
|---|---|
| `docs/第N册大纲.md` | 四册课程大纲 |
| `lessons/` | 每课一个 Markdown 源文件；第一册 `L01.md`，第二册起 `B2-L01.md` 等 |
| `exercises/` | 每课练习的结构化数据（YAML），格式见 `exercises/FORMAT.md` |
| `img/<课号>/` | 本课示意图（SVG） |
| `template.html`、`style.css`、`zh-punct.lua` | 印刷版模板、样式、汉语标点过滤器 |
| `build.sh` | 生成 PDF：`./build.sh L01` |
| `tools/exercises.py` | 由 YAML 生成 PDF 练习节、答案附录和交互页数据 |
| `tools/web.py`、`web/template.html` | 生成交互课页：`python3 tools/web.py L01`；发布为 artifact 时声明 capabilities `sample`（AI 批改）、`db` 和 `user`（答题记录）。已发布的地址（读者的答题记录存在各自的 artifact 里，更新时一律传 `url` 原地发布，不要新建）：第一册 https://claude.ai/artifact/HAM17DEyhspuKkKarPJk7W （首页 web/index.html），第二册 https://claude.ai/artifact/YHU3wuXLEqpFvUwguyoMhp （首页 web/B2-index.html），第三册 https://claude.ai/artifact/889DZx1UMGbNsHaJkvtJtL （首页 web/B3-index.html），第四册 https://claude.ai/artifact/N4Ry9sAFpZ9G7845h3DSmo （首页 web/B4-index.html）；课页作为附属文件一起发布 |
| `workbook/`、`tools/workbook.py`、`tools/workbook_web.py` | 练习册：每课一个 `workbook/<课号>.yaml`（第二册起 `B2-`、`B3-` 前缀），大纲见 `docs/第N册练习册大纲.md`；`python3 tools/workbook.py [--book N]` 生成 PDF；网页版（离线可用、在线作答自动判分）`python3 tools/workbook_web.py [--book N]` 生成单文件版 `dist/第N册练习册.html`（第一至三册；目录和各节都在一个文件里，`#L13` 切换，字体子集、样式、脚本全部内嵌，0 个外部请求，双击即可离线打开，手机可用）和调试用的多页版 `web/workbook/`；多页版的共用文件在 `web/shared/`：字体子集 `fonts/`（俄文 PT Serif / PT Sans，汉字 Noto CJK SC，同一行里每种文字只用一种字体）、`base.css`、判分 `grade.js`（忽略重音、ё/е、大小写、标点）、俄文输入 `ru-input.js`（音译、ЙЦУКЕН、屏幕键盘；音译表一一对应，`RuInput.translitCheck()` 自检）；需要 fonttools、brotli 和系统字体 fonts-paratype、fonts-noto-cjk |
| `grammar/`、`tools/grammar_book.py` | 配套《俄语语法》：每章一个源文件，`python3 tools/grammar_book.py` 生成 `dist/俄语语法.pdf`；大纲、编写规范、术语表见 `docs/语法书大纲.md`、`docs/语法书编写规范.md`、`docs/语法书术语.md`；检查用 `python3 tools/check.py grammar/` 和 `python3 tools/stress.py grammar` |
| `exams/`、`tools/exam.py` | 《第一册试卷》：10 套高考式累积试卷，每单元后一套、考从第 1 课起的全部内容；`python3 tools/exam.py` 生成 `dist/第一册试卷.pdf`，格式见 `exercises/FORMAT.md` 末节 |
| `exams/M*.yaml`、`F*.yaml`、`tools/midfinal.py`、`tools/exam_web.py` | 《第一册期中期末测试》：期中 10 套（M01–M10，考第 1–50 课）、期末 10 套（F01–F10，考第 1–100 课，后半册约占六成），全部是仿托福、GRE 的客观题；设计见 `docs/第一册期中期末测试设计.md`，题干用语见 `docs/试卷题目用语.md`，格式见 `exercises/FORMAT.md` 末节；超出范围的词在 `glossary` 里给汉语意思（网页上加虚线，点开看意思）；`python3 tools/exam.py --midfinal` 生成 `dist/第一册期中期末测试.pdf`，`exam.py --check` 查照搬（连续 8 个词相同）和答案分布，`--balance M03` 重排选项；网页版 `python3 tools/exam_web.py` 生成单文件 `dist/第一册期中期末测试.html`（目录和 20 套在一个文件里，`#M01` 切换，全部内嵌、离线可用）和调试用的 `web/exams/` |
| `tools/check.py` | 编写规范检查（词表累积、重音、ё、{.ru} 标记、练习格式）：`python3 tools/check.py L01` |
| `tools/stress.py` | 重音位置核对：全书标了重音的词形与离线词典（OpenRussian 词形表 + 扎利兹尼亚克语法词典，`tools/data/stress.tsv.gz`）比对，结果写进 `docs/重音核对.md`，只报告不自动改 |
| `tools/tts.py`、`tts/` | 课文朗读音频：`python tools/tts.py L89`、`--book 1`，输出 `audio/<课号>.mp3`；开源 Qwen3-TTS，音色由 `tts/voices.json` 的提示词生成，参考音频在 `tts/ref/`，安装和用法见 `tts/README.md` |

依赖：pandoc、WeasyPrint、PyYAML、pymorphy3（检查脚本用）、pypinyin（语法书术语索引排序）；字体 PT Serif、PT Sans、Noto Serif CJK SC、Noto Sans CJK SC、Fandol 楷体 FandolKai-Regular.otf（参考译文对话；在 TeX Live 的 fonts/opentype/public/fandol/ 下，Ubuntu 可 `apt-get download texlive-lang-chinese` 后解出这一个文件装入字体目录）。

## 每课结构

第一册新授课依次为：课前问题、课文、生词和短语、课文注释、俄罗斯知识、语法、语音·语调、练习、参考译文。第二册去掉语音·语调；第三册去掉俄罗斯知识；第四册为课前问题、选文（第四单元为编写组撰写的“课文”）、作者与作品简介（第四单元为“文本说明”）、生词和短语、课文注释、文体与修辞、练习、参考译文。语音入门课 P1–P8、复习课和诗歌课的结构见大纲。

## 俄语书写

- 第一、二册课文、例句、生词全部标重音（组合重音符 U+0301）。多音节词都标，单音节词不标。第三册起课文不标，只在生词表标；第四册诗歌全文标，用于格律分析。
- ё 一律写出，不用 е 代替。
- 所有俄语都放在 `[…]{.ru}` 里，否则字体会混用。对话用 `::: {.dialogue lang="ru"}`，说话人写成 `[А́нна]{.sp}`。
- 中文引号直接写全角“”，不用半角 "。
- 语音课里不成词的音节练习写成 `[ма мо ка]{.ru .syl}`，检查脚本不把它们当作生词。
- 手写体字样写成 `[А а]{.ru .hand}`，不标重音（手写体字体里没有重音符号，加了会混进别的字体）；书写格写成 `[]{.write}`，放在 `::: handwriting` 里。
- 单元复习课的词汇总表写 `<!-- UNIT_VOCAB L01-L09 -->`，构建时自动由各课生词表生成。
- 第一、二册每课课文配一张插图 `img/<课号>/scene.svg`（第三册起不用），画课文里的一个场景，可以多画细节（环境、道具、人物动作）。构建时自动放置：印刷版在课文右上角，各课同一尺寸；网页版在课文前占整行。画法与练习插图相同：横幅 viewBox `0 0 240 160`，单色 `#2b2b2b` 线条，主线宽 3、细节线宽 1.5–2，不填色，图里不放文字。
- 彩色插图 `img/<课号>/<名称>GPT.jpg`（AI 生成）或 `<名称>PD.jpg`（公有领域原作）构建时自动放置：第一、二册在“俄罗斯知识”第一个小标题下，第三册在课文第一段右侧，第四册在“作者与作品简介”右侧；印刷版右侧半栏、文字绕排，网页版占整行。

## 生词表

- 词性用英语缩写：interj.、pron.、part.、conj.、adv.、adj.、prep.；名词只标性 m / f / n，不变格加 indecl.；动词标 impf. / pf.
- 名词只给不规则复数和重音移动的复数；词干有变化的给第二格单数，例如 [пода́рок]{.ru} 标 gen. [пода́рка]{.ru}。
- 形容词写成 [но́вый, -ая, -ое, -ые]{.ru}；动词给变位类型和第一、二人称，如 (чита́ю, чита́ешь)。
- 不按读音规则读的词用西里尔字母转写注音，放在 `[[што]]{.tr}`；IPA 只在语音入门讲字母时使用。注音只用于第一、二册，第三册起读者已掌握读音规则，不再注音。
- 写法统一：过去时写成 `past [со́здал, создала́]{.ru}`，和变位之间用“; ”分隔，如 `pf. I ([создам, созда́шь]{.ru}; past [со́здал, создала́]{.ru})`；第六格 -у 写成 `第六格 [в ряду́]{.ru}`（prep. 只表示前置词）；不规则变位写 `irreg.`；动词支配写在词类栏变位之后，用俄语疑问词：`[кому́-что]{.ru}`、`[за чем]{.ru}`，不写进释义栏。
- 同形异义词（[за́мок / замо́к]{.ru}、[боле́ть]{.ru} 生病 / 疼）按重音、词性和变位类型区分，各自作为新词列出。旧词在后面的课里学新义项时，释义写成“新义：……”，如 `| [мир]{.ru} | m | 新义：和平 |`，不算重复。
- 每课新词：第一册约 13、第二册约 16、第三册约 50、第四册约 57。

## 编写约束

- 课文和例句只用已学语法；本课新语法在课文中至少出现 3 次；前一课的新语法在后两课课文中各至少出现一次。
- 课文中的新词必须全部列入本课词表。
- 语法讲解不限长度，难点可以多讲。
- 练习题型和题量按本课内容选择，不固定；练习只写在 `exercises/<课号>.yaml` 里，课文 Markdown 在练习位置写 `<!-- EXERCISES -->`。
- 每课的俄罗斯知识从课文细节引出，150–300 字，主题见大纲。
- 历史、社会题材只陈述事实和各方通行的说法，不做评价。
- 第四册原著只选 1951 年以前去世的作者；现代语体课文由编写组撰写，不直接选用报刊文章。
- 成品（课文、PDF、网页）里不写任何面向编者或读者的说明性旁白。
- 汉字不用斜体。

## 练习答案

答案附在每册末尾，由 YAML 自动生成。封闭题给答案和解析（为什么用这个形式、容易错在哪里）；翻译题列出全部可接受译文；开放题（缩写、作文、情景对话）给参考范文、评分要点和写作要点。判定答案时程序会忽略重音、ё/е、大小写、标点，`accept` 里不必为这些差别重复列出。

## 人物与故事线（第一、二册）

王磊（Ван Лэй，中国留学生，男）在莫斯科留学一年，住在彼得罗夫家：Ива́н Серге́евич（父，工程师）、Мари́я Никола́евна（母，医生）、А́нна（女儿，王磊的同学）、Ми́ша（小儿子，中学生）；俄语老师 О́льга Ви́кторовна；班上的外国同学 Ю́ми（由美，日本，女）、Пьер（皮埃尔，法国，男）；第二册新增同学 Ди́ма。第一册写九月到一月（第一学期，以寒假回国收尾），第二册写二月到七月。课文开头的 `speakers` 标注每个说话人的性别（f / m）。
