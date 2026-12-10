"""Retarget the chooser's persisted folder history without losing use times."""


def retarget_profile(document, rewrite):
    if not isinstance(document, dict):
        return rewrite(document)
    rest = dict(document)
    recent = rest.get("recent")
    times = rest.get("recentTimes")
    if isinstance(recent, list):
        del rest["recent"]
    if isinstance(times, dict):
        del rest["recentTimes"]
    result = rewrite(rest)
    if isinstance(recent, list):
        result["recent"] = retarget_recent(recent, rewrite)
    if isinstance(times, dict):
        result["recentTimes"] = retarget_recent_times(times, rewrite)
    return result


def retarget_recent(recent, rewrite):
    folded = []
    seen = {}
    for old in recent:
        new = rewrite(old)
        if not isinstance(new, str) or seen.setdefault(new, old) == old:
            folded.append(new)
    return folded


def retarget_recent_times(times, rewrite):
    folded = {}
    for old, stamp in times.items():
        new = rewrite(old)
        stamp = rewrite(stamp)
        if new in folded:
            previous = folded[new]
            if type(previous) not in (int, float) or type(stamp) not in (int, float):
                raise ValueError(f"Cannot merge non-numeric recent folder timestamps: {new}")
            stamp = max(previous, stamp)
        folded[new] = stamp
    return folded
