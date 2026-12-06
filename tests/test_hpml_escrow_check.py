"""Tests for hpml_escrow_check. All input is built in memory; no files are created."""
import io
import json
import unittest
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from hpml_escrow_check import rules
from hpml_escrow_check.checks import Report, check_loan
from hpml_escrow_check.cli import FOOTER, USAGE, main
from hpml_escrow_check.loan import InputError, load_loan


def base(**changes: Any) -> Dict[str, Any]:
    """A first-lien loan below the made-up 800,000.00 limit, spread 1.000 (not HPML)."""
    loan: Dict[str, Any] = {
        "apr": "7.000",
        "apor": "6.000",
        "lien": "first",
        "amount": "500000.00",
        "conforming_limit": "800000.00",
        "rate_set_date": "2026-03-02",
        "consummation_date": "2026-03-15",
    }
    loan.update(changes)
    return loan


def hpml(**changes: Any) -> Dict[str, Any]:
    """A first-lien HPML (spread 2.000) with no exemption."""
    loan = base(apr="8.000")
    loan.update(changes)
    return loan


def small(assets: str = "2784999999", sold: int = 2000, rural: bool = True,
          own: bool = False) -> Dict[str, Any]:
    return {"small_creditor": {
        "assets": assets, "first_liens_sold_prev_year": sold,
        "rural_or_underserved_prev_year": rural, "maintains_own_escrow": own}}


def idi(assets: str = "12485000000", loans: int = 1000, rural: bool = True,
        own: bool = False) -> Dict[str, Any]:
    return {"idi": {
        "assets": assets, "first_liens_prev_year": loans,
        "rural_or_underserved_prev_year": rural, "maintains_own_escrow": own}}


def cancel(request: str = "2031-03-15", unpaid: str = "100000.00",
           value: str = "200000.00", delinquent: bool = False) -> Dict[str, Any]:
    return {"escrow_cancel_request_date": request, "unpaid_principal": unpaid,
            "original_value": value, "delinquent": delinquent}


def run(loan: Dict[str, Any]) -> Report:
    return check_loan(load_loan(json.dumps(loan).encode("utf-8")))


def ids(report: Report) -> List[Tuple[str, str]]:
    return [(f.check_id, f.severity) for f in report.findings]


def error_of(data: bytes) -> str:
    try:
        load_loan(data)
    except InputError as exc:
        return exc.message
    raise AssertionError("no InputError")


def cli(argv: List[str], files: Dict[str, bytes]) -> Tuple[int, str, str]:
    def reader(name: str) -> bytes:
        if name not in files:
            raise OSError(name)
        return files[name]

    out, err = io.StringIO(), io.StringIO()
    code = main(argv, out, err, reader=reader)
    return code, out.getvalue(), err.getvalue()


class ThresholdTests(unittest.TestCase):
    def test_first_lien_at_1_5_is_hpml(self) -> None:
        r = run(base(apr="7.500")).result
        self.assertEqual((r.hpml, str(r.spread), str(r.threshold), r.hpml_paragraph),
                         (True, "1.500", "1.5", "1026.35(a)(1)(i)"))

    def test_first_lien_at_1_499_is_not_hpml(self) -> None:
        r = run(base(apr="7.499")).result
        self.assertEqual((r.hpml, str(r.spread)), (False, "1.499"))

    def test_jumbo_at_2_5_is_hpml(self) -> None:
        r = run(base(apr="8.500", amount="900000.00")).result
        self.assertEqual((r.hpml, str(r.threshold), r.hpml_paragraph),
                         (True, "2.5", "1026.35(a)(1)(ii)"))

    def test_jumbo_at_2_499_is_not_hpml(self) -> None:
        self.assertFalse(run(base(apr="8.499", amount="900000.00")).result.hpml)

    def test_subordinate_at_3_5_is_hpml(self) -> None:
        r = run(base(apr="9.500", lien="subordinate", amount="50000.00")).result
        self.assertEqual((r.hpml, str(r.threshold), r.hpml_paragraph),
                         (True, "3.5", "1026.35(a)(1)(iii)"))

    def test_subordinate_at_3_499_is_not_hpml(self) -> None:
        self.assertFalse(run(base(apr="9.499", lien="subordinate", amount="50000.00")).result.hpml)

    def test_amount_equal_to_limit_uses_1_5(self) -> None:
        r = run(base(apr="7.500", amount="800000.00")).result
        self.assertEqual((r.hpml, str(r.threshold)), (True, "1.5"))

    def test_amount_one_cent_over_limit_uses_2_5(self) -> None:
        r = run(base(apr="7.500", amount="800000.01")).result
        self.assertEqual((r.hpml, str(r.spread), str(r.threshold)), (False, "1.500", "2.5"))
        self.assertTrue(run(base(apr="8.500", amount="800000.01")).result.hpml)

    def test_negative_spread_is_not_hpml(self) -> None:
        r = run(base(apr="5.500")).result
        self.assertEqual((r.hpml, str(r.spread)), (False, "-0.500"))

    def test_hpml_mismatch_message(self) -> None:
        f = run(base(apr="7.500", amount="800000.01", stated={"hpml": True})).findings
        self.assertEqual(len(f), 1)
        self.assertEqual((f[0].check_id, f[0].severity, f[0].message, f[0].cite), (
            "hpml-mismatch", "error",
            "stated hpml true but the spread 1.500 is below the 2.5 threshold",
            "12 CFR 1026.35(a)(1)(ii)"))

    def test_not_hpml_has_no_escrow_or_appraisal(self) -> None:
        r = run(base(stated={"hpml": False, "escrow_required": False,
                             "appraisal_required": False}))
        self.assertEqual(r.findings, [])
        self.assertEqual((r.result.escrow, r.result.appraisal, r.result.cancel_earliest),
                         ("not-applicable", "not-applicable", None))


class EscrowTests(unittest.TestCase):
    def test_required_and_missing(self) -> None:
        r = run(hpml(stated={"escrow_established": False}))
        self.assertIn(("escrow-missing", "error"), ids(r))
        self.assertEqual((r.result.escrow, r.result.escrow_paragraph),
                         ("required", "1026.35(b)(1)"))
        msg = [f for f in r.findings if f.check_id == "escrow-missing"][0].message
        self.assertEqual(msg, "an escrow account is required but was not established before consummation")

    def test_required_and_established_is_clean(self) -> None:
        self.assertEqual(run(hpml(stated={"escrow_established": True,
                                          "escrow_required": True})).findings, [])

    def test_subordinate_hpml_has_no_escrow_rule(self) -> None:
        r = run(base(apr="9.500", lien="subordinate", amount="50000.00",
                     stated={"escrow_established": False}))
        self.assertEqual(r.result.escrow, "not-applicable")
        self.assertNotIn(("escrow-missing", "error"), ids(r))

    def test_coop_is_exempt(self) -> None:
        r = run(hpml(purpose_flags=["coop"], stated={"escrow_established": False}))
        self.assertEqual((r.result.escrow, r.result.escrow_paragraph),
                         ("exempt", "1026.35(b)(2)(i)(A)"))
        self.assertEqual(r.findings, [])

    def test_each_purpose_flag_exemption(self) -> None:
        cases = [("initial_construction", "(B)"), ("bridge_12_months_or_less", "(C)"),
                 ("reverse", "(D)"), ("pace", "(E)")]
        for flag, letter in cases:
            with self.subTest(flag=flag):
                r = run(hpml(purpose_flags=[flag])).result
                self.assertEqual((r.escrow, r.escrow_paragraph),
                                 ("exempt", "1026.35(b)(2)(i)" + letter))

    def test_pace_before_2026_03_01_is_not_exempt(self) -> None:
        r = run(hpml(purpose_flags=["pace"], rate_set_date="2026-02-02",
                     consummation_date="2026-02-28")).result
        self.assertEqual(r.escrow, "required")

    def test_small_creditor_all_tests_pass(self) -> None:
        r = run(hpml(creditor=small(), stated={"escrow_established": False}))
        self.assertEqual((r.result.escrow, r.result.escrow_paragraph),
                         ("exempt", "1026.35(b)(2)(iii)"))
        self.assertEqual(r.findings, [])

    def test_small_creditor_assets_at_limit_fail(self) -> None:
        f = run(hpml(creditor=small(assets="2785000000"))).findings
        self.assertEqual((f[0].check_id, f[0].severity, f[0].message, f[0].cite), (
            "exemption-claimed", "error",
            "small-creditor exemption does not hold: assets 2,785,000,000 are not less "
            "than 2,785,000,000 (iii)(C)", "12 CFR 1026.35(b)(2)(iii)"))

    def test_small_creditor_2001_sold_fails(self) -> None:
        f = run(hpml(creditor=small(sold=2001))).findings
        self.assertEqual(f[0].message, "small-creditor exemption does not hold: first liens "
                                       "sold 2,001 is more than 2,000 (iii)(B)")

    def test_small_creditor_not_rural_and_own_escrow_fail(self) -> None:
        f = run(hpml(creditor=small(rural=False, own=True))).findings
        self.assertEqual(f[0].message, "small-creditor exemption does not hold: no first-lien "
                                       "loan in a rural or underserved area last year (iii)(A); "
                                       "the creditor maintains escrow accounts (iii)(D)")

    def test_idi_at_limits_is_exempt(self) -> None:
        r = run(hpml(creditor=idi())).result
        self.assertEqual((r.escrow, r.escrow_paragraph), ("exempt", "1026.35(b)(2)(vi)"))

    def test_idi_assets_over_limit_fail(self) -> None:
        f = run(hpml(creditor=idi(assets="12485000001"))).findings
        self.assertEqual((f[0].check_id, f[0].message, f[0].cite), (
            "exemption-claimed",
            "insured-institution exemption does not hold: assets 12,485,000,001 are more "
            "than 12,485,000,000 (vi)(A)", "12 CFR 1026.35(b)(2)(vi)"))

    def test_idi_1001_loans_fail(self) -> None:
        f = run(hpml(creditor=idi(loans=1001))).findings
        self.assertEqual(f[0].message, "insured-institution exemption does not hold: first "
                                       "liens 1,001 is more than 1,000 (vi)(B)")

    def test_idi_rural_and_escrow_tests(self) -> None:
        f = run(hpml(creditor=idi(rural=False, own=True))).findings
        self.assertEqual(f[0].message, "insured-institution exemption does not hold: no "
                                       "first-lien loan in a rural or underserved area last "
                                       "year (vi)(C); the creditor maintains escrow accounts (vi)(C)")

    def test_failed_exemption_makes_escrow_required(self) -> None:
        r = run(hpml(creditor=small(sold=2001), stated={"escrow_established": False,
                                                        "escrow_required": False}))
        self.assertEqual(ids(r), [("exemption-claimed", "error"), ("escrow-mismatch", "error"),
                                  ("escrow-missing", "error")])
        self.assertEqual(r.findings[1].message,
                         "stated escrow_required false but the rule gives required")

    def test_commitment_removes_creditor_exemption(self) -> None:
        for creditor, name in ((small(), "small-creditor"), (idi(), "insured-institution")):
            with self.subTest(name=name):
                r = run(hpml(creditor=creditor, commitment_to_buyer_qualifies=False))
                self.assertEqual(r.result.escrow, "required")
                self.assertEqual((r.findings[0].check_id, r.findings[0].severity,
                                  r.findings[0].message, r.findings[0].cite), (
                    "commitment", "warning",
                    "the " + name + " exemption is lost: the loan is committed to a buyer "
                    "that does not meet the exemption tests, so escrow is required",
                    "12 CFR 1026.35(b)(2)(v)"))

    def test_commitment_does_not_remove_purpose_exemption(self) -> None:
        r = run(hpml(purpose_flags=["coop"], creditor=small(),
                     commitment_to_buyer_qualifies=False))
        self.assertEqual((r.result.escrow, r.findings), ("exempt", []))

    def test_condo_master_policy_taxes_only(self) -> None:
        r = run(hpml(condo_master_policy=True))
        self.assertEqual((r.result.escrow, r.result.escrow_paragraph),
                         ("required-taxes-only", "1026.35(b)(2)(ii)"))
        self.assertEqual((r.findings[0].check_id, r.findings[0].severity, r.findings[0].message),
                         ("taxes-only", "info", "escrow is required for property taxes; "
                          "insurance need not be included (master policy)"))

    def test_escrow_mismatch_when_exempt(self) -> None:
        r = run(hpml(purpose_flags=["coop"], stated={"escrow_required": True}))
        self.assertEqual(r.findings[0].message,
                         "stated escrow_required true but the rule gives exempt")
        self.assertEqual(r.findings[0].cite, "12 CFR 1026.35(b)(2)(i)(A)")

    def test_asset_threshold_unknown_year(self) -> None:
        r = run(hpml(creditor=small(), rate_set_date="2027-01-04",
                     consummation_date="2027-01-15", stated={"escrow_established": False}))
        self.assertEqual(r.findings[0].message,
                         "no small-creditor asset threshold for 2027; read comment 35(b)(2)(iii)-1.iii.E")
        self.assertEqual(r.result.escrow, "unknown")
        self.assertNotIn(("escrow-missing", "error"), ids(r))
        r2 = run(hpml(creditor=idi(), rate_set_date="2021-06-01", consummation_date="2021-06-15"))
        self.assertEqual(r2.findings[0].message,
                         "no insured-institution asset threshold for 2021; read comment 35(b)(2)(vi)(A)-1")

    def test_unknown_year_definitive_disqualifiers_require_escrow(self) -> None:
        r = run(hpml(
            creditor=small(own=True),
            rate_set_date="2027-01-04",
            consummation_date="2027-01-15",
            qualified_mortgage=True,
            stated=dict(cancel(request="2032-01-14"), escrow_established=False),
        ))
        self.assertEqual(r.result.escrow, "required")
        self.assertEqual(ids(r), [
            ("exemption-claimed", "error"),
            ("escrow-missing", "error"),
            ("cancel-early", "error"),
        ])
        r2 = run(hpml(
            creditor=idi(loans=1001),
            rate_set_date="2027-01-04",
            consummation_date="2027-01-15",
            qualified_mortgage=True,
            stated={"escrow_established": False},
        ))
        self.assertEqual(r2.result.escrow, "required")
        self.assertEqual(ids(r2), [("exemption-claimed", "error"), ("escrow-missing", "error")])
        r3 = run(hpml(
            creditor=small(),
            commitment_to_buyer_qualifies=False,
            rate_set_date="2027-01-04",
            consummation_date="2027-01-15",
            qualified_mortgage=True,
            stated={"escrow_established": False},
        ))
        self.assertEqual(r3.result.escrow, "required")
        self.assertEqual(ids(r3), [("commitment", "warning"), ("escrow-missing", "error")])

    def test_2025_figures_are_used_for_2025(self) -> None:
        r = run(hpml(creditor=small(assets="2717000000"), rate_set_date="2025-06-02",
                     consummation_date="2025-06-16"))
        self.assertIn("assets 2,717,000,000 are not less than 2,717,000,000", r.findings[0].message)


class CancelTests(unittest.TestCase):
    def test_earliest_is_five_years(self) -> None:
        self.assertEqual(run(hpml()).result.cancel_earliest, date(2031, 3, 15))

    def test_request_one_day_early(self) -> None:
        f = run(hpml(stated=cancel(request="2031-03-14"))).findings
        self.assertEqual((f[0].check_id, f[0].message, f[0].cite), (
            "cancel-early",
            "request 2031-03-14 is 1 day before the earliest 2031-03-15 (five years after 2026-03-15)",
            "12 CFR 1026.35(b)(3)(i)(B)"))

    def test_request_on_earliest_passes(self) -> None:
        self.assertEqual(run(hpml(stated=cancel())).findings, [])

    def test_exactly_80_percent_fails(self) -> None:
        f = run(hpml(stated=cancel(unpaid="160000.00"))).findings
        self.assertEqual((f[0].check_id, f[0].message, f[0].cite), (
            "cancel-ltv",
            "unpaid principal 160,000.00 is 80.00% of the original value 200,000.00; "
            "it must be less than 80%", "12 CFR 1026.35(b)(3)(ii)(A)"))

    def test_one_cent_under_80_percent_passes(self) -> None:
        self.assertEqual(run(hpml(stated=cancel(unpaid="159999.99"))).findings, [])

    def test_delinquent_fails(self) -> None:
        f = run(hpml(stated=cancel(delinquent=True))).findings
        self.assertEqual((f[0].check_id, f[0].message, f[0].cite), (
            "cancel-delinquent", "the consumer is delinquent or in default",
            "12 CFR 1026.35(b)(3)(ii)(B)"))

    def test_leap_day_is_march_1(self) -> None:
        r = run(hpml(rate_set_date="2024-02-01", consummation_date="2024-02-29"))
        self.assertEqual(r.result.cancel_earliest, date(2029, 3, 1))
        self.assertEqual((r.findings[0].check_id, r.findings[0].severity, r.findings[0].message), (
            "leap-day", "info",
            "five years after 2024-02-29 is taken as 2029-03-01 (that year has no February 29)"))

    def test_december_31(self) -> None:
        r = run(hpml(rate_set_date="2026-12-01", consummation_date="2026-12-31"))
        self.assertEqual(r.result.cancel_earliest, date(2031, 12, 31))

    def test_stated_earliest_mismatch(self) -> None:
        f = run(hpml(stated={"escrow_cancel_earliest": "2031-03-14"})).findings
        self.assertEqual((f[0].check_id, f[0].message), (
            "cancel-date-mismatch",
            "stated earliest cancellation 2031-03-14 but five years after 2026-03-15 is 2031-03-15"))

    def test_cancel_not_applicable_when_no_escrow_rule(self) -> None:
        r = run(base(stated=cancel(request="2026-04-01")))
        self.assertEqual(ids(r), [("cancel-not-applicable", "info")])
        self.assertEqual(r.findings[0].message, "no escrow was required under (b)(1), so the "
                                                "(b)(3) cancellation limits do not apply")
        r2 = run(hpml(purpose_flags=["coop"], stated={"escrow_cancel_earliest": "2020-01-01"}))
        self.assertEqual(ids(r2), [("cancel-not-applicable", "info")])


class AppraisalTests(unittest.TestCase):
    def sub(self, amount: str, closing: str, **changes: Any) -> Report:
        return run(base(apr="9.500", lien="subordinate", amount=amount,
                        rate_set_date=closing[:8] + "01", consummation_date=closing, **changes))

    def test_at_2026_threshold_is_exempt(self) -> None:
        r = self.sub("34200.00", "2026-05-15").result
        self.assertEqual((r.appraisal, r.appraisal_paragraph), ("exempt", "1026.35(c)(2)(ii)"))

    def test_over_2026_threshold_is_required(self) -> None:
        r = self.sub("34201.00", "2026-05-15").result
        self.assertEqual((r.appraisal, r.appraisal_paragraph), ("required", "1026.35(c)(3)(i)"))

    def test_2025_threshold(self) -> None:
        self.assertEqual(self.sub("33500.00", "2025-05-15").result.appraisal, "exempt")
        self.assertEqual(self.sub("33501.00", "2025-05-15").result.appraisal, "required")

    def test_unknown_year_is_error(self) -> None:
        r = self.sub("40000.00", "2027-01-15", stated={"appraisal_required": True})
        self.assertEqual(ids(r), [("threshold-unknown", "error")])
        self.assertEqual((r.findings[0].message, r.findings[0].cite), (
            "no appraisal threshold amount for 2027; read comment 35(c)(2)(ii)-3",
            "12 CFR 1026.35(c)(2)(ii)"))
        self.assertEqual(r.result.appraisal, "unknown")

    def test_unknown_year_with_flag_exemption(self) -> None:
        r = self.sub("40000.00", "2027-01-15", qualified_mortgage=True)
        self.assertEqual((r.findings, r.result.appraisal), ([], "exempt"))

    def test_qualified_mortgage_is_exempt(self) -> None:
        r = run(hpml(qualified_mortgage=True)).result
        self.assertEqual((r.appraisal, r.appraisal_paragraph), ("exempt", "1026.35(c)(2)(i)"))

    def test_each_purpose_flag_exemption(self) -> None:
        cases = [("mobile_home_boat_trailer", "(iii)"), ("initial_construction", "(iv)"),
                 ("bridge_12_months_or_less", "(v)"), ("reverse", "(vi)")]
        for flag, para in cases:
            with self.subTest(flag=flag):
                r = run(hpml(purpose_flags=[flag])).result
                self.assertEqual((r.appraisal, r.appraisal_paragraph),
                                 ("exempt", "1026.35(c)(2)" + para))

    def test_coop_and_pace_still_need_appraisal(self) -> None:
        for flag in ("coop", "pace"):
            with self.subTest(flag=flag):
                self.assertEqual(run(hpml(purpose_flags=[flag])).result.appraisal, "required")

    def test_streamlined_refi_first_lien_only(self) -> None:
        r = run(hpml(streamlined_refi=True)).result
        self.assertEqual((r.appraisal, r.appraisal_paragraph), ("exempt", "1026.35(c)(2)(vii)"))
        self.assertEqual(self.sub("90000.00", "2026-05-15", streamlined_refi=True).result.appraisal,
                         "required")

    def test_appraisal_mismatch(self) -> None:
        f = run(hpml(qualified_mortgage=True, stated={"appraisal_required": True})).findings
        self.assertEqual((f[0].check_id, f[0].message, f[0].cite), (
            "appraisal-mismatch", "stated appraisal_required true but the rule gives exempt",
            "12 CFR 1026.35(c)(2)(i)"))


class InputTests(unittest.TestCase):
    def test_input_errors(self) -> None:
        nested = b"[" * 100000 + b"]" * 100000
        cases = [
            (b" " * 1000001, "larger than 1000000 bytes"),
            (b"\xff", "not UTF-8"),
            (b'{"apr": "7.000", "apr": "7.000"}', 'duplicate key "apr"'),
            (b'{"apr": NaN}', "NaN and Infinity are not JSON"),
            (b"{", "not valid JSON"),
            (b'"' + b"[" * 200, "not valid JSON"),
            (nested, "nested too deep"),
            (b"[" * 65 + b"]" * 65, "nested too deep"),
            (b'{"a":' * 65 + b"1" + b"}" * 65, "nested too deep"),
            (b'{"a": "\\\\"' + b"[" * 65, "nested too deep"),
            (b"[" * 64 + b"]" * 64, "top level must be an object"),
            (b"[]", "top level must be an object"),
            (json.dumps(base(lien="[" * 200)).encode("utf-8"), '"lien" must be "first" or "subordinate"'),
        ]
        for data, message in cases:
            with self.subTest(message=message):
                self.assertEqual(error_of(data), message)

    def test_field_errors(self) -> None:
        def drop(key: str) -> Dict[str, Any]:
            loan = base()
            del loan[key]
            return loan

        cases = [
            (base(extra=1), 'unknown key "extra"'),
            (drop("apr"), 'missing "apr"'),
            (drop("consummation_date"), 'missing "consummation_date"'),
            (base(apr=7.5), '"apr" must be a string like "7.125" (three decimals)'),
            (base(apor="6.00"), '"apor" must be a string like "7.125" (three decimals)'),
            (base(lien="second"), '"lien" must be "first" or "subordinate"'),
            (base(amount="500,000.00"), '"amount" must be a string like "250000.00" (no commas)'),
            (base(amount="abc"), '"amount" must be a string like "250000.00" (no commas)'),
            (base(amount="0"), '"amount" must be more than 0'),
            (base(rate_set_date=20260302), '"rate_set_date" must be a date string'),
            (base(rate_set_date="2026-3-2"), '"rate_set_date": not a date; write YYYY-MM-DD'),
            (base(consummation_date="2026-02-30"), '"consummation_date": not a real calendar date'),
            (base(consummation_date="1999-12-31"),
             '"consummation_date": outside the supported range 2000-01-01 to 2099-12-31'),
            (base(purpose_flags="coop"), '"purpose_flags" must be a list'),
            (base(purpose_flags=["boat"]), 'unknown purpose flag "boat"'),
            (base(purpose_flags=["coop", "coop"]), 'repeated purpose flag "coop"'),
            (base(qualified_mortgage=1), '"qualified_mortgage" must be true or false'),
            (base(creditor=[]), '"creditor" must be an object'),
            (base(creditor={"bank": {}}),
             '"creditor" must have exactly one key: "small_creditor" or "idi"'),
            (base(creditor={"idi": 1}), '"idi" must be an object'),
            (base(creditor={"idi": {"assets": "1"}}), 'missing "first_liens_prev_year" in "idi"'),
            (base(creditor={"small_creditor": dict(small()["small_creditor"], x=1)}),
             'unknown key "x" in "small_creditor"'),
            (base(creditor=small(sold=True)),
             '"first_liens_sold_prev_year" must be a whole number from 0 to 1000000000'),
            (base(stated=[]), '"stated" must be an object'),
            (base(stated={"hmpl": True}), 'unknown key "hmpl" in "stated"'),
            (base(stated={"delinquent": True}),
             'cancellation fields must come together: "escrow_cancel_request_date", '
             '"unpaid_principal", "original_value", "delinquent"'),
            (base(stated=cancel(value="0.00")), '"original_value" must be more than 0'),
            (base(rate_set_date="2026-03-16"), '"rate_set_date" is after "consummation_date"'),
            (base(stated=cancel(request="2026-03-14")),
             '"escrow_cancel_request_date" is before "consummation_date"'),
        ]
        for loan, message in cases:
            with self.subTest(message=message):
                self.assertEqual(error_of(json.dumps(loan).encode("utf-8")), message)

    def test_non_ascii_digits_rejected(self) -> None:
        self.assertEqual(error_of(json.dumps(base(apr="\u0667.000")).encode("utf-8")),
                         '"apr" must be a string like "7.125" (three decimals)')


class CliTests(unittest.TestCase):
    def test_clean_file_exit_0(self) -> None:
        code, out, err = cli(["a.json"], {"a.json": json.dumps(base()).encode()})
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "a.json result hpml=no spread=1.000 threshold=1.5 "
                              "paragraph=1026.35(a)(1)(i)\n"
                              "a.json result escrow=not-applicable paragraph=-\n"
                              "a.json result cancel_earliest=-\n"
                              "a.json result appraisal=not-applicable paragraph=-\n" + FOOTER + "\n")

    def test_error_finding_exit_1(self) -> None:
        code, out, _ = cli(["b.json"], {"b.json": json.dumps(hpml(
            stated={"escrow_established": False})).encode()})
        self.assertEqual(code, 1)
        self.assertIn("b.json escrow-missing error: an escrow account is required but was not "
                      "established before consummation [12 CFR 1026.35(b)(1)]\n", out)

    def test_warning_only_exit_0(self) -> None:
        code, _, _ = cli(["c.json"], {"c.json": json.dumps(hpml(
            creditor=idi(), commitment_to_buyer_qualifies=False)).encode()})
        self.assertEqual(code, 0)

    def test_input_error_exit_2(self) -> None:
        loan = base()
        del loan["apr"]
        code, out, err = cli(["x.json", "a.json", "gone.json"], {
            "x.json": json.dumps(loan).encode(), "a.json": json.dumps(base()).encode()})
        self.assertEqual(code, 2)
        self.assertEqual(err, 'x.json: input error: missing "apr"\n'
                              "gone.json: input error: cannot read file\n")
        self.assertIn("a.json result hpml=no", out)

    def test_non_numeric_amount_exit_2(self) -> None:
        code, _, err = cli(["y.json"], {"y.json": json.dumps(base(amount="lots")).encode()})
        self.assertEqual((code, err), (2, 'y.json: input error: "amount" must be a string like '
                                          '"250000.00" (no commas)\n'))

    def test_usage_errors(self) -> None:
        for argv in ([], ["--json"], ["--json", "--json", "a"], ["-x", "a"]):
            with self.subTest(argv=argv):
                self.assertEqual(cli(argv, {}), (2, "", USAGE + "\n"))

    def test_json_output(self) -> None:
        code, out, _ = cli(["--json", "d.json"], {"d.json": json.dumps(hpml(
            stated={"escrow_established": False})).encode()})
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["not_checked"], FOOTER)
        self.assertEqual(data["files"][0]["file"], "d.json")
        self.assertEqual(data["files"][0]["findings"], [{
            "check": "escrow-missing", "severity": "error",
            "message": "an escrow account is required but was not established before consummation",
            "cite": "12 CFR 1026.35(b)(1)"}])
        self.assertEqual(data["files"][0]["result"], {
            "hpml": True, "spread": "2.000", "threshold": "1.5",
            "hpml_paragraph": "1026.35(a)(1)(i)", "escrow": "required",
            "escrow_paragraph": "1026.35(b)(1)", "cancel_earliest": "2031-03-15",
            "appraisal": "required", "appraisal_paragraph": "1026.35(c)(3)(i)"})

    def test_footer_text(self) -> None:
        self.assertEqual(FOOTER, "not checked: whether the APOR row is the comparable "
                                 "transaction, the April 1 two-year lookback, rural or "
                                 "underserved status, HPML appraisal copy and timing rules in "
                                 "(c)(5) and (c)(6), the (c)(4) second appraisal, state law")


class RulesTests(unittest.TestCase):
    def test_year_tables(self) -> None:
        self.assertEqual(sorted(rules.SMALL_CREDITOR_ASSETS), [2022, 2023, 2024, 2025, 2026])
        self.assertEqual(rules.SMALL_CREDITOR_ASSETS[2026], Decimal("2785000000"))
        self.assertEqual(rules.IDI_ASSETS[2026], Decimal("12485000000"))
        self.assertEqual(rules.IDI_ASSETS[2022], Decimal("10473000000"))
        self.assertEqual(rules.APPRAISAL_AMOUNT[2024], Decimal("32400"))
        self.assertEqual(sorted(rules.APPRAISAL_AMOUNT), [2022, 2023, 2024, 2025, 2026])


if __name__ == "__main__":
    unittest.main()
