"""Results remembered on the object that computed them."""

from __future__ import annotations

import functools


def memo(method=None, *, version=None):
    """Remembers a method's results on its instance, so they go when the instance does.

    functools.cache on a method keeps every instance, and all it returned, for as long
    as Python runs, which on iOS is as long as the game.
    """
    if method is None:
        return functools.partial(memo, version=version)
    name = "_memo_" + method.__name__

    @functools.wraps(method)
    def remembered(self, *args):
        stamp = version(self) if version else None
        cached = self.__dict__.get(name)
        if cached is None or cached[0] != stamp:
            cached = stamp, {}
            self.__dict__[name] = cached
        results = cached[1]
        if args not in results:
            results[args] = method(self, *args)
        return results[args]

    return remembered
