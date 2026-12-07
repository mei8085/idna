# IDNA2008 上下文标点判定排查：加泰罗尼亚中点、希腊数字符号/上句点、日文片假名中点

- 排查日期：2026-12-07
- 排查对象：本工作区的 **kjd/idna 3.21** 源码（git HEAD `8413aac`，分支 `task/919`），所有结论均用该仓库代码实际运行验证
- 规范依据：**RFC 5892**（IDNA Code Points）§2/§3 派生分类算法与 Appendix A「Contextual Rules Registry」；RFC 5891（IDNA Protocol）
- 数据表版本：`idna/idnadata.py` 由 `tools/idna-data` 按 **Unicode 18.0.0** UCD 生成（`idna.unicode_version == "18.0.0"`）；运行环境 Python 3.12.3，宿主 `unicodedata` 为 Unicode 15.0.0（仅用于 NFC、General_Category、bidi；**Script 判定一律使用仓库自带的 Unicode 18 脚本范围表**）
- 可复现实验：`task-probes/probe_context.py`（完整输出 `task-probes/probe-output.txt`，588 行）；规范原文与 Scripts 数据存于 `task-probes/rfc5892.txt`、`task-probes/Scripts-18.txt`（另比对了 `Scripts-6.0.0.txt`、`Scripts-15.0.0.txt`）
- 测试验证：`pytest tests/test_idna.py tests/test_idna_errors.py tests/test_idna_uts46.py tests/test_idna_cli.py tests/test_idna_codec.py` → **6416 passed, 54 subtests passed**

---

## 1. 结论速览（客服统一解释口径）

这三类标点在 IDNA2008 下都**不是普通合法标点**，而是 RFC 5892 派生属性中的 **CONTEXTO（需要上下文规则）码位**：码位本身被允许，但只有当标签满足 Appendix A 中对应规则时才放行，否则抛 `InvalidCodepointContext`（错误码 `contexto`）。三条规则的"判定视野"不同，这正是"有时被拒、有时放行"的制度性原因：

| 投诉类别 | 真正涉及的码位 | RFC 5892 规则 | 判定范围 | 放行的充要条件（规则层面） | 严格校验下的典型结果 |
|---|---|---|---|---|---|
| 加泰罗尼亚语名称里的中点 | **U+00B7** MIDDLE DOT | A.3 | **只看左右各 1 个紧邻字符**（纯码位相等） | 左邻居和右邻居**都严格是小写 `l` U+006C**（即 `l·l`，ela geminada） | `l·l`、`col·lectiu` ✅；`L·L`、`l·L`、`barcelona·cat` ❌ |
| 希腊语名称里的数字符号 | **U+0374** GREEK NUMERAL SIGN（上数字符号 ʹ）；**U+0375** GREEK LOWER NUMERAL SIGN（下数字符号/keraia ͵） | A.4 只覆盖 **U+0375** | **只看紧随其后的 1 个字符的 Script 属性** | U+0375 的**后随字符** Script 必须是 `Greek`（U+0375 在末位或后随非希腊文均拒） | `͵α` ✅；`α͵`、`͵a` ❌；U+0374 原样输入先撞 NFC 关卡，NFC/UTS46 后变成 U+02B9（PVALID）才合法 |
| 希腊语名称里的上句点 | **U+0387** GREEK ANO TELEIA（·） | 无专属规则；规范分解后落入 A.3 | （NFC 后按 U+00B7 的 A.3 处理） | U+0387 有规范分解 `U+0387 → U+00B7`；归一后在希腊字母之间不满足 `l·l` | 原样严格校验报 `not_nfc`（无位置）；NFC/UTS46 后报 `contexto`（U+00B7，位置仍在该标点槽位）❌ |
| 日文名称里的片假名中点 | **U+30FB** KATAKANA MIDDLE DOT（・） | A.7 | **扫描整个标签**，只要存在任意一个字符的 Script ∈ {Hiragana, Katakana, Han} | 标签内（中点自身除外）至少有一个平假名/片假名/汉字；与中点是否相邻无关 | `ア・イ`、`漢・字`、`か・な`、`a・ケ` ✅；`a・b`、`가・나`、`・`、`・ー` ❌ |

**"有时拒、有时放行"的五个具体来源：**

1. **同形不同码**：肉眼都是"中点/上点/撇"，但可能是 U+00B7、U+0387、U+2027（连字点）、U+30FB；`ʹ` 可能是 U+0374、U+02B9（修饰字母撇）、U+00B4 或 U+2032。不同码位的规则命运完全不同。
2. **大小写**：严格 IDNA2008 不做大小写折叠，RFC 5892 的 LDH 集合只含小写 `a-z`（§2.5：`{002D, 0030..0039, 0061..007A}`），大写 ASCII `U+0041–U+005A` 在派生算法中因 Unstable 被判 **DISALLOWED**（附录 B 表 `003A..0060 ; DISALLOWED` 覆盖该段）。所以 `L·L` 在严格路径下第一个错误是位置 1 的大写 `L`，**中点规则根本不会执行**；而做了小写化的系统（UTS #46、Nameprep、前台自行 `.lower()`）会把它变成 `l·l` 放行。
3. **NFC 规范化**：U+0374 规范分解为 U+02B9、U+0387 规范分解为 U+00B7。严格 `check_label` 先要求标签已是 NFC（`idna/core.py:478` → `check_nfc`），未归一的这些字符直接得到 `not_nfc` 错误（**不带字符位置**）；先 NFC 或走 UTS #46（映射表含这两条映射且末尾做 NFC）后，命运分别变为"U+02B9 是 PVALID 放行"和"U+00B7 受 A.3 约束"。
4. **规则条件本身的宽窄**：A.3 是极窄的邻接白名单（必须双小写 `l`）；A.4 看后随字符的脚本；A.7 是整标签脚本存在性。名称里标点的**位置和周围文字**不同，结论就不同。
5. **校验入口/Unicode 版本不同**：直接调用 `idna.encode()`（默认 `uts46=False`）/ `idna.check_label()` 是严格 IDNA2008；`idna.encode(uts46=True)` 与命令行 `python -m idna`（**默认启用 UTS #46**，需 `--strict` 才关闭，见 `idna/cli.py:113`）会先做 UTS #46 映射。浏览器、URL 库、各注册商 API 又可能用不同版本的 UTS #46/Unicode 表，于是同一字符串在不同前台表现不一致。

**关于报错位置是否指向标点（详见第 5 节汇总表）：**

- 凡是走到 CONTEXTO/DISALLOWED 逐码位判定而失败的，本库 3.21 的异常都带机器可读属性 `code`、`codepoint`、`position`：`position` 是**相对于被校验标签的 1-based 码点索引**，且有测试保证 `err.text[err.position - 1] == err.codepoint`（`tests/test_idna_errors.py:48-49`）。上下文规则失败时，`position` 正好就是那个标点的位置，消息也写明 `Codepoint U+xxxx not allowed at position N in '...'`。
- 但有三种情况报错位置**不指向投诉标点**，客服不能只看"position"就认定标点有问题：
  - `not_nfc`（U+0374/U+0387 原样输入）：异常没有 `position/codepoint`（均为 `None`），消息只说"Label must be in Normalization Form C"，不点名任何字符；
  - **左到右第一个非法码位抢先报错**：如 `L·L` 先报 U+004C@1、`、・。` 先报 U+3001@1、`ｱ・ｲ` 先报 U+FF71@1，标点在后面甚至是合法上下文，校验器在第一个错误处即终止；
  - **UTS #46 映射后报错**：`α(U+0387)β` 经映射变成 `α(U+00B7)β`，异常报告的 `codepoint=U+00B7` 而非原始 U+0387；由于这两条分解都是 1:1，`position=2` 的槽位仍对应原来的上句点。

---

## 2. 判定框架：RFC 5892 分类与本库执行顺序

### 2.1 码位派生分类

RFC 5892 §3 的算法（`task-probes/rfc5892.txt:532-542`）按序决定每个码位的派生属性：

1. 在 Exceptions 表中 → 用例外值；
2. 在 BackwardCompatible 表中 → 用兼容值；
3. 未分配 → `UNASSIGNED`；
4. 在 LDH 集合 `{U+002D, U+0030..U+0039, U+0061..U+007A}`（§2.5，`rfc5892.txt:354-356`）→ `PVALID`；
5. 是 Join_Control（U+200C/U+200D）→ `CONTEXTJ`；
6. **Unstable**（`toNFKC(toCaseFold(toNFKC(cp))) != cp`，§2.2）→ `DISALLOWED`；
7. Default_Ignorable/White_Space/Noncharacter 等 → `DISALLOWED`；
8. 特定块、旧 Hangul Jamo → `DISALLOWED`；
9. 属 LetterDigits（GC ∈ Ll/Lu/Lo/Nd/Lm/Mn/Mc，§2.1）→ `PVALID`；
10. 其余 → `DISALLOWED`。

Appendix A 再把若干码位显式登记为 `CONTEXTO`（`rfc5892.txt:399-428`）：

```text
CONTEXTO -- Would otherwise have been DISALLOWED
 00B7; CONTEXTO   # MIDDLE DOT（加泰罗尼亚 ela geminada）
 0375; CONTEXTO   # GREEK LOWER NUMERAL SIGN (KERAIA)
 05F3; CONTEXTO   # HEBREW PUNCTUATION GERESH
 05F4; CONTEXTO   # HEBREW PUNCTUATION GERSHAYIM
 30FB; CONTEXTO   # KATAKANA MIDDLE DOT
CONTEXTO -- Would otherwise have been PVALID
 0660..0669 / 06F0..06F9   # 阿拉伯-印度数字（A.8/A.9 禁混排）
```

生成器 `tools/idna-data` 把这份手工例外表落在 `tools/idna-data:29-71`（目标三项在 `:36-40`），分类函数 `CodePoint.idna2008_status`（`tools/idna-data:458-480`）与 RFC §3 同序；Script 范围从 Unicode `Scripts.txt` 解析（`tools/idna-data:266-279`），写入 `idna/idnadata.py` 的 `scripts` 字典。

### 2.2 本库校验管线

`idna.check_label(label)`（`idna/core.py:442-523`）顺序执行：

1. 空标签/超长/UTF-8 解码；
2. **纯 LDH 小写标签快捷放行**：正则 `_ldh_label_re = r"(?!..--)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\Z"`（`core.py:19`，无 `re.IGNORECASE`，故大写字母不走快捷路径）；
3. `check_nfc(label)`（`core.py:327-336`）：`unicodedata.normalize("NFC", label) != label` 即抛 `not_nfc`；
4. `check_hyphen_ok`（第 3/4 位 `--`、首尾连字符）、`check_initial_combiner`（首字符为 M 类）；
5. **逐码位循环**（`core.py:482-521`）：
   - 命中 `codepoint_classes["PVALID"]` → 继续；
   - 命中 `CONTEXTJ` → `valid_contextj`，失败抛 `InvalidCodepointContext(code="contextj", position=pos+1, ...)`；
   - 命中 `CONTEXTO` → 调 `valid_contexto(label, pos)`（`core.py:393-439`），失败抛：
     ```python
     InvalidCodepointContext(
         f"Codepoint {_unot(cp_value)} not allowed at position {pos + 1} in {label!r}",
         code="contexto", text=label, codepoint=cp_value, position=pos + 1)
     ```
     （`core.py:506-513`）——**position 就是当前标点的 1-based 位置**；
   - 都不命中 → `InvalidCodepoint(f"Codepoint U+{...} at position {pos+1} of {label!r} not allowed", code="disallowed_codepoint", ...)`（`core.py:514-521`）；
6. `check_bidi`（RFC 5893）。

`IDNAError` 的位置属性契约见 `core.py:71-107` 的文档字符串：`position` 是 `text` 中 1-based 下标，"matching the position quoted in the message"，不适用时为 `None`。

`idna.encode(s, uts46=False)`（`core.py:734-800`）默认**不做 UTS #46 映射**，仅按 `_unicode_dots_re = [.。．｡]`（`core.py:17`）切分标签后逐标签 `alabel → check_label`；传 `uts46=True` 时先 `uts46_remap`（`core.py:639-731`，映射后返回 NFC 结果）。CLI `python -m idna` 则相反：默认 `uts46 = not args.strict`（`idna/cli.py:113`），失败时向 stderr 打印 `idna: encode failed for '<domain>': <message>` 并以退出码 1 结束（`cli.py:84-95`）。

### 2.3 三种判定视野的分类

| 视野类型 | 规则 | 判定时检查的范围 | 本库实现 |
|---|---|---|---|
| **纯紧邻字符（码位相等）** | A.3 U+00B7 | 标点前 1 个 + 后 1 个码位，且必须等于指定字面量 | `core.py:412-413` |
| **紧邻字符的脚本属性** | A.4 U+0375（看后随）；A.5/A.6 U+05F3/U+05F4（看前导） | 仅相邻 1 个字符的 `Script(cp)` | `core.py:415-423`（`_is_script` 于 `core.py:129-130`） |
| **整个标签的脚本构成** | A.7 U+30FB | 对标签内**所有**字符求 `Script(cp) ∈ {Hiragana, Katakana, Han}` 的存在性 | `core.py:425-431` |
| 整个标签的码位集合（附带） | A.8/A.9 阿拉伯数字 | 全标签不得同时出现两段数字 | `core.py:433-437` |

RFC 伪代码约定（`rfc5892.txt:702-768`）：`Before/After` 指标签**网络逻辑序**（非 bidi 视觉序）的紧邻码位；对首/末字符求值为 `Undefined`，规则立即以 Undefined 终止，等价于不满足。附录 A 中 A.3–A.9 的 `Lookup` 字段均为 `False`（A.1/A.2 连接符为 `True`），即注册表对这些标点规则**未强制查询期执行**、主要面向注册/校验场景；但本库的 `check_label` 在编码校验路径上对所有 CONTEXTO 规则一律执行——这正是注册前台的使用方式。RFC 5892 §1 同时明确：CONTEXTJ/CONTEXTO 字符"is invalid to either register a string containing these characters or even to look one up unless such a contextual rule is found and satisfied"（`rfc5892.txt:206-212`）。

---

## 3. 分类排查

### 3.1 加泰罗尼亚语中点 U+00B7 —— 只取决于左右紧邻字符（A.3）

**规则原文**（RFC 5892 Appendix A.3，`task-probes/rfc5892.txt:866-884`）：

> Code point: U+00B7 MIDDLE DOT
> Overview: Between 'l' (U+006C) characters only, used to permit the Catalan character ela geminada to be expressed.
> Rule Set: `False;` / `If Before(cp) .eq. U+006C And After(cp) .eq. U+006C Then True;`

**实现**（`idna/core.py:412-413`），与伪代码逐字对应：

```python
if cp_value == 0x00B7:
    return 0 < pos < len(label) - 1 and ord(label[pos - 1]) == 0x006C and ord(label[pos + 1]) == 0x006C
```

要点：

- 条件是**两个邻居都等于小写 `l`（U+006C）**，不是"两侧是字母 L 形状"，也不是"标签含加泰罗尼亚语"；大写 `L`（U+004C）、`l` 的其他同形字、带音符的 `l` 都不算。
- 标点在标签首位/末位（`Before` 或 `After` 为 Undefined）直接 False。
- 该规则**不看整个标签的语言/脚本**：标签里其余字符是什么都不影响 A.3 的布尔结果（当然其余字符自身必须合法）。
- U+00B7 的 Script 属性是 `Common`（`Scripts-18.txt` 中 `00B7` 无单独脚本行、归入 Common；本库脚本范围表 Greek/Han/Hebrew/Hiragana/Katakana 均不含它），GC=Po，IDNA 分类为 CONTEXTO（否则本会是 DISALLOWED）。

**实测矩阵**（摘 `task-probes/probe-output.txt`；A-label 均经 `idna.decode` 回环核对）：

| 输入标签（码位） | 严格 `check_label`/`encode` | `encode(uts46=True)` / CLI 默认 | 严格路径报错（code / position / codepoint） |
|---|---|---|---|
| `l·l`（`6C 00B7 6C`） | ✅ `xn--ll-0ea` | ✅ `xn--ll-0ea` | — |
| `col·lectiu`（`…6C 00B7 6C…`，加泰罗尼亚语 col·lectiu） | ✅ `xn--collectiu-2pa` | ✅ 同 | — |
| `L·L`（`4C 00B7 4C`） | ❌ `InvalidCodepoint` | ✅ `xn--ll-0ea`（UTS46 把两个 U+004C 小写化为 U+006C，remap 结果即 `l·l`） | `disallowed_codepoint` / **pos=1** / **U+004C**：`Codepoint U+004C at position 1 of 'L·L' not allowed` |
| `l·L`（`6C 00B7 4C`） | ❌ `InvalidCodepointContext` | ✅ `xn--ll-0ea`（右邻 U+004C 被小写化后满足规则） | `contexto` / **pos=2（中点）** / U+00B7：`Codepoint U+00B7 not allowed at position 2 in 'l·L'` |
| `L·l`（`4C 00B7 6C`） | ❌ `InvalidCodepoint`（循环先遇到首位大写 L） | ✅ `xn--ll-0ea` | `disallowed_codepoint` / pos=1 / U+004C（**不指向中点**） |
| `barcelona·cat`（中点在 pos=10，邻居 `a`/`c`） | ❌ `InvalidCodepointContext` | ❌ 同样拒绝（UTS46 不动 U+00B7） | `contexto` / **pos=10（中点）** / U+00B7：`Codepoint U+00B7 not allowed at position 10 in 'barcelona·cat'` |
| `col·lectiu`（误用希腊上句点 U+0387 充当中点） | ❌ `IDNAError` | ✅ `xn--collectiu-2pa`（U+0387→U+00B7 的规范映射后恰为 `col·lectiu`） | `not_nfc` / **position=None**：`Label must be in Normalization Form C` |
| `col‧lectiu`（误用连字点 U+2027） | ❌ `InvalidCodepoint` | ❌ 同样拒绝（U+2027 无映射、表中 DISALLOWED） | `disallowed_codepoint` / **pos=4（该标点）** / U+2027：`Codepoint U+2027 at position 4 of 'col‧lectiu' not allowed` |

CLI 实测（`python -m idna --strict`，stderr）：

```text
idna: encode failed for 'a·b': Codepoint U+00B7 not allowed at position 2 in 'a·b'
idna: encode failed for 'L·L': Codepoint U+004C at position 1 of 'L·L' not allowed
idna: encode failed for 'l·L': Codepoint U+00B7 not allowed at position 2 in 'l·L'
```

**对投诉的解释**：加泰罗尼亚中点唯一的"身份证式"合法形态是**小写 `l` + U+00B7 + 小写 `l`**。投诉名称若出现以下任一情况就会被拒，且不同系统因是否做小写/NFC/UTS46 而表现不一：① 中点两侧不是两个小写 `l`（最常见的是品牌名把中点当通用分隔符，如 `barcelona·cat`，或大写 `L·L`）；② 输入的"中点"其实是 U+0387（希腊上句点，字形几乎相同）或 U+2027；③ 校验管线没有先做 NFC/大小写处理而调用了严格 IDNA2008。注意 `L·L` 的严格报错位置在第一个大写字母而非中点——前台若把 `position` 原样展示给客服/客户，会误以为"第一个 L 有问题"。

### 3.2 希腊语名称的数字符号与上句点 —— 码位谱系 + A.4 单邻脚本规则 + NFC 通道

这一组投诉最容易"给不出统一解释"，因为口语中的"希腊数字符号/上句点"对应至少三个不同码位，而 IDNA2008 只为其中一个（U+0375）立了上下文规则。先把码位事实固定下来（码位属性经 Python `unicodedata` 15 与下载的 Unicode 18 `Scripts.txt` 双向核对）：

| 字形 | 码位 | 官方名称 | GC | 规范分解（NFC） | Script（U6.0/U15/U18 一致） | 本库 IDNA2008 分类（Unicode 18 表） |
|---|---|---|---|---|---|---|
| ʹ | **U+0374** | GREEK NUMERAL SIGN（希腊数字符号/上数字符号，常称 keraia 上符） | Lm | **→ U+02B9**（规范分解，无 `<compat>` 标记） | Common | 不属于 PVALID/CONTEXTJ/CONTEXTO 任一组 → 按 §3 为 DISALLOWED（Unstable）；原始串先被 NFC 关卡拦截 |
| ͵ | **U+0375** | GREEK LOWER NUMERAL SIGN（希腊下数字符号，keraia 下符） | Sk | 无 | **Greek** | **CONTEXTO（A.4）** |
| · | **U+0387** | GREEK ANO TELEIA（希腊上句点/上标点） | Po | **→ U+00B7**（规范分解） | Common | 表中无合法类 → DISALLOWED；原始串先被 NFC 拦截；归一后按 U+00B7 走 A.3 |
| ʹ | U+02B9 | MODIFIER LETTER PRIME | Lm | 无 | Common | **PVALID** |
| · | U+00B7 | MIDDLE DOT | Po | 无 | Common | CONTEXTO（A.3） |

**A.4 规则原文**（`rfc5892.txt:903-918`）：

> Code point: U+0375 GREEK LOWER NUMERAL SIGN (KERAIA)
> Overview: The script of the following character MUST be Greek.
> Rule Set: `False;` / `If Script(After(cp)) .eq. Greek Then True;`

实现（`idna/core.py:415-418`）：

```python
if cp_value == 0x0375:
    if pos < len(label) - 1 and len(label) > 1:
        return _is_script(label[pos + 1], "Greek")
    return False
```

即检查**后一个**码位是否落在 `idnadata.scripts["Greek"]` 范围内。仓库自带的 Greek 脚本范围（Unicode 18，共 37 段）包括 `U+0370–0373`、`U+0375–0377`、`U+037A–037D`、`U+037F`、`U+0384`、`U+0386`、`U+0388–038A`、`U+038C`、`U+038E–03A1`、`U+03A3–03E1`（含 α U+03B1、ω U+03C9 等基本希腊字母）、`U+03F0–03FF`、希腊扩展区 `U+1F00–1FFE` 的 29 个分段（如 `U+1F00–1F15`、`U+1F80–1FB4`、`U+1FF6–1FFE`，含少量未分配空隙）、`U+2126`（Ω 欧姆符号）、`U+AB65`、`U+10140–1018E`（古希腊数字）、`U+1D200–1D245` 等（完整 37 段解码结果见 `task-probes/probe-output.txt` 开头的脚本范围输出）。注意 **U+0374 与 U+0387 自身不在 Greek 脚本段内（Script=Common）**——所以若 U+0375 后面跟的是 U+0374 或 U+0387，A.4 也不满足。

**实测矩阵**：

| 输入（码位） | 严格路径 | UTS #46 路径 | 报错 / 位置核查 |
|---|---|---|---|
| `͵α`（`0375 03B1`，下数字符号在前、希腊字母在后） | ✅ `xn--wva4j`（`idna.decode` 回环为 `͵α`） | ✅ 同 | —— A.4 满足 |
| `α͵`（U+0375 在末位，pos=2） | ❌ contexto | ❌ 同（UTS46 表中 U+0375 为 V 不改写） | `contexto` / **pos=2（U+0375 本身）**：`Codepoint U+0375 not allowed at position 2 in 'α͵'`；原因：`After(cp)` 为 LastChar → Undefined → False |
| `͵a`（U+0375 后随拉丁 `a` U+0061） | ❌ contexto | ❌ 同 | `contexto` / **pos=1（U+0375）**：`Codepoint U+0375 not allowed at position 1 in '͵a'`；原因：`Script(a)=Common/Latin` ≠ Greek |
| `αʹ`（希腊字母 + 上数字符号 U+0374） | ❌ `not_nfc`（pos=None） | ✅ `xn--jqa90c`（UTS46 把 U+0374 映射为 U+02B9；remap 实测 `U+03B1 U+0374 → U+03B1 U+02B9`） | 严格报错原因是 NFC，**位置不指向 U+0374**；先手动 `NFC` 后 `encode("αʹ")` 同样得 `xn--jqa90c` ✅ |
| `αʹ`（直接使用修饰字母撇） | ✅ `xn--jqa90c` | ✅ 同 | U+02B9 是 PVALID，无需上下文规则 |
| 单独 `ʹ` | ❌ `not_nfc` | ✅ `xn--jqa`（即 U+02B9 单独的 A-label） | 同上 |
| `α·β`（希腊字母 + 上句点 U+0387 + 希腊字母） | ❌ `not_nfc`（pos=None） | ❌ `contexto` | UTS46/NFC 后为 `α(U+00B7)β`；报错 `Codepoint U+00B7 not allowed at position 2 in 'α·β'`，`code=contexto, codepoint=U+00B7, position=2`；**槽位指向原 U+0387，但报告码位是归一后的 U+00B7**；失败根因是 A.3 要求 `l·l` 而实际邻居是 α/β |
| `α·β`（直接用中点夹希腊字母） | ❌ contexto | ❌ 同 | `contexto` / pos=2 / U+00B7，精确指向标点 |

UTS #46 数据表中的对应映射（`idna/uts46data.py`，按 Unicode 18 `IdnaMappingTable.txt` 生成，实测查询）：

```text
U+0374 -> status='M' (mapped), replacement = 'ʹ' (U+02B9)
U+0387 -> status='M' (mapped), replacement = '·' (U+00B7)
U+0375 -> status='V' (valid，保留；仍由 check_label 执行 A.4)
U+00B7 -> status='V'
U+30FB -> status='V'
```

**对投诉的解释**：

- 希腊语里那个"数字符号"如果是 **U+0374（ʹ）**，它在 IDNA2008 严格表中没有合法身份：原样提交会在 NFC 检查被拒（报错不提字符位置）；任何先做 NFC 或 UTS #46 的系统都会把它变成 **U+02B9（修饰字母撇，PVALID）**，于是放行并生成 `xn--jqa90c` 这类 A-label。客户在不同前台遇到的"有时拒有时放"，本质是各系统是否做这层归一。
- 如果是 **U+0375（͵）**，它是唯一有 IDNA 上下文规则的希腊标点，但规则要求它**后面紧跟希腊文字符**（它本就是前缀式下数字符号）；放在名称末尾或跟拉丁字母必拒，且错误位置精确指向 U+0375。
- "**上句点**" U+0387（希腊文 ano teleia）在 Unicode 中与 U+00B7 是**规范等价**关系，IDNA2008 不给它单独的希腊脚本规则；归一后它就是加泰罗尼亚中点，必须满足 `l·l` 邻接条件。因此它出现在希腊文名称中间（两侧是希腊字母）时，**无论哪条路径最终都被拒**——这不是 bug，而是 RFC 5892 的有意设计（IDNA2008 没有为希腊文间隔点设立脚本级例外）。客服可据此统一答复：希腊文上句点不能作为 IDNA 标点注册；如需在域名中表达分隔，应使用注册局允许的其他形式或改用合法希腊字母/数字。

### 3.3 日文片假名中点 U+30FB —— 取决于整个标签用到的文字系统（A.7）

**规则原文**（RFC 5892 Appendix A.7，`rfc5892.txt:976-998`）：

> Code point: U+30FB KATAKANA MIDDLE DOT
> Overview: Note that the Script of Katakana Middle Dot is not any of "Hiragana", "Katakana", or "Han". The effect of this rule is to require at least one character in the label to be in one of those scripts.
> Rule Set: `False;`
> `For All Characters: If Script(cp) .in. {Hiragana, Katakana, Han} Then True; End For;`

**实现**（`idna/core.py:425-431`）：

```python
if cp_value == 0x30FB:
    for cp in label:
        if cp == "・":
            continue
        if _is_script(cp, "Hiragana") or _is_script(cp, "Katakana") or _is_script(cp, "Han"):
            return True
    return False
```

与 RFC 伪代码的差异只有一处工程化处理：显式 `continue` 跳过 U+30FB 自身。这与规则 Overview 的说明一致——U+30FB 的 Script 是 `Common`（Unicode 6.0/15/18 的 `Scripts.txt` 均为 `30FB ; Common # Po`），伪代码若对中点自身求值本来也不会命中三脚本；跳过它同时保证在旧版数据或表生成差异下中点不能"自证"。

**什么字符才算"满足条件的文字"**：判定依据是仓库 `idnadata.scripts` 中从 **Unicode 18.0.0 `Scripts.txt`** 解析出的 Script 属性范围（不是 General_Category，也不是运行环境的 `unicodedata`）。实测范围与代表性成员：

| 脚本 | 主要范围（解码打包整数后） | 算满足条件的代表字符 |
|---|---|---|
| Hiragana（7 段） | `U+3041–3096`（平假名）、`U+309D–309F`（平假名叠字）、`U+1B001–1B11F`、`U+1B123`、`U+1B132`、`U+1B150–1B152`、`U+1F200` | `か` U+304B、`な` U+306A、`ぁ` U+3041 |
| Katakana（15 段） | `U+30A1–30FA`（片假名，**不含 U+30A0**）、`U+30FD–30FF`（叠字/合字）、`U+31F0–31FF`（片假名语音扩展）、`U+32D0–32FE`（带圈/方框片假名）、`U+3300–3357`（兼容片假名）、`U+FF66–FF6F` 与 `U+FF71–FF9D`（**半角片假名**，不含 U+FF70）、`U+1AFF0–1AFF3`、`U+1AFF5–1AFFB`、`U+1AFFD–1AFFE`、`U+1B000`、`U+1B120–1B122`、`U+1B124–1B128`、`U+1B155` | `ア` U+30A2、`イ` U+30A4、`ケ` U+30B1、半角 `ｱ` U+FF71（Script=Katakana） |
| Han（21 段） | `U+2E80–2E99`、`U+2E9B–2EF3`（部首）、`U+2F00–2FD5`（康熙部首）、**`U+3005`（々 迭字符号）**、**`U+3007`（〇  ideographic zero）**、`U+3021–3029`、`U+3038–303B`、`U+3400–4DBF`（扩展 A）、`U+4E00–9FFF`（基本汉字）、`U+F900–FA6D`/`U+FA70–FAD9`（兼容汉字）、`U+16FE2–16FE3`、`U+16FF0–16FF6`、`U+20000–2A6DF`（扩展 B 等） | `漢` U+6F22、`字` U+5B57、`々` U+3005、`〇` U+3007 |

明确**不计入**的字符（实测 `script_hits` 为空或仅 Common）：

- **U+30FB 中点自身**（Common）；
- **U+30FC 片假名-平假名长音符号 `ー`**：`Scripts.txt` 中为 `30FC ; Common # Lm`（Unicode 6.0 起就是 Common，因为它平/片假名通用）——所以 `・ー`、`ー・` 这种"只有中点+长音符"的标签 A.7 不满足，实测在中点位置报 `contexto`；
- U+3001 `、`、U+3002 `。`（Common 日文标点；且在 IDNA 码位表中 U+3001 是 DISALLOWED，U+3002 在严格标签校验中同样不合法，但在 `idna.encode` 默认切分逻辑里它被当作标签分隔符）；
- U+00B7、U+0374、U+0387、U+02B9（Common）；
- 谚文 `가` U+AC00/`나`（Script=Hangul，不在三脚本内）；拉丁、希腊、西里尔等任何其他脚本字符。

**实测矩阵**：

| 输入（码位） | 严格路径 | UTS #46 路径 | 报错 / 位置核查 |
|---|---|---|---|
| `ア・イ`（`30A2 30FB 30A4`） | ✅ `xn--ccke4x` | ✅ 同 | 标签含 Katakana，A.7 满足 |
| `ソフト・ウェア` | ✅ `xn--cckhd0g9b3dun` | ✅ 同 | 含多个片假名 |
| `漢・字`（Han 夹中点） | ✅ `xn--vek488jjom` | ✅ 同 | Han 满足即可，**不要求中点两侧是汉字** |
| `か・な`（Hiragana） | ✅ `xn--u8j2c9v` | ✅ 同 | Hiragana 满足 |
| `a・ケ`（拉丁+中点+片假名） | ✅ `xn--a-9euvk` | ✅ 同 | 文字字符在中点**右侧、不相邻**也算——证明是整标签存在性 |
| `ア・a`（片假名+中点+拉丁） | ✅ `xn--a-eeu1m` | ✅ 同 | 同上 |
| `a・b`（纯拉丁） | ❌ contexto | ❌ 同 | `contexto` / **pos=2（U+30FB）**：`Codepoint U+30FB not allowed at position 2 in 'a·b'` |
| `・`（仅中点） | ❌ contexto | ❌ 同 | `contexto` / **pos=1（U+30FB）** |
| `가・나`（谚文） | ❌ contexto | ❌ 同 | `contexto` / **pos=2（U+30FB）**；Hangul 不在 {Hiragana,Katakana,Han} |
| `・ー`（U+30FB+U+30FC） | ❌ contexto | ❌ 同 | `contexto` / pos=1（中点）；U+30FC 是 Common，不能充数 |
| `ー・`（U+30FC+U+30FB） | ❌ contexto | ❌ 同 | `contexto` / pos=2（中点） |
| `、・。`（U+3001+U+30FB+U+3002，全日文标点） | ❌ `disallowed_codepoint` | ❌ `disallowed_codepoint` | 循环先遇 U+3001：`Codepoint U+3001 at position 1 of '、・。' not allowed`（`strict=True` 时 `text` 为完整三字符；默认 `encode` 把 U+3002 当分隔符，校验标签是 `'、・'`，消息为 `... position 1 of '、・' not allowed`）——**首个错误不是中点，A.7 根本没被评估到** |
| `ｱ・ｲ`（半角片假名 U+FF71/U+FF72 + U+30FB） | ❌ `disallowed_codepoint` | ✅ `xn--ccke4x` | 严格路径先报 `Codepoint U+FF71 at position 1 of 'ｱ・ｲ' not allowed`（半角假名 NFKC 不稳定→DISALLOWED，**位置不指向中点**）；UTS46 把 U+FF71→`ア` U+30A2、U+FF72→`イ` U+30A4 后与全角写法同 A-label |

CLI 批量严格校验的实际输出（成功行在 stdout，失败行在 stderr，进程退出码 1）：

```text
idna: encode failed for 'a·b': Codepoint U+00B7 not allowed at position 2 in 'a·b'
idna: encode failed for 'α·β': Codepoint U+00B7 not allowed at position 2 in 'α·β'
idna: encode failed for 'α͵': Codepoint U+0375 not allowed at position 2 in 'α͵'
idna: encode failed for '・': Codepoint U+30FB not allowed at position 1 in '・'
idna: encode failed for '가・나': Codepoint U+30FB not allowed at position 2 in '가・나'
# 成功（stdout）：l·l -> xn--ll-0ea；col·lectiu -> xn--collectiu-2pa；
#                 ͵α -> xn--wva4j；ア・イ -> xn--ccke4x
```

**对投诉的解释**：片假名中点本身是 IDNA2008 明确允许的 CONTEXTO 标点，但它的合法条件是"**整个标签里至少有一个真正的平假名/片假名/汉字字符**"。因此 `ア・イ`、`漢・字` 这类正常日文/中文名称稳定放行；而把它当通用分隔符夹在拉丁字母（`a・b`）、谚文（`가・나`）、或只有日文标点/长音符的标签里时稳定拒绝，错误位置精确指向中点。若客户用的是半角片假名，严格校验会先在半角字符上报错（位置不在中点），需要先做全角归一（UTS #46 即如此）。

---

## 4. 报错原因与字符位置是否真的指向标点 —— 总核查表

下表对每一类**被拒名称**给出实际异常（均在本仓库代码上运行取得；`pos` 为异常属性 `position`，1-based、相对于 `err.text` 标签）。最后一列专门回答"报错位置是否真的指向投诉的那个标点"。

| # | 被拒名称（示意） | 路径 | 异常类 / `code` | 消息给出的原因 | `codepoint` | `position` | 是否指向投诉标点 |
|---|---|---|---|---|---|---|---|
| 1 | `L·L`（加泰罗尼亚，大写 L 邻接） | 严格 | `InvalidCodepoint` / `disallowed_codepoint` | U+004C 在位置 1 不允许（大写 ASCII 属 Unstable→DISALLOWED） | U+004C | 1 | **否**——指向第一个大写 `L`；中点@2 的 A.3 未执行。UTS46 路径直接放行 |
| 2 | `L·l` | 严格 | `InvalidCodepoint` / `disallowed_codepoint` | 同上，首位 U+004C | U+004C | 1 | **否**（同上） |
| 3 | `l·L`（右邻大写） | 严格 | `InvalidCodepointContext` / `contexto` | U+00B7 在位置 2 不满足 A.3（右邻须为 U+006C，实为 U+004C） | U+00B7 | 2 | **是**——位置正是中点；根因在邻居大小写 |
| 4 | `barcelona·cat`（中点当通用分隔） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+00B7@10 不满足 A.3（邻居 `a`/`c`） | U+00B7 | 10 | **是** |
| 5 | `col·lectiu`（U+0387 冒充加泰中点） | 严格 | `IDNAError` / `not_nfc` | 标签必须是 NFC；未指明字符 | 无（`None`） | 无（`None`） | **否**——无位置；问题字符是 U+0387，但报错不点名。NFC/UTS46 后该名称合法 |
| 6 | `col‧lectiu`（U+2027 连字点） | 严格/UTS46 | `InvalidCodepoint` / `disallowed_codepoint` | U+2027@4 不允许 | U+2027 | 4 | **是**——指向那个形似中点的标点本身 |
| 7 | `αʹ`（希腊上数字符号原样） | 严格 | `IDNAError` / `not_nfc` | 标签必须是 NFC（U+0374 有规范分解） | 无 | 无 | **否**——NFC 整标签错误，无位置；归一为 U+02B9 后放行 |
| 8 | `α͵`（U+0375 在末尾） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+0375@2 不满足 A.4（After 越界） | U+0375 | 2 | **是** |
| 9 | `͵a`（U+0375 后随拉丁） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+0375@1 不满足 A.4（后随 Script 非 Greek） | U+0375 | 1 | **是** |
| 10 | `α·β`（希腊上句点） | 严格 | `IDNAError` / `not_nfc` | 标签必须是 NFC | 无 | 无 | **否**——无位置 |
| 11 | `α·β`（经 UTS46/NFC 后） | UTS46 | `InvalidCodepointContext` / `contexto` | U+00B7@2 不满足 A.3（邻居 α/β 非 `l`） | U+00B7（映射后） | 2 | **槽位是原 U+0387 的位置；报告码位变成归一目标 U+00B7**——算"位置指向标点、码位经过归一" |
| 12 | `α·β`（希腊字母夹中点） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+00B7@2 不满足 A.3 | U+00B7 | 2 | **是** |
| 13 | `a・b`（拉丁夹片假名中点） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+30FB@2 不满足 A.7（标签无 Hiragana/Katakana/Han） | U+30FB | 2 | **是** |
| 14 | `・`（仅中点） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+30FB@1 不满足 A.7 | U+30FB | 1 | **是** |
| 15 | `가・나`（谚文夹中点） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+30FB@2 不满足 A.7（Hangul 不计） | U+30FB | 2 | **是** |
| 16 | `・ー` / `ー・`（中点+长音符） | 严格/UTS46 | `InvalidCodepointContext` / `contexto` | U+30FB@1/@2 不满足 A.7（U+30FC 为 Common） | U+30FB | 1/2 | **是** |
| 17 | `、・。`（日文标点串） | 严格 | `InvalidCodepoint` / `disallowed_codepoint` | U+3001@1 不允许（第一个字符即非法） | U+3001 | 1 | **否**——指向顿号 `、`；中点@2 的 A.7 未评估 |
| 18 | `ｱ・ｲ`（半角片假名） | 严格 | `InvalidCodepoint` / `disallowed_codepoint` | U+FF71@1 不允许（半角假名不稳定） | U+FF71 | 1 | **否**——指向首个半角假名；UTS46 归一后放行 |

**位置语义的三个工程细节（对接客服系统/前端埋点时重要）：**

1. **坐标空间**：`position` 是 Python 字符串的**码点下标（1-based）**，不是 UTF-16 码元也不是字节偏移；本报告所有目标字符都在 BMP，三者数值一致，但含 emoji/扩展平面字符时需注意。
2. **作用域是 label 不是整个域名**：`check_label/alabel` 的 `text` 是单个标签；`idna.encode` 先按 `.`（默认还按 U+3002/U+FF0E/U+FF61）切分。对 `α·β.gr` 这类域名，异常 `text='α·β'`、`position=2` 是标签内位置；若客服系统要在整串里高亮，需要加上该标签在域名中的起始偏移。默认切分还意味着 **U+3002 `。` 会被当作标签分隔符**（表 #17 的消息文本因此变短），用 `encode(..., strict=True)` 则只认 U+002E。
3. **错误属性与消息自洽且有测试守护**：`tests/test_idna_errors.py:22-24` 明确用 `idna.alabel("a\xb7b")` 断言 `(text="a·b", codepoint=0xB7, position=2)`，并在 `:44-53` 对全部用例断言 `err.text[err.position-1] == err.codepoint` 以及消息中 `position N` 与属性一致。结构类错误（空标签、连字符、超长、`not_nfc` 等）的 `text/codepoint/position` 为 `None`（`tests/test_idna_errors.py:117-133`）。

---

## 5. "哪些只看紧邻字符、哪些看整个标签文字系统"——判据总结

```text
对一个 CONTEXTO 标点 cp，RFC 5892 Appendix A 的规则视野只有三种：

A.3 U+00B7  ── 局部邻接（码位字面量）
                仅需 Before(cp)==U+006C 且 After(cp)==U+006C
                → 与标签用什么文字系统无关，与标点在标签中的整体位置无关
                  （只要不在首尾）。

A.4 U+0375  ── 局部邻接 + 单字符脚本属性
                仅需 Script(After(cp)) == Greek（越界=Undefined→False）
A.5 U+05F3 / A.6 U+05F4 ── 同上但看 Script(Before(cp)) == Hebrew

A.7 U+30FB  ── 全局脚本存在性
                对标签内所有字符求 Script，只要存在一个
                Script ∈ {Hiragana, Katakana, Han} 即 True
                → 文字条件由“整个标签用到的脚本”满足，
                  不要求该文字字符紧邻中点，也不要求所有字符同脚本
                  （实测 'a・ケ'、'ア・a' 均通过）。

A.8/A.9 U+0660-69 / U+06F0-F9 ── 全局码位集合互斥（与本次三类投诉无关，
                但同属“看整个标签”的 CONTEXTO 规则）。
```

而"**什么样的字符才算满足条件的文字**"这一问题，在本库中有明确、可审计的答案：

- 不是"看起来像日文/希腊文"，也不是 Unicode General_Category 为字母（U+30FC 长音符 GC=Lm 却因 Script=Common 而**不能**满足 A.7；U+0374 GC=Lm 却 Script=Common 且 IDNA 表 DISALLOWED）；
- 而是该码位在**随库发布的 `idnadata.scripts` 范围表**中（该表由 `tools/idna-data` 从指定版本 Unicode 的 `Scripts.txt` 逐码位展开、合并连续段为打包整数；当前为 Unicode 18.0.0）命中对应脚本段；
- 五个受上下文规则影响的脚本是生成器里的 `CONTEXT_SCRIPTS = ["Greek", "Han", "Hebrew", "Hiragana", "Katakana"]`（`tools/idna-data:18`）；
- 标点自身的 Script 归属以 `Scripts.txt` 为准：本次三类标点中 **U+00B7、U+0374、U+0387、U+30FB 以及 U+30FC 都是 Common**，只有 **U+0375 是 Greek**。这与 RFC 5892 写作时（Unicode 5.2/6.0）的归属一致（已比对 Unicode 6.0.0 与 15.0.0 的 `Scripts.txt`，这几个码位条目未变），所以规则语义在数据版本升级中稳定；但未来若 Unicode 调整某字符 Script，本库重新生成的数据会改变 A.4/A.7 的判定，排查时应以实际加载的 `idna.unicode_version` 和 `idnadata.scripts` 为准。

---

## 6. 给注册前台/客服的统一处置建议

1. **统一输入管线，消除"有时拒有时放"的路径差**。建议注册校验固定为一条确定性管线：
   `原始字符串 → NFC 规范化 →（可选但建议与主流浏览器一致）UTS #46 映射（其输出已含 NFC 与大小写折叠）→ idna.check_label / idna.encode(uts46=False 或 True，全系统统一)`。
   若业务要严格遵循 IDNA2008（RFC 5891/5892），则不要在校验前做大小写折叠，但应在**入口先做 NFC** 并对 `not_nfc` 自动归一后重试，而不是把 NFC 错误直接抛给客户；若选择 UTS #46（本库 CLI 与多数 URL/浏览器栈的默认），则大写、U+0374、U+0387、半角假名会被映射，需知道映射后仍会执行同一套 CONTEXTO 规则。
2. **错误展示使用结构化属性而非解析文案**：捕获 `idna.IDNAError` 的 `code`/`codepoint`/`position`/`text`，把 `code="contexto"` 映射为"该标点在当前上下文不满足 IDNA2008 上下文规则"，并用 `position` 在**标签内**高亮对应字符（注意第 4 节的三种位置偏差：`not_nfc` 无位置；首个其他非法字符会抢先；UTS46 后 codepoint 可能是归一目标）。客服话术应要求客户提供原始名称（或码位），不能只凭字形判断。
3. **三类名称的标准写法**：
   - 加泰罗尼亚语：中点只用 **U+00B7** 且构成 **小写 `l·l`**（如 `col·lectiu` → `xn--collectiu-2pa`；`l·l` → `xn--ll-0ea`）。`L·L` 等大写形式请先小写化；U+0387/U+2027 应替换或经 NFC 转换。
   - 希腊语：上数字符号 ʹ 建议使用 **U+02B9** 或依赖 NFC/UTS46 归一（`αʹ` → `xn--jqa90c`）；下数字符号 **U+0375 必须置于希腊字母之前**（`͵α` → `xn--wva4j`）；**U+0387 上句点在希腊文语境下无合法 IDNA 形态**（归一为 U+00B7 后只接受 `l·l`），应引导客户改用其他分隔/命名方式。
   - 日语：片假名中点 **U+30FB** 可用，但标签内必须含至少一个平假名/片假名/汉字（`ア・イ` → `xn--ccke4x`；`漢・字` → `xn--vek488jjom`）；半角假名先转全角；纯拉丁/谚文/日文标点+中点会被拒。
4. **区分 IDNA 底线与注册局政策**：以上是 IDNA2008/UTS #46 层面的统一判定；`.cat`、`.gr`、`.jp` 等注册局可能另有字符集、语言和预校验规则（部分注册局对加泰中点、希腊标点有自己的接受策略）。本次投诉中"同一字符串在不同前台结果不同"若发生在同一套库、同一参数下则不可能（规则是确定性的，且有 6416 个测试背书）；差异一定来自**输入码位/规范化程度/校验入口（strict vs UTS46）/库与 Unicode 版本**之一，可按本报告的矩阵逐项比对复现。

---

## 7. 复现方式与证据清单

```bash
# 在仓库根目录 /srv/fb2/mei8085/0919-idna-3-ef93c008
python3 task-probes/probe_context.py | tee task-probes/probe-output.txt
# 脚本通过 sys.path 指向仓库根，导入的就是本工作区的 idna 3.21（Unicode 18.0.0 数据表）

# 仓库自带测试（上下文规则编号测试在 tests/test_idna.py::test_valid_contexto，
# 错误位置契约在 tests/test_idna_errors.py）
python3 -m pytest tests/test_idna.py tests/test_idna_errors.py \
  tests/test_idna_uts46.py tests/test_idna_cli.py tests/test_idna_codec.py -q
# 结果：6416 passed, 54 subtests passed in 4.79s

# CLI 对照（--strict 为纯 IDNA2008；不带 --strict 默认 UTS #46）
python3 -m idna --strict 'a·b'          # stderr: Codepoint U+00B7 not allowed at position 2 ...
python3 -m idna 'L·L'                    # stdout: xn--ll-0ea（UTS46 小写化后放行）
```

证据文件（均在工作区内）：

- `task-probes/probe_context.py` —— 27 个代表性标签 + 5 个完整域名的探针；目标标点全部以显式码位别名构造并带 `assert ord(...) == 0x....` 校验，杜绝 U+00B7/U+0387、U+0374/U+02B9 同形混淆；
- `task-probes/probe-output.txt` —— 每个用例的逐码位表（位置/码位/GC/IDNA 类/Script 命中/NFC 映射）、`valid_contexto` 布尔结果、四条路径（`check_label`、`encode` 默认、`encode(uts46=True)`、`uts46_remap`）的完整结果与异常属性；
- `task-probes/rfc5892.txt` —— RFC 5892 全文（引用行：§2.5 LDH `:354-356`；§3 算法 `:532-542`；CONTEXTO 例外表 `:399-428`；A.3 `:866-884`；A.4 `:903-918`；A.7 `:976-998`；附录 B 大写 ASCII 段 `:1091`）；
- `task-probes/Scripts-18.txt`、`task-probes/Scripts-15.0.0.txt`、`task-probes/Scripts-6.0.0.txt` —— 对应 Unicode 版本的 `Scripts.txt`，用于核对 Script 归属与版本稳定性。

关键代码索引：

| 内容 | 位置 |
|---|---|
| CONTEXTO 四条规则实现（U+00B7 / U+0375 / U+05F3-U+05F4 / U+30FB / 阿拉伯数字） | `idna/core.py:393-439` |
| 逐码位分派与 `contexto`/`disallowed_codepoint` 异常（含 position） | `idna/core.py:482-521` |
| NFC 校验（`not_nfc`，无位置） | `idna/core.py:327-336` |
| `IDNAError` 的 `code/text/codepoint/position` 契约 | `idna/core.py:71-107` |
| Script 范围查询 | `idna/core.py:129-130` + `idna/idnadata.py`（`scripts` 字典，文件头 `__version__ = "18.0.0"`） |
| UTS #46 映射与 `encode(uts46=...)` | `idna/core.py:639-800`；`idna/uts46data.py` |
| CLI 默认 UTS46 / `--strict` | `idna/cli.py:113`、`idna/cli.py:84-95` |
| 码位分类算法与 CONTEXTO 例外表的生成源 | `tools/idna-data:29-71`、`tools/idna-data:458-480`、`tools/idna-data:266-279` |
| 规则编号与预期布尔值（A.3–A.9） | `tests/test_idna.py:258-309` |
| 错误位置/码位自洽性测试 | `tests/test_idna_errors.py:16-53`、`:117-133` |

---

*本报告所有判定均可由上述脚本与命令在当前工作区复现；报告中的示例名称为按投诉描述构造的代表性标签（其中 `l·l`、`col·lectiu`、`ア・イ`、`漢・字`、`か・な` 为真实语言中存在的写法/词），规则为确定性码位判定，结论适用于任意包含这些码位的注册名称。*
