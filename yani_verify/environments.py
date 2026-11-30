"""One Python environment per yani version, so two builds can be compared.

A code is named explicitly, with no default version:

* ``yani==0.36.0``: that ``yani`` release from PyPI;
* ``yani@<commit>``: ``yani`` built at that commit of a local
  fusion-neutronics/yamc-and-yani checkout (``core_dir``, else
  ``$YANI_CORE_ROOT``, else ``../yamc-and-yani``), with maturin from
  ``packages/yani`` in a throwaway worktree.

Each environment lives under ``~/.cache/yani-verification/envs/`` and holds
this repository's requirements (without yani and vv: the runs import vv from
the checkout that starts them) and the requested yani. It is checked after it
is built (the version, and for a commit that the build reports that commit
with no uncommitted changes) and only then marked ready, so a half-built one
is rebuilt rather than used.

    python -m yani_verify.environments ensure yani==0.36.0 yani@5d64f58
    python -m yani_verify.environments list
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ENVS_ROOT = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "yani-verification" / "envs"
_READY = "ready.json"


@dataclass(frozen=True)
class CodeSpec:
    """yani at an exact version (``kind="release"``) or commit (``kind="commit"``)."""

    kind: str
    ref: str

    def __str__(self) -> str:
        return f"yani=={self.ref}" if self.kind == "release" else f"yani@{self.ref}"


def parse_code(spec: str) -> CodeSpec:
    """Parse ``yani==X`` or ``yani@<commit>``; anything else, a bare name included, is refused."""
    m = re.fullmatch(r"\s*yani\s*(==|@)\s*([A-Za-z0-9._+-]+)\s*", str(spec))
    if m is None:
        raise ValueError(f"cannot read code {spec!r}: name yani with an exact version or commit, "
                         "e.g. 'yani==0.36.0' or 'yani@5d64f58'")
    op, ref = m.groups()
    return CodeSpec("release" if op == "==" else "commit", ref)


def _run(cmd, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], check=True, text=True, **kw)


def _python(env: Path) -> Path:
    return env / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")


def core_dir(path: Path | str | None = None) -> Path:
    """The yamc-and-yani checkout commits are built from."""
    folder = Path(path or os.environ.get("YANI_CORE_ROOT") or REPO_ROOT.parent / "yamc-and-yani")
    if not (folder / "packages" / "yani").is_dir():
        raise FileNotFoundError(f"no core checkout (fusion-neutronics/yamc-and-yani) at {folder}: pass "
                                "core_dir or set YANI_CORE_ROOT to build a yani commit")
    return folder.resolve()


def resolve_commit(folder: Path, ref: str) -> str:
    """The full hash of ``ref`` in the core checkout, fetching once if unknown."""
    def rev_parse():
        return subprocess.run(["git", "-C", str(folder), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                              capture_output=True, text=True)
    out = rev_parse()
    if out.returncode != 0:
        _run(["git", "-C", folder, "fetch", "--quiet", "origin"])
        out = rev_parse()
    if out.returncode != 0:
        raise ValueError(f"commit {ref!r} is not in the core checkout at {folder}")
    return out.stdout.strip()


def env_dir(spec: CodeSpec, commit: str | None = None) -> Path:
    """Where the environment for ``spec`` lives (a commit by its first 12 characters)."""
    return ENVS_ROOT / (f"yani-{spec.ref}" if spec.kind == "release" else f"yani-g{(commit or spec.ref)[:12]}")


def _base_requirements() -> list[str]:
    """requirements.txt without yani and vv."""
    out = []
    for line in (REPO_ROOT / "requirements.txt").read_text().splitlines():
        req = line.split("#", 1)[0].strip()
        if req and not req.startswith("-") and not re.match(r"(yani|vv)\b(?![_-])", req):
            out.append(req)
    return out


def available_versions() -> list[str]:
    """The yani versions on PyPI for the Python running this (``[]`` if they cannot be listed)."""
    out = subprocess.run([sys.executable, "-m", "pip", "index", "versions", "yani"],
                         capture_output=True, text=True).stdout
    m = re.search(r"Available versions: (.*)", out)
    return [v.strip() for v in m.group(1).split(",")] if m else []


def check_available(spec: CodeSpec | str, *, core: Path | str | None = None) -> None:
    """Raise ``ValueError``, saying what is available, if ``spec`` cannot be installed."""
    spec = parse_code(spec) if isinstance(spec, str) else spec
    if spec.kind == "commit":
        try:
            resolve_commit(core_dir(core), spec.ref)
        except FileNotFoundError as e:
            raise ValueError(str(e)) from None
        return
    available = available_versions()
    if not available:
        raise ValueError(f"cannot list the yani versions on PyPI for Python "
                         f"{sys.version_info.major}.{sys.version_info.minor} (offline?)")
    if spec.ref not in available:
        raise ValueError(f"yani {spec.ref} is not on PyPI; available: {available}")


def _ready_file(spec: CodeSpec, core) -> Path | None:
    if spec.kind == "commit":
        try:
            return env_dir(spec, resolve_commit(core_dir(core), spec.ref)) / _READY
        except (FileNotFoundError, ValueError, subprocess.CalledProcessError):
            return None
    return env_dir(spec) / _READY


def is_ready(spec: CodeSpec | str, *, core: Path | str | None = None) -> bool:
    """Whether the environment for ``spec`` is built and checked (never builds one)."""
    spec = parse_code(spec) if isinstance(spec, str) else spec
    ready = _ready_file(spec, core)
    return ready is not None and ready.exists()


def _identity(env: Path) -> dict:
    probe = ("import json, yani; print(json.dumps({'version': yani.__version__, "
             "'commit': getattr(yani, '__commit__', None), 'dirty': getattr(yani, '__commit_dirty__', None)}))")
    out = _run([_python(env), "-c", probe], capture_output=True).stdout
    return json.loads(out.strip().splitlines()[-1])


def _check(spec: CodeSpec, identity: dict, commit: str | None) -> None:
    if spec.kind == "release":
        if identity["version"] != spec.ref:
            raise RuntimeError(f"{spec}: the environment has yani {identity['version']}")
        return
    if identity["commit"] != commit:
        raise RuntimeError(f"{spec}: the built yani reports commit {identity['commit']!r}, not {commit}")
    if identity["dirty"]:
        raise RuntimeError(f"{spec}: the built yani reports uncommitted changes")


def _build_wheel(folder: Path, commit: str, env: Path, work: Path) -> Path:
    """Build yani at ``commit`` in a throwaway worktree; return the wheel."""
    src = work / "src"
    _run(["git", "-C", folder, "worktree", "add", "--detach", "--force", src, commit])
    try:
        _run([_python(env), "-m", "pip", "install", "--quiet", "maturin"])
        maturin = _python(env).parent / ("maturin.exe" if os.name == "nt" else "maturin")
        # Its own target directory: two checkouts sharing one reuse each other's crates.
        build_env = {**os.environ, "CARGO_TARGET_DIR": str(work / "target")}
        _run([maturin, "build", "--release", "-o", work / "dist", "-i", _python(env)],
             cwd=src / "packages" / "yani", env=build_env)
    finally:
        _run(["git", "-C", folder, "worktree", "remove", "--force", src])
    wheels = sorted((work / "dist").glob("yani-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one yani wheel from the build, found {wheels}")
    return wheels[0]


def ensure(spec: CodeSpec | str, *, core: Path | str | None = None, rebuild: bool = False) -> Path:
    """Return the ready environment for ``spec``, building it first if needed."""
    spec = parse_code(spec) if isinstance(spec, str) else spec
    commit = resolve_commit(core_dir(core), spec.ref) if spec.kind == "commit" else None
    env = env_dir(spec, commit)
    if (env / _READY).exists() and not rebuild:
        return env
    if spec.kind == "release":
        check_available(spec)
    shutil.rmtree(env, ignore_errors=True)
    env.parent.mkdir(parents=True, exist_ok=True)
    _run([sys.executable, "-m", "venv", env])
    pip = [_python(env), "-m", "pip", "install", "--quiet"]
    _run([*pip, "--upgrade", "pip"])
    _run([*pip, *_base_requirements()])
    if spec.kind == "release":
        _run([*pip, f"yani=={spec.ref}"])
    else:
        with tempfile.TemporaryDirectory(prefix="yani-build-") as work:
            _run([*pip, _build_wheel(core_dir(core), commit, env, Path(work))])
    identity = _identity(env)
    _check(spec, identity, commit)
    (env / _READY).write_text(json.dumps({"spec": str(spec), "commit": commit, "yani": identity}, indent=2))
    return env


def python_for(spec: CodeSpec | str, **kw) -> Path:
    """The interpreter of the ready environment for ``spec``."""
    return _python(ensure(spec, **kw))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("ensure", help="build (if needed) and check environments")
    e.add_argument("codes", nargs="+", help="yani==X or yani@<commit>")
    e.add_argument("--core-dir", help="core checkout for yani@<commit> (default $YANI_CORE_ROOT or ../yamc-and-yani)")
    e.add_argument("--rebuild", action="store_true", help="rebuild even if ready")
    sub.add_parser("list", help="list ready environments")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        if ENVS_ROOT.is_dir():
            for d in sorted(ENVS_ROOT.iterdir()):
                if (d / _READY).exists():
                    print(f"{json.loads((d / _READY).read_text())['spec']:24s} {d}")
        return 0
    for code in args.codes:
        print(f"{code}: ready at {ensure(code, core=args.core_dir, rebuild=args.rebuild)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
