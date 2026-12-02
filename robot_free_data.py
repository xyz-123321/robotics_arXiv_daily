"""Human/portable data used for robot learning, not generic internet video.

This is a conservative, evidence-based topic gate, not an arXiv category or a
claim that the entire training pipeline uses zero robot demonstrations.
"""

import html
import re
import unicodedata

from paper_filters import archived_title


TOPIC = 'Robot-Free Data'
ROBOT = re.compile(r'\b(?:robots?|robotic|robotics|humanoid\w*|vla\w*|vision language action|dexterous (?:manipulation|polic\w*)|bimanual manipulation|contact rich manipulation)\b')
USE = re.compile(r'\b(?:learn\w*|train\w*|pretrain\w*|pre train\w*|co train\w*|cotraining|imitation|imitat\w*|polic(?:y|ies)|skill transfer|retarget\w*|teaching|data collection|demonstration collection)\b')
EGO = re.compile(r'\b(?:egocentric|ego centric|first person|ego exo)\b')
HUMAN_DATA = re.compile(r'\bhuman(?: hand| motion| tactile| contact| visual| multimodal| video| egocentric| whole body| loco manipulation| visuo tactile){0,3} (?:demonstrations?|data|recordings?|trajectories|motions?)\b|\bhuman to robot\b')
WEARABLE = re.compile(r'\b(?:gloves?|wearable\w*|wristbands?|motion capture|mocap|electromyograph\w*|emg|semg|human worn|body worn)\b')
PORTABLE = re.compile(r'\b(?:robot free|handheld|hand held|universal manipulation interface|umi)\b')
INDEPENDENT_HUMAN = re.compile(r'\b(?:human (?:hand|motion|tactile|contact|kinematic|whole body) (?:data|demonstrations?|trajectories|recordings?)|human and robot (?:demonstrations?|data)|tactile human|human to robot (?:skill transfer|data|retarget\w*|imitation))\b')
CAPTURE = re.compile(r'\b(?:demonstrations?|data|record\w*|collect\w*|captur\w*|human|tactile|forces?|contact|kinematic\w*)\b')
WEB = re.compile(r'\b(?:internet|youtube|web videos?|web scale videos?|unconstrained web|online videos?)\b')
TELEOP = re.compile(r'\b(?:teleoperat\w*|remote control|remotely control\w*)\b')
ANALYSIS = re.compile(r'\b(?:action recognition|activity recognition|gesture recognition|hand gesture tracking|action captioning|hand motion forecasting|pose estimation|depth estimation|hand motion reconstruction|hand kinematics|object reconstruction|point tracking|video question answering)\b')
MEDICAL = re.compile(r'\b(?:rehabilitation|prosthe\w*|stroke|patient\w*|physiology|diagnos\w*|medical monitoring|surgery|surgical)\b')
ROBOT_USE = re.compile(
    r'\b(?:robot(?:ic)?|humanoid|dexterous|visuomotor|vla|vision language action) (?:\w+ ){0,2}(?:polic(?:y|ies)|learning|skills?|pretraining)\b|'
    r'\b(?:learning|training|pretraining|imitation|retargeting|teaching)\b.{0,80}\b(?:robot\w*|humanoid\w*|dexterous manipulation|bimanual manipulation|contact rich manipulation|vision language action)\b|'
    r'\b(?:human to robot|cross embodiment) (?:skill |policy |motion )?transfer\b|'
    r'\bpolicies (?:\w+ ){0,4}robot actions\b'
)


def normalized(value):
    value = html.unescape(unicodedata.normalize('NFKC', value or ''))
    value = re.sub(r'https?://\S+', '', value)
    value = ' '.join(re.findall(r'\w+', value.casefold()))
    return re.sub(r'\b(?:without|no|not requiring|does not require) (?:any |additional |new |real )*human (?:demonstrations?|data)\b', '', value)


def robot_free_data_evidence(title, abstract=''):
    """Return source/use evidence, or [] when the intended data use is unclear."""
    title_text = normalized(title)
    text = normalized(f'{title} {abstract}')
    if not ROBOT.search(text) or not USE.search(text):
        return []
    portable = bool(PORTABLE.search(text) and CAPTURE.search(text))
    wearable = bool(WEARABLE.search(text) and CAPTURE.search(text))
    human = bool(HUMAN_DATA.search(text))
    independent_human = bool(INDEPENDENT_HUMAN.search(text))
    ego = bool(EGO.search(text) and (
        human or re.search(r'\b(?:human|hand object)\b|\bfrom (?:a |single |large scale )?(?:egocentric|ego centric|first person)\b|\b(?:egocentric|first person) (?:visuo |visual |tactile |bimanual ){0,3}demonstrations?\b', text)
    ))
    if not (portable or wearable or independent_human or ego):
        return []
    # Demand use in learning/control, not neural-network training for perception.
    title_use = bool(ROBOT_USE.search(title_text))
    interface_title = bool(PORTABLE.search(title_text) and 'data collection' in title_text and ROBOT.search(title_text))
    if not title_use and not interface_title:
        sentences = [normalized(s) for s in re.split(r'(?<=[.!?])\s+|\n+', abstract or '')]
        if not any(ROBOT_USE.search(s)
                   and re.search(r'\b(?:we|our|propose\w*|present\w*|demonstrat\w*|evaluat\w*|experiment\w*|improv\w*|enable\w*)\b', s)
                   and not re.search(r'\b(?:could|may|potential|future|such as|promis\w*)\b', s)
                   for s in sentences):
            return []
    # Web-video mining is outside this column, even if some videos are ego-view.
    if WEB.search(title_text):
        return []
    if WEB.search(text) and not (wearable or portable):
        # Keep explicit human capture, not a generic mention of an ego dataset.
        if not re.search(r'\b(?:we|our) (?:\w+ ){0,3}(?:collect|record|capture)\w* (?:\w+ ){0,8}(?:human|egocentric|demonstrations)\b', text):
            return []
    # A glove used only to teleoperate a robot does not provide robot-free data.
    if TELEOP.search(text) and not portable:
        independent = re.search(
            r'\b(?:from|on|using) (?:\w+ ){0,3}human (?:\w+ ){0,3}(?:demonstrations?|data|recordings?)\b|'
            r'\bhuman (?:\w+ ){0,3}(?:demonstrations?|data) (?:\w+ ){0,3}(?:transfer|retarget|co train|pretrain)\w*\b', text)
        if not independent:
            return []
    # Clinical devices and pure perception tasks need explicit robot-policy use.
    if MEDICAL.search(title_text) or ANALYSIS.search(title_text):
        if not re.search(r'\b(?:we|our) (?:\w+ ){0,5}(?:train|learn|improve|pretrain)\w* (?:\w+ ){0,5}(?:robot|robotic|humanoid) (?:polic\w*|skills?)\b', normalized(abstract)):
            return []
    # Broad relevance/future applications do not establish actual use of the data.
    if abstract and not (ROBOT.search(title_text) and USE.search(title_text)):
        sentences = [normalized(s) for s in re.split(r'(?<=[.!?])\s+|\n+', abstract)]
        if not any(ROBOT.search(s) and USE.search(s)
                   and not re.search(r'\b(?:could|may|potential|future work|future applications)\b', s)
                   for s in sentences):
            return []
    sources = [name for name, present in (
        ('egocentric human demonstrations', ego), ('wearable multimodal data', wearable),
        ('robot-free or handheld capture', portable), ('human-to-robot data transfer', independent_human),
    ) if present]
    return sources + ['robot learning or skill transfer']


def collect_robot_free_papers(archive, metadata=None):
    """Build a deduplicated cross-index without changing any source topic."""
    metadata = metadata or {}
    candidates = {}
    for papers in archive.values():
        for paper_id, row in papers.items():
            if row is not None:
                candidates.setdefault(paper_id, row)
    # Prefer the current arXiv row over older cross-listed versions.
    candidates.update({paper_id: row for paper_id, row in archive.get(TOPIC, {}).items() if row is not None})
    selected = {}
    for paper_id, row in candidates.items():
        entry = metadata.get(re.sub(r'v\d+$', '', paper_id), {})
        if robot_free_data_evidence(entry.get('title') or archived_title(row), entry.get('abstract', '')):
            selected[paper_id] = row
    return selected
