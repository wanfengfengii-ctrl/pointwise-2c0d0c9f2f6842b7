from dataclasses import dataclass

from catalog.segments import SampleSegment, validate_segment


@dataclass(frozen=True)
class SourceMaterial:
    source_ref: str
    frames: tuple[tuple[int, ...], ...]

    @property
    def frame_count(self):
        return len(self.frames)


def validate_frames(frames, channels):
    if type(channels) is not int or channels <= 0:
        raise ValueError('channels must be a positive integer')
    if not isinstance(frames, list) or not frames:
        raise ValueError('original must contain sample frames')
    normalized = []
    for frame in frames:
        if not isinstance(frame, list) or len(frame) != channels:
            raise ValueError('each frame must contain one sample per channel')
        if any(type(sample) is not int for sample in frame):
            raise ValueError('every sample must be an integer')
        normalized.append(tuple(frame))
    return tuple(normalized)


def validate_material(source_ref, frames, channels):
    return SourceMaterial(source_ref, validate_frames(frames, channels))


def extract_frames(material: SourceMaterial, segment: SampleSegment):
    validate_segment(segment.start, segment.end, material.frame_count)
    return material.frames[segment.start:segment.end]
