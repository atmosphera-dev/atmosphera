#!/usr/bin/env python3
"""Disk usage by exact mount path: the rules, GNU df itself, and the service."""
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

from service_fixture import ROOT, probe
from system_stat_fixture import system_stats

WORKER = ROOT / 'Scripts/python/src/system'
sys.path.insert(0, str(WORKER))
try:
    import disk_records as disks
except ImportError:
    disks = None  # Before the worker existed; its own tests are skipped.

STUB = '''import json, os, time
class DiskError(Exception): pass
def sample():
    work = os.environ["WORK"]
    with open(work + "/requests", "a") as log: log.write(f"{os.getpid()}\\n")
    while os.path.exists(work + "/hold"): time.sleep(0.02)
    text = open(work + "/mounts.json").read()
    if text == "bad": raise DiskError("controlled failure")
    return {"mounts": json.loads(text), "failed": []}
'''
PROBE = probe('''
    function use(used: bool): void {
      if (used)
        SystemStatService.registerComponent("fixture");
      else
        SystemStatService.unregisterComponent("fixture");
    }
    function refresh(times: int): void {
      for (let i = 0; i < times; i++)
        SystemStatService.sampler().refresh();
    }
    function state(): string {
      const service = SystemStatService;
      return JSON.stringify({
        "percents": service.diskPercents,
        "available": service.diskAvailPercents,
        "used": service.diskUsedGb,
        "size": service.diskSizeGb,
        "histories": service.diskHistories,
        "text": Object.keys(service.diskPercents).map(path => service.formatDiskDisplay(path, {"padding": true}))
      });
    }
''', 'import qs.Services.System')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const row = (target, percent) => ({"target": target, "size": "4000000000", "used": "1000000000", "available": "-500000000", "percent": percent});
      const first = Disks.next(Disks.empty(), [row("/a", 25), row("/a ", 30)], 3);
      same("paths stay apart", first.percents, {"/a": 25, "/a ": 30});
      same("amounts", [first.sizeGb["/a"], first.usedGb["/a"], first.availableGb["/a"], first.availPercents["/a"]], [4, 1, -0.5, -12]);
      const second = Disks.next(first, [row("/a", 26)], 3);
      same("history", second.histories, {"/a": [0, 25, 26]});
      same("the earlier sample is unchanged", first.histories["/a"], [0, 0, 25]);
      const unknown = Disks.next(first, [{"target": "/a", "size": null, "used": null, "available": null, "percent": null}], 3);
      same("unknown amounts", [unknown.percents["/a"], unknown.sizeGb["/a"], unknown.availPercents["/a"]], [0, 0, 0]);
      same("incomplete samples", [undefined, [], [row("a", 1)], [row("/a", 1.5)], [Object.assign(row("/a", 1), {"size": 5})]].map(mounts => Disks.next(first, mounts, 3)), [null, null, null, null, null]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/DiskUsageSnapshot.js" as Disks')


def mount(source, target, root='/', device=1, kind='ext4'):
    source, kind = source.encode(), kind.encode()
    return disks.Mount(source, target.encode(), None if root is None else root.encode(), kind, device,
                       kind in disks.DUMMY_TYPES, disks.is_remote(source, kind))


def usage(blocks, free, available, unit=1, small=0):
    return SimpleNamespace(f_blocks=blocks, f_bfree=free, f_bavail=available, f_frsize=unit, f_bsize=small)


def mount_script(work, body):
    """Run in a private mount namespace, so nothing here changes the guest."""
    return subprocess.run(['unshare', '--user', '--map-root-user', '--mount', 'sh', '-ec', body, 'sh', str(work)],
                          text=True, capture_output=True, timeout=60)


@unittest.skipUnless(disks, 'no disk usage worker in this tree')
class Records(unittest.TestCase):
    def test_paths_are_decoded_once(self):
        line = rb'36 35 98:0 /r\040oot /a\040b\011\012\134040\040 rw,noatime shared:1 master:2 - ext4 /dev/x\040y rw'
        found, = disks.parse_mountinfo(line + b'\n')
        self.assertEqual((found.target, found.root, found.source), (b'/a b\t\n\\040 ', b'/r oot', b'/dev/x y'))
        self.assertEqual(found.device, os.makedev(98, 0))
        for broken in (b'36 35 x /r /t rw - ext4 s rw', b'36 35 1:2 /r /t rw ext4 s rw', b'junk'):
            with self.assertRaises(disks.DiskError):
                disks.parse_mountinfo(broken)

    def test_mtab_is_read_only_without_mountinfo(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as scratch:
            table = Path(scratch) / 'mtab'
            table.write_bytes(b'# note\n/dev/a /x\\040y ext4 rw 0 0\n/x /y none rw,bind 0 0\n/x /z none rw 0 0\n')
            found = disks.read_mounts(scratch + '/absent', table)
        self.assertEqual([(row.target, row.dummy, row.root) for row in found],
                         [(b'/x y', False, None), (b'/y', False, None), (b'/z', True, None)])

    def test_selection(self):
        at = {}
        def pick(*mounts):
            return [row.target.decode() for row in disks.select(mounts, lambda target: at.get(target, 1))]
        self.assertEqual(pick(mount('/dev/a', '/long/path'), mount('/dev/a', '/x')), ['/x'], 'nearer the root')
        self.assertEqual(pick(mount('/dev/a', '/x/y', '/'), mount('/dev/a', '/x', '/sub')), ['/x/y'], 'a bind of a subdirectory')
        self.assertEqual(pick(mount('tmpfs', '/x'), mount('/dev/a', '/long')), ['/long'], 'a real device')
        self.assertEqual(pick(mount('/dev/a', '/long'), mount('tmpfs', '/x')), ['/x'], 'the rules are alternatives')
        self.assertEqual(pick(mount('a', '/x'), mount('b', '/x'))[0], '/x', 'an overmount')
        self.assertEqual(disks.select([mount('a', '/x'), mount('b', '/x')], lambda target: 1)[0].source, b'b')
        self.assertEqual(pick(mount('h:/a', '/x'), mount('h:/b', '/y')), ['/x', '/y'], 'two remote exports')
        at[b'/other'] = 2
        self.assertEqual(pick(mount('/dev/a', '/long'), mount('/dev/b', '/other'), mount('/dev/a', '/x')), ['/x', '/other'],
                         'a replacement keeps its place')
        at[b'/gone'] = None
        self.assertEqual(pick(mount('/dev/a', '/x'), mount('/dev/a', '/gone')), ['/x', '/gone'], 'no device to compare')

    def test_remote(self):
        for source, kind, remote in (('h:/x', 'nfs', True), ('//h/x', 'cifs', True), ('//h/x', 'ext4', False),
                                     ('x', 'afs', True), ('-hosts', 'autofs', True), ('/dev/a', 'btrfs', False)):
            self.assertEqual(disks.is_remote(source.encode(), kind.encode()), remote, (source, kind))

    def test_amounts(self):
        fields = disks.usage_fields
        self.assertEqual(fields(usage(1000, 600, 500, 4096), 64),
                         {'size': 4096000, 'used': 1638400, 'available': 2048000, 'percent': 45}, 'reserved blocks')
        self.assertEqual(fields(usage(10, 5, 5, 0, 512), 64)['size'], 5120, 'the older block size field')
        self.assertIsNone(fields(usage(0, 0, 0), 64))
        self.assertEqual(fields(usage(100, 10, -5), 64)['available'], -5)
        self.assertEqual(fields(usage(100, 10, -5), 64)['percent'], 106)
        self.assertEqual(fields(usage(-1, 5, 5), 64), {'size': None, 'used': None, 'available': 5, 'percent': None})
        self.assertIsNone(fields(usage(10, 5, -2), 64)['available'], 'unknown, not minus two')
        self.assertEqual(fields(usage(-3, 0, 0), 64)['size'], disks.WORD - 3, 'a large count, not a negative one')
        more_free = fields(usage(10, 11, 5), 64)
        self.assertEqual((more_free['used'], more_free['percent']), (-1, None))
        self.assertEqual(fields(usage(1, 0, 0, -2), 32)['size'], (1 << 32) - 2)
        self.assertEqual(fields(usage(1, 0, 0, -2), 64)['size'], (1 << 64) - 2)
        self.assertEqual(fields(usage(3, 1, 1), 64)['percent'], 67, 'rounded up')

    def test_number_format(self):
        def width(long, **config):
            facts = {'SIZEOF_LONG': long, 'SIZEOF_LONG_LONG': 8, 'SIZEOF_OFF_T': 8, **config}
            return disks.unit_width(facts.get, long, 8, 'cpython', 'linux')
        self.assertEqual(width(8), 64)
        self.assertEqual(width(4, HAVE_LARGEFILE_SUPPORT=1), 32)
        for arguments in ({'long': 4}, {'long': 8, 'SIZEOF_OFF_T': 4}, {'long': 8, 'SIZEOF_LONG': 4}):
            with self.assertRaises(disks.DiskError):
                width(**arguments)
        self.assertIn(disks.unit_width(), (32, 64))

    def test_one_unreadable_mount_does_not_hide_the_others(self):
        def statvfs(target):
            code = {b'/dead': errno.ENOTCONN, b'/private': errno.EACCES}.get(target)
            if code:
                raise OSError(code, os.strerror(code))
            return usage(10, 5, 5)
        mounts = [mount('/dev/a', '/ok', device=1), mount('x', '/dead', device=2), mount('y', '/private', device=3)]
        reply = disks.sample(mounts, statvfs, lambda target: None)
        self.assertEqual([row['target'] for row in reply['mounts']], ['/ok'])
        self.assertEqual(len(reply['failed']), 1)
        self.assertIn('/dead', reply['failed'][0])
        with self.assertRaises(disks.DiskError):
            disks.sample(mounts[1:2], statvfs, lambda target: None)

    def test_efivarfs_is_never_asked(self):
        asked = []
        def statvfs(target):
            asked.append(target)
            return usage(10, 5, 5)
        disks.sample([mount('/dev/a', '/ok'), mount('efivarfs', '/efi', device=2, kind='efivarfs')], statvfs, lambda target: asked.append(target))
        self.assertNotIn(b'/efi', asked)

    def test_same_list_as_df(self):
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as scratch:
            work = Path(scratch)
            script = f'''cd "$1"
mkdir plain "with space" sub over lower upper work merged
mount -t tmpfs -o size=8m one plain
mount -t tmpfs -o size=4m two "with space"
head -c 1000000 /dev/zero > "with space/file"
mkdir plain/inner; mount --bind plain/inner sub
mount -t tmpfs -o size=2m three over; mount -t tmpfs -o size=1m four over
df --output=pcent,used,size,avail,target --block-size=1 -x efivarfs > df.txt 2>df.err || true
printf '{{"id":7}}\\n' | python3 -B "{WORKER}/disk-usage.py" > ours.txt'''
            result = mount_script(work, script)
            self.assertEqual(result.returncode, 0, result.stderr)
            reply = json.loads((work / 'ours.txt').read_text())
            self.assertEqual(reply['id'], 7)
            table = [line.split(None, 4) for line in (work / 'df.txt').read_text().splitlines()[1:]]
        # The guest's busy filesystems change between the two readings.
        self.assertEqual([row['target'] for row in reply['mounts']], [row[4] for row in table])
        ours = {row['target']: [f"{row['percent']}%", row['used'], row['size'], row['available']] for row in reply['mounts']}
        still = {row[4]: row[:4] for row in table if row[4].startswith(str(work))}
        self.assertEqual(len(still), 3)
        self.assertEqual({target: ours[target] for target in still}, still)

    def test_unusual_paths_survive(self):
        names = ['trailing ', 'tab\there', 'line\nbreak', 'octal\\040', '@@DF_END@@', 'umlaut \u00fc']
        with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as scratch:
            work = Path(scratch)
            for name in names:
                (work / name).mkdir()
            result = mount_script(work, f'''cd "$1"
for name in */; do mount -t tmpfs none "./${{name%/}}"; done
printf '{{"id":1}}\\n' | python3 -B "{WORKER}/disk-usage.py"''')
            self.assertEqual(result.returncode, 0, result.stderr)
            targets = {row['target'] for row in json.loads(result.stdout)['mounts']}
        self.assertLessEqual({f'{work}/{name}' for name in names}, targets)


class Service(unittest.TestCase):
    def fixture(self):
        fixture = system_stats(self)
        if WORKER.is_dir():
            shutil.copytree(WORKER, fixture.shell / 'Scripts/python/src/system')
            (fixture.shell / 'Scripts/python/src/system/disk_records.py').write_text(STUB)
        # The same disk as df would print it, for a tree that still asks df.
        fixture.program('df', '#!/bin/sh\necho "Mounted on Use% Used 1B-blocks Avail"\necho "/mnt/My Disk 40% 2000000000 5000000000 3000000000"\n')
        return fixture

    def mounts(self, fixture, percent=40, target='/mnt/My Disk'):
        staged = fixture.work / 'mounts.new'
        staged.write_text(json.dumps([{'target': target, 'size': '5000000000', 'used': '2000000000',
                                       'available': '3000000000', 'percent': percent}]))
        staged.replace(fixture.work / 'mounts.json')

    def test_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])

    def test_a_path_with_a_space(self):
        fixture = self.fixture()
        self.mounts(fixture)
        fixture.start(PROBE)
        fixture.call('use', True)
        state = fixture.wait(lambda: (state := fixture.state())['percents'] and state, 'the first sample')
        self.assertEqual(state['percents'], {'/mnt/My Disk': 40})
        self.assertEqual(state['available'], {'/mnt/My Disk': 60})
        self.assertEqual((state['used'], state['size']), ({'/mnt/My Disk': 2}, {'/mnt/My Disk': 5}))
        self.assertEqual(state['text'], ['2.0G'])

    def running(self):
        fixture = self.fixture()
        service = fixture.shell / 'Services/System/SystemStatService.qml'
        service.write_text(service.read_text().replace('  DiskUsageSampler {', '  function sampler() { return diskSampler; }\n  DiskUsageSampler {', 1))
        self.mounts(fixture, 10)
        fixture.start(PROBE)
        fixture.call('use', True)
        self.shows(fixture, 10)
        return fixture

    def shows(self, fixture, percent):
        fixture.wait(lambda: list(fixture.state()['percents'].values()) == [percent], f'{percent} percent')

    def history(self, fixture):
        return [value for value in next(iter(fixture.state()['histories'].values())) if value]

    @unittest.skipUnless(disks, 'no disk usage worker in this tree')
    def test_requests_during_a_sample_become_one(self):
        fixture = self.running()
        hold = fixture.work / 'hold'
        hold.touch()
        fixture.call('refresh', 5)
        fixture.wait(lambda: len(fixture.lines('requests')) == 2, 'the held request')
        self.mounts(fixture, 20)
        hold.unlink()
        fixture.wait(lambda: self.history(fixture) == [10, 20, 20], 'the held sample and one more')
        self.assertEqual(len(fixture.lines('requests')), 3)

    @unittest.skipUnless(disks, 'no disk usage worker in this tree')
    def test_a_failed_sample_keeps_the_last_one(self):
        fixture = self.running()
        (fixture.work / 'mounts.json').write_text('bad')
        fixture.call('refresh', 1)
        fixture.wait(lambda: 'controlled failure' in fixture.log.read_text(), 'the failure')
        self.assertEqual(self.history(fixture), [10])
        self.mounts(fixture, 30)
        fixture.call('refresh', 1)
        fixture.wait(lambda: self.history(fixture) == [10, 30], 'the next sample')

    @unittest.skipUnless(disks, 'no disk usage worker in this tree')
    def test_a_lost_worker_is_replaced(self):
        fixture = self.running()
        hold = fixture.work / 'hold'
        hold.touch()
        fixture.call('refresh', 1)
        worker = int(fixture.wait(lambda: fixture.lines('requests')[1:], 'the held request')[0])
        os.kill(worker, 9)
        fixture.wait(lambda: 'worker stopped' in fixture.log.read_text(), 'the loss is noticed')
        hold.unlink()
        self.mounts(fixture, 50)
        fixture.call('refresh', 1)
        self.shows(fixture, 50)
        self.assertNotEqual(int(fixture.lines('requests')[-1]), worker)

    @unittest.skipUnless(disks, 'no disk usage worker in this tree')
    def test_an_answer_for_a_hidden_widget_is_dropped(self):
        fixture = self.running()
        hold = fixture.work / 'hold'
        hold.touch()
        fixture.call('refresh', 1)
        fixture.wait(lambda: len(fixture.lines('requests')) == 2, 'the held request')
        fixture.call('use', False)
        self.mounts(fixture, 60)
        fixture.call('use', True)
        hold.unlink()
        self.shows(fixture, 60)
        self.assertEqual(self.history(fixture), [10, 60])
        self.assertEqual(len(set(fixture.lines('requests'))), 2, 'the first worker is gone')


if __name__ == '__main__':
    unittest.main()
