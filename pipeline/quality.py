def check(report, minimum):
    return (report['macro_f1'] >= minimum and report['invalid_passed'] == report['invalid_total']
            and report['invalid_total'] > 0)
