from copy import deepcopy
from typing import Iterable
from current_line import current_line
from runtime_data_types import MemLocationKind, MemSlot
from sizeOf import SizeOf
from dataclasses import fields
from parent_referencing import setUpParentPositioningWithinFunction
from ast_ import ClassDef, FunctionDef, Ident, Program, ScopeInfo, Type
from compilerTools import getTypeSize, getVariable, makeTypeMap, resolveFunctionReferenceToDefinition, substituteGenericTypes
from generate_bytecode import makeFunctionByteCode, makeStatementByteCode
from instructions import CallFunctionWithParamStackSize, Instruction, MemSlotOf, NonExecutableVariableInformation, PlaceHolderInstruction, PushFunctionDefReference, PushNumber, OffsetOfField
from more_compiler_tools import assignFieldOffsets
from parser import parse_file
import runtime_data
from source_range import Position, Range
from typeChecker import typeCheckFunction, typeCheckVariable
from utils.general_purpous import printList
from vm import Vm


program: Program = parse_file("main.code")


for symbol in program.symbols:
    if not isinstance(symbol.defaultValue, ClassDef):
        continue
    symbol.defaultValue.parent_positioning = ScopeInfo(program)
    assignFieldOffsets(symbol.defaultValue)


global_instructions: list[Instruction] = []
globalVariableMemslotsById: dict[int, MemSlot] = {}
for symbol in program.symbols:
    if isinstance(symbol.defaultValue, FunctionDef):
        continue
    if isinstance(symbol.defaultValue, ClassDef):
        continue
    typeCheckVariable(symbol, ScopeInfo(program))
    global_instructions.extend(makeStatementByteCode(symbol, ScopeInfo(program)))
    assert symbol.localId != None
    size = getTypeSize(symbol.type_, scopeInfo=ScopeInfo(program))
    globalVariableMemslotsById[symbol.localId] = MemSlot(runtime_data.globalMemBumpSlot, MemLocationKind.global_, size)
    runtime_data.globalMemBumpSlot += size



def stepOneFunctionCompilation(function: FunctionDef, program: Program):
    #for functions defined in the global scope, which for now are all functions
    function.parent_positioning = ScopeInfo(program)
    setUpParentPositioningWithinFunction(function)
    typeCheckFunction(function)
    assert isinstance(function, FunctionDef)
    if function.compilerData.irInstructions == None:
        function.compilerData.irInstructions = makeFunctionByteCode(function, ScopeInfo(program), isFromConstructor=function.isConstructor)


for symbol in program.symbols:
    if not isinstance(symbol.defaultValue, FunctionDef):
        continue
    function = symbol.defaultValue
    stepOneFunctionCompilation(function, program)
    


if ("main", ()) not in runtime_data.FunctionInstanciationsToTurnIntoInstructions:
    runtime_data.FunctionInstanciationsToTurnIntoInstructions[("main", ())] = runtime_data.functionIds
    runtime_data.functionIds+=1
else:
    print(f'("main", ()) already in runtime_data.FunctionInstanciationsToTurnIntoInstructions')




for (functionName, instanciation), functionId in runtime_data.FunctionInstanciationsToTurnIntoInstructions.items():
    function, _ = resolveFunctionReferenceToDefinition(Ident(functionName), ScopeInfo(program))
    if not function.compilerData.irInstructions:
        stepOneFunctionCompilation(function, program)
    assert len(instanciation) == len(function.genericParams) 
    function.type_map = makeTypeMap(instanciation, function.genericParams) #this is so that when we call getTypeSize (and of course we pass in the scope, whether thats generaly the function itself or a child scope of the function that may do a lookup at the function scope as its looking upwards) when its looking on the function scope it will see the typeMapping and be able to turn something like GenericType into int or class[Person] and make lower level instructions that have the exact size of an int or class[Person]
    memUpto = 0
    localVariableMemslotsById: dict[int, MemSlot] = {}
    runtime_data.FunctionInstructionStartLocations[functionId] = len(runtime_data.functionInstructions)
    assert function.compilerData.irInstructions != None, f"{stepOneFunctionCompilation.__name__} should be setting function.compilerData.irInstructions"

    for instruction in function.compilerData.irInstructions:
        instructionCopy: Instruction = deepcopy(instruction)
        if isinstance(instructionCopy, NonExecutableVariableInformation):
            size = getTypeSize(instructionCopy.variable.type_, scopeInfo=ScopeInfo(function))
            localVariableMemslotsById[instructionCopy.variable.localId] = MemSlot(memUpto, MemLocationKind.local_, size)
            memUpto += size
            instructionCopy = PlaceHolderInstruction()
        for f in fields(instructionCopy):
            if isinstance(getattr(instructionCopy, f.name), MemSlotOf):
                memSlotOf: MemSlotOf = getattr(instructionCopy, f.name)
                if memSlotOf.memLocationKind == MemLocationKind.local_:
                    setattr(instructionCopy, f.name, localVariableMemslotsById[memSlotOf.variableId])
                else:
                    assert memSlotOf.memLocationKind == MemLocationKind.global_
                    setattr(instructionCopy, f.name, globalVariableMemslotsById[memSlotOf.variableId])
            if isinstance(getattr(instructionCopy, f.name), SizeOf):
                so: SizeOf = getattr(instructionCopy, f.name)
                assert isinstance(so, SizeOf) #i need this line because if i dont have it then i dont get the field auto complete that hangs off it, (dont know why)
                print(f"{instructionCopy = }")
                setattr(instructionCopy, f.name, getTypeSize(so.type_, so.scopeInfo))
            if isinstance(getattr(instructionCopy, f.name), OffsetOfField):
                so: OffsetOfField = getattr(instructionCopy, f.name)
                field = so.cls.getField(so.field)
                setattr(instructionCopy, f.name, field.compileTimeInfo_memSlot.memOffset)
        if isinstance(instructionCopy, PushFunctionDefReference):
            mapped_over_generic_instanciation = tuple(map(lambda type_:  substituteGenericTypes(type_, function.type_map), instructionCopy.genericInstanciation))
            key = (instructionCopy.functionName, mapped_over_generic_instanciation)
            if key not in runtime_data.FunctionInstanciationsToTurnIntoInstructions:
                runtime_data.FunctionInstanciationsToTurnIntoInstructions[key] = runtime_data.functionIds
                runtime_data.functionIds +=1
                # as discover that we are calling functions, and more importantly that we are calling with specific instanciations, we now know not only that we should indeed compile down the instructions in that function but also we know to compile down the instructions to accomadate the specific general args that are being passed
            functionIdOfFunctionInstanciationWereCalling = runtime_data.FunctionInstanciationsToTurnIntoInstructions[key]
            instructionCopy = PushNumber(functionIdOfFunctionInstanciationWereCalling, range=instructionCopy.range, created_at=instructionCopy.created_at)
        
        runtime_data.functionInstructions.append(instructionCopy)
    runtime_data.FunctionStackBumpSize[functionId] = memUpto
    




for instructionIndex, instruction in enumerate(runtime_data.functionInstructions):
    if isinstance(instruction, PushFunctionDefReference):
        functionId = runtime_data.FunctionInstanciationsToTurnIntoInstructions[(instruction.functionName, instruction.genericInstanciation)]
        assert functionId != None, "hopefully by this point we have all those extablished with an actuall id, 🤷‍♂️"
        runtime_data.functionInstructions[instructionIndex] = PushNumber(functionId, range=instruction.range, created_at=instruction.created_at)




        
print(f"{runtime_data.FunctionInstanciationsToTurnIntoInstructions = }\n")
print(f"{runtime_data.FunctionInstructionStartLocations = }\n")
printList(runtime_data.functionInstructions, "runtime_data.functionInstructions", lines=True)




main_function, _ = resolveFunctionReferenceToDefinition(Ident("main"), ScopeInfo(program))

all_instructions = runtime_data.functionInstructions+global_instructions



start_ = Range(start=Position("start_.code", 0, 0), end=Position("start_.code", 0, 0))
vm = Vm(all_instructions)
main_function_id = runtime_data.FunctionInstanciationsToTurnIntoInstructions[("main", ())]
vm.instructions.append(PushNumber(main_function_id, range=start_, created_at=current_line()))
vm.instructions.append(CallFunctionWithParamStackSize(0, range=start_, created_at=current_line()))
vm.stack.extend([None] * runtime_data.globalMemBumpSlot)
vm.instructionPtr = len(runtime_data.functionInstructions)
vm.execute()
