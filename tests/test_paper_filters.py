import copy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import daily_arxiv
from paper_filters import archived_title, driving_exclusion_reason, filter_driving_papers
from test_topics import paper


def row(index, title):
    return f'|**2026-11-28**|**{title}**|Old Team|[2611.{index:05d}](https://arxiv.org/abs/2611.{index:05d})|null|\n'


class DrivingFilterTests(unittest.TestCase):
    def test_driving_titles_include_the_reported_examples(self):
        for title in (
            'InterScenes: A Dataset for VLA Evaluation in Automated Driving',
            'Patronus: Agentic Driving in Long-Tail Scenarios',
            'Pisco Sour: Distillation for End-to-End Driving',
            'A Vision-Language-Action Model for Autonomous Vehicles',
            'Self‐Driving Cars with VLA',
            'VLALight: A VLA Model for Traffic Signal Control',
            'MotoVerse: Motorized Two-Wheelers in Dense Unstructured Traffic',
            'HumanoidTurk: Haptics with Humanoids for Driving Simulations',
            '智能驾驶中的视觉语言动作模型',
        ):
            with self.subTest(title=title):
                self.assertIsNotNone(driving_exclusion_reason(title))

    def test_robot_navigation_manipulation_labs_and_driven_are_preserved(self):
        for title in (
            'Language-Driven Robot Skill Selection',
            'Data-driven Policies for Robot Manipulation',
            'Tactile Curiosity Drives Robot Interaction',
            'Driving Generalization in Robotic Manipulation',
            'Driving the Style: Velocity-Conditioned Whole-Body Control',
            'Object Navigation with Autonomous Mobile Robots',
            'Vision-and-Language Navigation for UAVs',
            'Autonomous Underwater Vehicles for Exploration',
            'ROAD-VLA: Robust Online Adaptation for VLA Models',
            'Robotic Manipulation for Self-Driving Laboratories',
            'Embodied Brains in Self-driving Chemical Laboratories',
        ):
            with self.subTest(title=title):
                self.assertIsNone(driving_exclusion_reason(title))

    def test_abstract_focus_and_evaluation_exclude_without_title_signal(self):
        for abstract in (
            'We propose a VLA policy for autonomous driving.',
            'Our method is evaluated in an off-road driving simulator.',
            'We evaluate on LIBERO manipulation, NAVSIM driving, and a real vehicle.',
            'Autonomous driving is difficult. This model improves autonomous driving.',
            'We build a VLA driving model and evaluate it on NAVSIM.',
        ):
            with self.subTest(abstract=abstract):
                self.assertIsNotNone(driving_exclusion_reason('A new policy', abstract))

    def test_background_negations_manufacturing_and_figurative_driving_are_retained(self):
        for abstract in (
            'These models are useful in autonomous driving. We study robot grasping on LIBERO.',
            'We study applications such as autonomous driving and robotics. This paper focuses on grasping.',
            'Unlike autonomous driving, our robot manipulates household objects.',
            'We reject vehicle driving videos when collecting robot manipulation demonstrations.',
            'Across four automotive manufacturing benchmark tasks, our method improves dexterous manipulation.',
            'Discrete supervision helps learn from human data, driving backbone gradients.',
            'Our project is https://example.com/autonomous-driving and concerns robotic grasping.',
            'Our robots work in self-driving chemical laboratories.',
        ):
            with self.subTest(abstract=abstract):
                self.assertIsNone(driving_exclusion_reason('Robot manipulation', abstract))

    def test_verified_ids_are_exact_and_support_arxiv_versions(self):
        self.assertIsNotNone(driving_exclusion_reason('Ambiguous', paper_id='2604.01765v2', excluded_ids=['2604.01765']))
        self.assertIsNone(driving_exclusion_reason('Ambiguous', paper_id='2604.01766', excluded_ids=['2604.01765']))

    def test_archive_title_isolated_from_authors_links_and_legacy_pipes(self):
        original = row(1, 'Robot | policy').replace('Old Team', 'Autonomous Driving University')
        self.assertEqual(archived_title(original), 'Robot | policy')
        self.assertIsNone(driving_exclusion_reason(archived_title(original)))
        self.assertEqual(archived_title(row(2, 'VLA for Autonomous Driving').replace('|null|', '|')), 'VLA for Autonomous Driving')
        self.assertEqual(archived_title('- 2026-11-28, **VLA for Driving**, Team, Paper: [url](url)'), 'VLA for Driving')

    def test_filter_applies_across_topics_without_mutating_archives_or_metadata(self):
        archive = {'VLA': {'2611.00001': row(1, 'Robot policy'), '2611.00002': row(2, 'Automated Driving')},
                   'Agentic Robotics': {'2611.00003': row(3, 'A policy'), '2611.00004': None}}
        metadata = {'2611.00003': {'title': 'A policy', 'abstract': 'We propose a policy for autonomous driving.'}}
        before = copy.deepcopy((archive, metadata))
        visible, excluded = filter_driving_papers(archive, metadata)
        self.assertEqual(set(visible['VLA']), {'2611.00001'})
        self.assertEqual(set(visible['Agentic Robotics']), {'2611.00004'})
        self.assertEqual(set(excluded['VLA']), {'2611.00002'})
        self.assertEqual(set(excluded['Agentic Robotics']), {'2611.00003'})
        self.assertEqual((archive, metadata), before)

    def test_fetch_rejects_driving_and_records_evidence_but_keeps_robot_paper(self):
        driving = paper(1, 'A VLA model for Autonomous Driving')
        robot = paper(2, 'Data-driven Robot Navigation')
        metadata, affiliations = {}, {}
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([driving, robot])):
            data, web = daily_arxiv.get_daily_papers('VLA', max_results=3, metadata=metadata,
                affiliations=affiliations, exclude_driving=True)
        self.assertEqual(set(data['VLA']), {'2611.00002'})
        self.assertEqual(set(web['VLA']), {'2611.00002'})
        self.assertIn('content_exclusion', metadata['2611.00001'])
        self.assertNotIn('2611.00001', affiliations)
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([driving])):
            data, _ = daily_arxiv.get_daily_papers('VLA', exclude_driving=False)
        self.assertIn('2611.00001', data['VLA'])

    def test_fetch_limit_still_detects_truncation_even_if_all_papers_are_excluded(self):
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([paper(i, 'Autonomous Driving') for i in (1, 2)])):
            with self.assertRaisesRegex(RuntimeError, 'exceeded max_results'):
                daily_arxiv.get_daily_papers('VLA', max_results=1, exclude_driving=True)

    def test_render_filters_before_counting_and_paging_and_can_restore_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, home, readme = root / 'papers.json', root / 'index.md', root / 'README.md'
            data = {'VLA': {f'2611.{i:05d}': row(i, 'Autonomous Driving' if i > 2 else 'Robot manipulation') for i in range(1, 6)}}
            source.write_text(json.dumps(data))
            original = source.read_bytes()
            opts = dict(show_badge=False, topics={'VLA': {}}, page_size=2)
            daily_arxiv.json_to_md(source, home, to_web=True, **opts)
            self.assertTrue((root / 'papers/vla/page-3.md').exists())
            for target, web in ((home, True), (readme, False)):
                daily_arxiv.json_to_md(source, target, to_web=web, exclude_driving=True, **opts)
            self.assertEqual(len(list((root / 'papers/vla').glob('*.md'))), 1)
            for target in (home, readme, root / 'papers/vla/page-1.md'):
                rendered = target.read_text()
                self.assertNotIn('Autonomous Driving', rendered)
                self.assertEqual(set(re.findall(r'\[(2611\.\d+)\]', rendered)), {'2611.00001', '2611.00002'})
            self.assertIn('共 2 篇 · 第 1 / 1 页', home.read_text())
            self.assertEqual(source.read_bytes(), original)
            daily_arxiv.json_to_md(source, home, to_web=True, exclude_driving=False, **opts)
            self.assertTrue((root / 'papers/vla/page-3.md').exists())

    def test_repository_enables_filter_and_invalid_config_fails(self):
        root = Path(__file__).resolve().parents[1]
        config = daily_arxiv.load_config(root / 'config.yaml')
        self.assertIs(config['exclude_driving'], True)
        self.assertIn('2604.01765', config['driving_excluded_ids'])
        self.assertIn('paper_filters.py', (root / '.github/workflows/cv-arxiv-daily.yml').read_text())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.yaml'
            for invalid in ('exclude_driving: "false"', 'driving_excluded_ids: [1]', 'driving_excluded_ids: invalid'):
                path.write_text('keywords: {}\n' + invalid + '\n')
                with self.assertRaises(ValueError):
                    daily_arxiv.load_config(path)

    def test_full_update_and_offline_render_share_filter_and_preserve_raw_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = row(1, 'An ambiguous historical policy')
            config = dict(
                json_readme_path=str(root / 'papers.json'), json_gitpage_path=str(root / 'web.json'),
                md_readme_path=str(root / 'README.md'), md_gitpage_path=str(root / 'index.md'),
                json_metadata_path=str(root / 'metadata.json'), status_path=str(root / 'status.json'),
                json_affiliations_path=str(root / 'affiliations.json'),
                kv={'VLA': 'robot policy'}, keywords={'VLA': {'filters': ['robot policy']}},
                max_results=3, publish_readme=True, publish_gitpage=True, publish_wechat=False,
                show_badge=False, update_paper_links=False, exclude_driving=True,
            )
            for name in ('papers.json', 'web.json'):
                (root / name).write_text(json.dumps({'VLA': {'2611.00001': old}}))
            driving = paper(1, 'A robot policy')
            driving.summary = 'We propose a new policy for autonomous driving.'
            with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([driving, paper(2)])), \
                 patch.object(daily_arxiv, 'enrich_affiliations') as enrich:
                daily_arxiv.demo(**config)
            self.assertNotIn('2611.00001', enrich.call_args.args[0]['VLA'])
            self.assertEqual(json.loads((root / 'papers.json').read_text())['VLA']['2611.00001'], old)
            before = {p: p.read_bytes() for p in root.glob('*.json')}
            with patch.object(daily_arxiv.arxiv_client, 'results', side_effect=AssertionError('offline render')):
                daily_arxiv.demo(**config, render_only=True)
            self.assertEqual({p: p.read_bytes() for p in root.glob('*.json')}, before)
            for name in ('README.md', 'index.md', 'papers/vla/page-1.md'):
                text = (root / name).read_text()
                self.assertNotIn('[2611.00001]', text)
                self.assertIn('[2611.00002]', text)


if __name__ == '__main__':
    unittest.main()
