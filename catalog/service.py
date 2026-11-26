from catalog.materials import validate_material
from catalog.segments import validate_segment
from catalog.takes import TakeCatalog, TakeRevision
from input_fields import fields, identifier


class InvalidTake(ValueError):
    pass


def register_take(connection, payload):
    try:
        fields(payload, 'take_id', 'revision_id', 'script_id', 'source_ref',
               'sample_rate', 'channels', 'segment', 'frames')
        take_id = identifier(payload['take_id'])
        revision_id = identifier(payload['revision_id'])
        script_id = identifier(payload['script_id'])
        source_ref = identifier(payload['source_ref'])
        rate, channels = payload['sample_rate'], payload['channels']
        if type(rate) is not int or rate <= 0:
            raise ValueError('sample_rate must be a positive integer')
        material = validate_material(source_ref, payload['frames'], channels)
        bounds = fields(payload['segment'], 'start', 'end')
        segment = validate_segment(bounds['start'], bounds['end'], material.frame_count)
        revision = TakeRevision(take_id, revision_id, script_id, rate, channels, segment, material)
        with connection:
            connection.execute('BEGIN IMMEDIATE')
            return TakeCatalog(connection).insert(revision)
    except ValueError as exc:
        raise InvalidTake(str(exc)) from exc
