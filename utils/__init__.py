from dataclasses import asdict, is_dataclass
from typing import Any


def dataclass_to_dict(data: Any) -> dict:
    if not is_dataclass(data) or isinstance(data, type):
        raise TypeError("Expected a dataclass instance")

    return asdict(data)