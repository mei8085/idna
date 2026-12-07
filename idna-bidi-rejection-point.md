# idna-bidi-rejection-point —— 希伯来文/阿拉伯文 RTL 标签的 Bidi 校验顺序与报错落点审计

- 审计对象：本工作区的 `idna` 库 **3.21**（提交 `8413aac`，合并 PR #294 `release-3.21`，分支 `task/905`）
- 审计依据：**RFC 5893**《Right-to-Left Scripts for IDNA》（2010-08），并对照其引用的 RFC 5892（IDNA 码点与 CONTEXTJ/CONTEXTO 规则）、RFC 5891
- 实测环境：`/usr/bin/python3` Python 3.12.3，标准库 `unicodedata` = **Unicode 15.0.0**（库自带生成表标注 Unicode 18.0.0；但 Bidi 类别取自运行时 `unicodedata.bidirectional()`，不取自 `idnadata` 表）
- 验证方式：逐行走读 + 定向探针 + 独立 RFC 六条件判定器差分（语料 174,130 个标签）+ 端到端 `idna.encode`/`alabel` 实证。复现脚本与原始输出在 `bidi-audit/`（见第 8 节）

> 本文所有位置（position）均为 **1-based、按 Python 字符（码位）计数、以网络序（输入字符串顺序）为准**，与异常对象的 `err.position` 一致；这与屏幕上的视觉左右顺序无关。

---

## 1. 一页结论（给审核员）

1. **库对"本身含 R/AL/AN 字符的 RTL 标签"的 Bidi 判定与 RFC 5893 第 2 节六条规则逐条对应，报错码和位置语义在 174,130 个标签的差分中零偏差。** 审核员看到的两类典型落点各有明确含义：

   - **报错落在标签末尾（或末尾记号前的基字符）→ `bidi_rule_3`（RFC 条件 3）**：标签最后一个"非 NSM 基字符"的方向类别必须是 `R/AL/EN/AN`。若标签以一个或多个 NSM 组合记号（如希伯来元音点 U+05B0–U+05C7、阿拉伯音符 U+064B–U+0651）收尾，**位置指向 NSM 尾巴之前最后一个基字符，而不是字面最后那个记号**。例：`א-ִ`（U+05D0 R + U+002D `ES` + U+05B4 `NSM`）报 `bidi_rule_3 position=2 codepoint=U+002D`，要改的是位置 2 的连字符（把它换成合法方向基字符或去掉），不是删位置 3 的元音点。
   - **报错落在中间某个数字上 → `bidi_rule_4`（RFC 条件 4）**：标签中 `EN` 类数字与 `AN` 类数字不得共存；`position` 指向**扫描中遇到的、与第一个数字类别不同的那一组数字的首个字符**（即冲突触发点），不是第一个数字，也不一定是末字符。例：`א0١ב` 报 `bidi_rule_4 position=3 codepoint=U+0661`——位置 3 的阿拉伯-印度数字 `١` 夹在两个希伯来字母中间。

2. **数字混排实际上有两层拦截，位置指向不同字符，工单必须按 `err.code` 区分：**
   - 若混用的是 **U+0660–U+0669（阿拉伯-印度数字，Bidi=`AN`）与 U+06F0–U+06F9（扩展阿拉伯-印度数字，Bidi=`EN`）**，完整校验路径会在更早的码点上下文检查（RFC 5892 附录 A.8/A.9）以 **`contexto`** 拒绝，位置指向**扫描时先遇到的那一组阿拉伯数字**（通常是位置 2）；`check_bidi` 本身则会在之后以 `bidi_rule_4` 指向后出现的冲突数字（位置 3）。例：`א١۱` 经 `idna.alabel` 报 `contexto@2 U+0661`，直接调 `check_bidi` 报 `bidi_rule_4@3 U+06F1`。
   - **ASCII 数字 U+0030–U+0039（`EN`）与 U+0660–U+0669（`AN`）混用没有 CONTEXTO 规则**，只能由 `bidi_rule_4` 拦截。

3. **库的放行结论与 RFC 5893 不一致的类别确实存在，根因是适用范围接缝，而非 RTL 判定逻辑写错：** `check_label()` 以默认参数调用 `check_bidi(label)`（`check_ltr=False`），而 `check_bidi` 的前置扫描只在标签含 `R/AL/AN` 时才执行六条件；`check_label` 还有一个整标签 LDH 短路。于是在**含希伯来/阿拉伯标签的域名**中，下列标签被库成功放行、但按 RFC 5893 六条件应被拒（详见第 6 节，均有实测 A-label 证据）：
   - **A 类：以 `EN` 数字开头**（违反条件 1）：ASCII 数字开头的 LDH 标签（`א.123.example` 整体放行 → `xn--4db.123.example`）、以 U+06F0–U+06F9 开头的标签（`۱` → `xn--emb`；`۱.مثال` → `xn--emb.xn--mgbh0fb`）、数字开头但夹带希伯来/阿拉伯记号的标签（`א.0ִ.com` → `xn--4db.xn--0-fgc.com`）。
   - **B 类：纯 LTR/非 RTL 标签以非法方向基收尾**（违反条件 6，或条件 1 的 ON 变体）：`あ・`（末字符 U+30FB 为 `ON`，CONTEXTO 允许）→ `xn--l8j4u`，域名 `ا.あ・.com` 放行；`a-ִ`（L + `ES` 连字符 + 希伯来 NSM 尾）→ `xn--a--ijd`，域名 `א.a-ִ.com` 放行。库自己的 `check_bidi(..., check_ltr=True)` 对这些样例分别报 `bidi_rule_6@2` / `bidi_rule_1@1`——规则代码就在库内，只是主路径没有启用。
   - **C 类：跨标签数字顺序**（RFC 5893 §5/§7.1 的警告项，规范未强制、库完全没有跨标签检查）：RTL 标签在前、`EN` 开头标签在后时数字会发生显示移位；`א.123.example`、`مثال.999.com` 均无警告放行。

4. **给审核系统的直接建议**：不要解析异常文案（`bidi_rule_3`/`bidi_rule_4` 的消息里不含位置数字），改用 `err.code` + `err.position` + `err.codepoint`；对域名级审核，在现有 `idna.encode` 之外对每个标签补跑 `idna.check_bidi(label, check_ltr=True)`，并增加 RFC §5 的跨标签顺序检查（第 7 节给出可直接落地的定位对照表）。

---

## 2. 入口与校验顺序：RTL 标签从进入到被拒的全过程

### 2.1 审核系统可能经过的入口

| 入口 | 调用链 | 说明 |
|---|---|---|
| `idna.encode(domain)`（最可能的资产审核入口） | `encode()` (`idna/core.py:734`) → 按标签分隔符切分 (`core.py:783`) → 每个标签 `alabel()` (`core.py:789-794`) | API 默认 **不做 UTS #46 映射**（`uts46=False`），走 IDNA2008 校验 |
| `idna.alabel(label)` / `idna.check_label(label)` | `alabel()` (`core.py:526`)：纯 ASCII 走 `ulabel()` 快路 (`core.py:541-549`)；非 ASCII 调 `check_label()` (`core.py:551`) → Punycode → 63 字节检查 | 单标签审核最常用；`check_label` 是全部规则的编排点 |
| `idna.check_bidi(label)`（公开 API，已从 `idna` 包导出，见 `idna/__init__.py:7`） | `check_bidi()` (`core.py:170`) | 只做 RFC 5893 六条件，**不做** NFC/连字符/码点表检查；审核系统若直接调它，报错就是 bidi 层本身 |
| `python -m idna` CLI | `idna/cli.py:91` → `encode(domain, uts46=uts46)` | CLI **默认 `uts46=True`**（`cli.py:111`，加 `--strict` 才关闭）；UTS#46 映射在 `check_label` 之前，本报告的希伯来/阿拉伯样例在两条路径下结论一致（已实测） |
| `name.encode("idna2008")` / 增量 codec | `idna/codec.py:102` 调 `alabel`（解码侧 `codec.py:188` 调 `ulabel`） | 与 `encode()` 同一条校验链，属性测试已断言两者结果一致 |

`encode()` 默认的标签分隔符除 U+002E 外还包括 U+3002（。）、U+FF0E（．）、U+FF61（｡）（`_unicode_dots_re`，`core.py:17`）；`strict=True` 时只认 U+002E。每个标签独立校验、独立抛错，异常的 `text` 是**当前标签**而非整个域名——这是第 6 节跨标签缺口的结构性来源。

### 2.2 `check_label()` 的七道关卡（严格按代码顺序）

`check_label()` 位于 `idna/core.py:442-523`，顺序如下：

| # | 关卡 | 代码位置 | 失败 `code` | 是否带 `position` 属性 |
|---|---|---|---|---|
| 0 | 输入长度 ≤1024；`bytes` 按 UTF-8 解码；空标签拒绝 | `core.py:460-468` | `input_too_long` / `invalid_utf8` / `empty_label` | 部分无 |
| 1 | **LDH 整标签快路**：命中 `_ldh_label_re`（整串为小写 ASCII 字母/数字/连字符，且第 3–4 位不是 `--`，`core.py:19`）即 `return` | `core.py:469-470` | —（直接放行，**后续全部跳过，包括 bidi**） | — |
| 2 | 长度上限（按 253/254 域名长度做防御性检查） | `core.py:475-476` | `label_too_long` | 无 |
| 3 | NFC 规范化检查（`check_nfc`，`core.py:327-336`） | `core.py:478` | `not_nfc` | **无**（消息也不带位置） |
| 4 | 连字符限制：第 3/4 位为 `--`；首尾为 `-`（`check_hyphen_ok`，`core.py:309-324`） | `core.py:479` | `hyphen_3_4` / `hyphen_start_end` | **无**（抛错时未传 `text/position`） |
| 5 | 首字符不得为 Unicode 组合记号（General Category 以 `M` 开头）（`check_initial_combiner`，`core.py:288-306`） | `core.py:480` | `leading_combiner` | 有，`position=1` |
| 6 | 逐码点分类循环（`core.py:482-521`）：`PVALID` 放行；`CONTEXTJ` 走 `valid_contextj`；`CONTEXTO` 走 `valid_contexto`；其余 `InvalidCodepoint` | `core.py:482-521` | `contextj` / `contexto` / `disallowed_codepoint` / `unknown_codepoint` | 有，均为 1-based |
| 7 | **RFC 5893 Bidi 六条件**（`check_bidi(label)`，默认 `check_ltr=False`） | `core.py:523` | `bidi_rule_1..6` / `bidi_unknown_direction` | 有（规则 3/4 的位置只在属性里，消息不含序号，见 5.4） |

因此一条 RTL 标签"从进入到被拒"的实际时序是：

```
encode(域名)
  └─ 按 '.' 切标签（每个标签独立）
     └─ alabel(标签)
        └─ check_label(标签)
           ├─ LDH 命中？ ── 是 → 直接放行（ASCII 标签不走 bidi）
           ├─ NFC / 连字符 / 首组合符  ← 任一失败在此终止（审核员先看到这些码）
           ├─ 逐码点 PVALID/CONTEXTJ/CONTEXTO  ← 数字两套区间互混在此以 contexto 终止
           └─ check_bidi(标签)
              ├─ 预扫描：是否存在 R/AL/AN？ 否 且 check_ltr=False → return True（放行）
              ├─ 条件1：首字符方向分类（R/AL→RTL 分支；L→LTR 分支；其他→bidi_rule_1@1）
              └─ 单遍扫描：
                   RTL 分支：条件2 允许类别 → 条件3 收尾基追踪 → 条件4 数字类别互斥
                   LTR 分支：条件5 允许类别 → 条件6 收尾基追踪
                 扫描结束：收尾基不合法 → bidi_rule_3/6，位置=最后一个非 NSM 字符
```

**关键推论**：Bidi 是最后一道关卡。审核员在完整 `encode`/`alabel` 路径上看到的"末尾字符"错误，可能来自关卡 4/5/6（连字符、首组合符、码点表/CONTEXTO），也可能来自关卡 7 的 `bidi_rule_3`；同样的字符串直接调 `check_bidi` 与走完整路径，落点可能不同（第 5 节的数字双层拦截是最典型例子）。排查工单时必须先看 `err.code` 确定是哪一关。

### 2.3 为什么同样含 RTL 文字，报错落点却不一样

- 若标签在到达 bidi 前就被码点表/上下文规则拦下，位置由关卡 6 的扫描下标决定（指向第一个违规码点或触发上下文规则的数字）。
- 若进入 `check_bidi`，报错位置取决于**六条件中哪一条先被触发**，而代码是单遍按网络序扫描：
  - 首字符不合格 → 永远在 `position=1`（条件 1 最先裁决）；
  - 扫描途中遇到不在允许集合的方向 → 位置是**该越界字符**（条件 2/5，立即抛错）；
  - 数字类别冲突 → 位置是**第二个数字系统的首个字符**（条件 4，扫描途中立即抛错），它可以在标签中部；
  - 收尾类别问题不在扫描途中抛错，而是用 `ending_idx` 记录"最后一个非 NSM 基字符"，扫描结束后才抛（条件 3/6），所以位置可以是末字符，也可以是末尾 NSM 串之前的基字符。

---

## 3. RFC 5893 六条件与库实现的逐条对应

### 3.1 规范的适用范围（审计定性的前提）

RFC 5893 §1.4 定义：

- **RTL label**：包含至少一个 Bidi 类别为 `R`、`AL` 或 `AN` 的字符的标签；
- **LTR label**：任何不是 RTL label 的标签；
- **Bidi domain name**：包含至少一个 RTL 标签的域名。

§2 开头："The following rule, consisting of six conditions, **applies to labels in Bidi domain names**." 六条条件全文要点（`/tmp/rfc5893.txt` 第 287–318 行；以 rfc-editor.org 原文为准）：

1. 首字符必须是 `L`、`R` 或 `AL`；首字符为 `R/AL` 则该标签按 RTL 处理，为 `L` 则按 LTR 处理。
2. RTL 标签中只允许 `R, AL, AN, EN, ES, CS, ET, ON, BN, NSM`。
3. RTL 标签的结尾必须是 `R, AL, EN, AN` 之一，**后接零个或多个 `NSM`**。
4. RTL 标签中若出现 `EN`，就不得出现 `AN`，反之亦然。
5. LTR 标签中只允许 `L, EN, ES, CS, ET, ON, BN, NSM`。
6. LTR 标签的结尾必须是 `L` 或 `EN`，**后接零个或多个 `NSM`**。

§2 随后的保证条款特别说明：满足规则的域名中"even LTR labels and pure ASCII labels have to be tested"；并给出一条跨标签保证：仅由 LDH 标签和满足规则的标签组成的域名，**只要以 ASCII 数字开头的标签不出现在 RTL 标签之后**，即可满足 §3 的 Character Grouping 要求。§5/§7.1 又把"RTL 标签后接 EN 开头标签"的显示错位列为**警告**，并明确规范**不禁止**纯 ASCII 前导数字标签（保护既有部署），建议注册局/区域管理者自行检查该组合。

### 3.2 代码对应表

| RFC 条件 | 库常量/逻辑 | 代码位置 | 异常 `code` | `position` 指向 |
|---|---|---|---|---|
| （RTL 触发定义）含 `R/AL/AN` 才视为 RTL 标签 | `_bidi_rtl_categories = {R,AL,AN}`；预扫描置 `bidi_label`；无 RTL 且 `check_ltr=False` 时 `return True` | `core.py:21,189-204` | — | — |
| 条件 1：首字符 `L/R/AL` 并定分支 | `direction in _bidi_rtl_first`（`{R,AL}`）→ `rtl=True`；`== "L"` → `rtl=False`；其他抛错 | `core.py:20,206-219` | `bidi_rule_1` | 固定 `1`，即首字符（`codepoint=ord(label[0])`） |
| 条件 2：RTL 允许类别集合 | `_bidi_rtl_allowed` 与 RFC 集合**完全一致**（10 类） | `core.py:22,228-236` | `bidi_rule_2` | 第一个方向不在允许集合内的字符下标 |
| 条件 3：RTL 末尾基类别 + NSM 尾 | `_bidi_rtl_valid_ending={R,AL,EN,AN}`；`ending_idx` 跟踪最后非 NSM 基；结束裁决 | `core.py:23,237-243,274-283` | `bidi_rule_3` | `ending_idx` = 最后一个非 NSM 字符的下标；`codepoint=label[ending_idx-1]` |
| 条件 4：`EN`/`AN` 互斥 | `_bidi_rtl_numeric={AN,EN}`；`number_type` 记首个数字类别，遇异类即抛 | `core.py:24,245-255` | `bidi_rule_4` | 当前异类数字字符的下标 `idx` |
| 条件 5：LTR 允许类别集合 | `_bidi_ltr_allowed={L,EN,ES,CS,ET,ON,BN,NSM}`（与 RFC 一致） | `core.py:25,257-265` | `bidi_rule_5` | 第一个越界字符下标（经 `alabel` 路径的典型样例是 `aא` 的 `א@2`） |
| 条件 6：LTR 末尾基 + NSM 尾 | `_bidi_ltr_valid_ending={L,EN}`；同一 `ending_idx` 机制 | `core.py:26,266-272,274-283` | `bidi_rule_6` | 最后一个非 NSM 基字符下标 |
| 方向类别无法确定（新 Unicode 未分配等） | `unicodedata.bidirectional(cp)==""` | `core.py:192-200` | `bidi_unknown_direction` | 该字符下标 |

异常承载的机器可读属性定义在 `IDNAError`（`core.py:71-107`）：`code`（稳定标识符）、`text`（被校验标签）、`codepoint`（违规码位）、`position`（1-based，且保证 `ord(text[position-1]) == codepoint`，库自带测试 `tests/test_idna_errors.py:49` 断言）。

### 3.3 审核相关字符的实测方向类别（Python 3.12.3 / UCD 15.0.0）

| 字符 | 码位 | Unicode 类别 | Bidi 类别 | 审计含义 |
|---|---|---|---|---|
| א ב ת（希伯来字母） | U+05D0/05D1/05EA | Lo | `R` | RTL 主字母，合法首/尾 |
| ִ HIRIQ、ְ SHEVA、ָ QAMATS、֑ | U+05B4/05B0/05B8/0591 | Mn | `NSM` | 组合记号，可作合法 NSM 尾 |
| ־ MAQAF | U+05BE | Pd | **`R`** | Bidi 视为 R，但 IDNA 码点表 **DISALLOWED**（`א־` 在关卡 6 被拒 `disallowed_codepoint@2`） |
| ׀ PASEQ / ׃ SOF PASUQ / ׆ | U+05C0/05C3/05C6 | Po | **`R`** | Bidi 合法收尾，但码点表 DISALLOWED |
| ׳ GERESH / ״ GERSHAYIM | U+05F3/U+05F4 | Po | **`R`** | 属 CONTEXTO（要求前邻希伯来文，`core.py:420-423`）；`א׳`、`א״` 全链路放行（`xn--4db4e`、`xn--4db6e`） |
| ا ب ء（阿拉伯字母） | U+0627/0628/0621 | Lo | `AL` | RTL 主字母，合法首/尾 |
| ـ TATWEEL | U+0640 | Lm | `AL` | Bidi 合法，但本版码点表在完整路径拒绝（`disallowed_codepoint@2`） |
| ً ّ（音符） | U+064B/0651 | Mn | `NSM` | 合法 NSM 尾 |
| ، ؛ ؟（阿拉伯逗号/分号/问号） | U+060C/061B/061F | Po | CS / **AL / AL** | 后两者 Bidi 竟算 `AL`（bidi 层放行），但码点表 DISALLOWED，完整路径在关卡 6 拒绝 |
| `0`–`9` | U+0030–0039 | Nd | `EN` | 欧洲数字阵营 |
| ٠–٩ 阿拉伯-印度数字 | U+0660–0669 | Nd | `AN` | 阿拉伯数字阵营（条件 4 的 AN） |
| ۰–۹ 扩展阿拉伯-印度数字 | U+06F0–06F9 | Nd | **`EN`** | 属 EN 阵营（RFC §1.4/§6 明确）；同时是 RFC 5892 A.9 的 CONTEXTO 码点 |
| ৴–৹ 孟加拉数字、૦–૯ 古吉拉特数字 | U+09E6–09EF / U+0AE6–0AEF | Nd | `L` | RFC §6 指出条件 4 管不到这类数字混排，需注册局规则 |
| `-` / `,` / `$` / `!` / 空格 | U+002D/002C/0024/0021/0020 | Pd/Po/Sc/Po/Zs | `ES/CS/ET/ON/WS` | 在 RTL 标签中属条件 2 允许集合，但不能作条件 3 的合法基；且 ASCII 标点大多在关卡 6 即被 DISALLOWED |
| `·` MIDDLE DOT / `・` KATAKANA MIDDLE DOT | U+00B7 / U+30FB | Po / Po | `ON` | CONTEXTO；前者必须两侧都是 U+006C `l`（`core.py:412-413`）；后者要求标签内含平/片假名或汉字（`core.py:425-431`）。另：U+0375 GREEK LOWER NUMERAL SIGN 为 `ON`/`Sk`，CONTEXTO 要求其后紧跟希腊文 |
| ZWNJ / ZWJ | U+200C / U+200D | Cf | `BN` | CONTEXTJ，上下文不满足时在关卡 6 以 `contextj` 拒绝（先于 bidi） |

> 注意：Bidi 类别随 Unicode 版本可能变化；本报告结论基于本机 UCD 15.0.0。生产审核应固定 Python/Unicode 版本或显式记录 `unicodedata.unidata_version`（库的 `idna.unicode_version` 只反映生成的数据表版本，不是 Bidi 类别来源版本）。

---

## 4. 专题一：标签末尾字符的方向类别怎样决定放行或拒收

### 4.1 `ending_idx` 状态机（`core.py:221-243` 与 `267-283`）

进入分支时初始化 `valid_ending=False`、`ending_idx=1`。单遍扫描中对每个字符的方向 `d`：

```python
if d in _bidi_rtl_valid_ending:   # RTL: {R, AL, EN, AN}；LTR: {L, EN}
    valid_ending = True
    ending_idx = idx              # 记录"当前基字符"
elif d != "NSM":                   # 任何其他非 NSM 字符（ES/CS/ET/ON/BN/...）
    valid_ending = False
    ending_idx = idx              # 记录"最后一个非 NSM 基字符"
# d == "NSM" 时什么都不做：NSM 只是挂在前一个基字符上的尾巴
```

扫描结束后：

```python
if not valid_ending:
    raise IDNABidiError("Label ends with illegal codepoint directionality",
                        code="bidi_rule_3" if rtl else "bidi_rule_6",
                        text=label, codepoint=ord(label[ending_idx - 1]),
                        position=ending_idx)
```

这正是 RFC 条件 3/6 的"**一个合法方向基字符 + 零或多个 NSM**"的前向等价实现：`ending_idx` 最终恒等于"标签中最后一个非 NSM 字符"的下标，`valid_ending` 表示该基字符的方向是否在合法收尾集合内。我们用独立判定器对 174,130 个标签核对了每个 `bidi_rule_3/6` 的位置，**全部一致，0 例偏差**。

### 4.2 末尾结构 × 结论 × 报错落点决策表（均为实测）

| 标签末尾结构（网络序） | 样例（码位/类别） | `check_bidi` 结论 | 完整 `alabel`/`encode` 结论 | 报错 `code` 与位置指向 |
|---|---|---|---|---|
| 末字符 ∈ {R,AL,EN,AN} | `א`（U+05D0 R）；`א׳`（U+05F3 R）；`א0`（末 U+0030 EN）；`א٠`（末 U+0660 AN）；`ا`（AL） | 放行 | 放行（`א׳`→`xn--4db4e`，`א0`→`xn--0-zhc`） | — |
| 合法基 + 一个/多个 NSM 尾 | `אִ`（א R + U+05B4 NSM）；`אִִ`（两个 NSM）；`שלום` 带元音的正常拼写 | 放行（RFC 明确允许 NSM 尾，库测试 `tests/test_idna.py:168-169,190-191` 固化） | 放行（`אִ`→`xn--cdb9c`） | — |
| 非法基（ON/ES/CS/ET 等）就是字面末字符 | 直接调 bidi：`א!`（末 U+0021 ON）、`א-`（末 U+002D ES）、`א,`（CS） | **拒收 rule_3，`position=末字符下标`** | 大多被更早关卡拦截：`א!`/`א,`/`א$` → `disallowed_codepoint@2`；`א-` → `hyphen_start_end`（无位置属性） | bidi 层位置=字面末字符；全路径以码点/连字符码报在同一位置或无位置 |
| 非法基 + NSM 尾巴 | `א-ִ`（pos2 `-` ES，pos3 U+05B4 NSM）；`א!ִ`（pos2 `!` ON，pos3 NSM） | **拒收 rule_3，`position=2` 指向非法基 `-`/`!`，不是 pos3 的 NSM** | `א-ִ` 能穿过连字符关（连字符不在首尾）和码点关（`-` PVALID、U+05B4 PVALID），**在 bidi 层以 `bidi_rule_3@2 U+002D` 拒绝**（这是全路径上"报错落在末尾区域但不在字面最后一个字符"的标准样例）；`א!ִ` 则在码点关以 `disallowed_codepoint@2 U+0021` 拒绝 | 位置指向**最后非 NSM 基字符** |
| 末基是希伯来/阿拉伯标点（方向类别反直觉） | `א،`（U+060C CS）；`א؟`（U+061F 实测 AL）；`א־`（U+05BE 实测 R） | `א،`→rule_3@2；`א؟`/`א־` 因类别 AL/R **bidi 放行** | 全部在关卡 6 以 `disallowed_codepoint@2` 拒绝（本版码点表不收这些标点）；`א״`（U+05F4 CONTEXTO + R）则全链路放行 | 同一位置（pos2）但 code 可能是 `disallowed_codepoint` 而非 `bidi_rule_3` |
| 整个标签只有 NSM（无基字符） | `ִ`（U+05B4 单字） | 预扫描无 R/AL/AN → **默认直接放行** | 关卡 5 `leading_combiner@1 U+05B4` 拒绝 | 全路径报 `leading_combiner`，位置 1 |
| LTR 分支的非法收尾（首字符 L 且标签含 R/AL/AN 时走条件 5/6） | `aא`（L + R）→ 条件 5 在 pos2 拒；`a-` 配合 `check_ltr=True` → rule_6@2 | 默认 `check_bidi("a-")` 因无 RTL 触发而放行；`check_ltr=True` 时 `bidi_rule_6@2` | `aא` 经 `alabel` 报 `bidi_rule_5@2`（`tests/test_idna_errors.py:31` 即此例） | 见第 6 节 B 类：纯 LTR 标签默认不走条件 6 |

### 4.3 审核员据此判断"该改哪里"

- 看到 `bidi_rule_3`（或 `bidi_rule_6`）且 `err.position < len(text)` 时，先检查 `text[position:]` 是否全是 NSM：若是，**修改点是 `position` 指向的基字符**——把它替换为 `R/AL/EN/AN`（RTL）或 `L/EN`（LTR）方向的合法字符，或调整语序让合法方向字符落在 NSM 串之前；末尾的元音/音符（NSM）本身合规，**不要为了消错而删除希伯来/阿拉伯文元音记号**（那会改变注册名的拼写）。
- 若 `position == len(text)`，则直接替换/删除末字符使其方向类别落入合法收尾集合。
- 若同位置的 code 是 `disallowed_codepoint`/`contexto`/`hyphen_start_end`，则问题在 RFC 5892/5891 码点与结构层而非 Bidi 方向层；修完后应重跑整条校验链，因为更靠后的 bidi 检查可能在码点问题消除后才暴露。

---

## 5. 专题二：混用不同数字系统由哪一步拒收、位置指向谁

### 5.1 先厘清"数字系统"与 Bidi 类别的对应（本库实测 + RFC 原文）

审核语境里的"不同数字系统"在 RFC 5893 下对应两个 Bidi 阵营，且有一个常见陷阱：

| 数字系统 | 码位 | Bidi 类别 | RFC 5893 条件 4 阵营 |
|---|---|---|---|
| 欧洲数字（ASCII） | U+0030–U+0039 | `EN` | EN |
| 阿拉伯-印度数字（Arabic-Indic） | U+0660–U+0669 | `AN` | **AN** |
| 扩展阿拉伯-印度数字（Extended Arabic-Indic） | U+06F0–U+06F9 | `EN`（UCD 15 实测；RFC 5893 §1.4 术语表与 §6 明文把它们归入 EN） | **EN** |
| 孟加拉 / 古吉拉特等数字 | U+09E6–09EF / U+0AE6–0AEF | `L` | 条件 4 不适用（RFC §6：需注册局自行限制） |

所以"阿拉伯数字混用"在协议里其实有**两条独立规则**，分属两个校验阶段。

### 5.2 第一层（先执行）：RFC 5892 附录 A.8/A.9 CONTEXTO —— 码点循环中的 `contexto`

RFC 5892 附录 A.8（U+0660–0669）与 A.9（U+06F0–06F9）的规则原文要点：

- A.8："Can not be mixed with Extended Arabic-Indic Digits."——对每个 U+0660–0669 字符，若标签中存在任何 U+06F0–06F9 则上下文非法；
- A.9：对称地，U+06F0–06F9 不得与任何 U+0660–0669 共存。

库实现于 `valid_contexto()`（`idna/core.py:433-437`）：

```python
if 0x660 <= cp_value <= 0x669:
    return not any(0x6F0 <= ord(cp) <= 0x06F9 for cp in label)
if 0x6F0 <= cp_value <= 0x6F9:
    return not any(0x660 <= ord(cp) <= 0x0669 for cp in label)
```

它在 `check_label` 的逐码点循环中被调用（`core.py:505-513`），**早于 `check_bidi`**。位置语义：循环按网络序逐个处理码点，`valid_contexto` 只要发现"另一区间在标签任意位置存在"就返回 False，于是异常落在**当前正在扫描的、属于这两组区间的第一个数字**上——即标签中**位置最靠前的那一个阿拉伯系数字**（无论它属于哪一组）。异常为 `InvalidCodepointContext`，`code="contexto"`，消息形如 `Codepoint U+0661 not allowed at position 2 in 'א١۱'`，且 `err.position=2` 与消息中的序号一致。

实测（`bidi-audit/collect_points.py`）：

| 标签 | 字符序列（位置:字符 码位/类别） | 完整 `alabel`/`encode`（审核系统主路径） | 直接 `check_bidi` |
|---|---|---|---|
| `א١۱` | 1:א U+05D0/R；2:١ U+0661/**AN**；3:۱ U+06F1/**EN** | **`contexto` @2，cp=U+0661**（关卡 6 先拒） | `bidi_rule_4` @3，cp=U+06F1 |
| `א۱١` | 1:א/R；2:۱ U+06F1/EN；3:١ U+0661/AN | **`contexto` @2，cp=U+06F1** | `bidi_rule_4` @3，cp=U+0661 |
| `א٠١`（两个 U+066x） | 同组 AN | 放行 `xn--4db20ad` | 放行 |
| `א۰۱`（两个 U+06Fx） | 同组 EN | 放行 `xn--4db09cda` | 放行 |

### 5.3 第二层（后执行）：RFC 5893 条件 4 —— `check_bidi` 的 `bidi_rule_4`

当混用的双方是 `EN` 与 `AN`（包括 ASCII 数字 ↔ U+0660–0669，以及 U+06F0–6F9 ↔ U+0660–0669，但后者通常已被 5.2 先行拦截），由 `check_bidi` 单遍扫描中的数字互斥逻辑处理（`core.py:245-255`）：

```python
if direction in _bidi_rtl_numeric:          # {AN, EN}
    if not number_type:
        number_type = direction             # 第一个数字类别记为基准
    elif number_type != direction:
        raise IDNABidiError("Can not mix numeral types in a right-to-left label",
                            code="bidi_rule_4", text=label,
                            codepoint=ord(cp), position=idx)  # idx = 当前字符 1-based
```

位置语义：`position` 指向**第一个与基准数字类别不同的数字字符**（第二套数字系统在网络序中的首次出现）。它不指向第一个数字，也不保证是末字符——如果冲突数字后面还有希伯来/阿拉伯字母，报错就落在标签中部，这正是审核员观察到的"落在中间某个数字上"。

实测：

| 标签 | 类别序列 | 报错（`check_bidi`/`check_label`/`alabel` 三者一致） | 位置指向 |
|---|---|---|---|
| `א0١` | R@1, EN `0`@2, AN `١`@3 | `bidi_rule_4` **pos=3 cp=U+0661** | 异类数字（恰为末字符） |
| `א١0` | R@1, AN `١`@2, EN `0`@3 | `bidi_rule_4` **pos=3 cp=U+0030** | 异类数字（末字符 ASCII 0；库测试 `tests/test_idna_errors.py:30` 固化） |
| `א0١ב` | R@1, EN@2, AN `١`@3, R `ב`@4 | `bidi_rule_4` **pos=3 cp=U+0661** | **中部数字，后面还有 U+05D1** |
| `ا1٢ب` | AL@1, EN `1`@2, AN `٢`@3, AL `ب`@4 | `bidi_rule_4` **pos=3 cp=U+0662** | 阿拉伯词中间的数字 |
| `שָלוֹם0١ב`（含元音） | R@1 NSM@2 R@3 R@4 NSM@5 R@6 EN `0`@7 AN `١`@8 R@9 | `bidi_rule_4` **pos=8 cp=U+0661** | 带元音希伯来词中、数字串处 |

### 5.4 两层落点差异与消息可读性

- 同一"阿拉伯数字阵营互混"问题：走完整审核链时审核员大概率先看到 **`contexto`，位置是靠前的那组阿拉伯数字（如 pos 2）**；若审核系统直接调 `idna.check_bidi`（或绕过 `check_label` 的码点循环），看到的是 **`bidi_rule_4`，位置是后出现的冲突数字（如 pos 3）**。两个位置都正确，只是两条规则的"违规锚点"定义不同；工单应记录 `code`，不要把两个位置当成两个不同缺陷。
- `bidi_rule_4` 的消息文本 `"Can not mix numeral types in a right-to-left label"` **不包含 `position N` 字样**；`bidi_rule_3/6` 的消息 `"Label ends with illegal codepoint directionality"` 同样不含序号。位置只存在于异常属性 `err.position` / `err.codepoint`（`IDNAError` 文档字符串声称"matching the position quoted in the message"对这两类并不成立——消息未引用位置；库测试 `tests/test_idna_errors.py:51-53` 也只在消息匹配到 `position (\d+)` 时才断言）。**审核系统若用正则从 `str(err)` 提取位置，对 rule_3/rule_4 会取不到值**，必须读属性。
- 修复方向统一：一个标签内只保留一个数字阵营——要么全部 ASCII（EN），要么全部 U+0660–0669（AN）；若使用 U+06F0–06F9，注意它在 Bidi 上属于 EN、在 RFC 5892 上又与 U+066x 互斥，不能与 U+066x 同标，但可以与 ASCII 数字同属 EN 阵营通过条件 4（不过要留意注册局层面的数字系统策略，RFC 5893 §6 允许注册局另定规则）。

---

## 6. 库的放行结论与 RFC 5893 不一致的注册名类别

### 6.1 差异根因：两个"提前返回"接缝

RFC 5893 的六条件是**域名级适用**：只要域名含一个 RTL 标签（`R/AL/AN`），其中**每个**标签都要满足六条件（条件 1/5/6 就是为非 `R/AL` 开头的标签准备的）。本库的实现把六条件写成了正确的单标签判定器，但主校验路径有两处范围收窄：

1. `check_label()` 末尾以默认参数调用 `check_bidi(label)`（`core.py:523`），即 `check_ltr=False`；
2. `check_bidi()` 预扫描后，对不含 `R/AL/AN` 的标签直接 `return True`（`core.py:203-204`）；
3. 更前面，`check_label()` 对整标签匹配 LDH 正则的输入直接 `return`（`core.py:469-470`），ASCII 数字开头的 LDH 标签连 `check_bidi` 都不会被调用。

`check_bidi` 的默认行为本身与其文档（`core.py:174-177`）及 RFC 对"不含 RTL 文字的域名不施加要求"的范围声明是自洽的——独立校验一个标签时库无法知道它是否属于某个 Bidi 域名。但**资产审核是域名级场景，且审核对象正是含希伯来/阿拉伯标签的域名**；`encode()` 又逐标签无状态地调用同一收窄路径，于是 RFC 要求一并受检的兄弟标签/半 RTL 标签被放行。差分实验证明：库在进入六条件主逻辑后对任何标签都判定正确（拒绝码/位置零偏差），所有"库放行 vs RFC 六条件拒收"都来自这两个接缝。

### 6.2 类别 A：以 `EN` 数字开头的标签 —— 违反 RFC 条件 1

条件 1 要求首字符为 `L/R/AL`；`EN`（含 ASCII 数字与 U+06F0–06F9）开头不满足。下列类别经实测被 `idna.alabel`/`idna.encode` 成功放行：

**A1. ASCII 数字开头的 LDH 注册名/兄弟标签（LDH 短路）**

| 输入标签/域名 | 库结论 | 产出 A-label |
|---|---|---|
| `0` / `123` / `0a` / `0-a` | `alabel` 直接返回 ASCII（LDH 快路） | `0` / `123` / `0a` / `0-a` |
| 域名 `א.123.example`（希伯来 RTL 标签 + 数字开头标签） | `encode` 成功 | `xn--4db.123.example` |
| 域名 `مثال.999.com`（阿拉伯 RTL 标签 + `999`） | `encode` 成功 | `xn--mgbh0fb.999.com` |

强制 `idna.check_bidi("123", check_ltr=True)` 时库自己报 `bidi_rule_1 position=1 cp=U+0031`——规则与位置都在，只是主路径没启用。

**A2. 以扩展阿拉伯-印度数字 U+06F0–U+06F9（Bidi=`EN`）开头的标签**

这些码点在 RFC 5892 中是 CONTEXTO（A.9），但其上下文规则只禁止与 U+0660–0669 互混；单组使用或与拉丁字母组合时上下文合法；而 bidi 预扫描的 RTL 触发集是 `{R,AL,AN}`，`EN` 不在其中，于是六条件条件 1 未执行：

| 输入 | 库结论 | 产出 |
|---|---|---|
| `۰`（U+06F0 单字，注意不是全角 U+FF10 `０`，后者被码点表拒） | 放行 | `xn--dmb` |
| `۱`（U+06F1） | 放行 | `xn--emb` |
| `۰a`（U+06F0 + `a`） | 放行 | `xn--a-gyc` |
| `۰-a`（U+06F0 + `-` + `a`） | 放行 | `xn---a-jbe` |
| 域名 `۱.مثال`（Ext-AI 数字标签 + 阿拉伯语"例子"AL 标签） | `encode` 成功 | `xn--emb.xn--mgbh0fb` |

强制检查：`check_bidi("۱", check_ltr=True)` → `bidi_rule_1@1 cp=U+06F1`。

**A3. 数字开头、夹带希伯来/阿拉伯区块字符（多为 NSM 记号）的"半 RTL"标签**

这类标签正是希伯来/阿拉伯资产审核中容易漏网的形态——含有希伯来文/阿拉伯文区块字符，但没有任何 `R/AL/AN` 基字符，触发不了 bidi 主逻辑：

| 输入 | 结构（类别） | 库结论 | 产出 |
|---|---|---|---|
| `0ִ` | `0` U+0030 EN + `ִ` U+05B4 NSM | 放行 | `xn--0-fgc` |
| `0ְ` | EN + U+05B0 NSM | 放行 | `xn--0-6fc` |
| `0aִ` | EN + L + NSM | 放行 | `xn--0a-ijd` |
| `0あ` | EN + 平假名 L | 放行 | `xn--0-x7t` |
| 域名 `א.0ִ.com` | RTL 兄弟 `א` + 半 RTL 标签 `0ִ` | `encode` 成功 | `xn--4db.xn--0-fgc.com` |

强制 `check_ltr=True`：`0ִ` → `bidi_rule_1@1 cp=U+0030`。

**反证边界**：同样数字开头但后面跟真正的 `R/AL/AN` 字母时（`0א`、`٠א`），预扫描命中 RTL 类别，库会在条件 1 以 `bidi_rule_1@1` 拒绝（实测与库测试 `tests/test_idna_errors.py:27` 一致）。这说明 A 类缺口纯粹由"标签内是否存在 R/AL/AN"的触发闸门造成。

### 6.3 类别 B：LTR/非 RTL 标签以非法方向基收尾 —— 违反条件 6（及条件 1 的 ON 变体）

差分中经完整 `alabel` 穿透、被 RFC 六条件拒收的假阳性只有 `(条件1,)` 与 `(条件6,)` 两类（174k 语料中分别为 5,261 与 15 例；定向 70k 注册名语料中 A 族 3,532 例、B2 族 16 例）。条件 6 要求末基为 `L/EN`（+NSM 尾），以下类别被放行：

**B1. 以 U+30FB KATAKANA MIDDLE DOT（`ON`）结尾、且标签内含平/片假名或汉字（满足 RFC 5892 A.7 CONTEXTO）**

| 输入 | 结构 | 库结论 | 产出 / 强制检查 |
|---|---|---|---|
| `あ・` | `あ` U+3042 L + `・` U+30FB ON（字面末字符） | `alabel` 放行 | `xn--l8j4u`；`check_bidi(..., check_ltr=True)` → **`bidi_rule_6@2 cp=U+30FB`** |
| `ア・` / `漢・` / `字・` | 片假名/汉字 L + U+30FB ON | 放行 | 差分语料实测均接受 |
| 域名 `ا.あ・.com`（阿拉伯 RTL 标签 + 违规 LTR 兄弟） | — | `encode` 成功（API 与 CLI 默认 UTS#46 路径均然） | `xn--mgb.xn--l8j4u.com` |

**B2. 拉丁字母 + ASCII 连字符（`ES`）+ 希伯来/阿拉伯 NSM 尾（条件 6 的"NSM 尾巴越过非法基"情形）**

| 输入 | 结构 | 库结论 | 产出 / 强制检查 |
|---|---|---|---|
| `a-ִ` | `a` L@1、`-` U+002D ES@2、`ִ` U+05B4 NSM@3 | `check_label`/`alabel` 放行（连字符不在首尾，不触发 hyphen 关；U+05B4 为 PVALID） | `xn--a--ijd`；`check_ltr=True` → **`bidi_rule_6@2 cp=U+002D`**，位置语义与 RTL 侧 `א-ִ` 的 `rule_3@2` 完全对称 |
| `a-ً` | L + ES + U+064B NSM | 放行 | 强制检查 `bidi_rule_6@2` |
| `x-ָ` | L + ES + U+05B8 NSM | 放行 | 强制检查 `bidi_rule_6@2` |
| 域名 `א.a-ִ.com` | RTL 兄弟 + 违规 LTR 标签 | `encode` 成功 | `xn--4db.xn--a--ijd.com` |

**B3. U+30FB 开头（`ON`）且其后有 Kana/Han 满足 A.7 —— 违反条件 1**

| 输入 | 库结论 | 产出 | 强制检查 |
|---|---|---|---|
| `・あ` | 放行（CONTEXTO A.7 只要求标签内存在 Hiragana/Katakana/Han，不要求 `・` 在末尾） | `xn--l8j3u` | `check_ltr=True` → `bidi_rule_1@1 cp=U+30FB` |
| `・ア` / `・漢` | 放行 | `xn--cckyj` / `xn--vek648p` | 同上 |

差分中还出现大量 `check_bidi` 默认放行但六条件拒收的纯标点/空格标签（如 `!`、`a `、`৴,` 等，check_bidi 层面条件 1/5/6 假阳性合计数万例），但它们在完整 `alabel` 路径上几乎全部被 NFC、连字符、首组合符或 RFC 5892 码点表提前拒绝，**不构成审核系统经 `encode`/`alabel` 可见的放行**；穿透全路径的只有上述 A、B 两族。

### 6.4 类别 C：跨标签数字顺序 —— RFC 5893 §5/§7.1 的警告项，库未实现

RFC 5893 §5 描述的最主要"满足规则仍可能显示意外"的情形：**一个以 `AL/R/AN` 收尾的 RTL 标签，后面紧跟一个以 `EN` 开头的标签**；此时 Unicode 双向算法会让数字在显示上"移入"RTL 标签，破坏 §3 的 Character Grouping 要求。规范工作组认为不能强制禁止（存量 ASCII 数字域名庞大、域名常拼合构造、DNAME/通配符等原因），因此"merely warns … and leaves it to application developers"；§7.1 建议"Registries and private zone managers can check for this particular condition before they allow registration of any RTL label"，并最好在上级标签以数字开头的区域中禁止 RTL 注册。

本库 `encode()` 对标签逐个调用 `alabel`，**没有任何跨标签状态或顺序检查**，实测以下最危险顺序全部无警告成功：

- `א.123.example` → `xn--4db.123.example`（RTL 标签 `א` 在前，`123` EN 开头在后）
- `مثال.999.com` → `xn--mgbh0fb.999.com`
- `א.0ִ.com` → `xn--4db.xn--0-fgc.com`（后随标签 `0ִ` 以 EN 开头）

定性要准确：C 类**不是**对 RFC 六条件某一条的违反（RFC 明确把它排除在硬性规则之外），而是 RFC 交给应用/注册局的防护点、本库完全未提供；资产审核系统应把它作为独立的域名级风险规则。

### 6.5 公允的范围说明

- 对**审核目标本身——含希伯来/阿拉伯字母（R/AL）的注册名标签**——库的 RTL 路径（条件 1–4）实现是忠实且经过差分验证的，审核员遇到的 `bidi_rule_1..4` 报错位置都可以直接按本报告第 4、5 节解读。
- 第 6.2–6.3 节的不一致，是因为审核按 RFC 5893 的**域名级适用范围**要求所有标签受六条件约束，而库的主入口把检查范围收窄到"自身含 R/AL/AN 的标签"，并被 LDH 短路进一步跳过 ASCII 标签。库已提供 `check_ltr=True` 开关来执行条件 5/6 与非 RTL 首字符的条件 1 检查（实测对 A/B 族全部在规范 implied 位置正确拒绝），但 `check_label`/`encode` 没有使用它，也没有域名级编排。
- 若审核系统的用法是**逐注册名标签单独调用 `idna.check_bidi(label)` 且输入保证是希伯来/阿拉伯注册名本体**，则 A/B 族通常不会出现（注册名本体含 R/AL）；这些类别主要在"整域名资产审核 / 兄弟标签 / 含区块记号但无方向基字符的畸形名"场景下暴露。

### 6.6 差分验证摘要（可复现）

- `bidi-audit/diff_rfc5893.py`：独立实现 RFC 六条件判定器（仅用 `unicodedata`），语料 174,130 标签（ASCII 可打印段、U+0590–U+08FF、U+0600–U+06FF、U+0700–U+07FF、U+08A0–U+08FF、孟加拉/古吉拉特数字、假名/汉字全码段单字；121 个高信号字符的两两组合；约 4 千个三元组合；12 万个确定性加权随机标签）。
- 结果：库所有 `bidi_rule_*` 拒绝的 `code↔条件` 映射与 `position` 对规范锚点的核对 **0 处不一致**；`err.codepoint` 与 `err.text[position-1]` 全部吻合。
- 经 `alabel` 仍被库接受、但独立 RFC 判定器拒收的类别仅 `(条件1)` 与 `(条件6)` 两组，即 6.2/6.3 的 A/B 族；`bidi-audit/taxonomy.py`（70,317 个注册名风格标签分桶 + 端到端证明）与 `bidi-audit/firstchar_sweep.py`（全部相关码位作首字符 × 15 种后缀）给出了完整子型与计数。

---

## 7. 给审核系统的落地建议：错误码 → 该改哪里

| `err.code` | `err.position` 语义 | 审核员处置 |
|---|---|---|
| `bidi_rule_1` | 恒为 1，指向首字符 | 注册名必须以 `L/R/AL` 开头；希伯来名以希伯来字母（如 U+05D0–U+05EA）、阿拉伯名以阿拉伯字母（如 U+0621–U+064A）开头。数字、标点、NSM 记号开头一律改首字符（注意：库主路径对"含 R/AL/AN 的标签"才报此码；A 类漏网需自行补 `check_ltr=True`） |
| `bidi_rule_2` | 第一个不在 RTL 允许集合的字符（消息含 position） | 典型是混入拉丁字母（`אa`→pos2 `a`）、空格 `WS` 或方向控制符；删除/替换为条件 2 允许的类别 |
| `bidi_rule_3` | **最后一个非 NSM 基字符**；若该位置后有 NSM 尾巴，指向的是基字符而非末尾记号 | 把该基字符换成 `R/AL/EN/AN` 类，或重排使合法方向字符收尾；**保留其后的元音/音符 NSM**。消息无位置数字，必须读 `err.position` |
| `bidi_rule_4` | 第二套数字系统首个冲突数字（可能在标签中部） | 统一数字阵营：ASCII 0-9 与 U+06F0–6F9 同属 EN；U+0660–0669 属 AN；二者不得混标。按 `err.codepoint` 定位具体数字 |
| `contexto`（U+066x/U+06Fx 互混） | 扫描中先遇到的那组阿拉伯数字（消息含位置） | 与 rule_4 同一数字统一问题；注意此码在 bidi 之前触发，位置比直接调 `check_bidi` 更靠前，工单按 code 解释 |
| `contextj` | ZWNJ/ZWJ 位置（1-based） | 按 RFC 5892 A.1/A.2 调整连接符上下文（ZWNJ 需两侧连接型语境或前接 virama；ZWJ 需前接 virama） |
| `disallowed_codepoint` | 违规码点位置 | 该字符不在 IDNA2008 PVALID/CONTEXT 集合（如 U+05BE MAQAF、阿拉伯逗号/问号、ASCII 标点）；替换为允许字符 |
| `leading_combiner` | 1 | 标签不得以组合记号开头 |
| `not_nfc` / `hyphen_3_4` / `hyphen_start_end` | 本版本异常**未带 position 属性** | 审核系统自行定位（NFC 差异需 `unicodedata.normalize` 比对；连字符查 `label[2:4]=="--"` 或首尾 `-`）；这些关卡先于 bidi，修复后重跑全链以暴露后续 bidi 问题 |

建议的审核流水线补丁（在现有库之外，不修改库即可补齐 RFC 5893 域名级要求）：

```python
import unicodedata

import idna
from idna.core import IDNAError

def audit_domain(domain: str) -> list[dict]:
    findings = []
    labels = domain.split(".")
    rtl_present = any(
        any(unicodedata.bidirectional(c) in {"R", "AL", "AN"} for c in lab)
        for lab in labels
    )
    prev_rtl_ending = False
    for i, lab in enumerate(labels):
        # 1) 库的完整 IDNA2008 校验（含 NFC/连字符/码点/CONTEXT/RTL bidi）
        try:
            idna.alabel(lab)
        except IDNAError as e:
            findings.append({"label": lab, "stage": "library", "code": e.code,
                             "position": e.position, "codepoint": e.codepoint})
        # 2) 补齐 RFC 5893 对"非 RTL 标签"的条件 1/5/6（库主路径默认跳过）
        try:
            idna.check_bidi(lab, check_ltr=True)
        except IDNAError as e:
            findings.append({"label": lab, "stage": "rfc5893-full-six", "code": e.code,
                             "position": e.position, "codepoint": e.codepoint})
        # 3) RFC 5893 §5 跨标签顺序警告：RTL 收尾标签后紧跟 EN 开头标签
        end_dirs = [unicodedata.bidirectional(c) for c in lab]
        base = next((d for d in reversed(end_dirs) if d != "NSM"), "")
        starts_en = bool(end_dirs) and end_dirs[0] == "EN"
        if prev_rtl_ending and starts_en:
            findings.append({"label": lab, "stage": "rfc5893-cross-label-order",
                             "code": "bidi_cross_label_en_after_rtl", "position": 1})
        prev_rtl_ending = base in {"R", "AL", "AN"}
    return findings
```

> 注：上例第 2 步对本身已是 RTL 的标签会重复执行（结论与 `alabel` 内的 bidi 一致）；工程上可只对"不含 R/AL/AN"的标签补跑，或直接始终以 `check_ltr=True` 作为域名级策略。是否把 C 类顺序作为硬拒收应由审核策略决定（RFC 允许注册局自定）。

---

## 8. 复现实验与测试基线

工作区新增的审计脚本与输出（不改动库代码）：

| 文件 | 作用 | 运行 |
|---|---|---|
| `bidi-audit/probe1.py` | 关键字符码位/类别/Bidi 类别实测表 | `python3 bidi-audit/probe1.py` |
| `bidi-audit/probe_curated.py` | 36 个审核场景在 `check_bidi`/`check_label`/`alabel`/`encode` 下的结论与位置 | 同上 |
| `bidi-audit/diff_rfc5893.py` | 独立 RFC 六条件判定器 × 174,130 标签差分 + 位置语义校验 | `python3 bidi-audit/diff_rfc5893.py > bidi-audit/diff_results.txt`（约 4 秒） |
| `bidi-audit/taxonomy.py` | 70,317 注册名风格标签分桶、A/B 族证据、端到端域名证明、`check_ltr` 对照 | `python3 bidi-audit/taxonomy.py > bidi-audit/taxonomy_results.txt` |
| `bidi-audit/firstchar_sweep.py` | 全部相关码位作首字符 × 后缀扫描 | `python3 bidi-audit/firstchar_sweep.py > bidi-audit/firstchar_results.txt` |
| `bidi-audit/collect_points.py` | 典型报错落点形状（末字符/NSM 基/中部数字）逐 API 对照 | `python3 bidi-audit/collect_points.py` |

库自带测试基线（本环境）：

- `python3 -m pytest tests/test_idna.py tests/test_idna_errors.py tests/test_idna_codec.py tests/test_idna_cli.py tests/test_idna_compat.py tests/test_idna_concurrency.py tests/test_intranges.py -q` → **99 passed, 1 skipped, 54 subtests passed**。
- `python3 -m unittest tests.test_idna tests.test_idna_errors` → **36 tests OK**（其中 `test_check_bidi` 与 `ErrorAttributeTests` 固化了第 3–5 节引用的全部位置断言）。
- `tests/test_idna_properties.py` 等 property/fuzz 模块依赖 `hypothesis`（本机未安装），未运行；不影响本报告结论（差分脚本自带等价的大规模随机/枚举覆盖）。

规范原文参考：RFC 5893 §1.4（RTL/LTR/Bidi domain 定义）、§2（六条件规则与保证条款）、§3（Character Grouping 需求）、§4.3（数字问题）、§5（跨标签数字顺序警告）、§6（数字系统与 U+06F0–06F9=EN）、§7.1（前导数字兼容性与注册局建议）；RFC 5892 附录 A.1/A.2（CONTEXTJ）、A.7（U+30FB）、A.8/A.9（U+0660–0669 与 U+06F0–06F9 互斥）。

---

## 附录 A：关键样例速查（审核工单可直接引用）

| 想验证的点 | 输入（网络序） | 期望结果（本库 3.21 / Py3.12 UCD15） |
|---|---|---|
| 正常希伯来注册名 | `שלום` | 放行 → `xn--9dbne9b` |
| 正常阿拉伯注册名 | `السلام` | 放行 → `xn--mgba9a2dbh` |
| 元音 NSM 尾合法 | `אִ` | 放行 → `xn--cdb9c` |
| 末尾非法基 + NSM 尾（位置指向基） | `א-ִ` | `bidi_rule_3` @2 U+002D |
| 中部数字混排（rule4 落点） | `א0١ב` | `bidi_rule_4` @3 U+0661 |
| 阿拉伯词中 EN/AN 混排 | `ا1٢ب` | `bidi_rule_4` @3 U+0662 |
| U+066x/U+06Fx 互混（全路径先触发 contexto） | `א١۱` | `contexto` @2 U+0661（直接 check_bidi：rule4@3 U+06F1） |
| U+06Fx/U+066x 反向 | `א۱١` | `contexto` @2 U+06F1（直接 check_bidi：rule4@3 U+0661） |
| 数字/AN 开头（含 RTL 在后） | `0א` / `٠א` | `bidi_rule_1` @1 |
| L 开头混入 R | `aא` | `bidi_rule_5` @2 U+05D0 |
| RTL 中混入 L | `אa` | `bidi_rule_2` @2 U+0061 |
| **放行不一致 A1** | `א.123.example` | 库放行 → `xn--4db.123.example`；补 `check_ltr=True` 后 `123` 报 rule1@1 |
| **放行不一致 A2** | `۱.مثال`（U+06F1 + U+0645…） | 库放行 → `xn--emb.xn--mgbh0fb`；补检 `۱` 报 rule1@1 U+06F1 |
| **放行不一致 A3** | `א.0ִ.com` | 库放行 → `xn--4db.xn--0-fgc.com`；补检 `0ִ` 报 rule1@1 U+0030 |
| **放行不一致 B1** | `ا.あ・.com` | 库放行 → `xn--mgb.xn--l8j4u.com`；补检 `あ・` 报 rule6@2 U+30FB |
| **放行不一致 B2** | `א.a-ִ.com` | 库放行 → `xn--4db.xn--a--ijd.com`；补检 `a-ִ` 报 rule6@2 U+002D |
| **跨标签顺序 C** | `مثال.999.com` | 库放行 → `xn--mgbh0fb.999.com`；RFC §5 风险（RTL 标签在前、EN 标签在后） |

## 附录 B：关键代码索引

- `idna/core.py:20-28` —— 六条件方向类别集合常量
- `idna/core.py:71-111` —— `IDNAError`（`code/text/codepoint/position`）与 `IDNABidiError`
- `idna/core.py:170-285` —— `check_bidi()`：预扫描触发闸门、条件 1 分支、单遍条件 2–6、`ending_idx` 收尾裁决
- `idna/core.py:288-336` —— `check_initial_combiner()` / `check_hyphen_ok()` / `check_nfc()`
- `idna/core.py:393-439` —— `valid_contexto()`（含 U+30FB 与 U+0660–0669/U+06F0–06F9 数字互斥）
- `idna/core.py:442-523` —— `check_label()` 校验编排（LDH 短路 469-470；bidi 收尾调用 523）
- `idna/core.py:526-557` —— `alabel()`（ASCII 快路与 `check_label` 调用）
- `idna/core.py:734-800` —— `encode()`（分隔符切分 783；逐标签 `alabel` 789-794）
- `idna/codec.py:102,188` —— `idna2008` codec 复用 `alabel`/`ulabel`
- `idna/cli.py:85-95,111` —— CLI 错误输出与默认 UTS#46
- `tests/test_idna.py:131-192` —— `test_check_bidi` 六条件样例
- `tests/test_idna_errors.py:15-53,59-94` —— 错误属性/位置与每个 `code` 的触发样例
