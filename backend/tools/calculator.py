"""安全计算器 — 使用 AST 安全解析数学表达式"""

import ast
import math
import operator


class _SafeCalculator(ast.NodeVisitor):
    """AST 安全访问器：仅允许白名单中的运算符和节点类型"""

    # 允许的运算符白名单
    _OPERATORS = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
        ast.Mod: operator.mod,
    }

    # 允许的函数白名单
    _FUNCTIONS = {
        "abs": abs,
        "round": round,
        "max": max,
        "min": min,
        "sqrt": math.sqrt,
        "pow": pow,
    }

    def visit_BinOp(self, node):
        left = self.visit(node.left)
        right = self.visit(node.right)
        op = self._OPERATORS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的运算符: {type(node.op).__name__}")
        return op(left, right)

    def visit_UnaryOp(self, node):
        operand = self.visit(node.operand)
        op = self._OPERATORS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的一元运算符: {type(node.op).__name__}")
        return op(operand)

    def visit_Constant(self, node):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"不支持的值类型: {type(node.value).__name__}")

    def visit_Call(self, node):
        func_name = node.func.id if isinstance(node.func, ast.Name) else None
        if func_name not in self._FUNCTIONS:
            raise ValueError(f"不允许的函数调用: {func_name}")
        args = [self.visit(arg) for arg in node.args]
        return self._FUNCTIONS[func_name](*args)

    def visit_Expression(self, node):
        return self.visit(node.body)

    def generic_visit(self, node):
        raise ValueError(f"不支持的语法节点: {type(node).__name__}")


def safe_calc(expression: str) -> float | int:
    """安全计算数学表达式

    仅支持：+, -, *, /, **, %, 括号, 常数, 以及白名单函数
    禁止：属性访问、导入、执行语句等任意非数学操作

    Args:
        expression: 数学表达式字符串

    Returns:
        计算结果

    Raises:
        ValueError: 表达式包含不安全操作时抛出
    """
    # 预处理：去除空白
    expr = expression.strip()
    if not expr:
        raise ValueError("表达式不能为空")

    # AST 解析 — 仅解析表达式，不解析语句
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"表达式语法错误: {e}")

    calculator = _SafeCalculator()
    return calculator.visit(tree)
