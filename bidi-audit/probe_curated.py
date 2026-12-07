"""Curated verdict probe: trace RTL labels through idna.check_bidi and idna.alabel/encode.

Run with the workspace idna package (cwd-independent via sys.path insert).
"""
import sys
import unicodedata

sys.path.insert(0, "/srv/fb2/mei8085/0905-idna-1-c2591d84")
import idna
from idna.core import IDNAError

R = "א"        # U+05D0 Hebrew Alef, bidi R
B = "ב"        # U+05D1 Hebrew Bet, bidi R
SHALOM = "שלום"
ALEF_AR = "ا"  # U+0627 Arabic Alef, AL
N_HIRIQ = "ִ"  # U+05B4 NSM
N_AR = "ً"     # U+064B NSM
HY = "-"       # U+002D ES
COMMA = ","    # U+002C CS
DOLLAR = "$"   # U+0024 ET
BANG = "!"     # U+0021 ON
SPACE = " "    # U+0020 WS
DOT = "·"      # U+00B7 ON
KDM = "・"     # U+30FB ON
ZWNJ = "‌"     # U+200C BN
EN0 = "0"      # U+0030 EN
AN0 = "٠"      # U+0660 AN
AN1 = "١"      # U+0661 AN
EX0 = "۰"      # U+06F0 EN (extended Arabic-Indic)
EX1 = "۱"      # U+06F1 EN
GERESH = "׳"   # U+05F3 R
MAQAF = "־"    # U+05BE R

CASES = [
    ("single Hebrew R", R),
    ("Hebrew word", SHALOM),
    ("Arabic word", "السلام"),
    ("R + trailing NSM (hiriq)", R + N_HIRIQ),
    ("R + two trailing NSM", R + N_HIRIQ + N_HIRIQ),
    ("R + maqaf(R) + R", R + MAQAF + B),
    ("R + geresh(R) at end", R + GERESH),
    ("R + ASCII hyphen ES end", R + HY),
    ("R + hyphen ES + NSM tail", R + HY + N_HIRIQ),
    ("R + bang ON end", R + BANG),
    ("R + bang ON + NSM tail", R + BANG + N_HIRIQ),
    ("R + comma CS end", R + COMMA),
    ("R + dollar ET end", R + DOLLAR),
    ("R + space WS end", R + SPACE),
    ("R + ASCII digit EN end", R + EN0),
    ("R + Arabic-Indic AN end", R + AN0),
    ("R + Extended-AI digit EN end", R + EX0),
    ("R + EN + AN (0 then ١)", R + EN0 + AN1),
    ("R + AN + EN (٠ then 0)", R + AN0 + EN0),
    ("R + EN + AN + R (mixed middle digit)", R + EN0 + AN1 + B),
    ("R + AN + ExtAI(EN) ١ then ۶", R + AN1 + EX1),
    ("R + ExtAI(EN) + AN ۶ then ١", R + EX1 + AN1),
    ("R + two AN digits", R + AN0 + AN1),
    ("R + two ExtAI EN digits", R + EX0 + EX1),
    ("AN-first + R (٠א)", AN0 + R),
    ("EN-first + R (0א)", EN0 + R),
    ("L-first + R (aא)", "a" + R),
    ("R + L (אa)", R + "a"),
    ("R + ZWNJ(BN) + R", R + ZWNJ + B),
    ("pure NSM label", N_HIRIQ),
    ("LTR-ish kana + katakana-middledot end", "あ" + KDM),
    ("LTR a + middot end", "a" + DOT),
    ("domain: RTL label + ascii digit-leading LDH sibling", R + ".123.example"),
    ("domain: ascii digit-leading before RTL", "123." + R + ".example"),
    ("domain: RTL + kana-middot LTR sibling", ALEF_AR + ".あ" + KDM + ".com"),
    ("domain: RTL + normal ascii", R + ".example"),
]


def char_table(label: str) -> str:
    parts = []
    for i, ch in enumerate(label, 1):
        cp = ord(ch)
        parts.append(f"{i}:{ch!r}(U+{cp:04X},{unicodedata.bidirectional(ch)})")
    return " ".join(parts)


def show(fn_name, fn, label):
    try:
        out = fn(label)
        print(f"  [{fn_name}] ACCEPT -> {out!r}")
    except IDNAError as e:
        print(f"  [{fn_name}] REJECT code={e.code!r} pos={e.position} cp={None if e.codepoint is None else hex(e.codepoint)}")
        print(f"      msg: {e}")
    except Exception as e:  # noqa: BLE001
        print(f"  [{fn_name}] OTHER {type(e).__name__}: {e}")


for name, label in CASES:
    print("=" * 100)
    print(f"CASE {name}")
    print(f"  label={label!r}  len={len(label)}")
    if "." not in label or name.startswith("domain"):
        print("  chars: " + char_table(label))
    show("check_bidi", idna.check_bidi, label)
    if "." in label:
        show("encode", idna.encode, label)
    else:
        show("alabel", idna.alabel, label)
        show("check_label", idna.check_label, label)
