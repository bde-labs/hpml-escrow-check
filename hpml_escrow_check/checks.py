from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_DOWN
from typing import List, Optional
from . import rules

@dataclass(frozen=True)
class Finding:
    check_id: str
    severity: str
    message: str
    cite: str

@dataclass(frozen=True)
class Result:
    hpml: bool
    spread: Decimal
    threshold: Decimal
    hpml_paragraph: str
    escrow: str
    escrow_paragraph: Optional[str]
    cancel_earliest: Optional[date]
    appraisal: str
    appraisal_paragraph: Optional[str]

@dataclass
class Report:
    findings: List[Finding] = field(default_factory=list)
    result: Optional[Result] = None

    @property
    def has_error(self):
        return any(f.severity == 'error' for f in self.findings)

def check_loan(loan):
    findings = []
    def add(check, severity, message, paragraph):
        findings.append(Finding(check, severity, message, '12 CFR ' + paragraph))
    def text(value):
        return str(value).lower()
    st = loan.stated
    spread = loan.apr - loan.apor
    threshold, hp = rules.hpml_threshold(loan.lien, loan.amount, loan.conforming_limit)
    hpml = spread >= threshold
    if st.hpml is not None and st.hpml != hpml:
        add('hpml-mismatch', 'error', 'stated hpml {} but the spread {} is {} the {} threshold'.format(text(st.hpml), spread, 'at or above' if hpml else 'below', threshold), hp)
    escrow, ep = 'not-applicable', None
    if hpml and loan.lien == 'first':
        escrow = None
        for flag, letter in (('coop', 'A'), ('initial_construction', 'B'), ('bridge_12_months_or_less', 'C'), ('reverse', 'D'), ('pace', 'E')):
            if flag in loan.purpose_flags and (flag != 'pace' or loan.consummation_date >= rules.PACE_FROM):
                escrow, ep = 'exempt', '1026.35(b)(2)(i)(' + letter + ')'
                break
        if escrow is None and loan.creditor is not None:
            c = loan.creditor
            small = c.kind == 'small_creditor'
            name = 'small-creditor' if small else 'insured-institution'
            para = '1026.35(b)(2)(iii)' if small else '1026.35(b)(2)(vi)'
            limit = rules.threshold_for(rules.SMALL_CREDITOR_ASSETS if small else rules.IDI_ASSETS, loan.consummation_date.year)
            if limit is None:
                comment = '35(b)(2)(iii)-1.iii.E' if small else '35(b)(2)(vi)(A)-1'
                add('threshold-unknown', 'error', 'no {} asset threshold for {}; read comment {}'.format(name, loan.consummation_date.year, comment), para)
                escrow = 'unknown'
            else:
                failures = []
                if small:
                    if not c.rural: failures.append('no first-lien loan in a rural or underserved area last year (iii)(A)')
                    if c.first_liens > rules.SMALL_CREDITOR_SOLD_MAX: failures.append('first liens sold {:,} is more than 2,000 (iii)(B)'.format(c.first_liens))
                    if c.assets >= limit: failures.append('assets {} are not less than {} (iii)(C)'.format(rules.money(c.assets), rules.money(limit)))
                    if c.own_escrow: failures.append('the creditor maintains escrow accounts (iii)(D)')
                else:
                    if c.assets > limit: failures.append('assets {} are more than {} (vi)(A)'.format(rules.money(c.assets), rules.money(limit)))
                    if c.first_liens > rules.IDI_FIRST_LIENS_MAX: failures.append('first liens {:,} is more than 1,000 (vi)(B)'.format(c.first_liens))
                    if not c.rural: failures.append('no first-lien loan in a rural or underserved area last year (vi)(C)')
                    if c.own_escrow: failures.append('the creditor maintains escrow accounts (vi)(C)')
                if failures:
                    add('exemption-claimed', 'error', name + ' exemption does not hold: ' + '; '.join(failures), para)
                elif not loan.commitment_to_buyer_qualifies:
                    add('commitment', 'warning', 'the {} exemption is lost: the loan is committed to a buyer that does not meet the exemption tests, so escrow is required'.format(name), '1026.35(b)(2)(v)')
                else:
                    escrow, ep = 'exempt', para
        if escrow is None:
            if loan.condo_master_policy:
                escrow, ep = 'required-taxes-only', '1026.35(b)(2)(ii)'
                add('taxes-only', 'info', 'escrow is required for property taxes; insurance need not be included (master policy)', ep)
            else:
                escrow, ep = 'required', '1026.35(b)(1)'
    required = escrow in ('required', 'required-taxes-only')
    if escrow != 'unknown':
        if st.escrow_required is not None and st.escrow_required != required:
            add('escrow-mismatch', 'error', 'stated escrow_required {} but the rule gives {}'.format(text(st.escrow_required), escrow), ep or '1026.35(b)(1)')
        if required and st.escrow_established is False:
            add('escrow-missing', 'error', 'an escrow account is required but was not established before consummation', '1026.35(b)(1)')
    earliest = None
    if required:
        earliest, leap = rules.add_five_years(loan.consummation_date)
        cp = '1026.35(b)(3)(i)(B)'
        if leap:
            add('leap-day', 'info', 'five years after {} is taken as {} (that year has no February 29)'.format(loan.consummation_date, earliest), cp)
        if st.escrow_cancel_earliest is not None and st.escrow_cancel_earliest != earliest:
            add('cancel-date-mismatch', 'error', 'stated earliest cancellation {} but five years after {} is {}'.format(st.escrow_cancel_earliest, loan.consummation_date, earliest), cp)
        if st.escrow_cancel_request_date is not None:
            if st.escrow_cancel_request_date < earliest:
                days = (earliest - st.escrow_cancel_request_date).days
                add('cancel-early', 'error', 'request {} is {} {} before the earliest {} (five years after {})'.format(st.escrow_cancel_request_date, days, 'day' if days == 1 else 'days', earliest, loan.consummation_date), cp)
            if st.unpaid_principal >= rules.CANCEL_LTV * st.original_value:
                pct = (st.unpaid_principal * 100 / st.original_value).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
                add('cancel-ltv', 'error', 'unpaid principal {} is {}% of the original value {}; it must be less than 80%'.format(rules.money(st.unpaid_principal), pct, rules.money(st.original_value)), '1026.35(b)(3)(ii)(A)')
            if st.delinquent:
                add('cancel-delinquent', 'error', 'the consumer is delinquent or in default', '1026.35(b)(3)(ii)(B)')
    elif escrow != 'unknown' and (st.escrow_cancel_request_date is not None or st.escrow_cancel_earliest is not None):
        add('cancel-not-applicable', 'info', 'no escrow was required under (b)(1), so the (b)(3) cancellation limits do not apply', '1026.35(b)(3)(i)')
    appraisal, ap = 'not-applicable', None
    if hpml:
        appraisal = None
        limit = rules.threshold_for(rules.APPRAISAL_AMOUNT, loan.consummation_date.year)
        if loan.qualified_mortgage:
            appraisal, ap = 'exempt', '1026.35(c)(2)(i)'
        elif limit is not None and loan.amount <= limit:
            appraisal, ap = 'exempt', '1026.35(c)(2)(ii)'
        else:
            for flag, numeral in (('mobile_home_boat_trailer', 'iii'), ('initial_construction', 'iv'), ('bridge_12_months_or_less', 'v'), ('reverse', 'vi')):
                if flag in loan.purpose_flags:
                    appraisal, ap = 'exempt', '1026.35(c)(2)(' + numeral + ')'
                    break
            if appraisal is None and loan.streamlined_refi and loan.lien == 'first':
                appraisal, ap = 'exempt', '1026.35(c)(2)(vii)'
            if appraisal is None:
                if limit is None:
                    appraisal = 'unknown'
                    add('threshold-unknown', 'error', 'no appraisal threshold amount for {}; read comment 35(c)(2)(ii)-3'.format(loan.consummation_date.year), '1026.35(c)(2)(ii)')
                else:
                    appraisal, ap = 'required', '1026.35(c)(3)(i)'
    if appraisal != 'unknown' and st.appraisal_required is not None and st.appraisal_required != (appraisal == 'required'):
        add('appraisal-mismatch', 'error', 'stated appraisal_required {} but the rule gives {}'.format(text(st.appraisal_required), appraisal), ap or '1026.35(c)(3)(i)')
    return Report(findings, Result(hpml, spread, threshold, hp, escrow, ep, earliest, appraisal, ap))
