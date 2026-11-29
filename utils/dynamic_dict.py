import random


class DynamicDict(dict):
    """A dictionary that supports adding entries during iteration."""

    def __iter__(self):
        queue = list(dict.keys(self))
        seen = set(queue)
        i = 0

        while i < len(queue):
            key = queue[i]
            i += 1

            if key in self:
                yield key

            # Pick up any newly added keys
            for new_key in dict.keys(self):
                if new_key not in seen:
                    seen.add(new_key)
                    queue.append(new_key)

    def items(self):
        for key in self:
            yield key, self[key]

    def values(self):
        for key in self:
            yield self[key]


