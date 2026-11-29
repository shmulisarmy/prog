from typing import TYPE_CHECKING, TypeAlias
from ast_ import AbsoluteFunctionKey
from instructions import Instruction
from utils.dynamic_dict import DynamicDict



if TYPE_CHECKING:
    from ast_ import FunctionDef, Type




globalMemBumpSlot = 0
functionIds = 1
functionInstructions: list[Instruction] = []
# FunctionDefinitionsToTurnIntoInstructions: list[FunctionDef] = []
FunctionInstanciationsToTurnIntoInstructions: dict[AbsoluteFunctionKey, int|None] = DynamicDict({})
FunctionId: TypeAlias = int
FunctionInstructionStartLocations: dict[FunctionId, int] = {}
FunctionStackBumpSize: dict[FunctionId, int] = {}




