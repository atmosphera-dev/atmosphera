"""Isolate private Quickshell fixtures from inherited Atmosphera profiles."""
import os

PROFILE_FOLDERS = dict(HOME='home', XDG_CONFIG_HOME='config', XDG_DATA_HOME='data', XDG_CACHE_HOME='cache',
                       XDG_STATE_HOME='state')
# What CompositorService and its backends tell compositors apart by.
COMPOSITOR_SELECTORS = ('NIRI_SOCKET', 'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK', 'LABWC_PID', 'MANGO_INSTANCE_SIGNATURE', 'XDG_CURRENT_DESKTOP')


def without_shell_overrides():
    """The caller's environment without ATMOSPHERA_*: the shell prefers those paths to HOME and XDG_*."""
    return {key: value for key, value in os.environ.items() if not key.startswith('ATMOSPHERA_')}


def without_compositors(environment, *kept):
    """environment without the variables that name a running compositor, except the kept ones."""
    return {key: value for key, value in environment.items() if key not in COMPOSITOR_SELECTORS or key in kept}


def adopt_environment(environment):
    """Make environment this process's own, for children that are started without one of theirs."""
    for name in [name for name in os.environ if name.startswith('ATMOSPHERA_') and name not in environment]:
        del os.environ[name]
    os.environ.update(environment)


def profile_paths(profile):
    """Where a profile keeps its home and XDG folders."""
    return {key: str(profile / leaf) for key, leaf in PROFILE_FOLDERS.items()}


def isolated_profile(profile, *, home=False):
    """The environment of a new private profile. Its folders must not exist yet."""
    env = without_shell_overrides()
    for key, path in profile_paths(profile).items():
        if key == 'HOME' and not home:
            continue
        os.makedirs(path)
        env[key] = path
    return env
