from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("backtest", "core", "strategies")


class _ToNumpyMutationScanner(ast.NodeVisitor):
    def __init__(self) -> None:
        self.numpy_vars: dict[str, tuple[int, bool]] = {}
        self.violations: list[tuple[str, int, int]] = []

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                src = self.numpy_vars.get(target.value.id)
                if src is not None and not src[1]:
                    self.violations.append((target.value.id, src[0], node.lineno))

        value = node.value
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and value.func.attr == "to_numpy":
            copy_true = False
            for kw in value.keywords:
                if kw.arg == "copy" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    copy_true = True
                    break
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.numpy_vars[target.id] = (node.lineno, copy_true)

        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        target = node.target
        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
            src = self.numpy_vars.get(target.value.id)
            if src is not None and not src[1]:
                self.violations.append((target.value.id, src[0], node.lineno))
        self.generic_visit(node)


def test_no_inplace_mutation_on_to_numpy_views():
    violations: list[tuple[str, str, int, int]] = []

    for scan_dir in SCAN_DIRS:
        base = ROOT / scan_dir
        for path in base.rglob("*.py"):
            if any(part == "__pycache__" for part in path.parts):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            scanner = _ToNumpyMutationScanner()
            scanner.visit(tree)
            for var_name, src_line, dst_line in scanner.violations:
                violations.append((str(path.relative_to(ROOT)), var_name, src_line, dst_line))

    assert not violations, (
        "发现对 to_numpy() 结果的原地下标写入，请改为纯函数式布尔运算，"
        "或在确需修改时显式使用 to_numpy(copy=True)：\n"
        + "\n".join(
            f"{path}: {var_name} from line {src_line} mutated at line {dst_line}"
            for path, var_name, src_line, dst_line in violations
        )
    )
