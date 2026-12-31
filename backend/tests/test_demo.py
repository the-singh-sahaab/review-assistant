"""The public demo is static, so a missing file would only show up in front of a visitor."""
import json
import unittest
from pathlib import Path

DEMO = Path(__file__).parents[2] / 'frontend' / 'public' / 'demo'


@unittest.skipUnless((DEMO / 'data.json').is_file(), 'Record the demo first: backend/build_demo.py')
class DemoTests(unittest.TestCase):
    def setUp(self):
        self.demo = json.loads((DEMO / 'data.json').read_text(encoding='utf-8'))
        self.ids = {paper['id'] for paper in self.demo['papers']}

    def test_every_answer_is_complete_and_points_inside_the_demo(self):
        pages = {paper['id']: paper['pages'] for paper in self.demo['papers']}
        self.assertEqual(set(self.demo['answers']), self.ids | {'library', 'timeline'})
        for items in self.demo['answers'].values():
            for item in items:
                message = item['message']
                self.assertTrue(message['content'].strip() or message.get('visual'), item['question'])
                for source in message.get('sources', []):
                    self.assertLessEqual(source['page'], pages[source['paper_id']])
                for figure in message.get('visual', {}).get('items', []):
                    self.assertTrue((DEMO / f"{figure['paper_id']}-{figure['index']}.jpg").is_file())

    def test_every_paper_is_ready_and_credited(self):
        self.assertEqual({paper['status'] for paper in self.demo['papers']}, {'ready'})
        self.assertEqual({credit['id'] for credit in self.demo['credits']}, self.ids)
        self.assertTrue(all(credit['doi'] and credit['authors'] for credit in self.demo['credits']))
        self.assertTrue(self.demo['draft'].strip())


if __name__ == '__main__':
    unittest.main()
