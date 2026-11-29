from current_line import current_line

from sizeOf import SizeOf
from typing import TypeAlias

from ast_ import Assignment, Block, ClassDef, ClassReturn, Deref, Expression, FieldAccess, FunctionCall, FunctionDef, Ident, IfStatement, New, Number, Operation, Pointer, Program, ReturnStmt, ScopeInfo, Statement, Type, Variable
from builtInFunctions import BuiltInFunction
from compilerTools import getClass, getExpressionType, getVariable, makeTypeMap, resolveFunctionReferenceToDefinition, substituteGenericTypes
from instructions import Allocate, AllocateArray, MemSlotOf, NonExecutableVariableInformation, OffsetPointer, BinaryOperation, CallFunctionWithParamStackSize, DerefInstruction, Instruction, JumpIfZero, PlaceAbsoluteMemSlotOnStack, PlaceHolderInstruction, PlaceStackMemoryIntoMemslotOnStack, PlaceStackMemoryIntoSlot, PushFunctionDefReference, PushNumber, ReturnInstruction, OffsetOfField
from runtime_data_types import MemLocationKind, MemSlot


varName: TypeAlias = str
Size: TypeAlias = int
def makeFunctionByteCode(function: FunctionDef, scopeInfo: ScopeInfo, isFromConstructor = False) -> list[Instruction]:
    instructions: list[Instruction] = []
    for param in function.params:
        instructions.extend(makeStatementByteCode(param, ScopeInfo(function), isFromConstructor=isFromConstructor))
    instructions.extend(makeBlockByteCode(function.body, ScopeInfo(function, 0)))
    # as we make turn the function into instructions we also dedicate memory slots to params and vars
    return instructions
def makeBlockByteCode(block: Block, scopeInfo: ScopeInfo):
    instructions: list[Instruction] = []
    for i, statement in enumerate(block.statements):
        instructions.extend(makeStatementByteCode(statement, ScopeInfo(block, i)))
    return instructions



def reserveVariableLocalId(var_: Variable, scopeInfo: ScopeInfo) -> int:
    if isinstance(scopeInfo.scope, (FunctionDef, Block)):
        current = scopeInfo.scope
        while not isinstance(current, FunctionDef):
            assert isinstance(scopeInfo.scope, Block)
            current = current.parent_positioning.scope
        localVariableIdUpTo =  current.LocalVariableIdUpTo
        current.LocalVariableIdUpTo+=1
        return localVariableIdUpTo
    if isinstance(scopeInfo.scope, Program):
        current = scopeInfo.scope
        localVariableIdUpTo = current.LocalVariableIdUpTo
        current.LocalVariableIdUpTo+=1
        return localVariableIdUpTo
    raise
def memLocationKindOf(declaringScope: ScopeInfo) -> MemLocationKind:
    # variables declared directly in the Program are globals, everything else (function params, block vars) is local
    return MemLocationKind.global_ if isinstance(declaringScope.scope, Program) else MemLocationKind.local_


# def reserveVariableMemorySlot(var_: Variable, scopeInfo: ScopeInfo) -> MemSlot:
#     if isinstance(scopeInfo.scope, (FunctionDef, Block)):
#         current = scopeInfo.scope
#         while not isinstance(current, FunctionDef):
#             assert isinstance(scopeInfo.scope, Block)
#             current = current.parent_positioning.scope
#         memSlotUpto = current.compilerData.memSlotUpto
#         size = getTypeSize(var_.type_, scopeInfo)
#         current.compilerData.memSlotUpto += size
#         return MemSlot(memSlotUpto, MemLocationKind.local_, size=size)
#     if isinstance(scopeInfo.scope, (Program)):
#         size = getTypeSize(var_.type_, scopeInfo)
#         memSlot = MemSlot(runtime_data.globalMemBumpSlot, MemLocationKind.global_, size)
#         runtime_data.globalMemBumpSlot+=size
#         return memSlot
#     raise


INTRINSIC_PREFIX = "intrinsic_"


def enclosingFunction(scopeInfo: ScopeInfo) -> FunctionDef:
    current = scopeInfo
    while isinstance(current.scope, Block):
        current = current.scope.parent_positioning
    assert isinstance(current.scope, FunctionDef), "intrinsics can only be used inside a function body"
    return current.scope


def makeIntrinsicByteCode(statement: BuiltInFunction, scopeInfo: ScopeInfo) -> list[Instruction]:
    """Expand `:intrinsic_<name>` into compiler-written instructions for the enclosing function.

    The function itself is ordinary source: its signature is type-checked and its generic params are
    instantiated like any other function's. Only this one statement is supplied by the compiler,
    using the enclosing function's params and generic params.
    """
    name = statement.name[len(INTRINSIC_PREFIX):]
    function = enclosingFunction(scopeInfo)
    at = dict(range=statement.range, created_at=current_line())
    match name:
        case "malloc":
            # malloc![T] function[int, pointer[T]] = function(elementCount int) pointer[T] { :intrinsic_malloc }
            assert len(function.genericParams) == 1 and len(function.params) == 1, (
                "intrinsic_malloc must be the body of a function with one generic param and one int param, "
                "e.g. malloc![T] function[int, pointer[T]] = function(elementCount int) pointer[T]"
            )
            elementCount = function.params[0]
            elementType = Type(function.genericParams[0])
            return (makeExpressionByteCode(Ident(elementCount.name, range=statement.range), scopeInfo)
                    + [AllocateArray(SizeOf(elementType, scopeInfo), **at),
                       ReturnInstruction(SizeOf(function.ReturnType, scopeInfo), **at)])
        case _:
            raise NameError(f"unknown intrinsic {statement.name!r}")


def makeStatementByteCode(statement: Statement, scopeInfo: ScopeInfo, isFromConstructor=False) -> list[Instruction]:
    instructions: list[Instruction]|None
    match statement:
        case Variable(defaultValue=defaultValue):
            instructions: list[Instruction] = []
            # mem_slot = reserveVariableMemorySlot(statement, scopeInfo)
            statement.localId = reserveVariableLocalId(statement, scopeInfo)
            instructions.append(NonExecutableVariableInformation(statement))
            if defaultValue:
                instructions.extend(makeExpressionByteCode(defaultValue, scopeInfo))
                instructions.append(PlaceStackMemoryIntoSlot(MemSlotOf(statement.localId, memLocationKindOf(scopeInfo)), range=statement.range, created_at=current_line()))
            return instructions
        case FunctionCall():
            return makeExpressionByteCode(statement, scopeInfo)
        case BuiltInFunction(name=name) if name.startswith(INTRINSIC_PREFIX):
            return makeIntrinsicByteCode(statement, scopeInfo)
        case BuiltInFunction():
            return [BuiltInFunction(statement.name, range=statement.range, created_at=current_line())]
        case ReturnStmt(expression):
            return makeExpressionByteCode(expression, scopeInfo)+[ReturnInstruction(SizeOf(getExpressionType(expression, scopeInfo), scopeInfo), range=expression.range, created_at=current_line())]
        case Block():
            return makeBlockByteCode(statement, scopeInfo)
        case IfStatement():
            instructions = makeExpressionByteCode(statement.expression, scopeInfo)
            thenBlockInstructions = makeBlockByteCode(statement.then, scopeInfo)
            instructions.append(JumpIfZero(len(thenBlockInstructions), range=statement.range, created_at=current_line()))
            instructions.extend(thenBlockInstructions)
            return instructions
        case ClassReturn():
            return [ClassReturn(range=statement.range, created_at=current_line())]
        case Assignment(left, right):
            instructions = makeExpressionByteCode(right, scopeInfo)
            expressionType = getExpressionType(right, scopeInfo)
            if isinstance(left, Deref):
                pointerType = getExpressionType(left.pointer, scopeInfo)
                assert pointerType.name == "pointer"
                instructions.extend(makeExpressionByteCode(left.pointer, scopeInfo))
                instructions.append(PlaceStackMemoryIntoMemslotOnStack(SizeOf(pointerType.subtypes[0], scopeInfo), range=statement.range, created_at=current_line()))
            else:
                instructions.extend(makeExpressionByteCode(left, scopeInfo))
                assert isinstance(instructions[-1], DerefInstruction), f"its {instructions[-1]}"
                instructions.pop()
                instructions.append(PlaceStackMemoryIntoMemslotOnStack(SizeOf(expressionType, scopeInfo), range=statement.range, created_at=current_line()))
            return instructions
        case _:
            raise Exception(f"unhandled {statement}")


def putUnderDeref(instructions: list[Instruction], instruction: Instruction):
    p = instructions.pop()
    assert isinstance(p, DerefInstruction), f"its {p}"
    instructions.append(instruction)
    instructions.append(p)

def makeExpressionByteCode(expression: Expression, scopeInfo: ScopeInfo) -> list[Instruction]:
    match expression:
        case FunctionCall(functionReference, args):
            instructions: list[Instruction] = []
            for arg in args:
                instructions.extend(makeExpressionByteCode(arg, scopeInfo))
            functionDef, functionDefScopeInfo = resolveFunctionReferenceToDefinition(functionReference, scopeInfo)
            assert isinstance(functionDef, FunctionDef)
            # instanciationKey = tuple(expression.genericArgs)
            assert isinstance(functionReference, Ident), "for now to make things simple were just gonna deal with classic globaly defined functions that are a simple lookup away"
            instructions.append(PushFunctionDefReference(functionName=functionReference.name, range=expression.functionReference.range, created_at=current_line(), genericInstanciation=expression.genericArgs))
            #the fact that were setting the scopeInfo field on SizeOf to functionDef has to do with lookups for genericParam types, basicly in order to find out the paramStackSize we need to know the param types and if its a generic then we need access to the functionDef as a scope in order to lookup the generic types (map them over) using the type map that gets set to the FunctionDef
            #
            type_map = makeTypeMap(expression.genericArgs, functionDef.genericParams)
            mapped_param_types = list(map(lambda param: substituteGenericTypes(param.type_, type_map), functionDef.params))
            type_ = Type("function", subtypes=mapped_param_types+[substituteGenericTypes(functionDef.ReturnType, type_map)])
            #
            instructions.append(CallFunctionWithParamStackSize(SizeOf(type_, scopeInfo), range=expression.range, created_at=current_line()))
            return instructions
        case Ident():
            var_, varsScope = getVariable(expression, scopeInfo)
            assert var_.localId, f"{var_} should have had a localId set on it when we called makeStatementByteCode on it, as we iterated through statements in the function, as the variable that we are linking to is earlyer in the function it have been procced by makeStatementByteCode first and thereby at this point would already have a localId"
            return [PlaceAbsoluteMemSlotOnStack(MemSlotOf(var_.localId, memLocationKindOf(varsScope)), range=expression.range, created_at=current_line()), DerefInstruction(SizeOf(var_.type_, varsScope), range=expression.range, created_at=current_line())]
        case FieldAccess():
            _, objectsScope = getVariable(expression.object, scopeInfo)
            objectsType = getExpressionType(expression.object, scopeInfo)
            if objectsType.name == "pointer":
                instructions = makeExpressionByteCode(expression.object, scopeInfo)
                clsType = objectsType.subtypes[0].subtypes[0]
                cls, clsScope = getClass(clsType, scopeInfo)
                field = cls.getField(expression.fieldName)
                instructions.append(OffsetPointer(
                    offset=OffsetOfField(clsType, expression.fieldName, scopeInfo),
                    newSize=SizeOf(field.type_, clsScope),
                    range=expression.range, created_at=current_line()
                ))
                instructions.append(DerefInstruction(
                    SizeOf(field.type_, clsScope),
                    range=expression.range, created_at=current_line()
                ))
                return instructions
            assert objectsType.name == "class"
            instructions = makeExpressionByteCode(expression.object, scopeInfo)
            clsType = objectsType.subtypes[0]
            cls, clsScope = getClass(clsType, objectsScope)
            field = cls.getField(expression.fieldName)
            putUnderDeref(instructions, OffsetPointer(
                offset=OffsetOfField(clsType, expression.fieldName, objectsScope),
                newSize=SizeOf(field.type_, clsScope),
                range=expression.range, created_at=current_line()
            ))
            derefInstruction = instructions[-1]
            assert isinstance(derefInstruction, DerefInstruction)
            derefInstruction.size = SizeOf(field.type_, clsScope)
            return instructions
        case Pointer():
            instructions = makeExpressionByteCode(expression.pointsTo, scopeInfo)
            assert isinstance(instructions[-1], DerefInstruction)
            instructions.pop()
            return instructions
        case Number(number):
            return [PushNumber(number, range=expression.range, created_at=current_line())]
        case Deref():
            instructions = makeExpressionByteCode(expression.pointer, scopeInfo)
            pointerType = getExpressionType(expression.pointer, scopeInfo)
            assert pointerType.name == "pointer", f"cannot dereference a {pointerType}"
            # read one pointee, not one pointer: *p for pointer[class[Person]] reads a whole Person
            instructions.append(DerefInstruction(SizeOf(pointerType.subtypes[0], scopeInfo), range=expression.range, created_at=current_line()))
            return instructions
        case New():
            instructions = makeExpressionByteCode(expression.expression, scopeInfo)
            type_ = getExpressionType(expression.expression, scopeInfo)
            instructions.append(Allocate(SizeOf(type_, scopeInfo), range=expression.range, created_at=current_line()))
            instructions.append(PlaceStackMemoryIntoMemslotOnStack(SizeOf(type_, scopeInfo), keepSlotAround=True, range=expression.range, created_at=current_line()))
            return instructions
        case Operation(op, left=left, right=right):
            return (
                makeExpressionByteCode(left, scopeInfo)
                + makeExpressionByteCode(right, scopeInfo)
                + [BinaryOperation(op, range=expression.range, created_at=current_line())]
            )
        case _:
            raise TypeError(f"Unsupported expression: {expression!r}")
