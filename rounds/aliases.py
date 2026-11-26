_ALIASES = ('X', 'Y')


def assign_aliases(revisions):
    first, second = revisions
    return ((_ALIASES[0], first), (_ALIASES[1], second))


def alias_rank(item_id):
    return _ALIASES.index(item_id)
