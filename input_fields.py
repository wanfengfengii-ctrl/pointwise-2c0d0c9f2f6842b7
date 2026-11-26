class InputError(ValueError):
    pass


def fields(value, *names):
    if not isinstance(value, dict) or value.keys() != set(names):
        raise InputError('expected fields: ' + ', '.join(names))
    return value


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise InputError('expected nonempty text')
    if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise InputError('text must contain Unicode scalar values')
    return value


def identifier(value):
    value = text(value)
    if value != value.strip() or any(ord(character) < 32 for character in value):
        raise InputError('invalid identifier')
    return value


def two_identifiers(values):
    if not isinstance(values, list) or len(values) != 2:
        raise InputError('expected two identifiers')
    first, second = map(identifier, values)
    if first == second:
        raise InputError('identifiers must differ')
    return first, second
