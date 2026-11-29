"""Linking: placing every lowered function and the global initializers into one runnable program.

Lowering decides what each function's instructions are; linking decides where they go.
assertLowered is the contract between the compiler and the VM: nothing unresolved gets through.
"""

from dataclasses import dataclass, fields, is_dataclass

from instructions import CallFunctionWithParamStackSize, Instruction, MemSlotOf, NonExecutableVariableInformation, OffsetOfField, PushFunctionDefReference, PushNumber
from lowering import FunctionId, LoweredFunction, LoweredGlobals
from sizeOf import SizeOf
from source_range import Position, Range


@dataclass
class LinkedProgram:
    """Everything the VM needs to run, and nothing it has to look up elsewhere."""
    instructions: list[Instruction]
    startLocations: dict[FunctionId, int]
    stackSizes: dict[FunctionId, int]
    entryPoint: int        # first instruction to run: global initializers, then the call to main
    globalsSize: int


_START = Range(start=Position("start_.code", 0, 0), end=Position("start_.code", 0, 0))


def link(functions: list[LoweredFunction], globals_: LoweredGlobals, mainId: FunctionId) -> LinkedProgram:
    instructions: list[Instruction] = []
    startLocations: dict[FunctionId, int] = {}
    stackSizes: dict[FunctionId, int] = {}
    for fn in functions:
        assert fn.functionId not in startLocations, f"{fn.key} linked twice"
        startLocations[fn.functionId] = len(instructions)
        stackSizes[fn.functionId] = fn.stackSize
        instructions.extend(fn.instructions)

    entryPoint = len(instructions)
    instructions.extend(globals_.instructions)
    instructions.append(PushNumber(mainId, range=_START, created_at=__name__))
    instructions.append(CallFunctionWithParamStackSize(0, range=_START, created_at=__name__))

    assertLowered(instructions)
    return LinkedProgram(instructions, startLocations, stackSizes, entryPoint, globals_.size)


_UNRESOLVED_INSTRUCTIONS = (NonExecutableVariableInformation, PushFunctionDefReference)
_UNRESOLVED_VALUES = (SizeOf, MemSlotOf, OffsetOfField)


def assertLowered(instructions: list[Instruction]) -> None:
    """Contract check before the VM: no placeholder instruction or placeholder field survived lowering."""
    for index, instruction in enumerate(instructions):
        assert not isinstance(instruction, _UNRESOLVED_INSTRUCTIONS), (
            f"#{index}: {type(instruction).__name__} should have been lowered away: {instruction!r}"
        )
        if not is_dataclass(instruction):
            continue
        for f in fields(instruction):
            value = getattr(instruction, f.name)
            assert not isinstance(value, _UNRESOLVED_VALUES), (
                f"#{index}: unresolved {type(value).__name__} in {type(instruction).__name__}.{f.name}: {instruction!r}"
            )
