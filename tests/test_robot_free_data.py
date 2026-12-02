import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_arxiv
from robot_free_data import TOPIC, robot_free_data_evidence, collect_robot_free_papers
from test_topics import paper


def row(index, title):
    return f'|**2026-11-28**|**{title}**|Old Team|[2611.{index:05d}](https://arxiv.org/abs/2611.{index:05d})|null|\n'


class RobotFreeDataTests(unittest.TestCase):
    def test_ego_tactile_and_independent_human_data_positive_cases(self):
        cases = [
            ('OSMO: Open-Source Tactile Glove for Human-to-Robot Skill Transfer', ''),
            ('Ego2Real: Learning Bimanual Dexterous Manipulation from Egocentric Visuo-Tactile Demonstrations', ''),
            ('VisTacAlign: Co-Training Dexterous Policies on Tactile Human and Robot Demonstrations', ''),
            ('EgoDex: Learning Dexterous Manipulation from Large-Scale Egocentric Video', ''),
            ('FreeTacMan: Robot-free Visuo-Tactile Data Collection System for Contact-rich Manipulation', ''),
            ('Learning Robot Policies from Human Motion Data', ''),
            ('A wearable force recorder', 'We train a robot policy with human demonstrations collected using tactile gloves.'),
            ('EMG-guided human skill recording', 'Our method learns robot skills using human motion data collected with a wearable EMG wristband.'),
            ('SteerUMI: Robot-Free Human-in-the-Loop Post-Training on Distributed UMI Devices',
             'We present a robot-free policy-guided training system using handheld UMI devices to collect human demonstrations.'),
        ]
        for title, abstract in cases:
            with self.subTest(title=title):
                self.assertTrue(robot_free_data_evidence(title, abstract))

    def test_web_video_and_pure_perception_or_medical_tasks_are_not_the_topic(self):
        cases = [
            ('Learning Robot Policies from Internet Videos', 'We train a policy with large-scale human video data.'),
            ('ZEGO: Egocentric Human Manipulation Video Curation from Unconstrained Web Videos',
             'We mine egocentric human demonstrations from YouTube for robot learning.'),
            ('EgoAction: Egocentric Action Recognition', 'Recognizing human actions may help future robot learning.'),
            ('T-800: A Data Glove for Hand Gesture Tracking', 'We learn hand gestures for robot interfaces.'),
            ('Wearable EMG for Patient Rehabilitation', 'We train a neural network to control a rehabilitation robot.'),
            ('EgoSurgHands: An Egocentric Hand Pose Dataset for Surgery Training',
             'Robot learning from demonstration benefits from tracking human hands. We collect glove recordings and evaluate pose estimation.'),
            ('MemHand: Hand Motion Reconstruction from Egocentric Videos',
             'Human demonstrations have potential applications in robot policy learning. We evaluate hand reconstruction.'),
            ('Adaptive Robot Grasping with Tactile Sensing', 'We train a robot policy with robot demonstrations and fingertip sensors.'),
            ('Autonomous Humanoid Running', 'We train a humanoid running policy. The robot uses IMU odometry.'),
            ('Robot Self-Improvement', 'Existing robot policies need human demonstrations. Our robot learns in simulation without additional human demonstrations.'),
            ('Robot Harnesses', 'Our robot policy improves without real robot demonstrations. All learning uses simulated data.'),
            ('Robot Imitation on ALOHA', 'We train robot policies with 40 human demonstrations collected on the robot.'),
        ]
        for title, abstract in cases:
            with self.subTest(title=title):
                self.assertFalse(robot_free_data_evidence(title, abstract))

    def test_robot_mounted_ego_camera_is_not_human_data(self):
        self.assertFalse(robot_free_data_evidence('Egocentric Robot Navigation',
            'We train robot navigation policies from the robot head camera and robot demonstrations.'))

    def test_teleoperation_only_is_rejected_but_independent_human_cotraining_is_kept(self):
        self.assertFalse(robot_free_data_evidence('Tactile Glove for Dexterous Teleoperation',
            'We teleoperate the robot and record robot demonstrations for policy learning.'))
        self.assertTrue(robot_free_data_evidence('Robot policy co-training with wearable tactile gloves',
            'We train robot policies using human demonstrations recorded independently with tactile gloves, '
            'together with robot teleoperation data.'))

    def test_archive_view_is_deduplicated_non_destructive_and_uses_cached_abstracts(self):
        data = {'VLA': {'2611.00001': row(1, 'EgoDex: Learning Dexterous Manipulation from Egocentric Video'),
                        '2611.00002': row(2, 'A wearable interface'), 'empty': None},
                'Dexterous': {'2611.00001': row(1, 'Older title')}}
        metadata = {'2611.00002': {'title': 'A wearable interface',
            'abstract': 'We train a robot policy using human tactile glove data.'}}
        before = copy.deepcopy((data, metadata))
        selected = collect_robot_free_papers(data, metadata)
        self.assertEqual(set(selected), {'2611.00001', '2611.00002'})
        self.assertEqual((data, metadata), before)

    def test_fetch_gate_only_affects_new_topic_and_retains_driving_exclusion(self):
        valid = paper(1, 'EgoDex: Learning Dexterous Manipulation from Egocentric Video')
        web = paper(2, 'Robot Policy Learning from Internet Human Videos')
        driving = paper(3, 'Autonomous Driving from Egocentric Human Demonstrations for Robot Policy Learning')
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([valid, web, driving])):
            data, _ = daily_arxiv.get_daily_papers(TOPIC, max_results=4, exclude_driving=True)
        self.assertEqual(set(data[TOPIC]), {'2611.00001'})
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([web])):
            data, _ = daily_arxiv.get_daily_papers('VLA')
        self.assertIn('2611.00002', data['VLA'])

    def test_seed_query_uses_ids_without_rolling_date_restriction(self):
        import datetime
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([])) as fetch:
            daily_arxiv.get_daily_papers(TOPIC, query='', paper_ids=['2512.08920'],
                start_date=datetime.date(2026, 11, 1), max_results=1)
        query = fetch.call_args.args[0]
        self.assertEqual(query.id_list, ['2512.08920'])
        self.assertNotIn('submittedDate', query.query)

    def test_render_cross_indexes_history_and_keeps_other_topics_and_raw_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / 'archive.json'; home = root / 'index.md'
            data = {'VLA': {'2611.00001': row(1, 'Learning Robot Policies from Egocentric Human Data'),
                            '2611.00002': row(2, 'Robot Policies from Internet Videos')},
                    'Dexterous': {'2611.00001': row(1, 'Learning Robot Policies from Egocentric Human Data')}}
            source.write_text(json.dumps(data)); before = source.read_bytes()
            daily_arxiv.json_to_md(source, home, to_web=True, show_badge=False,
                topics={'VLA': {}, TOPIC: {'label': 'Robot-Free Data for Robot Learning'}}, page_size=1)
            new_page = root / 'papers/robot-free-data/page-1.md'
            self.assertTrue(new_page.is_file())
            self.assertIn('[2611.00001]', new_page.read_text())
            self.assertNotIn('[2611.00002]', new_page.read_text())
            self.assertIn('共 1 篇', new_page.read_text())
            self.assertTrue((root / 'papers/vla/page-2.md').is_file())
            self.assertEqual(source.read_bytes(), before)

    def test_config_position_keywords_and_invalid_seeds(self):
        root = Path(__file__).resolve().parents[1]
        config = daily_arxiv.load_config(root / 'config.yaml')
        keys = list(config['keywords'])
        self.assertEqual(keys.index(TOPIC), keys.index('VLA') + 1)
        query = config['kv'][TOPIC]
        for term in ('egocentric', 'tactile glove', 'wearable', 'human-to-robot'):
            self.assertIn(f'ti:"{term}"', query)
        self.assertIn('cat:cs.RO', query)
        self.assertTrue(config['exclude_driving'])
        self.assertNotIn('World Models', keys)
        self.assertNotIn('Data and Evaluation', keys)
        self.assertIn('robot_free_data.py', (root / '.github/workflows/cv-arxiv-daily.yml').read_text())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.yaml'
            path.write_text('keywords:\n  Example:\n    filters: [robot]\n    seed_ids: [123]\n')
            with self.assertRaisesRegex(ValueError, 'seed_ids'):
                daily_arxiv.load_config(path)

    def test_complete_update_fetches_missing_seed_once_and_seed_failure_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            definition = {'filters': ['egocentric', 'tactile glove'], 'seed_ids': ['2512.08920']}
            config = dict(
                json_readme_path=str(root / 'papers.json'), json_gitpage_path=str(root / 'web.json'),
                md_readme_path=str(root / 'README.md'), md_gitpage_path=str(root / 'index.md'),
                json_metadata_path=str(root / 'metadata.json'), status_path=str(root / 'status.json'),
                kv={TOPIC: 'egocentric'}, keywords={TOPIC: definition},
                max_results=10, publish_readme=True, publish_gitpage=True, publish_wechat=False,
                show_badge=False, update_paper_links=False, exclude_driving=True,
            )
            old = {'VLA': {'2611.00003': row(3, 'Learning Robot Policies from Egocentric Human Data')}}
            for name in ('papers.json', 'web.json'):
                (root / name).write_text(json.dumps(old))
            current = paper(1, 'EgoDex: Learning Dexterous Manipulation from Egocentric Video')
            seed = paper(2, 'OSMO: Tactile Glove for Human-to-Robot Skill Transfer')
            seed.get_short_id = lambda: '2512.08920v1'
            seed.entry_id = 'https://arxiv.org/abs/2512.08920v1'
            with patch.object(daily_arxiv.arxiv_client, 'results', side_effect=[iter([current]), iter([seed])]) as fetch:
                daily_arxiv.demo(**config)
            self.assertEqual(fetch.call_count, 2)
            saved = daily_arxiv.read_json(config['json_readme_path'])
            self.assertEqual(saved['VLA'], old['VLA'])
            self.assertEqual(set(saved[TOPIC]), {'2611.00001', '2512.08920'})
            rendered = (root / 'papers/robot-free-data/page-1.md').read_text()
            for paper_id in ('2611.00001', '2611.00003', '2512.08920'):
                self.assertIn(f'[{paper_id}]', rendered)
            with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([current])) as fetch:
                daily_arxiv.demo(**config)
            self.assertEqual(fetch.call_count, 1)
            before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
            definition['seed_ids'].append('2512.00001')
            with patch.object(daily_arxiv.arxiv_client, 'results', side_effect=[iter([current]), RuntimeError('seed failed')]):
                with self.assertRaisesRegex(RuntimeError, 'seed failed'):
                    daily_arxiv.demo(**config)
            self.assertEqual({p: p.read_bytes() for p in before}, before)


if __name__ == '__main__':
    unittest.main()
