from runtime_types import dataclass
from enum import Enum, auto






class MemLocationKind(Enum):
    global_ = auto()
    local_ = auto()
    AbsoluteStackPosition = auto()
    NA = auto()
    heap = auto()

@dataclass
class MemSlot:
    memOffset: int
    memLocationKind: MemLocationKind
    size: int


    def __repr__(self) -> str:
        from utils.instruction_format import fmt_memslot
        return fmt_memslot(self)
