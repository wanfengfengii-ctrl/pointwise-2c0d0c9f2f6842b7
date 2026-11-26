from tests.support import ClassroomCase, scenario


class TestReviews(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.school.prepare()
        self.receipt = self.school.hear('alpha', 'river-class', 'original-x', 'X')
        self.receipt_id = self.receipt['receipt_id']

    def test_wrong_item(self):
        self.school.import_receipt(self.receipt).require(200)
        wrong = self.school.review('river-class', 'comment-x', 'Y', self.receipt_id)
        self.assertEqual(wrong.status, 409)
        self.assertEqual(self.school.rows('office', 'SELECT COUNT(*) FROM reviews'), [(0,)])
        correct = self.school.review('river-class', 'comment-x', 'X', self.receipt_id)
        entry = correct.require(201)
        self.assertEqual(entry['item_id'], 'X')
        self.assertEqual(entry['receipt_id'], self.receipt_id)
        self.assertEqual(self.school.rows('office', 'SELECT review_id, item_id FROM reviews'),
                         [('comment-x', 'X')])
        scenario('v6', {'heard': 'X', 'first_review_item': 'Y'}, 409, wrong.status, 'X', entry['item_id'],
                 ['reviews/imports.py', 'reviews/matching.py', 'reviews/service.py'],
                 'Review item must equal item from the actual X delivery')

    def test_wrong_round_import(self):
        other = self.school.issue(round_id='other-class').require(201)
        self.assertEqual(self.school.import_receipt(self.receipt, round_id=other['round_id']).status, 409)
        wrong_package = {**self.receipt, 'bundle_id': other['bundles'][0]['bundle_id']}
        self.assertEqual(self.school.import_receipt(wrong_package).status, 409)
        self.assertEqual(self.school.rows('office', 'SELECT COUNT(*) FROM imported_hearings'), [(0,)])
        self.school.import_receipt(self.receipt).require(200)
        self.assertEqual(self.school.rows('office', 'SELECT round_id, receipt_id FROM imported_hearings'),
                         [('river-class', self.receipt_id)])

    def test_import_replay_and_conflict(self):
        first = self.school.import_receipt(self.receipt).require(200)
        self.assertEqual(first, {'receipt_id': self.receipt_id})
        self.assertEqual(self.school.import_receipt(self.receipt).require(200), first)
        for change in ({'item_id': 'Y'}, {'receipt_id': 'alternate-id'}, {'desk_id': 'desk-a'}):
            with self.subTest(change=change):
                altered = {**self.receipt, **change}
                self.assertEqual(self.school.import_receipt(altered).status, 409)
        self.assertEqual(self.school.rows('office', 'SELECT receipt_id, item_id FROM imported_hearings'),
                         [(self.receipt_id, 'X')])

    def test_wrong_round_review(self):
        self.school.issue(round_id='other-class').require(201)
        self.school.import_receipt(self.receipt).require(200)
        self.assertEqual(self.school.review('other-class', 'wrong-round', 'X', self.receipt_id).status, 409)
        self.assertEqual(self.school.rows('office', 'SELECT COUNT(*) FROM reviews'), [(0,)])
        self.school.review('river-class', 'right-round', 'X', self.receipt_id).require(201)

    def test_before_import(self):
        self.assertEqual(self.school.review('river-class', 'early-note', 'X', self.receipt_id).status, 409)
        self.assertEqual(self.school.review('river-class', 'unused-note', 'Y', self.receipt['bundle_id']).status, 409)
        self.assertEqual(self.school.rows('office', 'SELECT COUNT(*) FROM reviews'), [(0,)])
        found = self.school.request('alpha', '/listen-receipts/original-x').require(200)
        self.assertEqual(found, self.receipt)
        self.school.import_receipt(found).require(200)
        self.school.stop('alpha')
        self.school.stop('beta')
        self.school.review('river-class', 'early-note', 'X', self.receipt_id).require(201)
