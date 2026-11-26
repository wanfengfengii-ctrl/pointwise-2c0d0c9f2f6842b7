from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class SampleSegment:
    start: int
    end: int

    @property
    def frame_count(self):
        return self.end - self.start


def validate_segment(start, end, frame_count):
    if type(start) is not int or type(end) is not int:
        raise ValueError('segment boundaries must be integer frames')
    if not 0 <= start < end <= frame_count:
        raise ValueError('segment must be nonempty and within the original recording')
    return SampleSegment(start, end)


def duration_ms(segment, sample_rate):
    if type(sample_rate) is not int or sample_rate <= 0:
        raise ValueError('sample_rate must be a positive integer')
    return Fraction(1000 * segment.frame_count, sample_rate)
