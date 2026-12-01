"""Explainable content exclusions shared by fetching and archive rendering.

Keep original archives intact. Do not classify from author affiliations, links,
generic `drive/driven`, robot navigation, or an isolated background example.
"""

import html
import re
import unicodedata


DOMAIN = re.compile(
    r'\b(?:(?:autonomous|automated|intelligent|end to end|agentic) driving|'
    r'self driving|driverless|(?:autonomous|automated|connected) (?:vehicles?|cars?|trucks?)|'
    r'automotive (?:perception|driving|navigation|radar|safety)|adas|robotaxis?|traffic signal control|road traffic|'
    r'pedestrian vehicle|vehicle to vehicle)\b|自动驾驶|智能驾驶|无人驾驶'
)
DRIVING = re.compile(r'\bdriving\b')
BENCHMARK = re.compile(r'\b(?:navsim\w*|bench2drive|alpasim|carla|nuscenes|waymo)\b')
STUDY = re.compile(r'\b(?:we|our|propose\w*|present\w*|introduce\w*|develop\w*|evaluat\w*|experiment\w*|outperform\w*)\b')
TASK = re.compile(r'\bdriving (?:polic\w*|models?|scenarios?|decisions?|simulat\w*|benchmark\w*|vl[am]s?|vision language|systems?|actions?|tasks?|dataset\w*|score\w*)\b')
ROBOT_FOCUS = re.compile(r'\b(?:humanoid|whole body|(?:robotic?|industrial|dexterous|bimanual) manipulation|robot interaction|robot navigation|motor control|legged|quadruped|locomotion)\b')


def normalized(text):
    text = html.unescape(unicodedata.normalize('NFKC', text or ''))
    text = re.sub(r'https?://\S+', '', text)
    text = ' '.join(re.findall(r'\w+', text.casefold()))
    # Autonomous chemistry/biology labs are robots, not road vehicles.
    text = re.sub(r'\b(?:self driving|autonomous) (?:\w+ ){0,3}(?:labs?|laborator(?:y|ies))\b', 'laboratory', text)
    return text


def driving_exclusion_reason(title, abstract='', paper_id='', excluded_ids=()):
    """Return evidence or None. Abstract-only evidence needs a study context."""
    if re.sub(r'v\d+$', '', paper_id) in excluded_ids:
        return 'manually verified driving paper'
    title = normalized(title)
    match = DOMAIN.search(title)
    if match:
        return f'title: {match.group()}'
    # A title about driving is strong evidence, except common causal wording.
    title = re.sub(r'\bdriving (?:progress|innovation|generalization|improvements?|robotic? manipulation|robot interaction)\b', '', title)
    if DRIVING.search(title) and (not ROBOT_FOCUS.search(title) or TASK.search(title)):
        return 'title: driving'
    if re.search(r'\bmotorized two wheelers\b', title) and 'traffic' in title:
        return 'title: motorized road traffic'
    abstract_text = normalized(abstract)
    evidence = list(DOMAIN.finditer(abstract_text))
    if len(evidence) >= 2:
        return 'abstract: repeated driving-domain evidence'
    # A single introductory mention is insufficient; inspect research sentences.
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', abstract or ''):
        sentence = normalized(sentence)
        if STUDY.search(sentence) and (DOMAIN.search(sentence) or TASK.search(sentence)):
            if not re.search(r'\b(?:such as|ranging from|unlike|in contrast to|exclude\w*|reject\w*|filter out)\b', sentence):
                return 'abstract: driving study or evaluation'
    if BENCHMARK.search(abstract_text) and DRIVING.search(abstract_text) and STUDY.search(abstract_text):
        return 'abstract: driving benchmark evaluation'
    return None


def archived_title(row):
    """Read only the title, including legacy literal pipes and missing Code."""
    paper_column = re.search(r'\|\[[^\]\n]*\]\(https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/[^)\n]+\)', row)
    if row.startswith('|') and paper_column:
        prefix, separator, _ = row[:paper_column.start()].rpartition('|')
        if separator and '|' in prefix[1:]:
            return prefix[1:].split('|', 1)[1].strip('* ')
    # Legacy wechat/list archive representation.
    match = re.match(r'- [^,]+, \*\*(.*?)\*\*,', row)
    return match.group(1) if match else ''


def filter_driving_papers(archive, metadata=None, excluded_ids=()):
    """Create a filtered view plus per-topic evidence; never mutate the input."""
    metadata = metadata or {}
    visible, excluded = {}, {}
    for topic, papers in archive.items():
        visible[topic], excluded[topic] = {}, {}
        for paper_id, row in papers.items():
            entry = metadata.get(re.sub(r'v\d+$', '', paper_id), {})
            title = entry.get('title') or archived_title(row or '')
            reason = driving_exclusion_reason(title, entry.get('abstract', ''), paper_id, excluded_ids)
            if row is not None and reason:
                excluded[topic][paper_id] = reason
            else:
                visible[topic][paper_id] = row
    return visible, excluded
