from secrets import token_hex
from uuid import uuid4

from catalog.compare import IncompatibleTakes, compare_takes
from catalog.materials import extract_frames
from catalog.takes import TakeCatalog
from input_fields import InputError, fields, identifier, two_identifiers
from rounds.aliases import assign_aliases
from rounds.comparisons import Comparison, ComparisonStore
from rounds.groups import DeskAssignment, IssuedRound, RoundStore
from rounds.packages import AnonymousItem, PackageRegistry, make_bundle
from rounds.source_map import FrozenSource, SourceMap


class RoundConflict(Exception):
    pass


def _mode_from_payload(payload):
    if 'mode' not in payload:
        return None
    mode = payload['mode']
    if not isinstance(mode, str) or mode != 'comparison':
        raise InputError('mode must be "comparison" when provided')
    return mode


def issue_round(connection, payload):
    base_fields = ('round_id', 'revision_ids', 'tolerance_ms', 'desk_ids')
    if 'mode' in payload:
        fields(payload, *base_fields, 'mode')
    else:
        fields(payload, *base_fields)
    mode = _mode_from_payload(payload)
    round_id = identifier(payload['round_id'])
    revision_ids = two_identifiers(payload['revision_ids'])
    desk_ids = two_identifiers(payload['desk_ids'])
    catalog = TakeCatalog(connection)
    rounds = RoundStore(connection)
    packages = PackageRegistry(connection)
    sources = SourceMap(connection)
    comparisons = ComparisonStore(connection)

    with connection:
        connection.execute('BEGIN IMMEDIATE')
        revisions = tuple(catalog.get_revision(revision_id) for revision_id in revision_ids)
        if any(revision is None for revision in revisions):
            raise IncompatibleTakes('both selected revisions must exist')
        compare_takes(*revisions, payload['tolerance_ms'])
        if rounds.get_round(round_id) is not None:
            raise RoundConflict('round identifier is already issued')

        assignments = tuple(DeskAssignment(desk, seat) for seat, desk in enumerate(desk_ids, 1))
        rounds.insert(IssuedRound(round_id, assignments))
        comparison_id = None
        comparison = None
        if mode == 'comparison':
            comparison_id = 'cmp-' + uuid4().hex
            comparison = Comparison(round_id, comparison_id, token_hex(32))
            comparisons.insert(comparison)
        items, provenance = [], []
        for item_id, revision in assign_aliases(revisions):
            items.append(AnonymousItem(
                item_id, revision.sample_rate, revision.channels,
                extract_frames(revision.material, revision.segment),
            ))
            provenance.append(FrozenSource(
                round_id, item_id, revision.take_id, revision.revision_id, revision.script_id,
                revision.material.source_ref, revision.sample_rate, revision.channels,
                revision.segment.start, revision.segment.end,
            ))
        sources.insert_round_sources(provenance)
        bundles = []
        for desk in assignments:
            details = None
            if comparison is not None:
                details = {
                    'comparison_id': comparison.comparison_id,
                    'seat': desk.seat,
                    'secret': comparison.secret,
                }
            bundle = make_bundle('pkg-' + uuid4().hex, round_id, desk.desk_id, items, details)
            packages.insert(bundle)
            bundles.append(bundle.to_payload())
    result = {'round_id': round_id, 'bundles': bundles}
    if comparison_id is not None:
        result['comparison_id'] = comparison_id
    return result
