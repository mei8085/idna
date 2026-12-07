# A-label 接收判定证据链复盘

对象：本仓库 `idna` 库 3.21（idnadata 基于 Unicode 18.0.0），核心入口 `idna/core.py` 的
`ulabel()`（单标签）与 `decode()`（整域名，逐标签调 `ulabel`）。所有行号对应
`task/927` 分支当前代码，行为均经实测验证。

## 0. 判定流水线：库收到一个 `xn--` 标签后依次做了什么

`ulabel()`（`idna/core.py:560-610`）的判定顺序，每一步都是**放行的必要条件**：

| # | 判定 | 位置 | 失败时的 `err.code` |
|---|------|------|---------------------|
| 1 | 输入总长 ≤ 1024（防御性上限，**不是** DNS 的 63 字节限制） | core.py:574 | `input_too_long` |
| 2 | 必须是纯 ASCII（bytes 含非 ASCII 直接拒；str 含非 ASCII 则**不按 A-label 处理**，改走 U-label 路径只做 `check_label`） | core.py:576-585 | `invalid_ascii` |
| 3 | 整体转小写（`label_bytes.lower()`）——大小写在进入后续所有判定**之前**就被抹平 | core.py:587 | — |
| 4 | 有 `xn--` 前缀才进入 A-label 流程；空前载荷、载荷以 `-` 结尾直接拒 | core.py:588-593 | `invalid_alabel` |
| 5 | **Punycode 解码**：`label_bytes.decode("punycode")` | core.py:598-601 | `invalid_alabel` |
| 6 | **规范性复验**：把解出的 U-label 重新 Punycode 编码，必须逐字节等于（已小写化的）输入，否则拒 | core.py:602-608 | `non_canonical_alabel` |
| 7 | **U-label 复验**：对解出的标签跑 `check_label`（core.py:442-523）：长度 ≤254 字符、NFC、连字符规则（首尾不得为 `-`、3/4 位不得同时为 `-`）、不得以前导组合符开头、逐码点查 RFC 5892 的 PVALID/CONTEXTJ/CONTEXTO 表、RFC 5893 Bidi 规则 | core.py:609 | `label_too_long` / `not_nfc` / `hyphen_*` / `leading_combiner` / `disallowed_codepoint` / `contextj` / `contexto` / `bidi_rule_*` 等 |

无 `xn--` 前缀的纯 ASCII 标签走 `check_label` 的 LDH 快路径（core.py:469-470，
`_ldh_label_re`），不经过 5-7 步。

`decode()`（core.py:803-869）在此基础上只做整域层面的两件事：总长 ≤253/254
字符（`domain_too_long`）、空标签拒绝（`empty_label`）。**注意 `display=True`
时第 5-7 步任何失败都被吞掉，原样（小写化后）返回 `xn--` 原文**（core.py:858-861）
——这是"解码给人看"的旁路，不是判定。

## 1. 两道关卡各自证明什么、证明不了什么

### 1.1 "解码成功"（第 5 步通过）证明的

- 载荷是**语法上合法的 Punycode**，能映射到某个 Unicode 字符串。
- 配合第 4 步：载荷非空、不以 `-` 结尾（后者顺带排除了"解码结果是纯 ASCII"
  的情形，因为纯 ASCII 的 Punycode 编码必以 `-` 结尾）。

### 1.1.1 "解码成功"证明不了的

- **证明不了拼写唯一**。Punycode 对同一 U-label 存在非规范拼写，例如
  `xn---bbk` 能解码出与 `xn--bbk` 相同的 U-label（RFC 5890 §2.3.2.1 的
  "fake A-label"）。只解码不复验，两个不同的线上字节串会显示成同一个名字。
  这正是第 6 步存在的理由——本库实测：`ulabel(b"xn---bbk")` 报
  `non_canonical_alabel`。
- **证明不了解出的东西是域名**。Punycode 可编码任意 Unicode；`xn--n3h`
  解出 `☃`（U+2603，IDNA2008 DISALLOWED），解码本身毫无障碍。
- **证明不了任何 IDNA2008 性质**：NFC、Bidi、上下文规则、码点是否已分配，
  解码一步都不看。

### 1.2 "标签复验通过"（第 6+7 步通过）证明的

第 6 步（规范性）+ 第 7 步（`check_label`）都过后，可以断言：

- 该 A-label 是其 U-label 的**唯一规范拼写**：`alabel(ulabel(a)) == a.lower()`，
  往返封闭。不同字节串不会塌缩到同一 U-label，同一 U-label 也不会有第二个
  能被本库接受的 A-label。**这是能拿它当"键"的最重要一条性质。**
- 解出的 U-label 在**本库内置的 Unicode 18.0.0 表**下满足 IDNA2008 的全部
  单标签规则（RFC 5891 §4.2.3 + 5892 码点表 + 5893 Bidi）。
- 大小写已归一：接受的键一定是小写形式。

### 1.2.1 "复验通过"证明不了的（实测确认）

- **证明不了它是合法的线上 DNS 标签**。`ulabel`/`decode` 全程不查 A-label 的
  63 字节上限（RFC 1035/5891 §4.2.4），只查 1024 的防御上限。实测：76 字节的
  `xn--wgvaaaaaaaaa...`（解出 60 个日文字符）被 `ulabel` 和 `decode` 接受，
  而同一 U-label 走 `alabel()` 编码方向会报 `label_too_long`。**收/发两个方向
  的接受集不对称**：库永远不会*发出*这样的标签，却会*收下*它。
- **证明不了整域合规**。`ulabel` 是单标签视角；`decode` 虽查整域 253 字符，
  但那是**字符数**不是线上字节数，也不逐标签查 63 字节。
- **证明不了注册局策略**。IDNA2008 有效 ≠ 任何 TLD 注册局允许注册（注册局
  还有自己的允许字符集、混合文字限制、变体规则）。
- **证明不了"不是仿冒"**。验证是纯句法的：全西里尔拼出的 `аррӏе`
  （`xn--pple-43d` 一类）与拉丁 `apple` 视觉不可区分，照样全部通过。
  同形异义（confusable/homoglyph）不在 IDNA2008 的管辖范围。
- **证明不了跨版本一致**。判定依赖本库的 Unicode 18.0.0 码点表和运行时
  `unicodedata`（NFC、Bidi 分类）。对端若用别的 Unicode 版本，同一个
  A-label 可能一边有效一边 UNASSIGNED。
- **证明不了"这是 A-label 而非 U-label"的输入形态**。str 类型且含非 ASCII
  的输入在 core.py:576-581 被静默当作 U-label 处理——同一个策略键若以
  U-label（UTF-8）和 A-label 两种形态到达，走的是**不同的判定路径**
  （U-label 路径没有规范性和 Punycode 检查）。

## 2. 网关要放行并拿它当策略比对的键，还缺哪些证据

库给的是"单个标签在 IDNA2008 下句法有效且拼写规范"。从"库接受"到"网关可以
放行并入库当键"，至少还缺以下证据，每条都对应一类会混进来的名字：

1. **线上格式证据：每个 A-label ≤ 63 字节、整域 ≤ 253 字节（按线上字节数）。**
   库不查（见 1.2.1 第一条）。缺了它：放进来的名字在真实 DNS 里**不可解析**，
   策略库里的键与解析器看到的名字对不上——网关放行了一个根本不存在的名字，
   而同名（截断/拒绝后）的另一条流可能绕过策略。

2. **键的规范化证据：键必须取自 `ulabel` 成功后的规范形式（小写 A-label
   或其 U-label），且 U/A 两种输入形态归一到同一键空间。**
   缺了它：`XN--MNCHEN-3YA`、`xn--mnchen-3ya`、`münchen` 会成为三个不同的
   键；若网关自己只做 Punycode 解码而跳过第 6 步（例如直接用
   `bytes.decode('punycode')` 或某些语言的标准库），`xn---bbk` 这类
   fake A-label 会以**第二个线上身份**解出与 `xn--bbk` 相同的显示名——
   黑名单按规范拼写封锁，攻击者换非规范拼写即可绕过，日志里两个名字
   显示得一模一样（这正是复盘里"记录很难分辨"的来源之一）。

3. **判定路径证据：确认走的是本库（IDNA2008），不是 Python 标准库的
   `idna` codec（IDNA2003）。** 实测：`b"xn--n3h"` 在 stdlib 下解出 `☃`
   直接放行，本库拒绝；`b"xn--fa-hia"`（faß）stdlib 因往返失败拒绝，
   本库接受。缺了它：同一个名字在网关前后两跳被不同标准判定，ß/ss、
   ZWJ、映射字符等差异点会系统性漏过或误杀。

4. **展示路径与放行路径分离的证据：`decode(display=True)` 的输出绝不能
   回灌进策略判定。** display 模式对非法 `xn--` 标签原样放行（实测
   `xn--`、`xn--a!b`、`xn---bbk`、解出 DISALLOWED 码点的标签全部透传）。
   缺了它：管理界面"能显示"被误当作"曾通过校验"，复盘时三类输入
   （坏载荷 / 解码有效但 IDNA 无效 / 正常）在日志里全部长成一个样。

5. **注册局/业务策略证据：IDNA 有效只是入场券。** 缺了它：句法完全合法的
   同形异义名（西里尔/希腊字母拼出的知名品牌）、注册局不允许的混合文字
   标签、未在目标 zone 分配的名字，全部以"完全正常"的身份进入策略比对。
   这类名字在库的视角下与正常名字**不可区分**，必须在库之外补
   confusable 检测（如 Unicode 的 confusables 表）和注册局策略表。

6. **版本基线证据：记录判定所用的库版本与 Unicode 表版本。** 缺了它：
   升级库或 Python 后，历史日志里"合法/非法"的结论无法复现，同一名字
   前后判定漂移时无法区分是输入问题还是基线问题。

### 落地建议（给网关的两条硬规则）

- 放行条件 = `ulabel` 成功 **且** `valid_label_length(alabel_bytes)` 为真
  **且** 整域字节长度合规；策略键统一存 `alabel(ulabel(x))` 的输出
  （即小写规范 A-label），U-label 形态的输入先归一再比对。
- 日志必须记录拒绝时的 `IDNAError.code`（库已提供机器可读字段，
  core.py:40-68）：`invalid_alabel`/`non_canonical_alabel` 对应
  "载荷不合法"，`not_nfc`/`disallowed_codepoint`/`bidi_rule_*` 等对应
  "能解码但不符合 IDNA2008"，无异常才是"完全正常"。三类输入由此在
  记录层面可直接区分，不需要事后靠肉眼分辨主机名形态。
