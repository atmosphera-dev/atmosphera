"""Run the package recipe's own installPhase outside a Nix build.

nixpkgs' stdenv gives that phase a writable copy of the source and the
substituteInPlace function. This provides both, and nothing that would hide a
mistake in the recipe: a replacement that matches nothing fails, like there.

As a command it is that substituteInPlace.
"""
from pathlib import Path
import subprocess
import sys


def replacements(arguments):
    """[(old, new)] from `--replace-fail OLD NEW ...`, the one form the recipe uses."""
    pairs = []
    while arguments:
        option, *arguments = arguments
        if option != '--replace-fail':
            raise SystemExit('substituteInPlace: unsupported argument ' + option)
        if len(arguments) < 2:
            raise SystemExit('substituteInPlace: --replace-fail needs two values')
        old, new, *arguments = arguments
        if not old:
            raise SystemExit('substituteInPlace: empty pattern')
        pairs.append((old, new))
    if not pairs:
        raise SystemExit('substituteInPlace: nothing to replace')
    return pairs


def substitute_in_place(path, arguments):
    """Literal replacements in one existing file, which keeps its mode."""
    path = Path(path)
    text = path.read_text()
    for old, new in replacements(arguments):
        if old not in text:
            raise SystemExit(f'substituteInPlace: pattern {old!r} is not in {path}')
        text = text.replace(old, new)
    path.write_text(text)


def run_install_phase(phase, source, unpacked, stage, environment, *, timeout=90):
    """Run phase on a writable copy of source, as after unpackPhase; the output goes to stage."""
    subprocess.run(['cp', '-r', '--no-preserve=ownership', str(source), str(unpacked)], check=True, timeout=timeout)
    subprocess.run(['chmod', '-R', 'u+w', str(unpacked)], check=True, timeout=timeout)
    prelude = 'substituteInPlace() { "$assembly_python" -B "$assembly_support" "$@"; }\n'
    result = subprocess.run(['bash', '-eu', '-c', prelude + phase], cwd=unpacked, text=True, capture_output=True, timeout=timeout,
        env=dict(environment, out=str(stage), assembly_python=sys.executable, assembly_support=str(Path(__file__).resolve())))
    if result.returncode:
        raise RuntimeError(f'installPhase failed ({result.returncode})\n{result.stdout}{result.stderr}')
    return result


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('substituteInPlace: no file')
    substitute_in_place(sys.argv[1], sys.argv[2:])
