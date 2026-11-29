from dataclasses import field
from runtime_types import dataclass
from typing import TYPE_CHECKING, Iterable, TypeAlias
from source_range import Node, Position, Range

from builtInFunctions import BuiltInFunction
from runtime_data_types import MemLocationKind, MemSlot
from classReturn import ClassReturn
import utils
from utils.general_purpous import green



if TYPE_CHECKING:
    from instructions import Instruction



@dataclass
class Program(Node):
    symbols: list['Variable']
    LocalVariableIdUpTo: int = 1



@dataclass
class ClassDefCompilerData:
    memSlotUpto: int = 0

@dataclass
class ClassDef(Node):
    fields: list['Variable']
    parent_positioning: ScopeInfo|None = None
    compilerData: ClassDefCompilerData|None = None
    # The class's constructor, built once on first call (see resolveFunctionReferenceToDefinition).
    # It's the same for every call, so it's safe to keep on the node.
    constructor: 'FunctionDef|None' = field(default=None, repr=False, compare=False)

    def getField(self, name: str) -> Variable:
        for field in self.fields:
            if field.name == name:
                return field


@dataclass
class Number(Node):
    number: int


@dataclass
class String(Node):
    string: str


@dataclass
class Operation(Node):
    op: str
    left:'Expression'
    right:'Expression'


@dataclass
class FunctionCall(Node):
    functionReference: 'Expression'
    args: tuple['Expression', ...]
    genericArgs: tuple['Type', ...] = ()


@dataclass
class FieldAccess(Node):
    object: 'Expression'
    fieldName: str


@dataclass
class IfStatement(Node):
    expression: 'Expression'
    then: 'Block'
    else_: 'Block|None' = None
@dataclass
class Ident(Node):
    name: str


@dataclass
class Pointer(Node):
    pointsTo: 'Expression'


@dataclass
class Deref(Node):
    pointer: 'Expression'


@dataclass
class New(Node):
    expression: 'Expression'


@dataclass
class Variable(Node):
    name: str
    type_: Type|None
    defaultValue: 'Expression|None' = None
    compileTimeInfo_memSlot: MemSlot|None = None
    localId: None|int = None


@dataclass
class Assignment(Node):
    left: 'Expression'    
    right: 'Expression' 




@dataclass
class Type(Node):
    name: str
    subtypes: Iterable['Type'] = field(default_factory=list)

 
    def __repr__(self) -> str:
        return self.__str__()
    def __str__(self) -> str:
        if not self.subtypes:
            return green(self.name) 
        return f"{green(self.name)}[{', '.join(map(str, self.subtypes))}]"

    # Needed so a tuple of types can key FunctionDef.instanciations. Matches __eq__: range is ignored.
    def __hash__(self) -> int:
        return hash((self.name, tuple(self.subtypes)))



FunctionName: TypeAlias = str
# Identifies one concrete instantiation of a function: its name plus the
# concrete type arguments it was instantiated with (empty for non-generic
# functions). Each distinct key gets its own compiled body, e.g.
#   ("swap", (Int, Bool)) and ("swap", (Int, Int)) are separate instantiations.
AbsoluteFunctionKey: TypeAlias = tuple[FunctionName, tuple[Type, ...]]


@dataclass
class CompilerData:
    memSlotUpto = 0
    irInstructions: list|None = None
@dataclass
class FunctionDef(Node):
    params: list[Variable]
    ReturnType: Type
    body: 'Block'
    parent_positioning: 'ScopeInfo|None' = None
    compilerData: CompilerData = field(default_factory=lambda:CompilerData())
    genericParams: list[str] = field(default_factory=list)
    isConstructor: bool = False
    LocalVariableIdUpTo: int = 1
    


@dataclass
class Block(Node):
    statements: list['Statement']
    parent_positioning: 'ScopeInfo|None' = None


@dataclass
class ReturnStmt(Node):
    value: 'Expression'




Statement: TypeAlias = Variable|Block|ReturnStmt|FunctionCall|BuiltInFunction|Assignment|IfStatement|ClassReturn


Expression = Number|String|Operation|FunctionCall|FieldAccess|Ident|Pointer|Deref|New|Variable|FunctionDef|ClassDef


Scope: TypeAlias = FunctionDef|Block|Program|ClassDef


@dataclass
class ScopeInfo:
    scope: Scope
    stmtIndex: int|None=None



