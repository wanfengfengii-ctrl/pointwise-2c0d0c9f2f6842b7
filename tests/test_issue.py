import copy
import json

from tests.support import ClassroomCase, mono_takes, sample, scenario


class TestIssue(ClassroomCase):
    def assert_no_issue(self):
        for table in ('issued_rounds', 'round_desks', 'issued_packages', 'round_sources'):
            self.assertEqual(self.school.rows('office', f'SELECT COUNT(*) FROM {table}'), [(0,)])

    def test_exact_tolerance(self):
        self.school.register()
        response = self.school.issue()
        issued = response.require(201)
        self.assertEqual(issued['round_id'], 'river-class')
        self.assertEqual(set(issued), {'round_id', 'bundles'})
        packages = issued['bundles']
        self.assertEqual(len(packages), 2)
        self.assertEqual([bundle['desk_id'] for bundle in packages], ['desk-z', 'desk-a'])
        self.assertNotEqual(packages[0]['bundle_id'], packages[1]['bundle_id'])
        expected_items = [
            {'item_id': 'X', 'sample_rate': 16000, 'channels': 1,
             'frames': [[frame] for frame in range(-160, 160)]},
            {'item_id': 'Y', 'sample_rate': 8000, 'channels': 1,
             'frames': [[frame] for frame in range(420, 620)]},
        ]
        for bundle in packages:
            self.assertEqual(set(bundle), {'bundle_id', 'round_id', 'desk_id', 'items'})
            self.assertEqual(bundle['round_id'], issued['round_id'])
            self.assertEqual(bundle['items'], expected_items)
        self.assertEqual(self.school.rows('office', '''
            SELECT item_id, revision_id, source_ref, start_frame, end_frame
              FROM round_sources ORDER BY item_id
        '''), [('X', 'lin-1', 'studio-lin-original', 40, 360),
               ('Y', 'qiu-1', 'studio-qiu-original', 20, 220)])
        actual_counts = [len(item['frames']) for item in packages[0]['items']]
        scenario('v1', {'segments': [[40, 360], [20, 220]], 'rates': [16000, 8000],
                        'tolerance_ms': 5}, 201, response.status, [320, 200], actual_counts,
                 ['catalog/segments.py', 'catalog/compare.py', 'rounds/issue.py'],
                 '320 / 16000 seconds and 200 / 8000 seconds are 20 and 25 ms')

    def test_outside_tolerance(self):
        takes = mono_takes()
        takes[1]['segment']['end'] = 228
        self.school.register(takes)
        response = self.school.issue()
        self.assertEqual(response.status, 422)
        self.assert_no_issue()
        packages = self.school.rows('office', 'SELECT COUNT(*) FROM issued_packages')[0][0]
        scenario('v2', {'second_end': 228, 'tolerance_ms': 5}, 422, response.status, 0, packages,
                 ['catalog/compare.py', 'rounds/issue.py'], '208 / 8000 seconds is 26 ms, 6 ms above 20')

    def test_fractional_overrun_and_exact_decimal(self):
        takes = mono_takes()
        takes[1]['segment']['end'] = 221
        self.school.register(takes)
        self.assertEqual(self.school.issue().status, 422)
        payload = sample('classroom.json')['round']
        payload.pop('tolerance_ms')
        prefix = json.dumps(payload)[:-1] + ',"tolerance_ms":'
        for tolerance in ('5.124999999999999999', 'null', 'false', '-1', 'NaN', '"5.125"'):
            with self.subTest(tolerance=tolerance):
                response = self.school.request('office', '/rounds', (prefix + tolerance + '}').encode())
                self.assertEqual(response.status, 422)
                self.assert_no_issue()
        accepted = self.school.request('office', '/rounds', (prefix + '5.125' + '}').encode())
        self.assertEqual(accepted.status, 201)
        self.assertEqual(len(accepted.body['bundles'][0]['items'][1]['frames']), 201)

    def test_invalid_segment_and_material(self):
        original, other = mono_takes()
        self.school.register([other])
        for change in (
            {'segment': {'start': 40, 'end': 40}},
            {'segment': {'start': -1, 'end': 20}},
            {'segment': {'start': 40, 'end': 401}},
            {'segment': {'start': 40.0, 'end': 360}},
            {'sample_rate': 0}, {'sample_rate': True}, {'channels': 2},
        ):
            with self.subTest(change=change):
                request = {**original, **change}
                self.assertEqual(self.school.request('office', '/takes', request).status, 422)
        for invalid_frame in ([], [None], [True], [1, 2]):
            with self.subTest(frame=invalid_frame):
                request = copy.deepcopy(original)
                request['frames'][47] = invalid_frame
                self.assertEqual(self.school.request('office', '/takes', request).status, 422)
        self.assertEqual(self.school.rows('office', 'SELECT revision_id FROM take_revisions'), [('qiu-1',)])
        self.assertEqual(self.school.rows('office', 'SELECT take_id FROM takes'), [('actor-qiu',)])
        self.assertEqual(self.school.rows('office', 'SELECT source_ref FROM source_materials'),
                         [('studio-qiu-original',)])
        self.assertEqual(self.school.issue().status, 422)
        self.assert_no_issue()

    def test_incompatible_identity(self):
        first, second = mono_takes()
        different_script = {**second, 'revision_id': 'script-2', 'take_id': 'other-actor',
                            'script_id': 'different-line'}
        different_channels = {**second, 'revision_id': 'stereo-2', 'source_ref': 'another-original',
                             'channels': 2, 'frames': [[n, -n] for n in range(240)]}
        self.school.register([first, different_script, different_channels])
        for revision_id in ('script-2', 'stereo-2'):
            with self.subTest(revision_id=revision_id):
                self.assertEqual(self.school.issue(revision_ids=['lin-1', revision_id]).status, 422)
                self.assert_no_issue()

    def test_fixed_revision_rejects_changes(self):
        first, _ = mono_takes()
        self.school.register([first, first])
        changed = {**first, 'segment': {'start': 41, 'end': 360}}
        self.assertEqual(self.school.request('office', '/takes', changed).status, 422)
        reused_original = {**first, 'revision_id': 'lin-2', 'sample_rate': 8000}
        self.assertEqual(self.school.request('office', '/takes', reused_original).status, 422)
        self.assertEqual(self.school.rows('office', 'SELECT revision_id, start_frame FROM take_revisions'),
                         [('lin-1', 40)])
