"""Differential audit: workspace idna.check_bidi / idna.alabel vs a literal
implementation of the six conditions of RFC 5893 section 2.

The RFC checker is independent (only stdlib unicodedata) and reports the
violated condition numbers plus the canonical rejection position implied by
the rule text. We then enumerate targeted corpora and random labels and
collect every category where the library ACCEPTS something the RFC rule
rejects, and verify the library's reported positions.
"""
from __future__ import annotations

import random
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, "/srv/fb2/mei8085/0905-idna-1-c2591d84")
import idna  # noqa: E402
from idna.core import IDNAError  # noqa: E402

RTL_FIRST = {"R", "AL"}
RTL_ANY = {"R", "AL", "AN"}
RTL_ALLOWED = {"R", "AL", "AN", "EN", "ES", "CS", "ET", "ON", "BN", "NSM"}
RTL_END = {"R", "AL", "EN", "AN"}
LTR_ALLOWED = {"L", "EN", "ES", "CS", "ET", "ON", "BN", "NSM"}
LTR_END = {"L", "EN"}


def dirs_of(label: str) -> list[str]:
    return [unicodedata.bidirectional(c) for c in label]


def rfc6_judge(label: str):
    """Return (violations, canonical).

    violations: sorted list of RFC condition numbers violated under the
    literal six-condition rule applied to this label.
    canonical: dict with the rule's implied rejection point(s).
    """
    d = dirs_of(label)
    n = len(d)
    if any(x == "" for x in d):
        return ["unknown"], {}
    violations: list[int] = []
    canon: dict = {}
    first = d[0]
    if first not in ("L", "R", "AL"):
        violations.append(1)
        canon["rule1_pos"] = 1
        # Condition 1 failure means the RTL/LTR branch is undefined; the
        # remaining conditions are only meaningful once branch is chosen.
        return violations, canon
    rtl = first in RTL_FIRST
    if rtl:
        bad = [i + 1 for i, x in enumerate(d) if x not in RTL_ALLOWED]
        if bad:
            violations.append(2)
            canon["rule2_pos"] = bad[0]
        j = n - 1
        while j >= 0 and d[j] == "NSM":
            j -= 1
        if j < 0 or d[j] not in RTL_END:
            violations.append(3)
            canon["rule3_base_pos"] = j + 1 if j >= 0 else n
        if ("EN" in d) and ("AN" in d):
            # first position at which the second numeric class appears
            first_num = d[[i for i, x in enumerate(d) if x in ("EN", "AN")][0]]
            for i, x in enumerate(d):
                if x in ("EN", "AN") and x != first_num:
                    canon["rule4_pos"] = i + 1
                    break
            violations.append(4)
    else:
        bad = [i + 1 for i, x in enumerate(d) if x not in LTR_ALLOWED]
        if bad:
            violations.append(5)
            canon["rule5_pos"] = bad[0]
        j = n - 1
        while j >= 0 and d[j] == "NSM":
            j -= 1
        if j < 0 or d[j] not in LTR_END:
            violations.append(6)
            canon["rule6_base_pos"] = j + 1 if j >= 0 else n
    return violations, canon


def lib_bidi(label: str):
    try:
        idna.check_bidi(label)
        return ("accept", None, None, None)
    except IDNAError as e:
        return ("reject", e.code, e.position, e.codepoint)


def lib_alabel(label: str):
    try:
        idna.alabel(label)
        return ("accept", None, None, None)
    except IDNAError as e:
        return ("reject", e.code, e.position, e.codepoint)
    except Exception as e:  # noqa: BLE001
        return ("other", type(e).__name__, None, None)


# ---- corpus -----------------------------------------------------------------

HEBREW_LETTERS = "אבגדהוזחטיכלמנסעפצקרשת" + "םןףץ"
HEBREW_MARKS_PUNCT = "ְֱֲֳִֵֶַָֻֽ֑֖֛֢֣֤֥֦֧֪֚֭֮֒֓֔֕֗֘֙֜֝֞֟֠֡֨֩֫֬֯־ֿ׀ׁׂ׃ׅׄ׆ׇ׳״"
ARABIC_LETTERS = "ءابتثجحخدذرزسشصضطظعغفقكلمنهوي" + "ۀە"
ARABIC_MARKS = "ٰٱۣۖۗۘۙۚۛۜ۟۠ۡۢۤۥۦۧۨ۩ًٌٍَُِّْ۪ۭ۫۬ٓٔٗ"
DIGITS = "0123456789" + "٠١٢٣٤٥٦٧٨٩" + "۰۱۲۳۴۵۶۷۸۹" + "৴৵৶৷৸৹" + "૦૧૨૩૪૫૬૭૮૯"
PUNCT = "-,.$%+!?/:;()@&#*_=~'\" " + "·・͵‌‍"
LATIN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
CJK = "あいうえおアイウエオ漢字"

ALPHABET = HEBREW_LETTERS + HEBREW_MARKS_PUNCT + ARABIC_LETTERS + ARABIC_MARKS + DIGITS + PUNCT + LATIN + CJK

single_cps = list(range(0x20, 0x7F))
for lo, hi in [(0x0590, 0x08FF), (0x0600, 0x06FF), (0x0700, 0x074F), (0x0750, 0x077F),
               (0x0780, 0x07BF), (0x07C0, 0x07FF), (0x0800, 0x083F), (0x08A0, 0x08FF),
               (0x09E6, 0x09EF), (0x0AE6, 0x0AEF), (0x3040, 0x30FF), (0x6F22, 0x6F22)]:
    single_cps.extend(range(lo, hi + 1))

corpus: list[str] = []
seen = set()


def add(s: str):
    if s not in seen and 1 <= len(s) <= 12:
        seen.add(s)
        corpus.append(s)


for cp in single_cps:
    add(chr(cp))
for a in ALPHABET:
    add(a)
    for b in ALPHABET:
        add(a + b)
# targeted 3-char combos over a reduced high-signal alphabet
REDUCED = "אבשת" + "אا" + "ִً" + "-!·・" + "0٠۰" + "a"
for a in REDUCED:
    for b in REDUCED:
        for c in REDUCED:
            add(a + b + c)
# random fuzz
rng = random.Random(20261207)
WEIGHTED = (
    list("אבגדex") * 6
    + list("ابتمن") * 6
    + list("ִָּً") * 4
    + list("0123456789") * 3
    + list("٠١٢٣٤٥٦٧٨٩") * 3
    + list("۰۱۲۳۴۵۶۷۸۹") * 3
    + list("-!,·・ ") * 3
    + list("abc") * 2
)
for _ in range(120000):
    L = rng.randint(1, 8)
    add("".join(rng.choice(WEIGHTED) for _ in range(L)))

print(f"corpus size: {len(corpus)}")

false_accept_bidi = Counter()   # (rfc violations tuple, lib code outcome) -> examples
false_accept_alabel = Counter()
examples_fa_bidi = defaultdict(list)
examples_fa_alabel = defaultdict(list)
verifier_mismatches = []
code_to_rule = {
    "bidi_rule_1": 1, "bidi_rule_2": 2, "bidi_rule_3": 3, "bidi_rule_4": 4,
    "bidi_rule_5": 5, "bidi_rule_6": 6,
}
stats = Counter()

for label in corpus:
    violations, canon = rfc6_judge(label)
    lb = lib_bidi(label)
    la = lib_alabel(label)
    stats["total"] += 1
    if violations:
        stats["rfc_rejects"] += 1
    if lb[0] == "accept":
        stats["lib_bidi_accept"] += 1
        if violations:
            key = tuple(violations)
            false_accept_bidi[key] += 1
            if len(examples_fa_bidi[key]) < 12:
                examples_fa_bidi[key].append(label)
    else:
        stats["lib_bidi_reject"] += 1
        # verify code <-> condition and position semantics when the library
        # reports a bidi_rule_* code.
        code, pos, cp = lb[1], lb[2], lb[3]
        if code in code_to_rule:
            rule = code_to_rule[code]
            if rule not in violations:
                verifier_mismatches.append(("code-rule mismatch", label, code, pos, violations, canon))
            expected_pos_key = {1: "rule1_pos", 2: "rule2_pos", 3: "rule3_base_pos",
                                4: "rule4_pos", 5: "rule5_pos", 6: "rule6_base_pos"}[rule]
            if expected_pos_key in canon and pos != canon[expected_pos_key]:
                verifier_mismatches.append(("position mismatch", label, code, pos,
                                             canon[expected_pos_key], violations, canon))
            if cp is not None and pos is not None and ord(label[pos - 1]) != cp:
                verifier_mismatches.append(("cp/pos mismatch", label, code, pos, hex(cp)))
    if la[0] == "accept":
        stats["lib_alabel_accept"] += 1
        if violations:
            key = tuple(violations)
            false_accept_alabel[key] += 1
            if len(examples_fa_alabel[key]) < 20:
                examples_fa_alabel[key].append((label, lb[1]))
    elif la[0] == "reject":
        stats["lib_alabel_reject"] += 1
    else:
        stats["lib_alabel_other"] += 1

print("stats:", dict(stats))
print("\n=== library check_bidi ACCEPTS but literal RFC6 rejects (by violated conds) ===")
for key, cnt in sorted(false_accept_bidi.items(), key=lambda kv: -kv[1]):
    print(f"conds {key}: {cnt} labels; examples:")
    for s in examples_fa_bidi[key][:12]:
        print("   ", repr(s), "->", " ".join(f"U+{ord(c):04X}/{unicodedata.bidirectional(c)}" for c in s))
print("\n=== library alabel ACCEPTS but literal RFC6 rejects (by violated conds) ===")
for key, cnt in sorted(false_accept_alabel.items(), key=lambda kv: -kv[1]):
    print(f"conds {key}: {cnt} labels; examples [(label, check_bidi code)]:")
    for s, bcode in examples_fa_alabel[key][:20]:
        print("   ", repr(s), "bidi=", bcode, "->",
              " ".join(f"U+{ord(c):04X}:{unicodedata.bidirectional(c)}" for c in s))
print("\n=== position/code verification mismatches:", len(verifier_mismatches), "===")
for m in verifier_mismatches[:40]:
    print(m)
