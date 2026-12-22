import json
import re
import tempfile
import unittest
from pathlib import Path

from bs4 import BeautifulSoup

import daily_arxiv
import paper_pagination as pagination


def rows(count):
    return {f'2611.{index:05d}': (
        f'|**2026-11-20**|**Paper {index}**|Old Team|'
        f'[2611.{index:05d}](https://arxiv.org/abs/2611.{index:05d})|null|\n'
    ) for index in range(1, count + 1)}


def paper_ids(text):
    return re.findall(r'\[(2611\.\d{5})\]\(https://arxiv.org/abs/', text)


class PaginationTests(unittest.TestCase):
    def test_reading_boxes_match_every_topic_and_share_current_page_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, home = root / 'archive.json', root / 'index.md'
            archive = {'VLA': rows(5), 'Robot RL': rows(2)}
            source.write_text(json.dumps(archive))
            topics = {'VLA': {}, 'Robot RL': {}, 'Empty': {}}
            daily_arxiv.json_to_md(source, home, to_web=True, topics=topics, page_size=2)
            soup = BeautifulSoup(home.read_text(), 'html.parser')
            self.assertEqual(len(soup.select('script[defer][src="./assets/reading.js"]')), 1)
            boxes = {box['data-topic']: box['data-page-ends'] for box in soup.select('.reading-box')}
            self.assertEqual(boxes, {'vla': '2611.00004 2611.00002 2611.00001',
                                     'robot-rl': '2611.00001', 'empty': ''})
            for path in root.glob('papers/*/page-*.md'):
                page = BeautifulSoup(path.read_text(), 'html.parser')
                self.assertTrue(page.select_one('script[defer][src="../../assets/reading.js"]'))
                self.assertEqual(len(page.select('.reading-box')), 1)
                self.assertEqual(page.select_one('.paper-table')['data-topic'], path.parent.name)
                box = page.select_one('.reading-box')
                self.assertEqual(box['data-topic'], path.parent.name)
                self.assertEqual(box['data-page-ends'], boxes[path.parent.name])
            # New arrivals move the old second row from page 1 to page 2.
            archive['VLA'] = rows(6)
            source.write_text(json.dumps(archive))
            daily_arxiv.json_to_md(source, home, to_web=True, topics=topics, page_size=2)
            updated = BeautifulSoup(home.read_text(), 'html.parser')
            self.assertEqual(updated.select_one('.reading-box')['data-page-ends'],
                             '2611.00005 2611.00003 2611.00001')
            self.assertIn('2611.00004', paper_ids((root / 'papers/vla/page-2.md').read_text()))

    def render(self, root, data, page_size=50, **kwargs):
        source, target = root / 'papers.json', root / 'index.md'
        source.write_text(json.dumps(data), encoding='utf-8')
        daily_arxiv.json_to_md(source, target, to_web=True, show_badge=False,
                               topics={'VLA': {'label': 'VLA and Robot Policies'}},
                               page_size=page_size, **kwargs)
        return source, target

    def test_every_historical_paper_appears_once_in_topic_pages_and_home_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = {'VLA': rows(105), 'World Models': rows(1)}
            source, target = self.render(root, data)
            home = target.read_text()
            self.assertEqual(len(paper_ids(home)), 50)
            self.assertIn('id="vla"', home)
            self.assertIn('共 105 篇 · 第 1 / 3 页', home)
            self.assertIn('显示 1–50 篇', home)
            actual = []
            for page, count in ((1, 50), (2, 50), (3, 5)):
                text = (root / f'papers/vla/page-{page}.md').read_text()
                ids = paper_ids(text)
                self.assertEqual(len(ids), count)
                self.assertIn('../../index.html#vla', text)
                self.assertIn('../../assets/pagination.css', text)
                actual.extend(ids)
            self.assertEqual(actual, sorted(data['VLA'], reverse=True))
            self.assertEqual(len(actual), len(set(actual)))
            self.assertEqual(json.loads(source.read_text()), data)
            self.assertFalse((root / 'papers/world-models').exists())

    def test_all_navigation_targets_exist_and_boundaries_have_no_invalid_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, home = self.render(root, {'VLA': rows(105)})
            for path in [home, *root.glob('papers/*/page-*.md')]:
                soup = BeautifulSoup(path.read_text(), 'html.parser')
                for link in soup.select('nav.paper-pagination a'):
                    target = path.parent / link['href'].replace('.html', '.md')
                    self.assertTrue(target.is_file(), target)
            first = BeautifulSoup((root / 'papers/vla/page-1.md').read_text(), 'html.parser')
            last = BeautifulSoup((root / 'papers/vla/page-3.md').read_text(), 'html.parser')
            self.assertIsNone(first.select_one('a[rel="prev"]'))
            self.assertIsNone(last.select_one('a[rel="next"]'))
            self.assertEqual(first.select_one('a[rel="next"]')['href'], './page-2.html')
            self.assertEqual(last.select_one('a[rel="prev"]')['href'], './page-2.html')
            self.assertEqual(last.select_one('[aria-current="page"]').get_text(), '3')

    def test_exact_multiple_does_not_create_empty_extra_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.render(root, {'VLA': rows(100)})
            self.assertEqual(len(list(root.glob('papers/vla/page-*.md'))), 2)
            self.assertIn('显示 51–100 篇', (root / 'papers/vla/page-2.md').read_text())

    def test_empty_topic_keeps_anchor_without_pagination_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, target = self.render(root, {'VLA': {'2611.00001': None}})
            text = target.read_text()
            self.assertIn('id="vla"', text)
            self.assertIn('暂无匹配论文', text)
            self.assertNotIn('page-1.html', text)
            self.assertEqual(list(root.glob('papers/*/page-*.md')), [])

    def test_large_archives_have_bounded_page_controls_and_first_last_links(self):
        soup = BeautifulSoup(pagination.navigation('vla', 100, 25000, 50), 'html.parser')
        links = soup.select('nav a')
        self.assertLessEqual(len(links), 8)
        self.assertIn('./page-1.html', [link['href'] for link in links])
        self.assertIn('./page-500.html', [link['href'] for link in links])

    def test_invalid_page_sizes_and_unsafe_slugs_are_rejected(self):
        for size in (0, -1, True, 2.5, '50'):
            with self.subTest(size=size), self.assertRaises(ValueError):
                pagination.navigation('vla', 1, 100, size)
        for slug in ('../escape', '', '/absolute', 'two words'):
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                pagination.navigation(slug, 1, 100, 50)

    def test_rerender_prunes_only_marked_obsolete_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.render(root, {'VLA': rows(105)})
            manual = root / 'papers/vla/page-99.md'
            manual.write_text('A manually maintained page')
            self.render(root, {'VLA': rows(20)})
            self.assertTrue((root / 'papers/vla/page-1.md').is_file())
            self.assertFalse((root / 'papers/vla/page-2.md').exists())
            self.assertFalse((root / 'papers/vla/page-3.md').exists())
            self.assertEqual(manual.read_text(), 'A manually maintained page')
            self.render(root, {'VLA': {}})
            self.assertFalse((root / 'papers/vla/page-1.md').exists())
            self.assertTrue(manual.is_file())

    def test_institution_limit_is_shared_by_home_pages_and_readme(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = {'VLA': rows(3)}
            cache = {key: {'institutions': ['First University', 'Second Labs', 'Third Institute'],
                           'source_url': f'https://arxiv.org/html/{key}'} for key in data['VLA']}
            before = json.dumps(cache)
            source, target = self.render(root, data, page_size=2, affiliations=cache)
            readme = root / 'README.md'
            daily_arxiv.json_to_md(source, readme, show_badge=False, affiliations=cache)
            for path in [target, readme, *root.glob('papers/*/page-*.md')]:
                text = path.read_text()
                self.assertIn('First University<br>Second Labs', text)
                self.assertNotIn('Third Institute', text)
                self.assertIn('[Source](https://arxiv.org/html/', text)
            self.assertEqual(len(paper_ids(readme.read_text())), 3)
            self.assertEqual(json.dumps(cache), before)

    def test_institution_labels_are_english_in_home_pages_and_readme(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = {'VLA': rows(3)}
            first_id = next(iter(data['VLA']))
            cache = {first_id: {'institutions': ['Example University'],
                                'source_url': f'https://arxiv.org/html/{first_id}'}}
            source, target = self.render(root, data, page_size=2, affiliations=cache)
            readme = root / 'README.md'
            daily_arxiv.json_to_md(source, readme, show_badge=False, affiliations=cache)
            for path in [target, readme, *root.glob('papers/*/page-*.md')]:
                text = path.read_text()
                self.assertIn('|Institutions|', text.replace(' ', ''))
                self.assertIn('Unconfirmed', text)
                for old_label in ('Institutions / 机构', '机构待确认', '[来源]'):
                    self.assertNotIn(old_label, text)
            self.assertIn('[Source]', readme.read_text())

    def test_generator_refuses_to_overwrite_unmanaged_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manual = root / 'papers/vla/page-1.md'
            manual.parent.mkdir(parents=True)
            manual.write_text('Handwritten content')
            with self.assertRaisesRegex(ValueError, 'non-generated'):
                self.render(root, {'VLA': rows(1)})
            self.assertEqual(manual.read_text(), 'Handwritten content')

    def test_invalid_page_size_is_rejected_by_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.yaml'
            config.write_text('keywords: {}\nweb_page_size: 0\n')
            with self.assertRaisesRegex(ValueError, 'web_page_size'):
                daily_arxiv.load_config(config)

    def test_rerender_is_deterministic_and_uses_successful_fetch_time_on_every_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            kwargs = {'fetch_status': {'last_successful_fetch': '2026-11-30T11:52:00+00:00'}}
            self.render(root, {'VLA': rows(51)}, **kwargs)
            paths = [root / 'index.md', *root.glob('papers/*/page-*.md')]
            before = {path: path.read_bytes() for path in paths}
            self.render(root, {'VLA': rows(51)}, **kwargs)
            self.assertEqual(before, {path: path.read_bytes() for path in paths})
            for path in paths:
                self.assertIn('2026-11-30 19:52', path.read_text())


if __name__ == '__main__':
    unittest.main()
