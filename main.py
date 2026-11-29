from dataclasses import dataclass

from ast_ import ClassDef, FunctionDef, Ident, Program, ScopeInfo, Variable
from compilerTools import resolveFunctionReferenceToDefinition
from generate_bytecode import makeFunctionByteCode, makeStatementByteCode
from instructions import Instruction
from linking import LinkedProgram, link
from lowering import CompilerContext, LoweredFunction, LoweredGlobals, lowerGlobals, lowerInstantiation
from parent_referencing import setUpParentPositioningWithinFunction
from parser import parse_file
from typeChecker import typeCheckFunction, typeCheckVariable
from utils.general_purpous import printList
from vm import Vm


@dataclass
class CompiledProgram:
    """Everything each compiler phase produced, so callers (and tests) can look at any stage."""
    program: Program
    ctx: CompilerContext
    functions: list[LoweredFunction]
    globals_: LoweredGlobals
    linked: LinkedProgram


def stepOneFunctionCompilation(function: FunctionDef, program: Program):
    """Type-check a function and generate its IR (once per function, shared by every instantiation)."""
    #for functions defined in the global scope, which for now are all functions
    function.parent_positioning = ScopeInfo(program)
    setUpParentPositioningWithinFunction(function)
    typeCheckFunction(function)
    if function.compilerData.irInstructions is None:
        function.compilerData.irInstructions = makeFunctionByteCode(function, ScopeInfo(program), isFromConstructor=function.isConstructor)


def compileProgram(program: Program) -> CompiledProgram:
    programScope = ScopeInfo(program)
    ctx = CompilerContext()

    # Classes: no layout pass. Field offsets and sizes depend on type arguments, so they're
    # worked out per concrete class type when lowering needs them (fieldOffset, getTypeSize).
    for symbol in program.symbols:
        if isinstance(symbol.defaultValue, ClassDef):
            symbol.defaultValue.parent_positioning = programScope

    # Globals: type-check and generate IR for each global variable's initializer
    globalVariables: list[Variable] = [symbol for symbol in program.symbols
                                       if not isinstance(symbol.defaultValue, (FunctionDef, ClassDef))]
    globalsIR: list[Instruction] = []
    for var_ in globalVariables:
        typeCheckVariable(var_, programScope)
        globalsIR.extend(makeStatementByteCode(var_, programScope))

    # Functions: type-check and generate IR, once per function
    for symbol in program.symbols:
        if isinstance(symbol.defaultValue, FunctionDef):
            stepOneFunctionCompilation(symbol.defaultValue, program)

    # Lowering. Globals first: their initializers may call functions, which queues those instantiations.
    globals_ = lowerGlobals(globalVariables, globalsIR, programScope, ctx)
    mainId = ctx.functionIdFor(("main", ()))
    functions: list[LoweredFunction] = []
    while ctx.pending:   # lowering a function can queue its callees, so keep going until nothing is pending
        key = ctx.pending.pop(0)
        functionName, _ = key
        function, _ = resolveFunctionReferenceToDefinition(Ident(functionName), programScope)
        if function.compilerData.irInstructions is None:
            stepOneFunctionCompilation(function, program)   # e.g. a class constructor, built on first call
        functions.append(lowerInstantiation(function, key, ctx))

    return CompiledProgram(program, ctx, functions, globals_, link(functions, globals_, mainId))


def printLowered(compiled: CompiledProgram) -> None:
    """The compiled program, one block per concrete function."""
    for fn in compiled.functions:
        name, instanciation = fn.key
        generics = f"![{', '.join(map(str, instanciation))}]" if instanciation else ""
        printList(fn.instructions, f"── {name}{generics}  id={fn.functionId}  stack={fn.stackSize}")
    printList(compiled.globals_.instructions, f"── globals  size={compiled.globals_.size}")


if __name__ == "__main__":
    compiled = compileProgram(parse_file("main.code"))
    printLowered(compiled)
    Vm.fromProgram(compiled.linked).execute()
