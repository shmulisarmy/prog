"""Tests for lowering and linking, one instantiation at a time (no VM run needed)."""

import unittest

from ast_ import Type
from instructions import CallFunctionWithParamStackSize, PushNumber
from linking import assertLowered
from lowering import LoweredFunction
from main import compileProgram
from parser import parse

INT = Type("int")

GENERIC_WRAPPER = """
void void

addGeneric![Type] function[Type, Type, Type] = function(a Type, b Type) Type {
    return a + b
}

addGenericWrapper![WrapperType] function[WrapperType, WrapperType, WrapperType] = function(a WrapperType, b WrapperType) WrapperType {
    heyYo WrapperType = addGeneric![WrapperType](a, a)
    return a + b
}

main function[void] = function() void {
    yep int = addGenericWrapper![int](1, 2)
    return void
}
"""


def lowered(source: str, key) -> tuple[LoweredFunction, object]:
    compiled = compileProgram(parse(source))
    for fn in compiled.functions:
        if fn.key == key:
            return fn, compiled
    raise AssertionError(f"{key} was never lowered; lowered: {[fn.key for fn in compiled.functions]}")


class LoweringTest(unittest.TestCase):
    def test_generic_calling_generic_is_sized_in_callers_terms(self):
        # bug 2: the call's param size has to be resolved through the caller's generic args
        wrapper, _ = lowered(GENERIC_WRAPPER, ("addGenericWrapper", (INT,)))
        call = next(i for i in wrapper.instructions if isinstance(i, CallFunctionWithParamStackSize))
        self.assertEqual(call.paramStackSize, 2)   # addGeneric![int] takes two ints

    def test_generic_calling_generic_queues_concrete_instantiation(self):
        # bug 3: the callee must be keyed with concrete types, never the caller's generic name
        _, compiled = lowered(GENERIC_WRAPPER, ("addGenericWrapper", (INT,)))
        keys = set(compiled.ctx.functionIds)
        self.assertIn(("addGeneric", (INT,)), keys)
        self.assertNotIn(("addGeneric", (Type("WrapperType"),)), keys)

    def test_call_target_is_the_callees_function_id(self):
        wrapper, compiled = lowered(GENERIC_WRAPPER, ("addGenericWrapper", (INT,)))
        calleeId = compiled.ctx.functionIds[("addGeneric", (INT,))]
        pushes = [i.value for i in wrapper.instructions if isinstance(i, PushNumber)]
        self.assertIn(calleeId, pushes)

    def test_frame_size_counts_params_and_locals(self):
        wrapper, _ = lowered(GENERIC_WRAPPER, ("addGenericWrapper", (INT,)))
        self.assertEqual(wrapper.stackSize, 3)     # a, b, heyYo

    def test_shared_instantiation_is_lowered_once(self):
        source = GENERIC_WRAPPER.replace("yep int = addGenericWrapper![int](1, 2)",
                                         "yep int = addGenericWrapper![int](1, 2)\n    x int = addGeneric![int](3, 4)")
        _, compiled = lowered(source, ("main", ()))
        keys = [fn.key for fn in compiled.functions]
        self.assertEqual(keys.count(("addGeneric", (INT,))), 1)

    def test_lowering_leaves_shared_ir_untouched(self):
        # concretize must copy, not edit: the IR is shared by every instantiation
        _, compiled = lowered(GENERIC_WRAPPER, ("addGenericWrapper", (INT,)))
        wrapperDef = next(s.defaultValue for s in compiled.program.symbols if s.name == "addGenericWrapper")
        irTypes = {t.name for i in wrapperDef.compilerData.irInstructions for t in _types(i)}
        self.assertIn("WrapperType", irTypes)

    def test_linked_program_has_no_placeholders(self):
        _, compiled = lowered(GENERIC_WRAPPER, ("main", ()))
        assertLowered(compiled.linked.instructions)   # also run by link(); explicit here as the contract


def _types(instruction):
    from lowering import typesIn
    return typesIn(instruction)


if __name__ == "__main__":
    unittest.main()
