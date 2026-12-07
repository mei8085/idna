import sys, unicodedata
sys.path.insert(0, "/srv/fb2/mei8085/0905-idna-1-c2591d84")
import idna

chars = {
 "א HEBREW ALEF":0x05D0, "ב HEBREW BET":0x05D1, "ת HEBREW TAV":0x05EA,
 "֑ HEBREW POINT? U+0591":0x0591, "ְ SHEVA U+05B0":0x05B0, "ִ HIRIQ U+05B4":0x05B4,
 "־ MAQAF U+05BE":0x05BE, "׀ PASEQ U+05C0":0x05C0, "׃ SOF PASUQ U+05C3":0x05C3,
 "ׄ U+05C4":0x05C4, "ׅ U+05C5":0x05C5, "ֆ U+05C6":0x05C6,
 "׳ GERESH U+05F3":0x05F3, "״ GERSHAYIM U+05F4":0x05F4,
 "ا ARABIC ALEF":0x0627, "ب ARABIC BEH":0x0628, "ء HAMZA":0x0621,
 "ـ TATWEEL U+0640":0x0640, "ً TANWIN FATHA U+064B":0x064B, "ّ SHADDA U+0651":0x0651,
 "ۀ U+06C0":0x06C0, "ۖ U+06D6":0x06D6,
 "0 ASCII ZERO":0x0030, "٠ ARABIC-INDIC 0":0x0660, "١ ARABIC-INDIC 1":0x0661,
 "۰ EXT ARABIC-INDIC 0":0x06F0, "۱ EXT ARABIC-INDIC 1":0x06F1, "۶ EXT AI 6":0x06F6,
 "- HYPHEN":0x002D, ", COMMA":0x002C, "$ DOLLAR":0x0024, "! BANG":0x0021,
 "SPACE":0x0020, "· MIDDLE DOT":0x00B7, "・ KATA MIDDLE DOT":0x30FB,
 "ZWNJ":0x200C, "ZWJ":0x200D, "͵ GREEK LOWER NUM SIGN":0x0375,
}
print(f"python {sys.version.split()[0]}  UCD {unicodedata.unidata_version}  idna {idna.__version__}  {idna.__file__}")
for name, cp in chars.items():
    ch = chr(cp)
    try:
        cat = unicodedata.category(ch)
    except Exception as e:
        cat = f"ERR {e}"
    print(f"U+{cp:04X} bidi={unicodedata.bidirectional(ch):3s} cat={cat:2s}  {name}  {ch!r}")
