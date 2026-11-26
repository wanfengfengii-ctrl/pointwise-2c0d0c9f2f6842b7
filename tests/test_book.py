from tests.support import ClassroomCase, mono_takes, scenario


class TestBook(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.school.prepare()
        self.round_id = 'river-class'

    def add_review(self, role, item, review_id):
        receipt = self.school.hear(role, self.round_id, 'request-' + review_id, item)
        self.school.import_receipt(receipt).require(200)
        return self.school.review(self.round_id, review_id, item, receipt['receipt_id']).require(201)

    def test_actual_reviews_required(self):
        second_receipt = self.school.hear('beta', self.round_id, 'beta-y', 'Y')
        self.school.import_receipt(second_receipt).require(200)
        self.add_review('alpha', 'X', 'alpha-note')
        self.add_review('beta', 'X', 'extra-note')
        ids = ['beta-note', 'alpha-note']
        attempt = self.school.book(self.round_id, 'lesson-book', ids)
        self.assertEqual(attempt.status, 409)
        self.assertEqual(self.school.request('office', '/books/lesson-book').status, 404)
        self.assertEqual(self.school.rows('office', 'SELECT COUNT(*) FROM books'), [(0,)])
        self.school.review(self.round_id, 'beta-note', 'Y', second_receipt['receipt_id']).require(201)
        book = self.school.book(self.round_id, 'lesson-book', ids).require(201)
        actual = [row['review']['review_id'] for row in book['rows']]
        self.assertEqual(actual, ['alpha-note', 'beta-note'])
        self.assertEqual([row['seat'] for row in book['rows']], [1, 2])
        self.assertEqual(book['rows'][1]['receipt'], second_receipt)
        scenario('v7', {'expected_reviews': ids, 'extra': 'extra-note'}, 409, attempt.status,
                 ['alpha-note', 'beta-note'], actual,
                 ['archive/readiness.py', 'archive/ordering.py', 'archive/reports.py'],
                 'Only the requested review IDs count, and desk-z was assigned seat 1')

    def test_business_order(self):
        arrivals = [('beta', 'Y', 'z-2-y'), ('beta', 'X', 'z-2-x'), ('alpha', 'Y', 'z-1-y'),
                    ('alpha', 'X', 'z-1-x'), ('alpha', 'X', 'a-1-x')]
        for role, item, review_id in arrivals:
            self.add_review(role, item, review_id)
        book = self.school.book(self.round_id, 'order-book', [row[2] for row in arrivals]).require(201)
        actual = [(row['seat'], row['item_id'], row['review']['review_id']) for row in book['rows']]
        self.assertEqual(actual, [(1, 'X', 'a-1-x'), (1, 'X', 'z-1-x'), (1, 'Y', 'z-1-y'),
                                  (2, 'X', 'z-2-x'), (2, 'Y', 'z-2-y')])
        self.assertEqual([row['receipt']['desk_id'] for row in book['rows']],
                         ['desk-z', 'desk-z', 'desk-z', 'desk-a', 'desk-a'])

    def test_fixed_source(self):
        self.school.stop('office')
        first = self.school.hear('alpha', self.round_id, 'first-room-x', 'X')
        second = self.school.hear('beta', self.round_id, 'second-room-y', 'Y')
        self.school.start('office')
        expected_reviews = []
        for receipt, review_id, comment in ((second, 'y-note', '句尾有层次'), (first, 'x-note', '换气清楚')):
            self.school.import_receipt(receipt).require(200)
            entry = self.school.review(self.round_id, review_id, receipt['item_id'],
                                       receipt['receipt_id'], comment).require(201)
            expected_reviews.append(entry)
        signed = self.school.book(self.round_id, 'history-book', ['y-note', 'x-note']).require(201)
        self.assertEqual([row['review'] for row in signed['rows']], list(reversed(expected_reviews)))
        self.assertEqual([row['receipt'] for row in signed['rows']], [first, second])
        self.assertEqual([row['source']['revision_id'] for row in signed['rows']], ['lin-1', 'qiu-1'])
        self.assertEqual(signed['rows'][0]['source']['segment'], {'start': 40, 'end': 360})
        self.assertEqual(signed['rows'][0]['source']['source_ref'], 'studio-lin-original')

        newer = mono_takes()[0]
        newer.update(revision_id='lin-2', source_ref='studio-lin-reread', frames=[[77]] * 400)
        self.school.register([newer])
        issued = self.school.issue(round_id='next-class', revision_ids=['lin-2', 'qiu-1']).require(201)
        self.assertEqual(issued['bundles'][0]['items'][0]['frames'], [[77]] * 320)
        self.school.stop('alpha')
        self.school.stop('beta')
        self.school.restart('office')
        self.school.restart('office')
        response = self.school.request('office', '/books/history-book')
        recovered = response.require(200)
        self.assertEqual(recovered, signed)
        self.assertEqual(self.school.book(self.round_id, 'history-book', ['x-note', 'y-note']).require(201),
                         signed)
        self.assertEqual(self.school.rows('office', 'SELECT revision_id FROM take_revisions ORDER BY revision_id'),
                         [('lin-1',), ('lin-2',), ('qiu-1',)])
        self.assertEqual(self.school.request('office', '/books/never-signed').status, 404)
        scenario('v8', {'book_id': 'history-book', 'appended_revision': 'lin-2'}, 200,
                 response.status, ['lin-1', 'qiu-1'],
                 [row['source']['revision_id'] for row in recovered['rows']],
                 ['rounds/source_map.py', 'archive/reports.py', 'archive/history.py'],
                 'The original round selected lin-1 and qiu-1. A new issue uses lin-2.')

    def test_wrong_round_checklist_and_book_reuse(self):
        self.add_review('alpha', 'X', 'round-one-note')
        other = self.school.issue(round_id='other-class').require(201)['round_id']
        refused = self.school.book(other, 'same-number', ['round-one-note'])
        self.assertEqual(refused.status, 409)
        self.assertEqual(self.school.request('office', '/books/same-number').status, 404)
        original = self.school.book(self.round_id, 'same-number', ['round-one-note']).require(201)
        self.assertEqual(self.school.book(other, 'same-number', ['round-one-note']).status, 409)
        self.assertEqual(self.school.book(self.round_id, 'same-number', ['missing']).status, 409)
        self.assertEqual(self.school.request('office', '/books/same-number').require(200), original)
