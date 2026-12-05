# hpml-escrow-check

Check whether a made-up mortgage is a higher-priced mortgage loan and which escrow rules apply.

[![Checks](https://github.com/bde-labs/hpml-escrow-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/hpml-escrow-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/hpml-escrow-check hpml-escrow-check path/to/input

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/hpml-escrow-check
hpml-escrow-check path/to/input

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/hpml-escrow-check.git && cd hpml-escrow-check
python3 -B -m hpml_escrow_check samples/clean.json
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, the bundled sample prints:

```
samples/clean.json result hpml=yes spread=1.625 threshold=1.5 paragraph=1026.35(a)(1)(i)
samples/clean.json result escrow=required paragraph=1026.35(b)(1)
samples/clean.json result cancel_earliest=2031-03-16
samples/clean.json result appraisal=required paragraph=1026.35(c)(3)(i)
not checked: whether the APOR row is the comparable transaction, the April 1 two-year lookback, rural or underserved status, HPML appraisal copy and timing rules in (c)(5) and (c)(6), the (c)(4) second appraisal, state law
```

An offline checker for **made-up** mortgage files against the higher-priced mortgage loan rule in Regulation Z, 12 CFR 1026.35 (eCFR text in force from 2026-03-01), and its official commentary.

**Engineering demo on made-up numbers. Not legal advice.** The user supplies the average prime offer rate (APOR) and the conforming loan limit. The CFPB APOR table, the official commentary (Supplement I to part 1026) and state law win over this tool. Never put a real borrower, loan or lender in an input file.

## Run

    python3 -B -m hpml_escrow_check [--json] FILE.json...

Exit 0 when clean, 1 when any finding is an `error`, 2 for an unreadable or invalid file or a usage error.

## Input

One JSON object per file. Required: `apr` and `apor` (strings with three decimals, like `"7.125"`), `lien` (`"first"` or `"subordinate"`), `amount` and `conforming_limit` (strings like `"250000.00"`, no commas), `rate_set_date` and `consummation_date` (`YYYY-MM-DD`, 2000-01-01 to 2099-12-31).

Optional: `purpose_flags` (any of `coop`, `initial_construction`, `bridge_12_months_or_less`, `reverse`, `pace`, `mobile_home_boat_trailer`), `condo_master_policy`, `qualified_mortgage`, `streamlined_refi`, `commitment_to_buyer_qualifies` (all `true`/`false`; the last defaults to `true`), `creditor` (`{"small_creditor": {...}}` or `{"idi": {...}}`, each with `assets`, a prior-year first-lien count, `rural_or_underserved_prev_year` and `maintains_own_escrow`), and `stated` (what the file claims: `hpml`, `escrow_required`, `escrow_established`, `appraisal_required`, `escrow_cancel_earliest`, and the cancellation group `escrow_cancel_request_date`, `unpaid_principal`, `original_value`, `delinquent`, which must come together). Anything else is rejected.

## What it checks

- (a)(1): higher-priced when APR minus APOR is 1.5 or more (first lien, amount not above the limit), 2.5 or more (first lien above the limit) or 3.5 or more (subordinate lien).
- (b)(1) and (b)(2): escrow for a first-lien higher-priced loan, the (b)(2)(i) purpose exemptions, the (b)(2)(ii) master-policy rule (taxes only), the small-creditor (b)(2)(iii) and insured-institution (b)(2)(vi) tests, and the (b)(2)(v) buyer-commitment override.
- (b)(3): cancellation no earlier than five years after consummation, unpaid principal below 80% of the original value, and no delinquency.
- (c)(2) and (c)(3)(i): whether an interior-visit appraisal is required, and which exemption applies.

## Choices this tool makes

- All arithmetic uses `Decimal`. The file gives one `rate_set_date`: it must be the last date the rate was set before consummation.
- Asset limits and the appraisal amount threshold come from the commentary for consummation years 2022 to 2026. Any other year gives `threshold-unknown` when that figure is needed.
- Five years after February 29 is taken as March 1 (an `info` finding says so).
- The PACE escrow exemption is used only for consummation on or after 2026-03-01, when it entered the text.
- The PACE start date is keyed to the consummation date. The amendment's own applicability rule (90 FR 2501) was not read.
- `amount` is used both as the principal obligation for (a)(1) and as the amount of credit extended for the (c)(2)(ii) appraisal threshold.
- `maintains_own_escrow` must already leave out the escrow accounts that (b)(2)(iii)(D) allows: escrows for first-lien higher-priced loans applied for from 2010-04-01 to before 2021-06-17, and escrows set up after consummation to help a distressed consumer.
- The (b)(2)(v) commitment override removes only the small-creditor and insured-institution exemptions, never a (b)(2)(i) purpose exemption.

## Not checked

Whether the APOR row is the comparable transaction, the April 1 two-year lookback, rural or underserved status, HPML appraisal copy and timing rules in (c)(5) and (c)(6), the (c)(4) second appraisal, state law.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/hpml-escrow-check/issues) or start a [discussion](https://github.com/bde-labs/hpml-escrow-check/discussions). Run `bash check` from the repository root to verify all tests offline.
