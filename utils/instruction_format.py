"""Pretty, colored one-line formatting for bytecode instructions.

Every instruction renders as aligned columns so a long listing is easy to scan:

    OPNAME                              args                       source range          created at
"""

import dataclasses
import os
import re

from utils import dataclass_to_dict

_ANSI = re.compile(r"\033\[[0-9;]*m")
RESET = "\033[0m"

# Column widths (visible characters, ANSI codes excluded).
OP_WIDTH = 35
ARGS_WIDTH = 34
RANGE_WIDTH = 24


def style(text: object, *codes: str) -> str:
    return f"\033[{';'.join(codes)}m{text}{RESET}"


# Category colors. Same color = same kind of operation.
PUSH = ("1", "32")          # bold green: puts a value on the stack
ARITH = ("1", "33")         # bold yellow: arithmetic / logic
LOAD = ("1", "36")          # bold cyan: reads memory / addresses
STORE = ("1", "31")         # bold red: writes memory
POINTER = ("1", "96")       # bold bright cyan: pointer math
HEAP = ("1", "93")          # bold bright yellow: heap allocation
CONTROL = ("1", "35")       # bold magenta: calls, returns, jumps
BUILTIN = ("1", "94")       # bold bright blue: built-in functions
META = ("2", "3")           # dim italic: not actually executed

KEY = ("2",)                # dim
VALUE = ("97",)             # bright white
SLOT = ("36",)              # cyan
TYPE = ("32",)              # green
UNRESOLVED = ("3", "33")    # italic yellow: still waiting on generic resolution


def visible_len(text: str) -> int:
    return len(_ANSI.sub("", text))


def pad(text: str, width: int) -> str:
    return text + " " * max(0, width - visible_len(text))


def fmt_type(type_) -> str:
    if type_ is None:
        return style("?", *TYPE)
    if not type_.subtypes:
        return style(type_.name, *TYPE)
    return style(type_.name, *TYPE) + "[" + ", ".join(fmt_type(t) for t in type_.subtypes) + "]"


# Each memory location kind gets its own color so locals/globals/heap stand apart.
MEM_KIND_STYLE = {
    "global_": ("1", "35"),                 # bold magenta
    "local_": ("1", "36"),                  # bold cyan
    "AbsoluteStackPosition": ("1", "34"),   # bold blue
    "heap": ("1", "33"),                    # bold yellow
    "NA": ("2",),                           # dim
}
MEM_KIND_LABEL = {
    "global_": "global",
    "local_": "local",
    "AbsoluteStackPosition": "abs-stack",
    "heap": "heap",
    "NA": "n/a",
}


def fmt_memslot(slot) -> str:
    """e.g. `local @0 size=1` or `global @2..4 size=3`: kind, cells covered, size."""
    kind = slot.memLocationKind.name
    label = style(MEM_KIND_LABEL.get(kind, kind), *MEM_KIND_STYLE.get(kind, SLOT))
    start, size = slot.memOffset, slot.size
    cells = f"@{start}" if size == 1 else f"@{start}..{start + size - 1}"
    return label + " " + style(cells, *VALUE) + style(f" size={size}", *KEY)


def fmt_value(value) -> str:
    """Formats operand values, including the not-yet-resolved placeholder kinds."""
    # Local imports avoid circular imports with instructions.py.
    from runtime_data_types import MemSlot
    from sizeOf import SizeOf

    if isinstance(value, MemSlot):
        return fmt_memslot(value)
    if isinstance(value, SizeOf):
        return style("sizeof(", *UNRESOLVED) + fmt_type(value.type_) + style(")", *UNRESOLVED)
    cls_name = type(value).__name__
    if cls_name == "MemSlotOf":
        kind = value.memLocationKind.name
        label = MEM_KIND_LABEL.get(kind, kind)
        return style(f"{label}#{value.variableId}", *UNRESOLVED)
    if cls_name == "OffsetOfField":
        return style("offsetof(", *UNRESOLVED) + fmt_type(value.clsType) + style(f".{value.field})", *UNRESOLVED)
    # Fallback: style() calls repr(value). If value's own __repr__ delegates back to
    # fmt_value (as many instruction-operand classes do), that would recurse forever,
    # so on re-entry for the same object render its fields directly instead.
    if id(value) in _formatting:
        if dataclasses.is_dataclass(value):
            fields = ", ".join(f"{f.name}={getattr(value, f.name)!r}"
                               for f in dataclasses.fields(value) if f.repr)
            return style(f"{cls_name}({fields})", *VALUE)
        return style(f"<{cls_name}>", *VALUE)
    _formatting.add(id(value))
    try:
        return style(value, *VALUE)
    finally:
        _formatting.discard(id(value))


_formatting: set[int] = set()


def arg(key: str, value) -> str:
    return style(f"{key}=", *KEY) + fmt_value(value)


def fmt_range(range_) -> str:
    if range_ is None:
        return style("<no range>", *KEY)
    s, e = range_.start, range_.end
    return style(f"{s.filename}:{s.line}:{s.character}-{e.line}.{e.character}", "34")


def fmt_created_at(created_at: str | None) -> str:
    if not created_at:
        return ""
    return style("← " + os.path.basename(created_at), "90")


def fmt_instruction(instr, category: tuple[str, ...], args: str = "", range_=None) -> str:
    op = style(type(instr).__name__, *category)
    line = pad(op, OP_WIDTH) + pad(args, ARGS_WIDTH)
    range_ = range_ or getattr(instr, "range", None)
    created_at = getattr(instr, "created_at", None)
    if range_ is not None or created_at is not None:
        line += " " + pad(fmt_range(range_), RANGE_WIDTH) + " " + fmt_created_at(created_at)
    return line.rstrip()
