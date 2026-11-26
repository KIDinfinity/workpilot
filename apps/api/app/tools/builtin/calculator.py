"""calculator 工具：用 ast 白名单安全求值，拒绝任意代码执行与超大指数。"""

import ast
import operator

from pydantic import BaseModel, Field

from app.tools.registry import register

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


class CalcArgs(BaseModel):
    expression: str = Field(..., max_length=200, description="算术表达式，如 (3+5)*2/7")


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError(f"unsupported: {type(node).__name__}")


@register(
    name="calculator",
    args_model=CalcArgs,
    timeout_s=2,
    description="精确计算算术表达式（+ - * / // % ** 括号）。任何数字计算都必须用它，不要心算。",
)
async def calculator(args: CalcArgs) -> str:
    return str(_eval(ast.parse(args.expression, mode="eval")))
