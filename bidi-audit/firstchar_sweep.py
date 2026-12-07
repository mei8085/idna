"""Focused first-character sweep: which non-L/R/AL first classes can still
reach an ACCEPT through idna.alabel, with suffixes that may satisfy context
rules. Buckets accepted-but-RFC-condition-1-violating labels by first bidi class.
"""
from __future__ import annotations

import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, "/srv/fb2/mei8085/0905-idna-1-c2591d84")
import idna  # noqa: E402
from idna.core import IDNAError  # noqa: E402
from diff_rfc5893 import rfc6_judge  # noqa: E402

# candidate first chars: every codepoint in the RTL-relevant blocks + ASCII punctuation/digits
first_cps = list(range(0x20, 0x7F))
for lo, hi in [(0x0590, 0x05FF), (0x0600, 0x06FF), (0x0700, 0x074F), (0x0750, 0x077F),
               (0x0780, 0x07BF), (0x07C0, 0x07FF), (0x0800, 0x083F), (0x08A0, 0x08FF),
               (0x3000, 0x303F), (0x3040, 0x30FF)]:
    first_cps.extend(range(lo, hi + 1))

suffixes = ["", "a", "א", "ا", "あ", "ア", "漢", "aִ", "0", "١", "۰", "·", "・", "ִ", "ً", "-a"]

buckets = defaultdict(list)
counts = Counter()
for cp in first_cps:
    first = chr(cp)
    fd = unicodedata.bidirectional(first)
    if fd in ("L", "R", "AL", ""):
        continue  # condition 1 satisfied (or unknown) at first position
    for suf in suffixes:
        label = first + suf
        violations, canon = rfc6_judge(label)
        if 1 not in violations:
            continue
        try:
            out = idna.alabel(label)
            acc = out.decode("ascii") if isinstance(out, bytes) else out
        except IDNAError as e:
            counts[(fd, "reject", e.code)] += 1
            continue
        counts[(fd, "accept")] += 1
        key = (fd, unicodedata.category(first))
        if len(buckets[key]) < 8:
            buckets[key].append((label, acc))

print("=== first-class sweep outcome counts (non-L/R/AL first chars x suffixes) ===")
for k, v in sorted(counts.items(), key=lambda kv: str(kv[0])):
    print(f"  first_bidi={k[0]:3s} {k[1]:10s} {k[2] if len(k) > 2 else ''} : {v}")
print("\n=== ACCEPTED examples per first bidi/category ===")
for key, items in sorted(buckets.items()):
    print(f"\nfirst bidi={key[0]} general_cat={key[1]} ({len(items)} shown)")
    for label, acc in items:
        dirs = " ".join(f"U+{ord(c):04X}:{unicodedata.bidirectional(c)}" for c in label)
        print(f"   {label!r:14s} -> {acc:22s} [{dirs}]")
