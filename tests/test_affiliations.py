import datetime
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

import daily_arxiv
import paper_affiliations as affiliations


NOW = datetime.datetime(2026, 11, 30, tzinfo=datetime.timezone.utc)
ROW = '|**2026-11-27**|**Example | title**|Someone Team|[2611.37948](https://arxiv.org/abs/2611.37948)|**[link](https://github.com/a/b)**|\n'


class AffiliationTests(unittest.TestCase):
    def test_display_keeps_only_first_two_distinct_institutions_without_mutating_evidence(self):
        cache = {'2611.00001': {
            'institutions': ['First University', 'First University', 'Second Labs', 'Third Institute'],
            'source_url': 'https://arxiv.org/html/2611.00001v1',
        }}
        before = json.dumps(cache)
        cell = affiliations.institution_cell('2611.00001v2', cache)
        self.assertEqual(cell, 'First University<br>Second Labs <small>[Source](https://arxiv.org/html/2611.00001v1)</small>')
        self.assertNotIn('Third Institute', cell)
        self.assertEqual(json.dumps(cache), before)

    def test_display_limit_applies_after_cleanup_and_ignores_empty_entries(self):
        cache = {'1': {'institutions': ['', 'MicrosoftCorresponding author:', 'Microsoft', 'Example University', 'Third Labs']}}
        self.assertEqual(affiliations.institution_cell('1', cache), 'Microsoft<br>Example University')

    def test_optional_api_affiliations_do_not_infer_from_author_names(self):
        authors = [SimpleNamespace(name='Jane Stanford'),
                   SimpleNamespace(affiliation=['Example University', 'Example University']),
                   SimpleNamespace(affiliation='Example Labs')]
        self.assertEqual(affiliations.author_affiliations(authors), ['Example University', 'Example Labs'])
        self.assertEqual(affiliations.author_affiliations(['Microsoft Person']), [])

    def test_daily_fetch_uses_api_institutions_and_keeps_author_metadata(self):
        author = daily_arxiv.arxiv.Result.Author('Jane Doe', affiliation=['Example University'])
        paper = SimpleNamespace(
            title='A VLA paper', summary='Robot policy', authors=[author], comment=None,
            entry_id='https://arxiv.org/abs/2611.00001v1', get_short_id=lambda: '2611.00001v1',
            published=NOW, updated=NOW, primary_category='cs.RO', categories=['cs.RO'],
        )
        cache, metadata = {}, {}
        with patch.object(daily_arxiv.arxiv_client, 'results', return_value=iter([paper])):
            data, _ = daily_arxiv.get_daily_papers('VLA', affiliations=cache, metadata=metadata)
        self.assertIn('Example University', data['VLA']['2611.00001'])
        self.assertNotIn('Jane Doe Team', data['VLA']['2611.00001'])
        self.assertEqual(metadata['2611.00001']['authors'], ['Jane Doe'])
        self.assertEqual(cache['2611.00001']['method'], 'arxiv_api_author_affiliation')

    def test_explicit_html_affiliations_strip_labels_and_deduplicate(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_personname">Jane Doe</span>
        <span class="ltx_role_affiliation"><span class="ltx_contact_name">Affiliation: </span>Example University</span>
        <span class="ltx_role_affiliation">Example Robotics<sup>†</sup><span>Corresponding authors</span></span>
        <span class="ltx_role_affiliation">Example University</span>
        </div><p>Other University funded this work.</p></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document), ['Example University', 'Example Robotics'])

    def test_nested_affiliation_nodes_do_not_crash_or_duplicate(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <div class="ltx_affiliation"><span class="ltx_role_affiliation">Example University</span></div>
        </div></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document), ['Example University'])

    def test_unstructured_byline_ignores_people_notes_and_body(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_personname">Alice Doe</span>  
        <span class="ltx_personname">Microsoft Research Asia  Peking University  Tsinghua University
        <br>Core Contributor Intern at MSRA Project Lead</span>
        <span class="ltx_note">Work done at Wrong University</span>
        </div><div class="ltx_abstract">We compare with Google and Fake University.</div>
        <section><span class="ltx_role_affiliation">Wrong Institute</span></section></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document),
                         ['Microsoft Research Asia', 'Peking University', 'Tsinghua University'])

    def test_email_domains_and_missing_html_stay_unknown(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_personname">Alice Stanford</span><br>alice@stanford.edu
        </div><p>Stanford University</p></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document), [])
        self.assertEqual(affiliations.extract_html_institutions('<p>University unavailable</p>'), [])
        self.assertEqual(affiliations.institution_cell('2611.00001', {}), 'Unconfirmed')

    def test_institution_metadata_is_supported(self):
        self.assertEqual(affiliations.extract_html_institutions(
            '<meta name="citation_author_institution" content="A*STAR">'), ['A*STAR'])

    def test_structured_multiple_institutions_keep_separators_and_drop_project_urls(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_role_affiliation">NVIDIA  KE:SAI  ELLIS Institute Tübingen  EPFL</span>
        <span class="ltx_role_affiliation">Stanford University<a href="https://example.github.io/project">example.github.io/project</a></span>
        </div></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document),
                         ['NVIDIA', 'KE:SAI', 'ELLIS Institute Tübingen', 'EPFL', 'Stanford University'])

    def test_affiliation_sentences_drop_person_names_and_email_addresses(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_role_affiliation">Alice and Bob are also with the Example University.
        <span class="ltx_font_typewriter">{alice,bob}@example.edu</span></span>
        </div></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document), ['Example University.'])
        malformed = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_personname">Danda Pani PaudelInstitute for Computer Science, Artificial Intelligence and Technology (INSAIT)Google</span>
        </div></article>'''
        self.assertEqual(affiliations.extract_html_institutions(malformed), [])

    def test_wrapped_department_address_and_contribution_suffix_are_not_separate_institutions(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_role_affiliation">Research Section<br>Example Institute<br>Gwangju, South Korea</span>
        <span class="ltx_role_affiliation">Center of Advanced Systems
        and Technologies (CAST), Example University</span>
        <span class="ltx_role_affiliation">University of Verona, ItalyEqual contribution</span>
        </div></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document), [
            'Research Section Example Institute Gwangju, South Korea',
            'Center of Advanced Systems and Technologies (CAST), Example University',
            'University of Verona, Italy',
        ])

    def test_author_names_in_malformed_affiliation_markup_are_not_institutions(self):
        document = '''<article class="ltx_document"><div class="ltx_authors">
        <span class="ltx_role_affiliation">Qiongjie Cui</span>
        <span class="ltx_role_affiliation">Co-advising.</span>
        <span class="ltx_personname">Alice Doe, Ning Ding Zhejiang University  Westlake University</span>
        </div></article>'''
        self.assertEqual(affiliations.extract_html_institutions(document, ['Alice Doe', 'Ning Ding', 'Qiongjie Cui']),
                         ['Zhejiang University', 'Westlake University'])

    def test_replaces_only_author_column_even_for_historical_pipe_titles(self):
        cache = {'2611.37948': {'institutions': ['Example University', 'Example Labs'],
                              'source_url': 'https://arxiv.org/html/2611.37948v1'}}
        rendered = affiliations.institution_row(ROW, '2611.37948', cache)
        expected = ROW.replace('Example | title', 'Example &#124; title')
        self.assertEqual(rendered, expected.replace('Someone Team', affiliations.institution_cell('2611.37948', cache)))
        self.assertEqual(affiliations.institution_row(ROW, '2611.37948', {}), expected.replace('Someone Team', 'Unconfirmed'))

    def test_historical_row_without_code_column_does_not_shift_the_title(self):
        row = '|**2025-10-22**|**[De|Re]constructing VLMs**|Author Team|[2510.19555](http://arxiv.org/abs/2510.19555)|\n'
        expected = row.replace('[De|Re]', '[De&#124;Re]').replace('Author Team', 'Unconfirmed')
        self.assertEqual(affiliations.institution_row(row, '2510.19555', {}), expected)

    def test_untrusted_institution_text_is_escaped_and_source_is_restricted(self):
        cache = {'1': {'institutions': ['<script>alert(1)</script> | [X](bad)'], 'source_url': 'javascript:alert(1)'}}
        rendered = affiliations.institution_cell('1', cache)
        self.assertNotIn('<script>', rendered)
        self.assertNotIn('|', rendered)
        self.assertNotIn('javascript:', rendered)
        self.assertEqual(rendered, affiliations.UNKNOWN)

    def test_cached_byline_notes_and_project_teams_are_cleaned_for_display(self):
        cases = {
            'Noetix RoboticsCorresponding authorsProject Page:': 'Noetix Robotics',
            'MicrosoftCorresponding author:': 'Microsoft',
            '\\calmregularHorizon Robotics HoloBrain Team': 'Horizon Robotics',
            'Robotics Foundation Model Team, XPENG': 'XPENG',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(affiliations.clean_institution(raw), expected)
                self.assertEqual(affiliations.institution_cell('1', {'1': {'institutions': [raw]}}), expected)

    def test_enrichment_deduplicates_cross_topics_and_preserves_positive_cache(self):
        cache = {'2611.00002': {'institutions': ['Keep University'], 'source_url': 'https://arxiv.org/abs/2611.00002'}}
        archive = {'VLA': {'2611.00001': ROW, '2611.00002': ROW}, 'Agentic Robotics': {'2611.00001': ROW},
                   'World Models': {'2611.00003': ROW}}
        fetch = Mock(return_value=(['New University'], 'https://arxiv.org/html/2611.00001'))
        stats = affiliations.enrich_affiliations(archive, cache, topics=['VLA', 'Agentic Robotics'], fetcher=fetch, now=NOW)
        fetch.assert_called_once_with('2611.00001')
        self.assertEqual(stats, {'attempted': 1, 'found': 1, 'errors': 0})
        self.assertEqual(cache['2611.00002']['institutions'], ['Keep University'])

    def test_negative_cache_and_limits_avoid_repeated_downloads(self):
        cache = {'2611.00003': {'institutions': [], 'status': 'not_found', 'checked_at': NOW.isoformat()}}
        archive = {'VLA': {key: ROW for key in ('2611.00001', '2611.00002', '2611.00003')}}
        fetch = Mock(return_value=([], 'https://arxiv.org/html/2611.00002'))
        affiliations.enrich_affiliations(archive, cache, topics=['VLA'], limit=1, fetcher=fetch, now=NOW)
        fetch.assert_called_once_with('2611.00002')
        self.assertEqual(cache['2611.00002']['status'], 'not_found')
        fetch.reset_mock()
        affiliations.enrich_affiliations(archive, cache, topics=['VLA'], limit=0, fetcher=fetch, now=NOW)
        fetch.assert_not_called()

    def test_rate_limiting_stops_without_erasing_existing_evidence(self):
        cache = {'2611.00001': {'institutions': ['Keep University']}}
        archive = {'VLA': {key: ROW for key in ('2611.00001', '2611.00002', '2611.00003')}}
        fetch = Mock(side_effect=affiliations.RateLimited('HTTP 429'))
        stats = affiliations.enrich_affiliations(archive, cache, topics=['VLA'], fetcher=fetch, now=NOW)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(stats['errors'], 1)
        self.assertEqual(cache['2611.00001']['institutions'], ['Keep University'])
        self.assertEqual(cache['2611.00003']['status'], 'error')

    def test_fetcher_uses_bounded_read_only_arxiv_requests(self):
        fetcher = affiliations.HtmlFetcher()
        response = Mock(status_code=200, headers={'Content-Type': 'text/html'})
        response.iter_content.return_value = [b'<meta name="citation_author_institution" content="Example University">']
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch.object(fetcher.session, 'get', return_value=response) as request:
            self.assertEqual(fetcher('2611.00001')[0], ['Example University'])
            self.assertEqual(request.call_args.args[0], 'https://arxiv.org/html/2611.00001')
            self.assertEqual(request.call_args.kwargs['timeout'], (10, 20))
        with self.assertRaises(ValueError):
            fetcher('../../private')

    def test_affiliation_only_and_offline_render_preserve_papers_and_fetch_time(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = dict(
                json_readme_path=str(root / 'papers.json'), json_gitpage_path=str(root / 'web.json'),
                md_readme_path=str(root / 'README.md'), md_gitpage_path=str(root / 'index.md'),
                json_metadata_path=str(root / 'metadata.json'), status_path=str(root / 'status.json'),
                json_affiliations_path=str(root / 'affiliations.json'),
                kv={'VLA': 'vla'}, keywords={'VLA': {'filters': ['VLA']}},
                max_results=100, publish_readme=True, publish_gitpage=True,
                publish_wechat=False, show_badge=False, update_paper_links=False,
                affiliations_per_run=10, affiliation_max_seconds=10,
            )
            for key in ('json_readme_path', 'json_gitpage_path'):
                Path(config[key]).write_text(json.dumps({'VLA': {'2611.37948': ROW}}))
            Path(config['json_metadata_path']).write_text('{"authors": "unchanged"}')
            Path(config['status_path']).write_text(json.dumps({'last_successful_fetch': NOW.isoformat()}))
            protected = {config[k]: Path(config[k]).read_bytes() for k in
                         ('json_readme_path', 'json_gitpage_path', 'json_metadata_path', 'status_path')}
            def enrich(archive, cache, **kwargs):
                cache['2611.37948'] = {'institutions': ['Example University']}
            with patch.object(daily_arxiv, 'enrich_affiliations', side_effect=enrich), \
                 patch.object(daily_arxiv.arxiv_client, 'results', side_effect=AssertionError('must not fetch papers')):
                daily_arxiv.demo(**config, update_affiliations=True)
            self.assertEqual(protected, {path: Path(path).read_bytes() for path in protected})
            for key in ('md_readme_path', 'md_gitpage_path'):
                rendered = Path(config[key]).read_text()
                self.assertIn('|Institutions|', rendered.replace(' ', ''))
                self.assertIn('Example University', rendered)
                self.assertNotIn('Someone Team', rendered)
            with patch.object(daily_arxiv, 'enrich_affiliations', side_effect=AssertionError('offline network')):
                daily_arxiv.demo(**config, render_only=True)


if __name__ == '__main__':
    unittest.main()
