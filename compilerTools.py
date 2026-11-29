from current_line import current_line
from copy import deepcopy
from os import name
from dataclasses import replace
from typing import Generator, Iterable

from typeguard import typechecked as typecheck
import utils

from ast_ import (
    Block,
    ClassDef,
    ClassReturn,
    Deref,
    Expression,
    FieldAccess,
    FunctionCall,
    FunctionDef,
    Ident,
    New,
    Number,
    Operation,
    Pointer,
    Program,
    ReturnStmt,
    ScopeInfo,
    String,
    Type,
    Variable,
)
from utils.general_purpous import cyan


@typecheck
def getVariable(ident: Ident, scopeInfo: ScopeInfo|None) -> tuple[Variable, ScopeInfo]:
    assert scopeInfo, f"Cannot resolve variable {utils.cyan(ident.name)}: no enclosing scope"
    match scopeInfo.scope:
        case Block(statements):
            for i, stmt in enumerate(statements[:scopeInfo.stmtIndex]):
                match stmt:
                    case Variable(name):
                        if name == ident.name:
                            return (stmt, ScopeInfo(scopeInfo.scope, i))
        case FunctionDef(params=params):
            for param in params:
                if param.name == ident.name:
                    return (param, scopeInfo)
        case Program():
            for stmt in scopeInfo.scope.symbols:
                match stmt:
                    case Variable(name):
                        if name == ident.name:
                            return (stmt, scopeInfo)
            raise NameError(f"Unknown variable {cyan(ident.name)}")
    return getVariable(ident, scopeInfo.scope.parent_positioning)



@typecheck
def getClass(clsInnerType: Type, scopeInfo: ScopeInfo) -> tuple[ClassDef, ScopeInfo]:
    """Look up a class with its type arguments applied, e.g. Box[int] -> Box with `item Item` as `item int`.

    Like substituting a function's header at a call site: the field types come back in the terms of
    the type arguments as written where the class is used. Those may be the user's own generic names
    (Box[T] inside a generic function); lowering's concretize step makes them concrete later.
    """
    clsVar, clsVarsScopeInfo = getVariable(Ident(clsInnerType.name), scopeInfo)
    cls = clsVar.defaultValue
    assert isinstance(cls, ClassDef), f"{cyan(clsInnerType.name)} is not a class"
    assert len(cls.genericParams) == len(clsInnerType.subtypes), (
        f"Class {cyan(clsInnerType.name)}: expected {len(cls.genericParams)} type arguments "
        f"({', '.join(cls.genericParams) or 'none'}), got {len(clsInnerType.subtypes)}"
    )
    if not cls.genericParams:
        return cls, clsVarsScopeInfo
    typeMap = makeTypeMap(clsInnerType.subtypes, cls.genericParams)
    # replace() makes shallow copies: only the fields are new. A deepcopy here would also copy
    # cls.parent_positioning, i.e. the whole program.
    instantiated = replace(cls, fields=[replace(f, type_=substituteGenericTypes(f.type_, typeMap)) for f in cls.fields])
    return instantiated, clsVarsScopeInfo


@typecheck
def fieldOffset(clsInnerType: Type, fieldName: str, scopeInfo: ScopeInfo) -> int:
    """Offset of a field inside a concrete class instance: the total size of the fields before it.

    Worked out per concrete class type (Box[int] and Box[class[Person]] differ), never stored on the
    shared ClassDef. Only call it with concrete types, i.e. after lowering's concretize step.
    """
    cls, clsScope = getClass(clsInnerType, scopeInfo)
    offset = 0
    for field in cls.fields:
        if field.name == fieldName:
            return offset
        offset += getTypeSize(field.type_, clsScope)
    raise NameError(f"Class {cyan(clsInnerType.name)} has no field {cyan(fieldName)}")


@typecheck
def getExpressionSize(expression: Expression, scopeInfo: ScopeInfo):
    return getTypeSize(getExpressionType(expression, scopeInfo), scopeInfo)


@typecheck
def getTypeSize(type: Type, scopeInfo: ScopeInfo):
    match type:
        case Type("void"):
            return 0
        case Type("int"):
            return 1
        case Type("pointer"):
            return 1 #temp hack because we store a MemSlot in that spot
        case Type("function", subtypes):
            return sum(map(lambda type_: getTypeSize(type_, scopeInfo), subtypes[:-1]))
        case Type("class", subtypes):
            cls, clsesScope = getClass(type.subtypes[0], scopeInfo)
            total = 0
            for field in cls.fields:
                total+=getTypeSize(field.type_, clsesScope)
            return total
        case _:
            # Generic names never reach here: lowering's concretize step replaces them with concrete
            # types first. So anything left is a type we don't know how to size.
            raise TypeError(f"Cannot determine storage size for type {type}")

def substituteGenericTypes(type: Type, typeMap: dict[str, Type]) -> Type:
    """Replace generic parameter names with their arguments, at any nesting depth: pointer[T] -> pointer[int]."""
    if type.name in typeMap:
        return typeMap[type.name]
    return Type(type.name, [substituteGenericTypes(subtype, typeMap) for subtype in type.subtypes], range=type.range)




def makeTypeMap(instanciation: Iterable[Type], genericParams: Iterable[str]):
    type_map = {}
    for genericArg, genericParam in zip(instanciation, genericParams):
        type_map[genericParam] = genericArg
    return type_map


def makeCallTypeMap(functionDef: FunctionDef, call: FunctionCall) -> dict[str, Type]:
    """Map the function's generic parameter names to this call's generic arguments (empty if not generic)."""
    assert len(call.genericArgs) == len(functionDef.genericParams), (
        f"Function {cyan(call.functionReference.name)}: expected "
        f"{len(functionDef.genericParams)} generic arguments ({', '.join(functionDef.genericParams) or 'none'}), "
        f"got {len(call.genericArgs)}"
    )
    return dict(zip(functionDef.genericParams, call.genericArgs))


@typecheck
def getExpressionType(expression: Expression, scopeInfo: ScopeInfo) -> Type:
    match expression:
        case New():
            innerType = getExpressionType(expression.expression, scopeInfo)
            return Type("pointer", subtypes=[innerType])
        case Number():
            return Type("int")
        case String():
            return Type("string")
        case Operation(op=op, left=left, right=right):
            left_type = getExpressionType(left, scopeInfo)
            right_type = getExpressionType(right, scopeInfo)
            assert left_type == right_type, (
                f"Operator {utils.cyan(op)} requires matching operand types: "
                f"left is {left_type}, right is {right_type} "
                f"for operands {left!r} and {right!r}"
            )
            return left_type
        case Ident(name):
            if name == "void":
                return Type("void")
            var_, scopeInfo = getVariable(expression, scopeInfo)
            #potential bug
            return var_.type_
        case Pointer():
            return Type("pointer", [getExpressionType(expression.pointsTo, scopeInfo)])
        case FieldAccess():
            type_ = getExpressionType(expression.object, scopeInfo)
            if type_.name == "pointer":
                assert type_.subtypes[0].name == "class"
                cls, _ = getClass(type_.subtypes[0].subtypes[0], scopeInfo)
            else:
                assert type_.name == "class"
                cls, _ = getClass(type_.subtypes[0], scopeInfo)
            assert isinstance(cls, ClassDef), f"{cls} is not ClassDef"
            field = cls.getField(expression.fieldName)
            return field.type_
        case Deref():
            pointerType = getExpressionType(expression.pointer, scopeInfo)
            assert pointerType.name == "pointer"
            return pointerType.subtypes[0]
        case FunctionDef():
            return Type("function", list(map(lambda param: param.type_ , (expression.params)))+[expression.ReturnType])
        case FunctionCall():
            # a class's constructor is a (possibly generic) FunctionDef too, so this covers Box![int](...)
            functionDef, _ = resolveFunctionReferenceToDefinition(expression.functionReference, scopeInfo)
            return substituteGenericTypes(functionDef.ReturnType, makeCallTypeMap(functionDef, expression))

        case _:
            raise TypeError(f"Cannot determine type of expression {expression!r}")


def iterReturnStmts(block: Block) -> Generator[tuple[ReturnStmt, ScopeInfo]]:
    for i, stmt in enumerate(block.statements):
        match stmt:
            case ReturnStmt():
                yield (stmt, ScopeInfo(block, i))
            case Block():
                yield from iterReturnStmts(stmt)





#####
@typecheck
def resolveFunctionReferenceToDefinition(functionReference: Expression, scopeInfo: ScopeInfo) -> tuple[FunctionDef, ScopeInfo]:
    assert isinstance(functionReference, Ident), (
        f"Function call requires a named function, got {functionReference!r}"
    )
    var_, scopeInfo = getVariable(functionReference, scopeInfo)
    assert isinstance(scopeInfo.scope, Program), (
        f"Function {utils.cyan(functionReference.name)}: only calls to global functions "
        f"are supported; found in {type(scopeInfo.scope).__name__} scope"
    )
    assert isinstance(var_, Variable), (
        f"Function {utils.cyan(functionReference.name)}: expected a variable definition, got {var_!r}"
    )
    if isinstance(var_.defaultValue, ClassDef):
        cls = var_.defaultValue
        if cls.constructor is None:
            # Built once and reused, so its IR is generated once like any other function's.
            # A generic class's constructor is a generic function: Box![Item] gets
            # function(item1 Item, item2 Item) class[Box[Item]], instantiated like any other.
            selfType = Type("class", [Type(var_.name, [Type(param) for param in cls.genericParams])])
            cls.constructor = FunctionDef(params=deepcopy(cls.fields), ReturnType=selfType, body=Block([
                ClassReturn(range=cls.range, created_at=current_line())
            ]), parent_positioning=cls.parent_positioning, isConstructor=True, genericParams=list(cls.genericParams))
        functionDef = cls.constructor
    else:
        functionDef = var_.defaultValue
    assert isinstance(functionDef, FunctionDef), (
        f"Cannot call {utils.cyan(functionReference.name)}: expected a function, "
        f"got variable of type {var_.type_} with value {functionDef!r}"
    )
    return functionDef, scopeInfo
