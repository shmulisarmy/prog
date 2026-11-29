"""Lowering: turning a function's IR into concrete, runnable instructions for one instantiation.

IR instructions (from generate_bytecode.py) are written in their own function's generic names and
still hold placeholders (SizeOf, MemSlotOf, OffsetOfField, PushFunctionDefReference). Lowering one
instantiation happens in fixed steps, and each step has a contract the next one can rely on:

    concretize           every Type on the instruction is concrete (no generic param names left)
    allocateLocals       every local has a slot; NonExecutableVariableInformation is gone
    resolvePlaceholders  no SizeOf / MemSlotOf / OffsetOfField left on any field
    resolveCallTarget    no PushFunctionDefReference left; callees are queued on the CompilerContext

The result is a LoweredFunction: one concrete copy of one function, ready to be linked.
"""

from dataclasses import dataclass, field, fields, is_dataclass, replace
from typing import Any, Iterator

from ast_ import AbsoluteFunctionKey, FunctionDef, ScopeInfo, Type, Variable
from compilerTools import fieldOffset, getTypeSize, makeTypeMap, substituteGenericTypes
from instructions import Instruction, MemSlotOf, NonExecutableVariableInformation, OffsetOfField, PlaceHolderInstruction, PushFunctionDefReference, PushNumber
from runtime_data_types import MemLocationKind, MemSlot
from sizeOf import SizeOf
from source_range import Node


FunctionId = int


@dataclass
class LoweredFunction:
    """One concrete instantiation of a function: concrete types, no placeholders."""
    key: AbsoluteFunctionKey
    functionId: FunctionId
    instructions: list[Instruction]
    stackSize: int


@dataclass
class CompilerContext:
    """Compiler-wide state, passed explicitly instead of living in module globals."""
    functionIds: dict[AbsoluteFunctionKey, FunctionId] = field(default_factory=dict)
    pending: list[AbsoluteFunctionKey] = field(default_factory=list)
    globalSlots: dict[int, MemSlot] = field(default_factory=dict)

    def functionIdFor(self, key: AbsoluteFunctionKey) -> FunctionId:
        """The id of this instantiation. The first time a key is seen, it is queued for lowering."""
        if key not in self.functionIds:
            self.functionIds[key] = len(self.functionIds) + 1
            self.pending.append(key)
        return self.functionIds[key]


def concretize(value: Any, type_map: dict[str, Type]) -> Any:
    """Copy `value` with every Type in it substituted through `type_map`, at any depth.

    This is the generics boundary: after it, nothing on the instruction names a generic param.
    It builds new objects, so the original IR (shared by every instantiation) is never changed.
    It stops at references back into the AST (any other Node, or a ScopeInfo): those are shared,
    must not be rewritten, and must not be copied (deepcopy used to copy the whole program here).
    """
    match value:
        case Type():
            return substituteGenericTypes(value, type_map)
        case Variable():
            # NonExecutableVariableInformation carries the declared Variable; its type is per-instantiation.
            return replace(value, type_=concretize(value.type_, type_map))
        case Node() | ScopeInfo():
            return value
        case list() | tuple():
            return type(value)(concretize(item, type_map) for item in value)
        case _ if is_dataclass(value) and not isinstance(value, type):
            # Instructions and placeholders (SizeOf, MemSlotOf, ...): rebuild with every field concretized.
            return replace(value, **{f.name: concretize(getattr(value, f.name), type_map)
                                     for f in fields(value) if f.init})
        case _:
            return value


def typesIn(value: Any) -> Iterator[Type]:
    """Every Type reachable from `value`, walking the same way concretize does."""
    match value:
        case Type():
            yield value
            for subtype in value.subtypes:
                yield from typesIn(subtype)
        case Variable():
            yield from typesIn(value.type_)
        case Node() | ScopeInfo():
            return
        case list() | tuple():
            for item in value:
                yield from typesIn(item)
        case _ if is_dataclass(value) and not isinstance(value, type):
            for f in fields(value):
                yield from typesIn(getattr(value, f.name))


def assertConcrete(instruction: Any, genericParams: list[str]) -> None:
    """Contract check for the generics boundary: no generic param name survived concretize."""
    for type_ in typesIn(instruction):
        assert type_.name not in genericParams, (
            f"generic type {type_.name!r} survived concretize in {instruction!r}"
        )


def allocateLocals(instructions: list[Instruction], function: FunctionDef) -> tuple[list[Instruction], dict[int, MemSlot], int]:
    """Give each declared local a slot in the frame. Returns (instructions, slots by localId, frame size)."""
    slots: dict[int, MemSlot] = {}
    upto = 0
    out: list[Instruction] = []
    for instruction in instructions:
        if isinstance(instruction, NonExecutableVariableInformation):
            # types are concrete by now, so the scope is only used to look up class names
            size = getTypeSize(instruction.variable.type_, ScopeInfo(function))
            slots[instruction.variable.localId] = MemSlot(upto, MemLocationKind.local_, size)
            upto += size
            instruction = PlaceHolderInstruction()
        out.append(instruction)
    return out, slots, upto


def resolvePlaceholders(instruction: Instruction, localSlots: dict[int, MemSlot], ctx: CompilerContext) -> Instruction:
    """Replace every placeholder field (MemSlotOf, SizeOf, OffsetOfField) with its final value."""
    def resolve(value: Any) -> Any:
        match value:
            case MemSlotOf(variableId=id_, memLocationKind=MemLocationKind.local_):
                return localSlots[id_]
            case MemSlotOf(variableId=id_, memLocationKind=MemLocationKind.global_):
                return ctx.globalSlots[id_]
            case MemSlotOf():
                raise AssertionError(f"MemSlotOf with unexpected kind {value.memLocationKind} in {instruction!r}")
            case SizeOf():
                return getTypeSize(value.type_, value.scopeInfo)
            case OffsetOfField():
                return fieldOffset(value.clsType, value.field, value.scopeInfo)   # clsType is concrete by now
            case _:
                return value
    if not is_dataclass(instruction):
        return instruction
    return replace(instruction, **{f.name: resolve(getattr(instruction, f.name))
                                   for f in fields(instruction) if f.init})


def resolveCallTarget(instruction: Instruction, ctx: CompilerContext) -> Instruction:
    """Turn a call target into the callee's function id, queueing that instantiation if it's new."""
    if isinstance(instruction, PushFunctionDefReference):
        # genericInstanciation is already concrete: concretize ran first
        key = (instruction.functionName, instruction.genericInstanciation)
        return PushNumber(ctx.functionIdFor(key), range=instruction.range, created_at=instruction.created_at)
    return instruction


def lowerInstantiation(function: FunctionDef, key: AbsoluteFunctionKey, ctx: CompilerContext) -> LoweredFunction:
    """Lower one instantiation of `function` (whose IR must already exist) into a LoweredFunction."""
    _, instanciation = key
    assert function.compilerData.irInstructions is not None, f"IR for {key} must be generated before lowering"
    assert len(instanciation) == len(function.genericParams), f"{key}: expected {len(function.genericParams)} generic args"

    type_map = makeTypeMap(instanciation, function.genericParams)   # local: never stored on the shared FunctionDef
    instructions = [concretize(instruction, type_map) for instruction in function.compilerData.irInstructions]
    for instruction in instructions:
        assertConcrete(instruction, function.genericParams)
    instructions, localSlots, stackSize = allocateLocals(instructions, function)
    instructions = [resolveCallTarget(resolvePlaceholders(instruction, localSlots, ctx), ctx) for instruction in instructions]
    return LoweredFunction(key, ctx.functionIds[key], instructions, stackSize)


@dataclass
class LoweredGlobals:
    """Global variable initializers, fully resolved, plus how much global memory they need."""
    instructions: list[Instruction]
    size: int


def lowerGlobals(globalVariables: list[Variable], instructions: list[Instruction], programScope: ScopeInfo, ctx: CompilerContext) -> LoweredGlobals:
    """Give each global a slot, then lower its initializer IR like any other instructions.

    Must run before the instantiation queue is drained: an initializer may call a function,
    which queues that function's instantiation.
    """
    upto = 0
    for var_ in globalVariables:
        assert var_.localId is not None, f"global {var_.name!r} has no id: generate its IR before lowering"
        size = getTypeSize(var_.type_, programScope)
        ctx.globalSlots[var_.localId] = MemSlot(upto, MemLocationKind.global_, size)
        upto += size
    # Globals aren't generic, but the same boundary keeps the contract uniform for everything that gets linked.
    instructions = [concretize(instruction, {}) for instruction in instructions]
    instructions = [PlaceHolderInstruction() if isinstance(instruction, NonExecutableVariableInformation) else instruction
                    for instruction in instructions]
    instructions = [resolveCallTarget(resolvePlaceholders(instruction, {}, ctx), ctx) for instruction in instructions]
    return LoweredGlobals(instructions, upto)
