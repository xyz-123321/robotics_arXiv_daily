"""Read institution names from paper bylines, never infer them from authors.

Only explicit institution metadata and the HTML author/affiliation block are
examined. Abstracts, citations, acknowledgements and email domains are not used.
Missing/ambiguous information stays unknown. No model or paid API is required.
"""

import datetime
import html
import logging
import re
import time

import requests
from bs4 import BeautifulSoup
from institution_display import compact_institutions


UNKNOWN = 'Unconfirmed'
PARSER_VERSION = 1
PAPER_ID = re.compile(r'(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?$')
# These words only recognize text already printed in an author block; they do
# not map authors, domains, projects or abbreviations to guessed affiliations.
ORGANIZATION = re.compile(
    r'\b(?:universit\w*|institut\w*|college|school|department|laborator\w*|labs?'
    r'|academy|research|centre|center|robotics|technolog\w*|tech\.?|inc\.?|ltd\.?'
    r'|gmbh|google|microsoft|nvidia|deepmind|openai|meta|amazon|apple|tesla'
    r'|huawei|tencent|bytedance|alibaba|baidu|samsung|toyota|bosch|siemens'
    r'|unitree|agibot|figure\s+ai|physical\s+intelligence|allen\s+ai'
    r'|MIT|CMU|EPFL|ETH\s+Z[üu]rich|KAIST|UCL|NUS|NTU|HKUST|USTC|SJTU|INRIA|CNRS)\b'
    r'|大学|学院|研究院|研究所|实验室|公司', re.IGNORECASE,
)
NON_AFFILIATION = re.compile(
    r'\b(?:equal contribution|contributed equally|corresponding author|project lead'
    r'|core contributor|intern at|work (?:was )?done|supported by|funded by)\b', re.I,
)


def clean_institution(value, explicit=False):
    """Clean a byline fragment; reject prose, URLs, email and author-only text."""
    value = re.sub(r'\s+', ' ', value).strip()
    value = value.replace('\\calmregular', '')
    value = re.sub(r'(?:Corresponding authors?|Project Page):?.*$', '', value, flags=re.I).strip()
    value = re.sub(r'^(?:Affiliation|Address):\s*', '', value, flags=re.I)
    value = re.sub(r'^.*?\b(?:is|are)\s+(?:also\s+)?with\s+(?:the\s+)?', '', value, flags=re.I)
    value = re.sub(r'\s*[†‡*]*\s*Corresponding authors?\.?$', '', value, flags=re.I)
    value = re.sub(r'\s*(?:Equal contribution|Contributed equally)\.?$', '', value, flags=re.I)
    value = re.sub(r'\s+and\s*$', '', value)
    value = re.sub(r',\s*\.$', '.', value)
    value = re.sub(r'^[\s\d¹²³⁴⁵⁶⁷⁸⁹⁰*,;:†‡§¶※✉]+', '', value).strip(' ,;')
    value = re.sub(r'^and\s+', '', value)
    value = re.sub(r'[\s†‡*]+$', '', value)
    # Keep the explicitly named parent institution, not a named project team.
    value = re.sub(r'^.*?\bTeam,\s*', '', value)
    parent = re.match(r'^(.+?\b(?:Robotics|University|Institute|Research))\s+.+\s+Team$', value)
    if parent:
        value = parent.group(1)
    value = re.sub(r'\s+Team$', '', value)
    if not 2 <= len(value) <= 220 or '@' in value or '://' in value or not re.search(r'[^\W\d_]', value):
        return None
    # Some broken HTML fuses the final author's name directly to an institution.
    # Do not try to guess where the name ends in such a malformed byline.
    if re.search(r'[a-z](?:Institute|University|College|Google|Microsoft)', value):
        return None
    if re.search(r'\b[\w.-]+\.(?:com|org|edu|io|net)/', value):
        return None
    if NON_AFFILIATION.search(value) or re.search(r'co[- ](?:advis|supervis)', value, re.I) or len(value.split()) > 30:
        return None
    short_brand = re.search(r'\b(?:[A-Z]{2,}[A-Z0-9:-]*|[A-Z][a-z]+[A-Z][A-Za-z]*)\b', value)
    if not explicit and not (ORGANIZATION.search(value) or (short_brand and len(value.split()) <= 8)):
        return None
    return value


def unique_institutions(values):
    output, seen = [], set()
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            output.append(value)
    return output


def author_affiliations(authors):
    """arxiv.py exposes optional author affiliation fields in recent versions."""
    values = []
    for author in authors:
        affiliations = getattr(author, 'affiliation', []) or []
        if isinstance(affiliations, str):
            affiliations = [affiliations]
        for item in affiliations:
            value = clean_institution(item, explicit=True)
            if value:
                values.append(value)
    return unique_institutions(values)


def extract_html_institutions(document, author_names=()):
    soup = BeautifulSoup(document, 'html.parser')
    names = list(author_names)
    names.extend(node.get('content', '') for node in soup.select('meta[name="citation_author"]'))
    # Names are used only to REMOVE people from malformed bylines, not to infer
    # an employer. Group authors that are themselves organizations are retained.
    names = [name for name in names if len(name.split()) >= 2 and not ORGANIZATION.search(name)]
    def remove_people(text):
        for name in sorted(names, key=len, reverse=True):
            text = re.sub(r'(?<!\w)' + re.escape(name) + r'(?=$|\W|Institute|University|College|Google)', ' ', text)
        return text
    values = []
    for node in soup.select('meta[name="citation_author_institution"]'):
        value = clean_institution(node.get('content', ''), explicit=True)
        if value:
            values.append(value)

    article = soup.select_one('article.ltx_document')
    if article is None:
        return unique_institutions(values)
    blocks = article.select('.ltx_authors')
    for block in blocks:
        # Preserve explicit affiliation structures even for names without a
        # recognizable university/company keyword.
        for node in block.select('.ltx_role_affiliation, .ltx_affiliation'):
            if node.name is None:
                continue
            fragment = BeautifulSoup(str(node), 'html.parser')
            for mark in fragment.select('sup, math, .ltx_note_mark, .ltx_contact_name, script, style'):
                if mark.name is not None:
                    mark.decompose()
            for mark in fragment.select('a, .ltx_font_typewriter'):
                if mark.name is None:
                    continue
                if '@' in mark.get_text() or re.search(r'\b[\w.-]+\.(?:com|org|edu|io|net)/', mark.get_text()):
                    mark.decompose()
            for mark in fragment.select('br'):
                # A structured affiliation often wraps department, institution
                # and postal address onto separate lines; keep them together.
                mark.replace_with(' ')
            raw = re.sub(r'[ \t]*[\r\n]+[ \t]*', ' ', remove_people(fragment.get_text()))
            raw = re.sub(r'[\u2002-\u200a\u3000]+| {2,}', '\u241e', raw)
            for part in re.split(r'[\u241e;]+|(?<=\.)\s+and\s+', raw):
                value = clean_institution(part)
                if value:
                    values.append(value)
            node.decompose()

        for node in block.select('sup, math, .ltx_note, script, style, .ltx_role_email'):
            node.decompose()
        # A normal person-name element must not leak into affiliation text.
        # Some LaTeX styles put the institution line in a person-name element,
        # so retain those only when they contain organization indicators.
        for node in block.select('.ltx_personname'):
            if not ORGANIZATION.search(node.get_text(' ', strip=True)):
                node.decompose()
        for node in block.select('br'):
            node.replace_with('\u241e')
        raw = remove_people(block.get_text())
        # Source line wraps are spaces; explicit line breaks, quad spacing,
        # affiliation-number markers and semicolons separate institutions.
        raw = re.sub(r'[ \t]*[\r\n]+[ \t]*', ' ', raw)
        raw = re.sub(r'[\u2002-\u200a\u3000]+| {2,}', '\u241e', raw)
        raw = re.sub(r'(?<!\w)[¹²³⁴⁵⁶⁷⁸⁹]+', '\u241e', raw)
        for fragment in re.split(r'[\u241e;]+', raw):
            value = clean_institution(fragment)
            if value:
                values.append(value)
    return unique_institutions(values)


def institution_cell(paper_id, cache):
    entry = cache.get(re.sub(r'v\d+$', '', paper_id), {})
    values = tuple(filter(None, (
        clean_institution(value, explicit=True) for value in entry.get('institutions', [])
    )))
    catalog = tuple(value for item in cache.values() for value in item.get('institutions', []) if isinstance(value, str))
    institutions = compact_institutions(values, catalog)
    if not institutions:
        return UNKNOWN
    # Escape Markdown/HTML metacharacters from externally supplied bylines.
    def escape(value):
        text = html.escape(value).replace('|', '&#124;').replace('\n', ' ')
        return re.sub(r'([\\\[\]*_`])', r'\\\1', text)
    # Keep the full evidence in the cache; only shorten the displayed column.
    # Source order is stable and does not imply a ranking of contributions.
    label = '<br>'.join(escape(value) for value in institutions[:2])
    source = entry.get('source_url', '')
    if re.fullmatch(r'https://arxiv\.org/(?:html|abs)/[A-Za-z0-9./-]+', source):
        label += f' <small>[Source]({source})</small>'
    return label


def institution_row(row, paper_id, cache):
    # Locate the paper column: some legacy rows omit Code, and some titles
    # contain literal pipes. Counting delimiters from either end corrupts them.
    paper_column = re.search(r'\|\[[^\]\n]*\]\(https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/[^)\n]+\)', row)
    if row.startswith('|') and paper_column:
        prefix, separator, _ = row[:paper_column.start()].rpartition('|')
        if separator and '|' in prefix[1:]:
            date, title = prefix[1:].split('|', 1)
            prefix = '|' + date + '|' + title.replace('|', '&#124;')
            return prefix + '|' + institution_cell(paper_id, cache) + row[paper_column.start():]
    return row


class RateLimited(requests.RequestException):
    pass


class HtmlFetcher:
    """One connection, bounded downloads, and at least 3 seconds between calls."""
    def __init__(self, delay=3.2, metadata=None):
        self.session = requests.Session()
        self.session.headers['User-Agent'] = 'robotics-arxiv-daily/1.0 (paper affiliation indexing)'
        self.delay = max(3.0, delay)
        self.last_request = None
        self.metadata = metadata or {}

    def __call__(self, paper_id):
        if not PAPER_ID.fullmatch(paper_id):
            raise ValueError('Invalid arXiv ID')
        if self.last_request is not None:
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        url = 'https://arxiv.org/html/' + paper_id
        with self.session.get(url, timeout=(10, 20), stream=True, allow_redirects=False) as response:
            if response.status_code in (403, 429):
                raise RateLimited(f'arXiv returned HTTP {response.status_code}; stop enrichment')
            if response.status_code == 404:
                return [], url
            response.raise_for_status()
            if 300 <= response.status_code < 400:
                return [], url
            if 'html' not in response.headers.get('Content-Type', '').lower():
                raise requests.RequestException('Expected arXiv HTML')
            chunks, size = [], 0
            started = time.monotonic()
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > 5 * 1024 * 1024 or time.monotonic() - started > 45:
                    raise requests.RequestException('HTML download exceeded safety limit')
                chunks.append(chunk)
        names = self.metadata.get(paper_id, {}).get('authors', [])
        return extract_html_institutions(b''.join(chunks).decode('utf-8', errors='replace'), names), url


def enrich_affiliations(archive, cache, *, topics, limit=150, max_seconds=600,
                        fetcher=None, now=None, metadata=None):
    """Prioritize unseen recent papers; cache failures without erasing evidence."""
    if limit < 0:
        raise ValueError('Affiliation limit must be non-negative')
    now = now or datetime.datetime.now(datetime.timezone.utc)
    ids = {re.sub(r'v\d+$', '', key) for topic in topics for key in archive.get(topic, {})}
    pending = []
    for paper_id in sorted(ids, reverse=True):
        if not PAPER_ID.fullmatch(paper_id):
            continue
        previous = cache.get(paper_id, {})
        if previous.get('institutions'):
            continue
        if previous.get('checked_at'):
            checked = datetime.datetime.fromisoformat(previous['checked_at'])
            retry_days = 1 if previous.get('status') == 'error' else 30
            if now - checked < datetime.timedelta(days=retry_days):
                continue
        pending.append(paper_id)
    # Never-attempted older papers must not starve behind repeated misses.
    pending.sort(key=lambda key: bool(cache.get(key)))
    fetcher = fetcher or HtmlFetcher(metadata=metadata)
    started = time.monotonic()
    attempted = found = errors = 0
    for paper_id in pending[:limit]:
        if time.monotonic() - started >= max_seconds:
            break
        attempted += 1
        try:
            institutions, source = fetcher(paper_id)
            cache[paper_id] = {
                'institutions': institutions, 'source_url': source,
                'method': 'arxiv_html_byline',
                'status': 'found' if institutions else 'not_found',
                'checked_at': now.isoformat(), 'parser_version': PARSER_VERSION,
            }
            found += bool(institutions)
            logging.info('Institutions %s: %s', paper_id, '; '.join(institutions) or UNKNOWN)
        except requests.RequestException as error:
            errors += 1
            cache[paper_id] = {
                **cache.get(paper_id, {}), 'status': 'error',
                'checked_at': now.isoformat(), 'error': str(error)[:300],
            }
            logging.warning('Institution lookup failed for %s: %s', paper_id, error)
            if isinstance(error, RateLimited) or errors >= 3:
                break
    logging.info('Institution enrichment: attempted=%d, found=%d, errors=%d, remaining=%d',
                 attempted, found, errors, len(pending) - attempted)
    return {'attempted': attempted, 'found': found, 'errors': errors}
