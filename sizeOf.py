from ast_ import ScopeInfo, Type
from dataclasses import dataclass

from source_range import Range
@dataclass
class SizeOf:
    type_: Type
    scopeInfo: ScopeInfo
