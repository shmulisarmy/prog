from dataclasses import field
from source_range import Range
from ast_ import ClassDef, Expression, FunctionDef, ScopeInfo, Type, Variable
from sizeOf import SizeOf
from runtime_types import dataclass
from typing import TypeAlias

from builtInFunctions import BuiltInFunction
from runtime_data_types import MemLocationKind, MemSlot
from classReturn import ClassReturn
from utils.instruction_format import (
    fmt_instruction, arg, style, fmt_type, fmt_value,
    PUSH, ARITH, LOAD, STORE, POINTER, HEAP, CONTROL, META, VALUE,
)


@dataclass
class PushNumber:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    value: int

    def __repr__(self) -> str:
        return fmt_instruction(self, PUSH, style(self.value, *VALUE))



@dataclass
class PushFunctionDefReference:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    functionName: str
    genericInstanciation: tuple[Type, ...]

    def __repr__(self) -> str:
        generics = ""
        if self.genericInstanciation:
            generics = "[" + ", ".join(fmt_type(t) for t in self.genericInstanciation) + "]"
        return fmt_instruction(self, PUSH, style(self.functionName, *VALUE) + generics)





@dataclass
class BinaryOperation:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    op: str

    def __repr__(self) -> str:
        return fmt_instruction(self, ARITH, style(self.op, *VALUE))


@dataclass
class CallFunctionWithParamStackSize:
    paramStackSize: int|SizeOf
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)

    def __repr__(self) -> str:
        return fmt_instruction(self, CONTROL, arg("paramStackSize", self.paramStackSize))


@dataclass
class ReturnInstruction:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    ExpressionSize: int|SizeOf

    def __repr__(self) -> str:
        return fmt_instruction(self, CONTROL, arg("size", self.ExpressionSize))
@dataclass
class PlaceHolderInstruction:
    pass #this is for when I need to remove an existing instruction but i dont wanna just remove it from the list because that would mess with the jump offsets (JumpIfZero kinda stuff)

    def __repr__(self) -> str:
        return fmt_instruction(self, META)


@dataclass
class NonExecutableVariableInformation:
    variable: Variable
    #this is for when we want to place information that a variable exists and we to tie that information to a specific spot next to other instructions but we dont want to actually excute anything

    def __repr__(self) -> str:
        v = self.variable
        args = style("var ", *META) + style(v.name, "1") + style(": ", *META) + fmt_type(v.type_) + style(f"  local#{v.localId}", *META)
        return fmt_instruction(self, META, args, range_=v.range)

@dataclass
class PlaceStackMemoryIntoSlot:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    memSlot: MemSlot|MemSlotOf

    def __repr__(self) -> str:
        return fmt_instruction(self, STORE, arg("slot", self.memSlot))


@dataclass
class PlaceStackMemoryIntoMemslotOnStack:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    size: int|SizeOf
    keepSlotAround: bool = False

    def __repr__(self) -> str:
        args = arg("size", self.size)
        if self.keepSlotAround:
            args += " " + style("keepSlot", "1", "33")
        return fmt_instruction(self, STORE, args)


@dataclass
class OffsetOfField:
    """Offset of `field` inside an instance of `clsType` (e.g. Box[T]), resolved during lowering.

    It holds the class *type* rather than the ClassDef, so lowering's concretize step maps its type
    arguments (Box[T] -> Box[int]) like any other type on an instruction before the offset is computed.
    """
    clsType: Type
    field: str
    scopeInfo: ScopeInfo   # where to look the class name up; not walked by concretize

    def __repr__(self) -> str:
        return fmt_value(self)

@dataclass
class OffsetPointer:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    offset: int|OffsetOfField
    newSize: int|SizeOf

    def __repr__(self) -> str:
        return fmt_instruction(self, POINTER, arg("offset", self.offset) + " " + arg("newSize", self.newSize))


@dataclass
class LoadMemoryFromSlot:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    memSlot: MemSlot

    def __repr__(self) -> str:
        return fmt_instruction(self, LOAD, arg("slot", self.memSlot))

@dataclass
class PlaceAbsoluteMemSlotOnStack:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    memSlot: MemSlot|MemSlotOf

    def __repr__(self) -> str:
        return fmt_instruction(self, LOAD, arg("slot", self.memSlot))


@dataclass
class DerefInstruction:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    size: int|SizeOf

    def __repr__(self) -> str:
        return fmt_instruction(self, LOAD, arg("size", self.size))
@dataclass
class JumpIfZero:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    jumpBy: int

    def __repr__(self) -> str:
        return fmt_instruction(self, CONTROL, arg("by", f"{self.jumpBy:+d}"))



@dataclass
class MemSlotOf:
    variableId: int
    memLocationKind: MemLocationKind

    def __repr__(self) -> str:
        return fmt_value(self)


@dataclass
class Allocate:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    amount: int|SizeOf

    def __repr__(self) -> str:
        return fmt_instruction(self, HEAP, arg("amount", self.amount))


@dataclass
class AllocateArray:
    """Pop an element count, allocate room for that many elements on the heap, push a pointer.

    The pushed pointer points at the first element (its size is one element), so dereferencing a
    pointer[T] from malloc![T](n) reads exactly one T.
    """
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    elementSize: int|SizeOf

    def __repr__(self) -> str:
        return fmt_instruction(self, HEAP, arg("elementSize", self.elementSize))


@dataclass
class Dup:
    range: Range = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    pass

    def __repr__(self) -> str:
        return fmt_instruction(self, PUSH)


Instruction: TypeAlias = PushNumber | BinaryOperation|CallFunctionWithParamStackSize|ReturnInstruction|PlaceStackMemoryIntoSlot|LoadMemoryFromSlot|ClassReturn|BuiltInFunction|PlaceAbsoluteMemSlotOnStack|DerefInstruction|PlaceStackMemoryIntoMemslotOnStack|OffsetPointer|Allocate|AllocateArray|Dup|JumpIfZero|PlaceHolderInstruction|NonExecutableVariableInformation
