"""Layer DAG enforcement (spec section 1.3): acyclic layers, zero dropped-subsystem imports, hardened modules.

Layers (an arrow means "may import"): config/schemas/algorithms -> ir -> llm (independent leaf) -> nl -> runtime ->
verification/compiler -> research -> server -> cli. The checks below pin the four hard invariants plus a repo-wide
guard that no module of the legacy coding-agent product (or its package name) can creep back in.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PKG_ROOT = REPO_ROOT / "hypo_verify"
PKG = "hypo_verify"
LEGACY_PKG = "invar" + "_agent"  # the pre-extraction package name; must never reappear

IR_LEAF_MODULES = (
    "units", "unit_algebra", "constants", "forcing", "provenance", "expr_ast", "function_registry",
    "schema", "ihcg_bridge", "typechecker", "state_family", "json_recovery", "capabilities",
)

FORBIDDEN_FOR_IR_LEAVES = (f"{PKG}.research", f"{PKG}.nl", f"{PKG}.runtime", f"{PKG}.server")
FORBIDDEN_FOR_LLM = (f"{PKG}.ir", f"{PKG}.nl", f"{PKG}.research", f"{PKG}.server")
FORBIDDEN_FOR_NL = (f"{PKG}.research", f"{PKG}.runtime", f"{PKG}.server")
FORBIDDEN_FOR_RUNTIME = (f"{PKG}.research", f"{PKG}.server", f"{PKG}.cli")
FORBIDDEN_FOR_RESEARCH = (f"{PKG}.server", f"{PKG}.cli")

# Subsystems of the legacy product that were deliberately dropped; nothing may import them (even lazily).
DROPPED_SUBSYSTEMS = (
    "builder", "healing", "copilot", "uast", "transpiler", "overlay", "core", "scheduler", "sandbox", "guards",
    "terminal", "context", "cache", "orchestrator", "environment", "export", "_fallback", "shbt_federation",
)
DROPPED_MODULES = ("research.planner", "research.state_machine", "nl.engine", "nl.builder_payload",
                   "runtime.cabi_bridge", "context_compactor")
DROPPED_THIRD_PARTY = ("libcst",)

# In-process exec() of kernel text is allowed only inside the isolated child-process workers.
EXEC_ALLOWED = {"runtime/_smoke_worker.py", "runtime/research_reference.py"}


def _py_files(sub: str = ""):
    base = PKG_ROOT / sub if sub else PKG_ROOT
    return sorted(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)


def _resolve(py_path: Path, node: ast.ImportFrom) -> str:
    if node.level == 0:
        return node.module or ""
    parts = list(py_path.relative_to(REPO_ROOT).parts[:-1])  # package of the importing module
    parts = parts[: len(parts) - (node.level - 1)] if node.level > 1 else parts
    if node.module:
        parts += node.module.split(".")
    return ".".join(parts)


def _imports(py_path: Path, *, top_level_only: bool) -> list[tuple[str, int]]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    nodes = tree.body if top_level_only else list(ast.walk(tree))
    found: list[tuple[str, int]] = []
    for node in nodes:
        if isinstance(node, ast.Import):
            found.extend((alias.name, node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = _resolve(py_path, node)
            found.append((base, node.lineno))
            # `from . import x` / `from pkg import sub` may name a submodule
            found.extend((f"{base}.{alias.name}", node.lineno) for alias in node.names if alias.name != "*")
    return found


def _violations(paths, forbidden, *, top_level_only=True) -> list[str]:
    out = []
    for path in paths:
        for imp, line in _imports(path, top_level_only=top_level_only):
            for bad in forbidden:
                if imp == bad or imp.startswith(bad + "."):
                    out.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{line} imports {imp}")
    return sorted(set(out))


@pytest.mark.parametrize("leaf", [f"{PKG}.ir.units", f"{PKG}.ir.schema", f"{PKG}.ir.unit_algebra", f"{PKG}.ir.provenance"])
def test_fresh_interpreter_ir_leaf_loads_no_upper_layers(leaf: str) -> None:
    code = (
        f"import sys, importlib; importlib.import_module({leaf!r}); "
        f"bad = [m for m in sys.modules if m.startswith(({PKG + '.research'!r}, {PKG + '.nl'!r}, {PKG + '.runtime'!r}, {PKG + '.server'!r}))]; "
        "assert not bad, f'Forbidden modules loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False, cwd=REPO_ROOT)
    assert proc.returncode == 0, f"Import DAG violation for {leaf}:\n{proc.stderr}"


def test_ir_leaf_modules_have_no_upper_layer_imports() -> None:
    paths = [PKG_ROOT / "ir" / f"{m}.py" for m in IR_LEAF_MODULES]
    assert all(p.exists() for p in paths), [p.name for p in paths if not p.exists()]
    assert not _violations(paths, FORBIDDEN_FOR_IR_LEAVES, top_level_only=False)


def test_llm_layer_imports_no_ir_nl_research_or_server() -> None:
    assert not _violations(_py_files("llm"), FORBIDDEN_FOR_LLM, top_level_only=False)


def test_nl_layer_imports_no_research_runtime_or_server() -> None:
    assert _py_files("nl"), "nl/ must exist"
    assert not _violations(_py_files("nl"), FORBIDDEN_FOR_NL, top_level_only=True)


def test_runtime_never_imports_research_or_server() -> None:
    assert not _violations(_py_files("runtime"), FORBIDDEN_FOR_RUNTIME, top_level_only=True)


def test_research_layer_never_imports_server_or_cli() -> None:
    assert not _violations(_py_files("research"), FORBIDDEN_FOR_RESEARCH, top_level_only=False)


def test_no_dropped_subsystem_imports_anywhere() -> None:
    bad_prefixes = [f"{PKG}.{name}" for name in DROPPED_SUBSYSTEMS] + [f"{PKG}.{name}" for name in DROPPED_MODULES]
    bad_prefixes += list(DROPPED_THIRD_PARTY) + [LEGACY_PKG]
    problems = _violations(_py_files(), tuple(bad_prefixes), top_level_only=False)
    assert not problems, "dropped subsystem imported:\n" + "\n".join(problems)


def test_dropped_subsystem_directories_do_not_exist() -> None:
    present = [n for n in DROPPED_SUBSYSTEMS if (PKG_ROOT / n).exists() or (PKG_ROOT / f"{n}.py").exists()]
    assert not present, f"dropped subsystems reappeared: {present}"


def test_package_has_no_legacy_name_or_host_paths() -> None:
    pattern = re.compile(rf"{LEGACY_PKG}|{LEGACY_PKG.replace(chr(95), chr(45))}|[A-Za-z]:\\Users\\|/home/[a-z]|/Users/[A-Za-z]")
    hits = []
    for path in _py_files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{path.relative_to(REPO_ROOT).as_posix()}:{number}")
    assert not hits, hits


def test_no_eval_or_raw_sympify_in_hardened_modules() -> None:
    for rel in ("ir/state_family.py", "research/fidelity.py", "research/safe_expr.py", "research/invariants.py"):
        tree = ast.parse((PKG_ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    assert node.func.id not in ("eval", "exec"), f"{rel} must not call {node.func.id}()"
                elif isinstance(node.func, ast.Attribute):
                    assert node.func.attr != "sympify", f"{rel} must not call sympify() on strings"


def test_exec_and_eval_only_inside_isolated_workers() -> None:
    offenders = []
    for path in _py_files():
        rel = path.relative_to(PKG_ROOT).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("exec", "eval"):
                if rel not in EXEC_ALLOWED:
                    offenders.append(f"{rel}:{node.lineno} {node.func.id}()")
    assert not offenders, offenders
