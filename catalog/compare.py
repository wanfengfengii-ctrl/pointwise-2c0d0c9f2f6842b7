from decimal import Decimal
from fractions import Fraction

from catalog.segments import duration_ms
from catalog.takes import TakeRevision


class IncompatibleTakes(ValueError):
    pass


def compare_takes(first: TakeRevision, second: TakeRevision, tolerance_ms):
    if type(tolerance_ms) is int:
        tolerance = Fraction(tolerance_ms)
    elif isinstance(tolerance_ms, Decimal) and tolerance_ms.is_finite():
        tolerance = Fraction(tolerance_ms)
    else:
        raise IncompatibleTakes('tolerance_ms must be a finite JSON number')
    if tolerance < 0:
        raise IncompatibleTakes('tolerance_ms must be nonnegative')
    if first.script_id != second.script_id:
        raise IncompatibleTakes('the recordings use different scripts')
    if first.channels != second.channels:
        raise IncompatibleTakes('the recordings use different channel counts')
    difference = abs(
        duration_ms(first.segment, first.sample_rate)
        - duration_ms(second.segment, second.sample_rate)
    )
    if difference > tolerance:
        raise IncompatibleTakes('effective duration difference exceeds tolerance')
    return difference
