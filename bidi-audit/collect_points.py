"""Collect real alabel/check_label bidi rejections and classify WHERE the
reported position lands relative to label structure (literal last char,
last non-NSM base, or a middle digit)."""
from __future__ import annotations

import sys
import unicodedata
from collections import Counter

sys.path.insert(0, "/srv/fb2/mei8085/0905-idna-1-c2591d84")
import idna  # noqa: E402
from idna.core import IDNAError  # noqa: E402

R = "א"; B = "ב"; AL = "ا"
cases = [
    # rule 3 / rule 6 ending shapes reachable through the FULL pipeline
    ("א-ִ (RTL: ES hyphen base + NSM tail)", "א-ִ"),
    ("א!ִ (RTL: ON bang base + NSM tail)", "א!ִ"),
    ("א׳ (RTL: geresh U+05F3 is class R -> accepted)", "א׳"),
    ("א־ (maqaf U+05BE class R but DISALLOWED by tables)", "א־"),
    ("a-ִ (LTR: ES hyphen base + Hebrew NSM tail)", "a-ִ"),
    ("あ・ (LTR: ON katakana dot at literal end)", "あ・"),
    # rule 4 numeral mixing shapes
    ("א0١ (EN then AN, AN at pos3 = literal end)", "א0١"),
    ("א١0 (AN then EN, ASCII 0 at pos3 = literal end)", "א١0"),
    ("א0١ב (conflicting AN digit at pos3, R after -> MIDDLE)", "א0١ב"),
    ("שלום2٣עולם? mixed in word", "שָלוֹם0١ב"),
    ("ا1٢ب (Arabic word with EN/AN mix, middle)", "ا1٢ب"),
    ("א١۱ (AN U+0661 + ExtAI EN U+06F1: bidi4 direct; contexto via alabel)", "א١۱"),
    ("א۱١ (ExtAI EN + AN: contexto preempts)", "א۱١"),
    # rule 1 shapes
    ("٠א (AN first)", "٠א"),
    ("0א (EN first, RTL later)", "0א"),
    # rule 2 / 5
    ("אa (RTL then L)", "אa"),
    ("aא (L first then R -> rule5)", "aא"),
    ("א  (RTL then WS)", "א "),
]

for name, s in cases:
    print("=" * 96)
    print(f"{name}\n  label={s!r}")
    print("  " + " | ".join(f"pos{i}:{c!r}(U+{ord(c):04X},{unicodedata.bidirectional(c)},{unicodedata.category(c)})"
                            for i, c in enumerate(s, 1)))
    for api, fn in [("check_bidi", lambda: idna.check_bidi(s)),
                    ("check_label", lambda: idna.check_label(s)),
                    ("alabel", lambda: idna.alabel(s))]:
        try:
            r = fn()
            extra = r.decode() if isinstance(r, bytes) else r
            print(f"  {api:12s} ACCEPT -> {extra!r}")
        except IDNAError as e:
            in_msg = None
            import re
            m = re.search(r"position (\d+)", str(e))
            in_msg = m.group(1) if m else "-"
            shape = ""
            if e.position is not None:
                p = e.position
                if p == len(s):
                    shape = "POSITION == literal last char"
                else:
                    # is the reported char followed only by NSM?
                    tail = s[p:]
                    if all(unicodedata.bidirectional(c) == "NSM" for c in s[p:]):
                        shape = f"position char is last NON-NSM base; {len(s)-p} NSM after it"
                    else:
                        shape = "position points at an INTERIOR char"
                if e.code == "bidi_rule_4":
                    shape += " [NUMERAL MIX: first differing numeric class]"
            print(f"  {api:12s} REJECT code={e.code} attr.position={e.position} "
                  f"msg-position={in_msg} cp={None if e.codepoint is None else 'U+%04X' % e.codepoint} {shape}")
            print(f"               message: {e}")
