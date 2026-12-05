import json
from .loan import InputError, load_loan, MAX_BYTES
from .checks import check_loan

USAGE = 'usage: python3 -B -m hpml_escrow_check [--json] FILE.json...'
FOOTER = 'not checked: whether the APOR row is the comparable transaction, the April 1 two-year lookback, rural or underserved status, HPML appraisal copy and timing rules in (c)(5) and (c)(6), the (c)(4) second appraisal, state law'

def read_file(path):
    with open(path, 'rb') as f:
        return f.read(MAX_BYTES + 1)

def render(name, report):
    lines = ['{} {} {}: {} [{}]'.format(name, f.check_id, f.severity, f.message, f.cite) for f in report.findings]
    r = report.result
    lines.extend([
        '{} result hpml={} spread={} threshold={} paragraph={}'.format(name, 'yes' if r.hpml else 'no', r.spread, r.threshold, r.hpml_paragraph),
        '{} result escrow={} paragraph={}'.format(name, r.escrow, r.escrow_paragraph or '-'),
        '{} result cancel_earliest={}'.format(name, r.cancel_earliest or '-'),
        '{} result appraisal={} paragraph={}'.format(name, r.appraisal, r.appraisal_paragraph or '-')])
    return '\n'.join(lines) + '\n'

def to_json(name, report):
    r = report.result
    return {'file': name, 'findings': [{'check': f.check_id, 'severity': f.severity, 'message': f.message, 'cite': f.cite} for f in report.findings], 'result': {'hpml': r.hpml, 'spread': str(r.spread), 'threshold': str(r.threshold), 'hpml_paragraph': r.hpml_paragraph, 'escrow': r.escrow, 'escrow_paragraph': r.escrow_paragraph, 'cancel_earliest': r.cancel_earliest.isoformat() if r.cancel_earliest else None, 'appraisal': r.appraisal, 'appraisal_paragraph': r.appraisal_paragraph}}

def main(argv, stdout, stderr, reader=read_file):
    json_mode = False
    files = []
    for arg in argv:
        if arg == '--json' and not json_mode:
            json_mode = True
        elif arg.startswith('-'):
            stderr.write(USAGE + '\n')
            return 2
        else:
            files.append(arg)
    if not files:
        stderr.write(USAGE + '\n')
        return 2
    results = []
    exit_code = 0
    for name in files:
        try:
            report = check_loan(load_loan(reader(name)))
        except OSError:
            stderr.write(name + ': input error: cannot read file\n')
            exit_code = 2
            continue
        except InputError as exc:
            stderr.write(name + ': input error: ' + exc.message + '\n')
            exit_code = 2
            continue
        if report.has_error and exit_code == 0:
            exit_code = 1
        if json_mode:
            results.append(to_json(name, report))
        else:
            stdout.write(render(name, report))
    if json_mode:
        stdout.write(json.dumps({'files': results, 'not_checked': FOOTER}, indent=2, sort_keys=True) + '\n')
    else:
        stdout.write(FOOTER + '\n')
    return exit_code

def main_cli():
    import sys
    return main(sys.argv[1:], sys.stdout, sys.stderr)
