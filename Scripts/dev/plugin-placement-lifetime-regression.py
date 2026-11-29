#!/usr/bin/env python3
"""Guest-only native placement API lifetime proof."""
import argparse
import fcntl
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess

from fixture_receipts import receipt_run, stage_receipt
from guest_profile import activate_profile, profile_argument


SPEC = importlib.util.spec_from_file_location(
    'entry_routes', Path(__file__).with_name('plugin-settings-entry-routes-regression.py'))
routes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(routes)
runner = routes.runner


@receipt_run
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    profile_argument(parser)
    for name in ('source', 'work-root', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    profile = activate_profile(args.guest_profile)
    profile.prepare_roots()
    if args.source.resolve() != Path(__file__).resolve().parents[2]:
        parser.error('execute supplied source')
    for path, parent in ((args.work_root, profile.work_base), (args.output, profile.journal_base)):
        if path != path.resolve() or path == parent or not path.is_relative_to(parent) or path.exists():
            parser.error('fresh roots must belong to the verified guest profile')
    with (profile.work_base / '.plugin-settings-host-assets.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        args.work_root.mkdir(); args.output.mkdir()
        outputs = subprocess.run(['niri', 'msg', '--json', 'outputs'], env=profile.session_environment(),
                                 check=True, capture_output=True, text=True, timeout=10)
        routes.seed(args.work_root, args.source, 'global-bar', sorted(json.loads(outputs.stdout))[0])
        plugin = args.work_root / 'config/plugins/values-fixture'
        routes.select_fixture_version(plugin, json.loads((plugin / 'manifest.json').read_text())['version'])
        install = args.work_root / 'install'
        shutil.copytree(args.source, install, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
        try:
            text = runner.run_fixture(profile, install, args.work_root, args.output,
                                      args.source / 'Scripts/dev/fixtures/plugin-placement-lifetime.qml', timeout=35)
        finally:
            (args.work_root / 'config/settings').chmod(0o700)
        if 'PLACEMENT_LIFETIME: PASS' not in text or any(marker in text for marker in routes.COLD_REJECTED):
            raise RuntimeError('placement lifetime proof failed')
        stage_receipt(args.output / 'result.json', dict(status='PASS', nativePlacement=True, distinctDuplicateHandles=True))
        runner.remove_completed_installs(args.work_root, args.output)
        print('PLACEMENT_LIFETIME: PASS', flush=True)


if __name__ == '__main__':
    main()
