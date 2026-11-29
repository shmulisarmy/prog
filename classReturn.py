from dataclasses import field
from source_range import Range
from runtime_types import dataclass


@dataclass
class ClassReturn:
    range: Range|None = field(kw_only=True, compare=False)
    created_at: str = field(kw_only=True, compare=False)
    pass

    def __repr__(self) -> str:
        from utils.instruction_format import fmt_instruction, CONTROL
        return fmt_instruction(self, CONTROL)
