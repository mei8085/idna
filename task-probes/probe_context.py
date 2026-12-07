#!/usr/bin/env python3
"""
Probe IDNA2008 contextual-rule adjudication for the three complaint
clusters:

  * Catalan middle dot      U+00B7  (RFC 5892 Appendix A.3, neighbour-only)
  * Greek numeral sign /    U+0374 / U+0375 / U+0387 (Appendix A.4 + NFC)
    Greek ano teleia
  * Japanese katakana       U+30FB  (Appendix A.7, whole-label script scope)

Runs against the *checked-out* idna package in the parent directory and
prints, for every sample: per-codepoint properties and the exact outcome of
the strict IDNA2008 path (idna.check_label / idna.encode) and the UTS #46
path (idna.encode(uts46=True) / idna.uts46_remap), including the
machine-readable error attributes (code / codepoint / 1-based position).

Run:  python3 task-probes/probe_context.py
"""

from __future__ import annotations

import os
import sys
import unicodedata

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

import idna  # noqa: E402
from idna import idnadata  # noqa: E402
from idna.intranges import intranges_contain  # noqa: E402

SCRIPTS = ("Greek", "Hiragana", "Katakana", "Han", "Hebrew")

# Target punctuation as explicit code points so confusable lookalikes
# (U+00B7 vs U+0387, U+0374 vs U+02B9) cannot be conflated.
B7 = "·"    # MIDDLE DOT (Catalan ela geminada)
GNP = "ʹ"   # GREEK NUMERAL SIGN (canonical NFC -> U+02B9)
PRIME = "ʹ"  # MODIFIER LETTER PRIME (NFC twin of U+0374)
GLNS = "͵"  # GREEK LOWER NUMERAL SIGN (keraia), CONTEXTO A.4
ATE = "·"   # GREEK ANO TELEIA (canonical NFC -> U+00B7)
KMD = "・"   # KATAKANA MIDDLE DOT, CONTEXTO A.7
HP = "‧"    # HYPHENATION POINT (visual lookalike)
ALPHA = "α"
BETA = "β"


def cp_name(cp: int) -> str:
    try:
        return unicodedata.name(chr(cp))
    except ValueError:
        return "<no name in host unicodedata %s>" % unicodedata.unidata_version


def idna_class(cp: int) -> str:
    for cls, ranges in idnadata.codepoint_classes.items():
        if intranges_contain(cp, ranges):
            return cls
    return "-"  # not in PVALID / CONTEXTJ / CONTEXTO -> table says DISALLOWED


def script_hits(cp: int) -> list[str]:
    return [s for s in SCRIPTS if intranges_contain(cp, idnadata.scripts[s])]


def describe_chars(label: str) -> None:
    print("    codepoints (1-based positions = Python code-point indices):")
    for i, ch in enumerate(label, 1):
        cp = ord(ch)
        nfc = unicodedata.normalize("NFC", ch)
        nfc_note = "" if nfc == ch else " NFC-> " + " ".join(
            f"U+{ord(c):04X}" for c in nfc
        )
        print(
            f"      [{i:2d}] {ch!r:>6} U+{cp:04X} "
            f"gc={unicodedata.category(ch):3s} idna={idna_class(cp):9s} "
            f"script={','.join(script_hits(cp)) or '-':20s} "
            f"{cp_name(cp)}{nfc_note}"
        )


def run_path(label: str, mode: str, fn) -> None:
    try:
        result = fn(label)
        shown = result.decode("ascii") if isinstance(result, bytes) else repr(result)
        print(f"    {mode:28s} OK -> {shown}")
    except idna.IDNAError as err:
        cp = f"U+{err.codepoint:04X}" if err.codepoint is not None else "-"
        pos = err.position if err.position is not None else "-"
        print(f"    {mode:28s} REJECT {type(err).__name__}")
        print(f"        message : {err}")
        print(f"        code    : {err.code}")
        print(f"        cp      : {cp}   position(1-based in text): {pos}")
        print(f"        text    : {err.text!r}")
    except Exception as err:  # noqa: BLE001 - probe reports everything
        print(f"    {mode:28s} UNEXPECTED {type(err).__name__}: {err}")


def probe(label: str, dot_pos: int | None = None) -> None:
    print("=" * 104)
    print(f"LABEL {label!r}   (length={len(label)} code points)")
    describe_chars(label)
    if dot_pos is not None and 0 <= dot_pos < len(label):
        print(
            f"    valid_contexto(label, pos={dot_pos}) = "
            f"{idna.valid_contexto(label, dot_pos)}   "
            f"(0-based pos; punctuation at 1-based {dot_pos + 1})"
        )
    run_path(label, "check_label (IDNA2008)", idna.check_label)
    run_path(label, "encode default (strict)", idna.encode)
    run_path(label, "encode uts46=True", lambda s: idna.encode(s, uts46=True))
    run_path(label, "uts46_remap", idna.uts46_remap)
    print()


def probe_domain(domain: str) -> None:
    print("=" * 104)
    print(f"DOMAIN {domain!r}")
    run_path(domain, "encode default (strict)", idna.encode)
    run_path(domain, "encode uts46=True", lambda s: idna.encode(s, uts46=True))
    print()


def script_roster() -> None:
    print("=" * 104)
    print(
        f"idna package {idna.__version__} at {os.path.dirname(idna.__file__)}; "
        f"bundled IDNA data Unicode {idna.unicode_version}; "
        f"host unicodedata Unicode {unicodedata.unidata_version}"
    )
    print("Script ranges used by valid_contexto (decoded from packed ranges):")
    for s in ("Greek", "Hiragana", "Katakana", "Han"):
        spans = []
        for packed in idnadata.scripts[s]:
            lo, hi = packed >> 32, packed & 0xFFFFFFFF
            spans.append(f"U+{lo:04X}..U+{hi - 1:04X}")
        print(
            f"  {s:9s} ({len(spans)} runs): "
            + ", ".join(spans[:14])
            + (" ..." if len(spans) > 14 else "")
        )
    roster = [
        ("U+00B7 MIDDLE DOT", 0x00B7),
        ("U+0374 GREEK NUMERAL SIGN", 0x0374),
        ("U+0375 GREEK LOWER NUMERAL SIGN", 0x0375),
        ("U+0387 GREEK ANO TELEIA", 0x0387),
        ("U+03B1 GREEK SMALL ALPHA", 0x03B1),
        ("U+02B9 MODIFIER LETTER PRIME", 0x02B9),
        ("U+30FB KATAKANA MIDDLE DOT", 0x30FB),
        ("U+30A2 KATAKANA A", 0x30A2),
        ("U+30FC KATAKANA-HIRAGANA PROLONGED", 0x30FC),
        ("U+3042 HIRAGANA A", 0x3042),
        ("U+6F22 HAN", 0x6F22),
        ("U+3001 IDEOGRAPHIC COMMA", 0x3001),
        ("U+3002 IDEOGRAPHIC FULL STOP", 0x3002),
        ("U+3005 IDEOGRAPHIC ITERATION MARK", 0x3005),
        ("U+FF71 HALFWIDTH KATAKANA A", 0xFF71),
        ("U+AC00 HANGUL GA", 0xAC00),
        ("U+05D0 HEBREW ALEF", 0x05D0),
    ]
    print("Script membership roster:")
    for name, cp in roster:
        print(f"  {name:42s} scripts={','.join(script_hits(cp)) or '(none / Common)'}")
    print()


def main() -> None:
    script_roster()

    # ---- Catalan U+00B7 (RFC 5892 A.3: both immediate neighbours == U+006C) ----
    probe("l" + B7 + "l", dot_pos=1)                    # minimal canonical pass
    probe("col" + B7 + "lectiu", dot_pos=3)             # real Catalan col·lectiu
    probe("L" + B7 + "L", dot_pos=1)                    # uppercase L neighbours
    probe("l" + B7 + "L", dot_pos=1)                    # mixed case
    probe("L" + B7 + "l", dot_pos=1)                    # mixed case
    probe("barcelona" + B7 + "cat", dot_pos=9)          # dot as generic separator
    probe("col" + ATE + "lectiu", dot_pos=3)            # U+0387 lookalike in Catalan
    probe("col" + HP + "lectiu", dot_pos=3)             # U+2027 lookalike

    # ---- Greek U+0374 / U+0375 / U+0387 (A.4 script-after; NFC twins) ----
    probe(ALPHA + GNP, dot_pos=1)                       # alpha + U+0374 numeral sign
    probe(ALPHA + PRIME, dot_pos=1)                     # alpha + U+02B9 (NFC twin)
    probe(GLNS + ALPHA, dot_pos=0)                      # U+0375 + Greek alpha -> pass
    probe(ALPHA + GLNS, dot_pos=1)                      # U+0375 last -> After Undefined
    probe(GLNS + "a", dot_pos=0)                        # U+0375 + Latin a -> fail
    probe(ALPHA + ATE + BETA, dot_pos=1)                # alpha + U+0387 + beta
    probe(ALPHA + B7 + BETA, dot_pos=1)                 # plain U+00B7 between Greek
    probe(GNP, dot_pos=None)                            # U+0374 alone

    # ---- Japanese U+30FB (RFC 5892 A.7: >=1 Hiragana/Katakana/Han anywhere) ----
    probe("ア" + KMD + "イ", dot_pos=1)                 # ア・イ pass
    probe("ソフト" + KMD + "ウェア", dot_pos=3)         # ソフト・ウェア
    probe("漢" + KMD + "字", dot_pos=1)                 # 漢・字 Han
    probe("か" + KMD + "な", dot_pos=1)                 # か・な Hiragana
    probe("a" + KMD + "ケ", dot_pos=1)                  # Latin + dot + Katakana -> pass
    probe("ア" + KMD + "a", dot_pos=1)                  # Katakana + dot + Latin -> pass
    probe("a" + KMD + "b", dot_pos=1)                   # a・b -> fail
    probe(KMD, dot_pos=0)                                # dot alone -> fail
    probe("가" + KMD + "나", dot_pos=1)                 # Hangul 가・나 -> fail
    probe("、" + KMD + "。", dot_pos=1)                  # Japanese punctuation only
    probe("ｱ" + KMD + "ｲ", dot_pos=1)                  # halfwidth katakana ｱ・ｲ

    # ---- Full domains: error position is label-local ----
    probe_domain("col" + B7 + "lectiu.cat")
    probe_domain("l" + B7 + "l.cat")
    probe_domain("ア" + KMD + "イ.jp")
    probe_domain(ALPHA + B7 + BETA + ".gr")
    probe_domain("L" + B7 + "L.cat")


if __name__ == "__main__":
    main()
