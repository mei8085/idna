"""Focused taxonomy of library-accept vs RFC5893-six-rule-reject categories,
restricted to Hebrew/Arabic registration-like labels and whole-domain proofs.
"""
from __future__ import annotations

import sys
import unicodedata
from collections import defaultdict

sys.path.insert(0, "/srv/fb2/mei8085/0905-idna-1-c2591d84")
import idna  # noqa: E402
from idna import core  # noqa: E402
from idna.core import IDNAError  # noqa: E402
from diff_rfc5893 import rfc6_judge  # reuse independent checker  # noqa: E402

# --- gate classification helpers -------------------------------------------

def gate_path(label: str) -> str:
    """Which early gate in check_label would short-circuit / where bidi is skipped."""
    if core._ldh_label_re.match(label):
        return "LDH-early-return (check_label line 469)"
    # replicate the class scan to see if every cp is PVALID/CONTEXT*
    for pos, cp in enumerate(label):
        v = ord(cp)
        if core.intranges_contain(v, core.idnadata.codepoint_classes["PVALID"]):
            continue
        if core.intranges_contain(v, core.idnadata.codepoint_classes["CONTEXTJ"]):
            return f"CONTEXTJ at {pos+1}"
        if core.intranges_contain(v, core.idnadata.codepoint_classes["CONTEXTO"]):
            return f"CONTEXTO at {pos+1}"
        return f"DISALLOWED at {pos+1}"
    return "codepoint-loop-passed -> check_bidi(default)"


def cp_class(cp: int) -> str:
    for name in ("PVALID", "CONTEXTJ", "CONTEXTO", "DISALLOWED", "UNASSIGNED"):
        try:
            if core.intranges_contain(cp, core.idnadata.codepoint_classes[name]):
                return name
        except KeyError:
            pass
    return "?"


# --- targeted registration-like corpus --------------------------------------

HE = list("אבגדהוזחטיכלמנסעפצקרשת")
HE_MARK = list("ְִֵֶַָֻֽ֑֣֥֯") + ["ְ", "ִ", "ׁ", "ׂ", "ׇ"]
HE_PUNCT = ["־", "׀", "׃", "׳", "״"]
AR = list("ابتثجحخدذرزسشصضطظعغفقكلمنهوي")
AR_MARK = ["ً", "ٌ", "ٍ", "َ", "ُ", "ِ", "ّ", "ْ", "ٰ", "ؐ", "ۖ"]
DIG = list("0123456789") + ["٠", "١", "٢", "٣", "٤", "٥", "٦", "٧", "٨", "٩"] + \
       ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"]
NEUT = ["-", "!", "·", "・", ".", "_"]
LAT = ["a", "b", "x", "e"]

pool = HE + HE_MARK + HE_PUNCT + AR + AR_MARK + DIG + NEUT + LAT
# dedup preserve order
pool = list(dict.fromkeys(pool))

labels = set()
for c in pool:
    labels.add(c)
for a in pool:
    for b in pool:
        labels.add(a + b)
# length-3 over a high-signal subset
sub = HE[:6] + AR[:6] + HE_MARK[:4] + AR_MARK[:4] + DIG[:4] + DIG[10:14] + DIG[20:24] + NEUT[:4] + LAT[:2]
sub = list(dict.fromkeys(sub))
for a in sub:
    for b in sub:
        for c in sub:
            labels.add(a + b + c)
# full Hebrew/Arabic block single codepoints
for lo, hi in [(0x0590, 0x05FF), (0x0600, 0x06FF), (0x0700, 0x074F), (0x0750, 0x077F),
               (0x0780, 0x07BF), (0x07C0, 0x07FF), (0x0800, 0x083F), (0x08A0, 0x08FF)]:
    for cp in range(lo, hi + 1):
        labels.add(chr(cp))

print(f"taxonomy corpus: {len(labels)} labels; pool={len(pool)}")

buckets = defaultdict(list)
for label in sorted(labels):
    violations, canon = rfc6_judge(label)
    if not violations:
        continue
    try:
        encoded = idna.alabel(label)
        accepted = True
        err = None
    except IDNAError as e:
        accepted = False
        encoded = None
        err = (e.code, e.position)
    if not accepted:
        continue
    d = [unicodedata.bidirectional(c) for c in label]
    first_dir = d[0]
    j = len(d) - 1
    while j >= 0 and d[j] == "NSM":
        j -= 1
    last_base_dir = d[j] if j >= 0 else "<all-NSM>"
    key = (tuple(violations), first_dir, last_base_dir, core._ldh_label_re.match(label) is not None)
    buckets[key].append((label, encoded.decode("ascii") if encoded else None, gate_path(label)))

print("\n=== ACCEPTED BY alabel BUT RFC6 VIOLATED — buckets ===")
for key, items in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
    viols, first_dir, last_base, is_ldh = key
    print(f"\n--- violations={viols} first_dir={first_dir} last_nonNSM_dir={last_base} ldh_shortcut={is_ldh} count={len(items)}")
    seen_examples = set()
    shown = 0
    for label, acase, path in items:
        sig = "".join(unicodedata.bidirectional(c) for c in label)
        if sig in seen_examples:
            continue
        seen_examples.add(sig)
        print(f"    {label!r:18s} dirs=[{sig:20s}] alabel={acase:24s} via {path}")
        print(f"        codepoint classes: " + " ".join(f"U+{ord(c):04X}:{cp_class(ord(c))}" for c in label))
        shown += 1
        if shown >= 10:
            break

# --- end-to-end domain proofs ------------------------------------------------

print("\n=== END-TO-END idna.encode proofs (domains containing an RTL label) ===")
proofs = [
    ("RTL label then ASCII digit-leading LDH sibling", "א.123.example"),
    ("Arabic RTL then digit-leading LDH", "مثال.999.com"),
    ("digit-leading Ext-AI sole registrant + Arabic sibling", "۱.مثال"),
    ("Latin+hyphen+Hebrew-mark ending ES base + Hebrew sibling", "א.a-ִ.com"),
    ("Kana middot ON ending sibling + Arabic RTL", "ا.あ・.com"),
    ("Hebrew mark-only label starting EN digit + Hebrew sibling", "א.0ִ.com"),
    ("control: proper Hebrew registration", "שלום.א"),
    ("control: mixed numeral systems must fail", "א0١ב.com"),
]
for name, dom in proofs:
    try:
        out = idna.encode(dom)
        print(f"ACCEPT  {name:60s} {dom!r} -> {out.decode()}")
    except IDNAError as e:
        print(f"REJECT  {name:60s} {dom!r} -> code={e.code} pos={e.position} cp={None if e.codepoint is None else hex(e.codepoint)} msg={e}")

# --- direct check_bidi opt-in comparison for the C6 category -----------------

print("\n=== check_bidi default vs check_ltr=True on cond-6 labels ===")
for s in ["あ・", "a-ִ", "a-ً", "x-ָ", "123", "۰"]:
    row = []
    for kw in ({}, {"check_ltr": True}):
        try:
            idna.check_bidi(s, **kw)
            row.append("accept")
        except IDNAError as e:
            row.append(f"{e.code}@pos{e.position}")
    print(f"  {s!r:10s} default={row[0]:18s} check_ltr=True={row[1]}")
