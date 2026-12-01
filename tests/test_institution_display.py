import copy
import unittest

from institution_display import compact_institutions
from paper_affiliations import institution_cell


class InstitutionDisplayTests(unittest.TestCase):
    def test_embodied_monitor_departments_collapse_to_two_real_parents(self):
        raw = [
            'State Key Laboratory of General Artificial Intelligence, Beijing Institute for General Artificial Intelligence (BIGAI), Beijing 100080, China.',
            'School of Psychological and Cognitive Sciences and Beijing Key Laboratory of Behavior and Mental Health, Key Laboratory of Machine Perception (Ministry of Education), Peking University, Beijing 100871, China.',
            'School of Electronics Engineering and Computer Science, Peking University, Beijing 100871, China.',
            'Institute for Artificial Intelligence, Peking University, Beijing 100871, China.',
        ]
        cache = {'2611.37053': {'institutions': raw, 'source_url': 'https://arxiv.org/html/2611.37053'}}
        before = copy.deepcopy(cache)
        self.assertEqual(compact_institutions(raw), ['BIGAI', 'Peking University'])
        self.assertEqual(institution_cell('2611.37053', cache), 'BIGAI<br>Peking University <small>[Source](https://arxiv.org/html/2611.37053)</small>')
        self.assertEqual(cache, before)

    def test_deduplicates_departments_before_selecting_two_parents(self):
        values = [
            'School of Artificial Intelligence, Beihang University, Beijing, China',
            'National College for Excellent Engineers, Beihang University, Beijing, China',
            'School of Software, Beihang University, Beijing, China',
            'Communication University of China, Beijing, China',
            'West Virginia University, Morgantown, USA',
        ]
        self.assertEqual(compact_institutions(values), ['Beihang University', 'Communication University of China'])

    def test_semicolon_and_merged_names_are_not_one_institution(self):
        self.assertEqual(compact_institutions(['Peking University; Tsinghua University; Example Labs']),
                         ['Peking University', 'Tsinghua University'])
        self.assertEqual(compact_institutions([
            'Tongji University Shanghai Innovation Institute Eastern Institute of Technology University of Michigan University of California, Los Angeles Peking University'
        ]), ['Tongji University', 'Shanghai Innovation Institute'])

    def test_catalog_matches_only_names_present_in_current_byline(self):
        self.assertEqual(compact_institutions(['University of Freiburg HKUST'], ['University of Freiburg', 'HKUST', 'Wrong University']),
                         ['University of Freiburg', 'HKUST'])
        self.assertEqual(compact_institutions(['Unknown person'], ['Stanford University']), [])
        self.assertEqual(compact_institutions(['Northwestern University Microsoft UC Berkeley Carnegie Mellon University']),
                         ['Northwestern University', 'Microsoft'])

    def test_campus_and_named_institute_commas_are_not_postal_addresses(self):
        values = [
            'Math Department, University of California, San Diego, La Jolla, CA 92093 USA.',
            'Engineering Department, University of California, San Diego, La Jolla, CA 92093 USA.',
            'Department of Engineering, University of California, Berkeley, Berkeley, CA 94720, USA.',
        ]
        self.assertEqual(compact_institutions(values), ['University of California, San Diego', 'University of California, Berkeley'])
        self.assertEqual(compact_institutions(['Institute of Automation, Chinese Academy of Sciences, Beijing, China']),
                         ['Institute of Automation, Chinese Academy of Sciences'])

    def test_internal_comma_and_glued_company_are_split_without_losing_acronym(self):
        self.assertEqual(compact_institutions([
            'Institute for Computer Science, Artificial Intelligence and Technology (INSAIT)Google'
        ]), ['INSAIT', 'Google'])

    def test_lab_and_research_center_do_not_displace_their_university(self):
        cases = [
            ('Adaptive Robotic Controls Lab (ArcLab), Department of Mechanical Engineering, University of Hong Kong, Hong Kong SAR, China.', 'University of Hong Kong'),
            ('Centre for Robotics Research, Department of Engineering, King’s College London, UK.', "King's College London"),
            ('Automation and Control Institute, TU Wien, Vienna, Austria.', 'TU Wien'),
            ('Neuro-Rehabilitation Engineering Laboratory, Department of Mechanical Engineering, KAIST, Daejeon 34141, Republic of Korea', 'KAIST'),
            ('Intelligent Space Robotics Laboratory, Skolkovo Institute of Science and Technology, Moscow, Russian Federation', 'Skolkovo Institute of Science and Technology'),
            ('TU Delft, Cognitive Robotics', 'TU Delft'),
            ('Reality Labs Research, Meta', 'Meta'),
            ('Institute of Robotics and Mechatronics, German Aerospace Center (DLR), Weßling, Germany.', 'German Aerospace Center (DLR)'),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(compact_institutions([raw]), [expected])

    def test_removes_key_value_address_and_chinese_school_suffix(self):
        raw = 'organization=School of Electrical, Electronic and Mechanical Engineering, University of Bristol, addressline=Queens Building, University Walk, city=Bristol, postcode=BS8 1TR, country=United Kingdom'
        self.assertEqual(compact_institutions([raw]), ['University of Bristol'])
        self.assertEqual(compact_institutions(['北京大学心理与认知科学学院，北京 100871，中国']), ['北京大学'])

    def test_does_not_invent_acronyms_or_institutions(self):
        self.assertEqual(compact_institutions(['Beijing Institute for General Artificial Intelligence']),
                         ['Beijing Institute for General Artificial Intelligence'])
        self.assertEqual(compact_institutions(['Beijing 100871, China', 'Department of Computer Science']), [])
        self.assertEqual(compact_institutions(['DexForce Technology Co., Ltd.']), ['DexForce Technology Co'])


if __name__ == '__main__':
    unittest.main()
