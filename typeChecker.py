from typeguard import typechecked as typecheck

from ast_ import Assignment, Block, Expression, FunctionCall, FunctionDef, ScopeInfo, Type, Variable
from compilerTools import getExpressionType, iterReturnStmts, makeCallTypeMap, resolveFunctionReferenceToDefinition, substituteGenericTypes
from source_range import at
from utils.general_purpous import *


@typecheck
def typeCheckExpression(expression: Expression, scopeInfo: ScopeInfo):
    match expression:
        case FunctionCall():
            (func, _) = resolveFunctionReferenceToDefinition(expression.functionReference, scopeInfo)
            functionType = getExpressionType(func, func.parent_positioning)
            assert isinstance(functionType, Type), (
                f"Function {expression.functionReference!r}: expected a function type, "
                f"got {functionType!r}{at(expression)}"
            )
            functionName = cyan(expression.functionReference.name)
            assert len(func.params) == len(expression.args), (
                f"Function {functionName}: expected {green(len(func.params))} arguments, "
                f"got {red(len(expression.args))}; "
                f"parameters: {', '.join(f'{p.name}: {p.type_}' for p in func.params) or '(none)'}"
                f"{at(expression)}"
            )
            typeMap = makeCallTypeMap(func, expression)
            for i, (arg, param) in enumerate(zip(expression.args, func.params), start=1):
                actual_type = getExpressionType(arg, scopeInfo)
                expected_type = substituteGenericTypes(param.type_, typeMap)
                assert expected_type == actual_type, (
                    f"Function {functionName}, argument {i} ({cyan(param.name)}): "
                    f"expected {expected_type}, got {actual_type} for value {arg!r}{at(arg)}"
                )


@typecheck
def typeCheckVariable(variable: Variable, scopeInfo: ScopeInfo):
    if not variable.defaultValue:
        return
    actual_type = getExpressionType(variable.defaultValue, scopeInfo)
    assert actual_type == variable.type_, (
        f"Variable {variable.name!r}: expected {green(variable.type_)}, "
        f"got {green(actual_type)} for value {variable.defaultValue!r}{at(variable.defaultValue)}"
    )
    typeCheckExpression(variable.defaultValue, scopeInfo)


@typecheck
def typeCheckFunction(function: FunctionDef):
    for param in function.params:
        typeCheckVariable(param, ScopeInfo(function, None))
    typeCheckBlock(function.body)
    for (stmt, scopeInfo) in iterReturnStmts(function.body):
        actual_type = getExpressionType(stmt.value, scopeInfo)
        assert actual_type == function.ReturnType, (
            f"Return type mismatch: expected {green(function.ReturnType)}, "
            f"got {green(actual_type)} for expression {stmt.value!r}{at(stmt.value)}"
        )



@typecheck    
def typeCheckBlock(block: Block):
    for i, stmt in enumerate(block.statements):
        match stmt:
            case Assignment(right=right):
                typeCheckExpression(right, ScopeInfo(block, i))
            case FunctionCall():
                typeCheckExpression(stmt, ScopeInfo(block, i))
            case Variable():
                typeCheckVariable(stmt, ScopeInfo(block, i))
            case Block():
                typeCheckBlock(stmt)
