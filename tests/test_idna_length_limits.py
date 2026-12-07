"""Tests for the DNS length limits that guard name registration.

RFC 1035 §2.3.4 and RFC 5891 §4.2.4 put the limits on the form that actually
reaches the DNS: a label is at most 63 octets, and a name at most 253 octets
(254 when the root dot is written).  Both are measured over the
ASCII-compatible encoding -- the A-label form produced by Punycode with the
``xn--`` prefix (RFC 3492, RFC 5891 §4.4) -- never over the number of Unicode
characters the user typed.

A registration front end may show a character count and use
:func:`idna.valid_label_length` and :func:`idna.valid_string_length` as a
pre-check, then hand the encoded name to the registry.  Those two
measurements must agree.  In particular:

* the pre-check must not pass a Unicode label or name whose A-label form
  exceeds the limit (a Chinese or German name that "looks short");
* the whole-name check must allow 253 octets without a root dot and 254 with
  one, so the written and unwritten forms are judged alike;
* the same semantic name written in Unicode, as its A-label, or with a
  trailing root dot must get the same label verdict, the same whole-name
  verdict, and the same encoded bytes;
* a passing whole-name check must not hide a label that encoding will reject.

These tests build the expected wire form independently of the library
(Punycode per RFC 3492 preceded by ``xn--``) and compare that octet count with
both the predicates and :func:`idna.encode`.  A failing assertion therefore
says exactly whether the pre-check verdict disagrees with the length that is
actually sent.
"""

from __future__ import annotations

import unittest

import idna

MAX_LABEL_OCTETS = 63
MAX_NAME_OCTETS = 253  # RFC 1035 §3.1, excluding the root dot; 254 with it
ACE_PREFIX = b"xn--"


# --- Independent reference for the bytes a registry receives ---------------
def wire_label(label: str) -> bytes:
    """Return the A-label octets a registry receives for a single label."""
    if label.isascii():
        return label.encode("ascii")
    return ACE_PREFIX + label.encode("punycode")


def wire_domain(domain: str) -> bytes:
    """Return the A-label wire form of ``domain``, keeping a written root dot."""
    body = domain.removesuffix(".")
    labels = body.split(".") if body else []
    wire = b".".join(wire_label(label) for label in labels)
    return wire + (b"." if domain.endswith(".") else b"")


def label_fits(label: str) -> bool:
    """True when the encoded label is within the 63-octet DNS limit."""
    return len(wire_label(label)) <= MAX_LABEL_OCTETS


def name_fits(domain: str, trailing_dot: bool) -> bool:
    """True when the encoded name is within the 253/254-octet DNS limit."""
    return len(wire_domain(domain)) <= MAX_NAME_OCTETS + trailing_dot


def domain_labels(domain: str) -> list[str]:
    """Split a domain into its labels, dropping a written root dot."""
    body = domain.removesuffix(".")
    return body.split(".") if body else []


def encode_ok(name: str) -> bytes | None:
    """Return the bytes ``encode`` would send, or ``None`` if it refuses."""
    try:
        return idna.encode(name)
    except idna.IDNAError:
        return None


def encode_reason(name: str) -> str | None:
    """Return ``encode``'s error code, or ``None`` when the name is accepted."""
    try:
        idna.encode(name)
    except idna.IDNAError as err:
        return err.code or str(err)
    return None


def describe_label(label: str) -> str:
    return f"{label[:10]!r}... chars={len(label)} wire_octets={len(wire_label(label))} (limit {MAX_LABEL_OCTETS})"


def describe_name(name: str) -> str:
    labels = domain_labels(name)
    per_label = [len(wire_label(label)) for label in labels]
    return (
        f"{name[:10]!r}... chars={len(name)} wire_octets={len(wire_domain(name))} "
        f"label_octets={per_label} root_dot={name.endswith('.')}"
    )


# --- Cases -----------------------------------------------------------------
# Labels chosen at and just past the boundary.  The A-label of a Unicode
# string is always longer than its character count, so several of these look
# comfortably short while encoding past 63 octets.
LABELS = [
    ("ascii-63", "a" * 63),  # 63 chars -> 63 octets, fits
    ("ascii-64", "a" * 64),  # 64 chars -> 64 octets, over
    ("ascii-plus-cjk-63chars", "a" * 62 + "中"),  # 63 chars -> 72 octets, over
    ("ascii-plus-cjk-55chars", "a" * 44 + "中" * 11),  # 55 chars -> 64 octets, over
    ("cjk-57", "中" * 57),  # 57 chars -> 63 octets, fits
    ("cjk-58", "中" * 58),  # 58 chars -> 64 octets, over
    ("cjk-test-26", "测试" * 26),  # 52 chars -> 63 octets, fits
    ("cjk-test-27", "测试" * 27),  # 54 chars -> 65 octets, over
    ("german-ueber-14", "über" * 14),  # 56 chars -> 63 octets, fits
    ("german-ueber-15", "über" * 15),  # 60 chars -> 67 octets, over
    ("german-gruessen-8", "grüßen" * 8),  # 48 chars -> 58 octets, fits
    ("german-gruessen-9", "grüßen" * 9),  # 54 chars -> 64 octets, over
    ("german-strasse-9", "straße" * 9),  # 54 chars -> 61 octets, fits
    ("german-strasse-10", "straße" * 10),  # 60 chars -> 67 octets, over
]

# Names at the whole-name boundary.  Every label in the CJK and German names
# is within 63 octets, so only the whole-name limit can decide them.
ASCII_253 = ".".join(["a" * 63] * 3 + ["a" * 61])  # 253 octets, no root dot
ASCII_254 = ".".join(["a" * 63] * 3 + ["a" * 62])  # 254 octets, no root dot
CJK_253 = ".".join("中" * n for n in (57, 57, 57, 55))  # 253 octets
CJK_254 = ".".join("中" * n for n in (57, 57, 57, 56))  # 254 octets
CJK_255 = ".".join("中" * n for n in (57, 57, 57, 57))  # 255 octets
GERMAN_253 = ".".join(["über" * 14] * 3 + ["straße" * 9])  # 253 octets
GERMAN_254 = ".".join(["über" * 14] * 3 + ["über" * 13 + "abc"])  # 254 octets
# One label over 63 octets while the name itself is short: the whole-name
# check alone would wave this through.
SHORT_WITH_LONG_LABEL = "grüßen" * 9 + ".example"  # 62 chars, 72 octets

NAMES = [
    ("ascii-253", ASCII_253),
    ("ascii-254", ASCII_254),
    ("cjk-253", CJK_253),
    ("cjk-254", CJK_254),
    ("cjk-255", CJK_255),
    ("german-253", GERMAN_253),
    ("german-254", GERMAN_254),
    ("short-with-long-label", SHORT_WITH_LONG_LABEL),
]


class LabelLengthTests(unittest.TestCase):
    """``valid_label_length`` must count the encoded A-label octets."""

    def test_str_argument_measures_encoded_octets(self):
        for case, label in LABELS:
            with self.subTest(case=case):
                expected = label_fits(label)
                actual = idna.valid_label_length(label)
                self.assertEqual(
                    actual,
                    expected,
                    f"valid_label_length({describe_label(label)}) returned {actual}, "
                    f"but the encoded label is {len(wire_label(label))} octets",
                )

    def test_bytes_argument_measures_octets(self):
        # The A-label form is what the registry receives, so the predicate
        # must be right when handed those bytes.  Failures here would mean a
        # problem with the octet count itself, not with the character count.
        for case, label in LABELS:
            with self.subTest(case=case):
                wire = wire_label(label)
                self.assertEqual(
                    idna.valid_label_length(wire),
                    label_fits(label),
                    f"valid_label_length(bytes) for {describe_label(label)} is wrong",
                )

    def test_predicate_agrees_with_alabel(self):
        # True must mean alabel() hands over a label of 63 octets or fewer;
        # False must mean alabel() refuses on length.  A disagreement is a
        # pre-check that lets an over-long Unicode label through.
        for case, label in LABELS:
            with self.subTest(case=case):
                expected = label_fits(label)
                try:
                    encoded = idna.alabel(label)
                except idna.IDNAError as err:
                    self.assertEqual(
                        idna.valid_label_length(label),
                        False,
                        f"valid_label_length({describe_label(label)}) passed but alabel() refused ({err.code})",
                    )
                    continue
                self.assertEqual(len(encoded), len(wire_label(label)))
                self.assertEqual(
                    idna.valid_label_length(label),
                    True,
                    f"valid_label_length({describe_label(label)}) refused but alabel() produced {len(encoded)} octets",
                )
                self.assertEqual(len(encoded) <= MAX_LABEL_OCTETS, expected)


class WholeNameLengthTests(unittest.TestCase):
    """``valid_string_length`` must count the encoded name octets."""

    def test_str_argument_measures_encoded_octets(self):
        for case, domain in NAMES:
            with self.subTest(case=case):
                expected = name_fits(domain, False)
                actual = idna.valid_string_length(domain, False)
                self.assertEqual(
                    actual,
                    expected,
                    f"valid_string_length({describe_name(domain)}, trailing_dot=False) "
                    f"returned {actual}, but the encoded name is "
                    f"{len(wire_domain(domain))} octets",
                )

    def test_dotted_str_argument_measures_encoded_octets(self):
        for case, domain in NAMES:
            with self.subTest(case=case):
                dotted = domain + "."
                expected = name_fits(dotted, True)
                actual = idna.valid_string_length(dotted, True)
                self.assertEqual(
                    actual,
                    expected,
                    f"valid_string_length({describe_name(dotted)}, trailing_dot=True) "
                    f"returned {actual}, but the encoded name is "
                    f"{len(wire_domain(dotted))} octets",
                )

    def test_bytes_argument_measures_octets(self):
        for case, domain in NAMES:
            for dotted, trailing_dot in ((domain, False), (domain + ".", True)):
                with self.subTest(case=case, trailing_dot=trailing_dot):
                    wire = wire_domain(dotted)
                    self.assertEqual(
                        idna.valid_string_length(wire, trailing_dot),
                        name_fits(dotted, trailing_dot),
                        f"valid_string_length(bytes) is wrong for {describe_name(dotted)}",
                    )


class RootDotTests(unittest.TestCase):
    """The root dot adds one octet: 253 without it, 254 with it."""

    def test_name_at_253_octets_round_trips_with_and_without_root_dot(self):
        for base in (ASCII_253, CJK_253, GERMAN_253):
            with self.subTest(base=base[:10]):
                self.assertEqual(len(wire_domain(base)), 253)
                self.assertTrue(name_fits(base, False))
                self.assertTrue(name_fits(base + ".", True))
                self.assertEqual(len(wire_domain(base + ".")), 254)
                sent = encode_ok(base)
                self.assertIsNotNone(sent, describe_name(base))
                assert sent is not None
                self.assertEqual(len(sent), 253)
                sent_dotted = encode_ok(base + ".")
                self.assertIsNotNone(sent_dotted, describe_name(base + "."))
                assert sent_dotted is not None
                self.assertEqual(len(sent_dotted), 254)
                self.assertEqual(sent_dotted, sent + b".")

    def test_name_of_254_octets_is_rejected_with_or_without_root_dot(self):
        for base in (ASCII_254, CJK_254, CJK_255, GERMAN_254):
            with self.subTest(base=base[:10]):
                octets = len(wire_domain(base))
                self.assertGreaterEqual(octets, 254)
                self.assertFalse(name_fits(base, False))
                self.assertFalse(name_fits(base + ".", True))
                self.assertIsNone(encode_ok(base), f"encode accepted {describe_name(base)}")
                self.assertEqual(encode_reason(base), "domain_too_long")
                self.assertIsNone(encode_ok(base + "."), f"encode accepted {describe_name(base + '.')}")
                self.assertEqual(encode_reason(base + "."), "domain_too_long")

    def test_rejection_reason_distinguishes_label_and_name_limits(self):
        # A whole-name overflow is reported separately from a label overflow,
        # so a caller can tell which limit the pre-check missed.
        with self.assertRaises(idna.IDNAError) as label_err:
            idna.alabel("a" * 64)
        self.assertEqual(label_err.exception.code, "label_too_long")

        self.assertIsNone(encode_ok(SHORT_WITH_LONG_LABEL))
        self.assertEqual(encode_reason(SHORT_WITH_LONG_LABEL), "label_too_long")

        for overlong_name in (CJK_254, CJK_255, GERMAN_254, ASCII_254):
            self.assertIsNone(encode_ok(overlong_name), describe_name(overlong_name))
            self.assertEqual(encode_reason(overlong_name), "domain_too_long")


class CrossFormTests(unittest.TestCase):
    """Unicode, A-label, and rooted spellings agree on every verdict."""

    def test_label_verdict_matches_across_unicode_and_alabel_forms(self):
        # For each label, the same octets are described by a U-label string
        # and by its A-label string, so the predicate must return the same
        # answer for both.  A mismatch is the "looks short in Unicode" bug.
        labels = [label for _, label in LABELS]
        for _, domain in NAMES:
            labels.extend(domain_labels(domain))
        for label in labels:
            ace = wire_label(label).decode("ascii")
            self.assertEqual(
                idna.valid_label_length(label),
                idna.valid_label_length(ace),
                f"label verdict differs between Unicode and A-label forms: "
                f"{describe_label(label)} vs A-label {len(wire_label(label))} octets",
            )

    def test_name_verdict_matches_across_unicode_and_alabel_forms(self):
        for case, domain in NAMES:
            for form, trailing_dot in ((domain, False), (domain + ".", True)):
                with self.subTest(case=case, trailing_dot=trailing_dot):
                    ace = wire_domain(form).decode("ascii")
                    self.assertEqual(
                        idna.valid_string_length(form, trailing_dot),
                        idna.valid_string_length(ace, trailing_dot),
                        f"name verdict differs between Unicode and A-label forms: {describe_name(form)}",
                    )

    def test_encoded_bytes_are_identical_across_forms(self):
        # Whatever the pre-checks say, the bytes handed to the registry must
        # be the same for the Unicode and A-label spellings (and the rooted
        # spelling must be those bytes plus exactly one dot).
        for case, domain in NAMES:
            with self.subTest(case=case):
                ace = wire_domain(domain).decode("ascii")
                out_u = encode_ok(domain)
                out_a = encode_ok(ace)
                self.assertEqual(out_u is None, out_a is None, describe_name(domain))
                self.assertEqual(
                    out_u is not None, name_fits(domain, False) and all(label_fits(label) for label in domain_labels(domain))
                )
                if out_u is not None:
                    self.assertEqual(out_u, out_a, describe_name(domain))
                    self.assertEqual(out_u, wire_domain(domain))

                out_du = encode_ok(domain + ".")
                out_da = encode_ok(ace + ".")
                self.assertEqual(out_du is None, out_da is None, describe_name(domain + "."))
                if out_du is not None:
                    self.assertEqual(out_du, out_da)
                    self.assertEqual(out_du, wire_domain(domain + "."))


class PrecheckConsistencyTests(unittest.TestCase):
    """The pre-check's verdict must equal what encoding actually sends."""

    @staticmethod
    def _frontend_precheck(name: str, trailing_dot: bool) -> bool:
        """The check a registration front end would run before submitting."""
        return all(idna.valid_label_length(label) for label in domain_labels(name)) and idna.valid_string_length(
            name, trailing_dot
        )

    def test_precheck_verdict_matches_encode_outcome(self):
        cases = [(domain, False) for _, domain in NAMES] + [(domain + ".", True) for _, domain in NAMES]
        for name, trailing_dot in cases:
            precheck = self._frontend_precheck(name, trailing_dot)
            sent = encode_ok(name)
            reason = encode_reason(name)
            expected = name_fits(name, trailing_dot) and all(label_fits(label) for label in domain_labels(name))
            self.assertEqual(
                sent is not None,
                expected,
                f"encode() verdict disagrees with the encoded length for {describe_name(name)}: encode -> {reason!r}",
            )
            self.assertEqual(
                precheck,
                sent is not None,
                f"pre-check verdict {precheck} disagrees with encode success {sent is not None}: "
                f"{describe_name(name)}; "
                f"valid_string_length={idna.valid_string_length(name, trailing_dot)}, "
                f"label_verdicts={[idna.valid_label_length(label) for label in domain_labels(name)]}, "
                f"encode -> {reason!r}",
            )
            if sent is not None:
                # The accepted name is actually sent at the octet count the
                # reference predicts, and within the RFC limit.
                self.assertEqual(len(sent), len(wire_domain(name)))
                self.assertLessEqual(len(sent), MAX_NAME_OCTETS + trailing_dot)


if __name__ == "__main__":
    unittest.main()
