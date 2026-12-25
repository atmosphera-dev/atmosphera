#!/usr/bin/env python3
"""Regional formatting and literal substitution through real callers (VM only)."""
from translation_probe import parse_args, play, unreached

# A VPN profile may be named anything; its label must show exactly that name.
NAMES = ["A$$B$&C$`D$'E", '{name} {count}']


def language(select, published, name=NAMES[0]):
    step = {'published': published, 'plugin': {'name': name},
            'calls': [{'key': 'actions.connect-vpn', 'values': {'name': name}}]}
    return step if select is None else {'select': select, **step}


# name, system locale, saved preference, steps, expected (locale, first day of week)
CASES = [
    ('automatic-returns', 'en_AU', '', [language(None, 'en'), language('fr', 'fr'), language('', 'en')],
     [('en_AU', 1), ('fr', 1), ('en_AU', 1)]),
    ('same-dictionary', 'en_AU', 'en', [language(None, 'en'), language('', 'en', NAMES[1]), language('en', 'en')],
     [('en', 0), ('en_AU', 1), ('en', 0)]),
    ('region-without-catalog', 'el_GR', '', [language(None, 'en')], [('el_GR', 1)]),
    ('region-of-catalog', 'fr_CA', '', [language(None, 'fr')], [('fr_CA', 0)]),
]


def problems(name, steps, expected, found):
    failures = unreached(name, steps, found)
    for step, want, report in zip(steps, expected, found):
        vpn = step['plugin']['name']
        if (report['locale'], report['firstDay']) != want:
            failures.append(f'{name}: {step["published"]} uses {report["locale"]}, first day {report["firstDay"]}; expected {want}')
        if vpn not in report['texts'][0]:
            failures.append(f'{name}: core label {report["texts"][0]!r}')
        if report['plugin'] != ['Connect to ' + vpn, '2: ' + vpn]:
            failures.append(f'{name}: plugin labels {report["plugin"]}')
    return failures


def main():
    source, output = parse_args(__doc__)
    failures = []
    for name, system, saved, steps, expected in CASES:
        failures += problems(name, steps, expected, play(source, output, name, steps, saved=saved, system=system))
    print('\n'.join(failures))
    print('TRANSLATION_LOCALE:', 'FAIL' if failures else 'PASS')
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
