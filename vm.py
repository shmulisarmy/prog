from copy import deepcopy
from dataclasses import field
from runtime_types import dataclass
import operator

from ast_ import ClassReturn
from builtInFunctions import BuiltInFunction, builtInFunctions
from heap import Heap
from instructions import Allocate, AllocateArray, Dup, OffsetPointer, BinaryOperation, CallFunctionWithParamStackSize, DerefInstruction, Instruction, JumpIfZero, LoadMemoryFromSlot, PlaceAbsoluteMemSlotOnStack, PlaceHolderInstruction, PlaceStackMemoryIntoMemslotOnStack, PlaceStackMemoryIntoSlot, PushNumber, ReturnInstruction
from runtime_data_types import MemLocationKind, MemSlot
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from linking import LinkedProgram


OPERATIONS = {
    "+": operator.add,
    "<": operator.lt,
    ">": operator.gt,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
    "//": operator.floordiv,
    "%": operator.mod,
}


@dataclass
class Stackframe:
    stackLocalMemLocationStart: int
    InstructionReturnAdrress: int|None

@dataclass
class Vm:
    instructions: list[Instruction]
    stack: list[int | float] = field(default_factory=list)
    stackframes: list[Stackframe] = field(default_factory=list)
    instructionPtr = 0
    heap: Heap = field(default_factory=Heap)
    # where each function id starts, and how big its frame is (from the LinkedProgram)
    startLocations: dict[int, int] = field(default_factory=dict)
    stackSizes: dict[int, int] = field(default_factory=dict)

    @classmethod
    def fromProgram(cls, program: "LinkedProgram") -> "Vm":
        """A VM ready to run a linked program: globals reserved, positioned at the entry point."""
        vm = cls(program.instructions, startLocations=program.startLocations, stackSizes=program.stackSizes)
        vm.stack.extend([None] * program.globalsSize)
        vm.instructionPtr = program.entryPoint
        return vm

    def currentFrame(self):
        return self.stackframes[-1]

    def execute(self) -> list[int | float]:
        while self.instructionPtr < len(self.instructions):
            assert self.instructionPtr != None
            instruction = self.instructions[self.instructionPtr]
            self.instructionPtr+=1
            # print(f"{instruction.range}")
            match instruction:
                case PlaceHolderInstruction():
                    pass
                case PushNumber(value):
                    self.stack.append(value)
                case ReturnInstruction():
                    recentFrame = self.stackframes.pop()
                    memoryToReturn = self.stack[-instruction.ExpressionSize:] if instruction.ExpressionSize else []
                    self.stack[recentFrame.stackLocalMemLocationStart:] = []
                    self.stack.extend(memoryToReturn)
                    self.instructionPtr = recentFrame.InstructionReturnAdrress
                case ClassReturn():
                    recentFrame = self.stackframes.pop()
                    self.instructionPtr = recentFrame.InstructionReturnAdrress
                case BuiltInFunction():
                    builtInFunctions[instruction.name](self)
                case CallFunctionWithParamStackSize():
                    functionId = self.stack.pop()
                    self.stackframes.append(Stackframe(len(self.stack)-instruction.paramStackSize, self.instructionPtr))
                    self.instructionPtr = self.startLocations[functionId]
                    self.stack.extend([None] * (self.stackSizes[functionId]-instruction.paramStackSize))
                case LoadMemoryFromSlot(slot):
                    match slot.memLocationKind:
                        case MemLocationKind.local_:
                            source = self.currentFrame().stackLocalMemLocationStart + slot.memOffset
                            self.stack.extend(self.stack[source:source+slot.size])
                        case MemLocationKind.global_:
                            self.stack.extend(self.stack[slot.memOffset:slot.memOffset+slot.size])
                        case MemLocationKind.NA:
                            raise Exception(f"cannot load from a slot with no location kind: {slot}")
                case DerefInstruction():
                    absoluteMemSlot = self.stack.pop()
                    assert isinstance(absoluteMemSlot, MemSlot), f"its {absoluteMemSlot}"
                    assert instruction.size == absoluteMemSlot.size, f"{instruction.size} != {absoluteMemSlot.size}"
                    match absoluteMemSlot.memLocationKind:
                        case MemLocationKind.heap:
                            mem = self.heap.read(absoluteMemSlot)
                            self.stack.extend(mem)
                        case MemLocationKind.AbsoluteStackPosition:
                            mem = self.stack[absoluteMemSlot.memOffset:absoluteMemSlot.memOffset+instruction.size]
                            self.stack.extend(mem)
                        case _:
                            raise Exception(f"not handling {absoluteMemSlot.memLocationKind} yet")
                case PlaceAbsoluteMemSlotOnStack(memSlot):
                    match memSlot.memLocationKind:
                        case MemLocationKind.local_:
                            offset = self.currentFrame().stackLocalMemLocationStart+memSlot.memOffset
                            self.stack.append(MemSlot(offset, MemLocationKind.AbsoluteStackPosition, memSlot.size))
                        case MemLocationKind.global_:
                            self.stack.append(MemSlot(memSlot.memOffset, MemLocationKind.AbsoluteStackPosition, memSlot.size))
                        case _:
                            raise Exception(f"we dont handle {memSlot.memLocationKind} yet")

                case JumpIfZero(jumpBy):
                    if self.stack.pop() == 0:
                        self.instructionPtr+=jumpBy
                case PlaceStackMemoryIntoSlot(slot):
                    match slot.memLocationKind:
                        case MemLocationKind.global_:
                            start = slot.memOffset
                            source = len(self.stack) - slot.size
                            self.stack[start:start + slot.size] = self.stack[source:]
                            del self.stack[source:]
                        case MemLocationKind.local_:
                            start = self.currentFrame().stackLocalMemLocationStart + slot.memOffset
                            source = len(self.stack) - slot.size
                            self.stack[start:start + slot.size] = self.stack[source:]
                            del self.stack[source:]
                        case _:
                            raise Exception(f"we dont handle {slot.memLocationKind} yet")
                case PlaceStackMemoryIntoMemslotOnStack(size):
                    memslot = self.stack.pop()
                    assert isinstance(memslot, MemSlot)
                    assert memslot.size
                    assert memslot.size == size, f"{memslot.size} != {size}"
                    match memslot.memLocationKind:
                        case MemLocationKind.heap:
                            source = len(self.stack) - memslot.size
                            self.heap.write(memslot, self.stack[source:])
                            del self.stack[source:]
                        case MemLocationKind.AbsoluteStackPosition:
                            source = len(self.stack) - memslot.size
                            self.stack[memslot.memOffset: memslot.memOffset + memslot.size] = self.stack[source:]
                            del self.stack[source:]
                        case _:
                            raise Exception(f"we dont handle {memslot.memLocationKind} yet")
                    if instruction.keepSlotAround:
                        self.stack.append(memslot)

                case OffsetPointer(offset, newSize):
                    pointer = self.stack[-1]
                    assert isinstance(pointer, MemSlot)
                    self.stack[-1] = MemSlot(
                        memOffset=pointer.memOffset + offset,
                        memLocationKind=pointer.memLocationKind,
                        size=newSize,
                    )
                case Dup():
                    self.stack.append(deepcopy(self.stack[-1]))
                case Allocate(size):
                    memSlot = self.heap.allocate(size)
                    self.stack.append(memSlot)
                case AllocateArray(elementSize=elementSize):
                    elementCount = self.stack.pop()
                    if type(elementCount) is not int or elementCount <= 0:
                        raise ValueError(f"malloc needs a positive element count, got {elementCount!r}")
                    allocation = self.heap.allocate(elementCount * elementSize)
                    # point at the first element, not the whole allocation
                    self.stack.append(MemSlot(allocation.memOffset, MemLocationKind.heap, elementSize))
                case BinaryOperation(op):

                    if op not in OPERATIONS:
                        raise ValueError(f"Unsupported operation: {op!r}")
                    if len(self.stack) < 2:
                        raise ValueError(f"Operation {op!r} requires two stack values")
                    right = self.stack.pop()
                    left = self.stack.pop()
                    self.stack.append(OPERATIONS[op](left, right))
                case _:
                    raise TypeError(f"Unsupported instruction: {instruction!r}")
