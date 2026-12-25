"""Mounted filesystems and their usage, chosen and calculated as GNU df does.

df prints mount points as text and replaces some characters, so its output cannot
be split back into paths. This reads the same sources and keeps every path whole.

select(), usage_fields() and the type lists are translated from coreutils 9.7
(src/df.c) and gnulib (lib/mountlist.c, lib/fsusage.c), which are
Copyright (C) 1991-2025 Free Software Foundation, Inc. and licensed under the
GNU General Public License, version 3 or later.
"""

from collections import namedtuple
import errno
import os
import re
import struct
import sys
import sysconfig


Mount = namedtuple('Mount', 'source target root type device dummy remote')

DUMMY_TYPES = {b'autofs', b'proc', b'subfs', b'debugfs', b'devpts', b'fusectl', b'fuse.portal', b'mqueue',
               b'rpc_pipefs', b'sysfs', b'devfs', b'kernfs', b'ignore'}
REMOTE_TYPES = {b'acfs', b'afs', b'coda', b'auristorfs', b'fhgfs', b'gpfs', b'ibrix', b'ocfs2', b'vxfs'}
# Asking efivarfs for its usage can stall the whole system.
EXCLUDED_TYPES = {b'efivarfs'}
UNKNOWN_DEVICE = -1
WORD = 1 << 64
MAXIMUM = WORD - 1


class DiskError(Exception):
    """No list of filesystems can be given at all."""


def is_remote(source, kind):
    return (b':' in source or source.startswith(b'//') and kind in (b'smbfs', b'smb3', b'cifs')
            or kind in REMOTE_TYPES or source == b'-hosts')


def unescape(field):
    """Decode octal escapes once; a decoded backslash starts no new escape."""
    return re.sub(rb'\\([0-3][0-7]{2})', lambda match: bytes([int(match[1], 8)]), field)


def parse_mountinfo(data):
    mounts = []
    for line in data.split(b'\n'):
        if not line:
            continue
        # Fields hold no raw spaces, so the first " - " ends the optional ones.
        head, _, tail = line.partition(b' - ')
        front, back = head.split(b' '), tail.split(b' ')
        numbers = re.fullmatch(rb'(\d+):(\d+)', front[2]) if len(front) >= 6 else None
        if not numbers or len(back) < 3:
            raise DiskError('malformed mountinfo')
        kind, source = unescape(back[0]), unescape(back[1])
        mounts.append(Mount(source, unescape(front[4]), unescape(front[3]), kind,
                            os.makedev(int(numbers[1]), int(numbers[2])),
                            kind in DUMMY_TYPES or kind == b'none', is_remote(source, kind)))
    return mounts


def parse_mtab(data):
    mounts = []
    for line in data.split(b'\n'):
        fields = re.split(rb'[ \t]+', line.strip(b' \t'))
        if fields[0].startswith(b'#') or fields == [b'']:
            continue
        if len(fields) < 4:
            raise DiskError('malformed mtab')
        source, target, kind = map(unescape, fields[:3])
        bind = b'bind' in fields[3].split(b',')
        mounts.append(Mount(source, target, None, kind, UNKNOWN_DEVICE,
                            kind in DUMMY_TYPES or kind == b'none' and not bind, is_remote(source, kind)))
    return mounts


def read_mounts(mountinfo='/proc/self/mountinfo', mtab='/etc/mtab'):
    try:
        source = open(mountinfo, 'rb')
    except OSError:
        with open(mtab, 'rb') as source:
            return parse_mtab(source.read())
    with source:
        return parse_mountinfo(source.read())


def is_skipped(mount):
    return mount.dummy or mount.type in EXCLUDED_TYPES


def device_at(target):
    try:
        return os.stat(target).st_dev
    except OSError:
        return None


def replaces(mount, seen):
    """Whether df shows `mount` instead of an earlier mount of the same device."""
    nearer_root = len(seen.target) > len(mount.target)
    below_root = seen.root is not None and mount.root is not None and len(seen.root) < len(mount.root)
    return (b'/' in mount.source and b'/' not in seen.source or nearer_root and not below_root
            or seen.source != mount.source and seen.target == mount.target)


def select(mounts, device_of=device_at):
    """One mount per device, in df's order. Skipped types stay, for later filtering."""
    kept, latest = [], {}
    for mount in mounts:
        device = None if is_skipped(mount) else device_of(mount.target)
        if device is None:
            device = mount.device
        elif device in latest:
            seen = kept[latest[device]]
            if not (mount.remote and seen.remote and seen.source != mount.source):
                if replaces(mount, seen):
                    kept[latest[device]] = mount
                continue
        latest[device] = len(kept)
        kept.append(mount)
    return kept


def unit_width(config=sysconfig.get_config_var, long=struct.calcsize('@l'), quad=struct.calcsize('@q'),
               implementation=sys.implementation.name, platform=sys.platform):
    """Bits in a block size, after checking how os.statvfs returns its numbers.

    CPython hands out these unsigned C fields as signed ones: sizes as `long`,
    counts as `long long`, or as `long` where that is already wide enough.
    """
    counts = quad if config('HAVE_LARGEFILE_SUPPORT') else long
    if (implementation != 'cpython' or platform != 'linux' or long not in (4, 8) or counts != 8
            or (config('SIZEOF_LONG'), config('SIZEOF_LONG_LONG'), config('SIZEOF_OFF_T')) != (long, 8, 8)):
        raise DiskError('unsupported-counter-format')
    return long * 8


def unsigned(value, bits):
    if type(value) is not int or not -(1 << bits - 1) <= value < 1 << bits:
        raise DiskError('unsupported-counter-format')
    return value % (1 << bits)


def is_known(value):
    return value < MAXIMUM - 1


def quantity(negative, value, unit):
    if not is_known(value) and not negative:
        return None
    return -(-value % WORD) * unit if negative else value * unit


def used_percent(used, used_negative, available, available_negative):
    if not is_known(used) or not is_known(available):
        return None
    total = (used + available) % WORD
    if not used_negative and used <= MAXIMUM // 100 and total and (total < used) == available_negative:
        return -(-used * 100 // total)
    used = -float(-used % WORD) if used_negative else float(used)
    available = -float(-available % WORD) if available_negative else float(available)
    if not used + available:
        return None
    percent = used * 100 / (used + available)
    if abs(percent) >= 1 << 63:
        raise DiskError('unsupported-counter-format')
    whole = int(percent)
    if whole - 1 < percent <= whole + 1:
        percent = whole + (whole < percent)
    return int(percent) if percent >= 0 else None


def usage_fields(info, unit_bits):
    """Bytes and percentage from a statvfs result, or None for an empty filesystem."""
    unit = unsigned(info.f_frsize, unit_bits) or unsigned(info.f_bsize, unit_bits)
    if unit == (1 << unit_bits) - 1:
        unit = MAXIMUM
    blocks, free, available = (unsigned(value, 64) for value in (info.f_blocks, info.f_bfree, info.f_bavail))
    if blocks == 0:
        return None
    available_negative = available >= WORD // 2 and is_known(available)
    used, used_negative = MAXIMUM, False
    if is_known(blocks) and is_known(free):
        used, used_negative = (blocks - free) % WORD, blocks < free
    return {'size': quantity(False, blocks, unit), 'used': quantity(used_negative, used, unit),
            'available': quantity(available_negative, available, unit),
            'percent': used_percent(used, used_negative, available, available_negative)}


def sample(mounts=None, statvfs=os.statvfs, device_of=device_at):
    """All filesystems df would list. One that cannot be read is named in `failed`."""
    unit_bits = unit_width()
    records, failed = [], []
    for mount in select(read_mounts() if mounts is None else mounts, device_of):
        if is_skipped(mount) or not mount.target.startswith(b'/'):
            continue
        name = mount.target.decode('utf-8', 'backslashreplace')
        try:
            fields = usage_fields(statvfs(mount.target), unit_bits)
            target = mount.target.decode()
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.ENOENT):
                failed.append(f'{name}: {error.strerror}')
            continue
        except UnicodeDecodeError:
            failed.append(f'{name}: the path is not UTF-8')
            continue
        if fields:
            # Bytes travel as text, because JSON numbers lose digits in JavaScript.
            sizes = {key: None if fields[key] is None else str(fields[key]) for key in ('size', 'used', 'available')}
            records.append({'target': target, **sizes, 'percent': fields['percent']})
    if not records:
        raise DiskError('; '.join(failed) or 'no filesystems found')
    return {'mounts': records, 'failed': failed}
