from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

from tests.support import ClassroomCase, mono_takes, sample, scenario


class TestListening(ClassroomCase):
    def test_wrong_desk(self):
        self.school.register()
        issued = self.school.issue().require(201)
        self.assertEqual(self.school.request('beta', '/bundles', issued['bundles'][0]).status, 409)
        self.school.listen('beta', 'river-class', 'beta-first', 'X', status=404)
        self.assertEqual(self.school.rows('beta', 'SELECT COUNT(*) FROM loaded_bundles'), [(0,)])
        genuine = issued['bundles'][1]
        self.school.request('beta', '/bundles', genuine).require(201)
        self.assertEqual(self.school.hear('beta', 'river-class', 'beta-first', 'X')['bundle_id'],
                         genuine['bundle_id'])

    def test_offline_play(self):
        issued = self.school.prepare()
        self.school.stop('office')
        for (role, alias, sample_range), bundle in zip(
            [('alpha', 'X', range(-160, 160)), ('beta', 'Y', range(420, 620))],
            issued['bundles'], strict=True,
        ):
            with self.subTest(role=role):
                delivery = self.school.listen(role, 'river-class', 'same-local-number', alias)
                self.assertEqual(delivery['item']['frames'], [[value] for value in sample_range])
                self.assertEqual(delivery['receipt']['bundle_id'], bundle['bundle_id'])
                self.assertEqual(delivery['receipt']['desk_id'], bundle['desk_id'])
                self.assertEqual(delivery['receipt']['item_id'], alias)
        a = self.school.request('alpha', '/listen-receipts/same-local-number').require(200)
        b = self.school.request('beta', '/listen-receipts/same-local-number').require(200)
        self.assertNotEqual(a['receipt_id'], b['receipt_id'])

    def test_separate_round_payloads(self):
        early = self.school.prepare()
        first, _ = mono_takes()
        changed = {**first, 'revision_id': 'lin-2', 'source_ref': 'lin-reread',
                   'frames': [[1200 + index] for index in range(400)]}
        self.school.register([changed])
        late = self.school.issue(round_id='second-class', revision_ids=['lin-2', 'qiu-1']).require(201)
        self.school.load(late)
        self.school.stop('office')
        for issued, start, request_id in ((early, -160, 'early-x'), (late, 1240, 'late-x')):
            with self.subTest(round=issued['round_id']):
                delivery = self.school.listen('alpha', issued['round_id'], request_id, 'X')
                self.assertEqual(delivery['item']['frames'], [[n] for n in range(start, start + 320)])
                self.assertEqual(delivery['receipt']['round_id'], issued['round_id'])
                self.assertEqual(delivery['receipt']['bundle_id'], issued['bundles'][0]['bundle_id'])

    def test_exact_clip(self):
        lesson = sample('stereo.json')
        self.school.register(lesson['takes'])
        issued = self.school.request('office', '/rounds', lesson['round']).require(201)
        self.school.load(issued)
        delivery = self.school.listen('alpha', 'door-class', 'stereo-x', 'X')
        expected = [[3, 30], [4, 40], [5, 50]]
        self.assertEqual(delivery['item']['frames'], expected)
        self.assertEqual(delivery['item']['channels'], 2)
        self.assertEqual(delivery['receipt']['item_id'], 'X')
        self.assertEqual(delivery['receipt']['bundle_id'], issued['bundles'][0]['bundle_id'])
        scenario('v4.exact_clip', {'segment': [1, 4], 'channels': 2}, expected,
                 delivery['item']['frames'], 'X', delivery['receipt']['item_id'],
                 ['catalog/materials.py', 'rounds/issue.py', 'listening/delivery.py'],
                 'Copy input frames 1, 2 and 3 in their original channel order')

    def test_receipt_after_restart(self):
        issued = self.school.prepare()
        path = '/rounds/river-class/listen'
        request = {'request_id': 'lost-x', 'item_id': 'X'}
        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.school.pause_reply('alpha', 'POST', path, drop=True) as gate:
                sent = executor.submit(self.school.request, 'alpha', path, request)
                self.assertTrue(gate.arrived.wait(5), 'listen did not reach response gate')
                committed = self.school.rows('alpha', '''
                    SELECT receipt_id, round_id, bundle_id, item_id FROM listen_receipts
                ''')
                self.assertEqual(len(committed), 1)
                self.assertEqual(committed[0][1:], ('river-class', issued['bundles'][0]['bundle_id'], 'X'))
                gate.released.set()
                with self.assertRaises(RemoteDisconnected):
                    sent.result(timeout=10)
        self.school.restart('alpha')
        recovered = self.school.request('alpha', '/listen-receipts/lost-x').require(200)
        self.assertEqual(recovered['receipt_id'], committed[0][0])
        self.assertNotIn('item', recovered)
        self.assertNotIn('frames', recovered)
        replay = self.school.request('alpha', path, request).require(200)
        self.assertEqual(replay['receipt'], recovered)
        self.assertEqual(replay['item'], issued['bundles'][0]['items'][0])
        count = self.school.rows('alpha', 'SELECT COUNT(*) FROM listen_receipts')[0][0]
        self.assertEqual(count, 1)
        self.assertEqual(self.school.rows('alpha', 'SELECT COUNT(*) FROM listen_requests'), [(1,)])
        scenario('v5', {'request_id': 'lost-x', 'reply': 'dropped', 'reopened': 'alpha'},
                 committed[0][0], recovered['receipt_id'], 1, count,
                 ['listening/receipts.py', 'listening/delivery.py', 'listening/history.py'],
                 'Read the committed identity before disconnect and count rows after lookup and replay')

    def test_changed_request_and_unknown_receipt(self):
        self.school.prepare()
        self.assertEqual(self.school.request('alpha', '/listen-receipts/absent').status, 404)
        self.school.listen('alpha', 'river-class', 'change-x', 'missing', status=404)
        self.assertEqual(self.school.request('alpha', '/listen-receipts/change-x').status, 404)
        first = self.school.hear('alpha', 'river-class', 'change-x', 'X')
        self.school.listen('alpha', 'river-class', 'change-x', 'Y', status=409)
        self.school.listen('alpha', 'other-round', 'change-x', 'X', status=409)
        self.assertEqual(self.school.hear('alpha', 'river-class', 'change-x', 'X'), first)
        self.assertEqual(self.school.rows('alpha', 'SELECT COUNT(*) FROM listen_receipts'), [(1,)])

    def test_original_bundle_reload(self):
        issued = self.school.prepare()
        bundle = issued['bundles'][0]
        first = self.school.listen('alpha', 'river-class', 'reload-x', 'X')
        self.school.request('alpha', '/bundles', bundle).require(201)
        changed = {**bundle, 'bundle_id': 'another-package'}
        self.assertEqual(self.school.request('alpha', '/bundles', changed).status, 409)
        self.assertEqual(self.school.listen('alpha', 'river-class', 'reload-x', 'X'), first)
        self.assertEqual(self.school.rows('alpha', 'SELECT COUNT(*) FROM listen_receipts'), [(1,)])

    def test_concurrent_same_request_records_one_delivery(self):
        self.school.prepare()
        path = '/rounds/river-class/listen'
        request = {'request_id': 'parallel-x', 'item_id': 'X'}
        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.school.pause_reply('alpha', 'POST', path) as gate:
                first = executor.submit(self.school.request, 'alpha', path, request)
                self.assertTrue(gate.arrived.wait(5))
                second = self.school.request('alpha', path, request).require(200)
                gate.released.set()
                self.assertEqual(first.result(timeout=10).require(200), second)
        self.assertEqual(self.school.rows('alpha', 'SELECT COUNT(*) FROM listen_receipts'), [(1,)])
