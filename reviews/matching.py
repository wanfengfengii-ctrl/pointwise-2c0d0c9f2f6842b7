from reviews.imports import HearingImportStore


class ReviewEvidenceConflict(Exception):
    pass


def require_matching_hearing(connection, round_id, item_id, receipt_id):
    hearing = HearingImportStore(connection).get(receipt_id)
    if hearing is None:
        raise ReviewEvidenceConflict('receipt has not been imported')
    if (hearing.round_id, hearing.item_id) != (round_id, item_id):
        raise ReviewEvidenceConflict('receipt is for a different round or item')
    return hearing
