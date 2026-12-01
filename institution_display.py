"""Compact explicit affiliation text for display; preserve the original cache.

The vocabulary is learned only from names already present in the affiliation
cache. It locates names inside merged bylines, not affiliations of people.
Ambiguous prose is omitted rather than shown as a multi-institution paragraph.
"""

from functools import lru_cache
import re
import unicodedata


ROOT = re.compile(r'\b(?:universit\w*|institut\w*|college|academy|polytechnic|laborator\w*|labs?|research|robotics|technolog\w*|tech|inc|ltd|corporation|group|center|centre)\b|大学|研究院|研究所|公司|实验室', re.I)
SUBUNIT = re.compile(r'^(?:the\s+)?(?:department|dept\.?|school|faculty|division|research (?:group|section)|.*?key lab(?:oratory)?|.*?教育部重点实验室|.*?重点实验室)\b|^(?:学院|系|部门)', re.I)
COMPANY = re.compile(r'\b(?:google|microsoft|nvidia|deepmind|openai|meta|amazon|apple|tesla|huawei|tencent|bytedance|alibaba|baidu|samsung|toyota|bosch|siemens|xiaomi|agibot|xpeng|unitree|figure ai|physical intelligence|changan automobile)\b', re.I)
ADDRESS = re.compile(r'\b\d{4,}\b|\b(?:addressline|postcode|postal code|city|country|e-mail|ORCID)\s*[:=]', re.I)
LOCATIONS = {name.casefold() for name in (
    'China', 'PR China', 'PRC', 'USA', 'US', 'United States', 'UK', 'United Kingdom',
    'Germany', 'France', 'Italy', 'Austria', 'Switzerland', 'Singapore', 'Australia',
    'Canada', 'Japan', 'South Korea', 'Republic of Korea', 'Türkiye', 'Sweden',
    'Russian Federation', 'Hong Kong SAR', 'Beijing', 'Shanghai', 'Shenzhen',
    'Guangdong', 'Moscow', 'Vienna', 'Stockholm', 'CA', 'MA', 'NY', 'NJ', 'TX', 'WA',
)}
# These spellings are explicit names/campuses, not inferred postal addresses.
CAMPUS = {
    'University of California': {'Berkeley', 'Los Angeles', 'San Diego', 'Santa Barbara', 'Santa Cruz', 'Irvine', 'Davis', 'Riverside', 'Merced'},
    'University of Maryland': {'College Park', 'Baltimore County'},
    'The Chinese University of Hong Kong': {'Shenzhen'},
    'Harbin Institute of Technology': {'Shenzhen', 'Weihai'},
}
COMPOUND_NAMES = (
    'Institute for Computer Science, Artificial Intelligence and Technology (INSAIT)',
    'Institute of Automation, Chinese Academy of Sciences',
    'Institute of Computing Technology, Chinese Academy of Sciences',
    'Institute of Computing Technology, CAS',
)


def _prepare(value):
    value = unicodedata.normalize('NFKC', value).replace('’', "'")
    value = re.sub(r'\s+', ' ', value).strip()
    value = re.sub(r'\[\d+mm\]|\\calmregular', '', value)
    value = re.sub(r'\borganization\s*=\s*', '', value, flags=re.I)
    value = re.sub(r',?\s*(?:addressline|postcode|city|country)\s*=.*$', '', value, flags=re.I)
    value = re.sub(r'(?:Corresponding authors?|Project Page|E-mail|ORCID|Work partially done).*$', '', value, flags=re.I)
    value = re.sub(r'\band\s+(?:also\s+)?with\s+(?:the\s+)?', '', value, flags=re.I)
    value = re.sub(r'([\u4e00-\u9fff]{2,30}?大学)[\u4e00-\u9fff]{1,30}(?:学院|实验室|系)(?=[,，;；]|$)', r'\1', value)
    return value.strip(' ,.;')


def _parts(value):
    """Keep organizational commas/campus names, split affiliation separators."""
    protected = []
    names = list(COMPOUND_NAMES)
    for parent, campuses in CAMPUS.items():
        names.extend(f'{parent}, {campus}' for campus in campuses)
    for name in sorted(names, key=len, reverse=True):
        pattern = re.escape(name).replace(r'\ ', r'\s+')
        def protect(match):
            protected.append(match.group())
            return f';@@ORG{len(protected) - 1}@@;'
        value = re.sub(pattern, protect, value, flags=re.I)
    # Some cached HTML has lost the spacing between adjacent institutions.
    value = re.sub(r'\b(University|Institute|College|Academy)\s+(?=(?:[A-Z][\w\'-]*\s+){0,5}(?:University|Institute|Laboratory)\b)', r'\1;', value)
    value = re.sub(r'\s+and\s+(?=[A-Z]{2,}\b)', ';', value)
    # Do not split "Huazhong University of ..."; split a second prefix-style university.
    for match in list(re.finditer(r'\s+(?=University of\b)', value)):
        position = match.start()
        if re.search(r'\bUniversity\b', re.split(r'[;,]', value[:position])[-1]):
            value = value[:position] + ';' + value[position + 1:]
    for fragment in re.split(r'[;；,，]+', value):
        for index, name in enumerate(protected):
            fragment = fragment.replace(f'@@ORG{index}@@', name)
        fragment = fragment.strip(' .')
        if fragment:
            yield fragment


def _is_name(value):
    if not 2 <= len(value) <= 110 or value.casefold() in LOCATIONS:
        return False
    if SUBUNIT.search(value) or ADDRESS.search(value) or re.search(r'[@<>|=]|https?://', value):
        return False
    if value.casefold() in {'github', 'project page', 'code', 'research', 'university', 'institute',
                            'inc', 'ltd', 'co', 'corp', 'corporation', 'gmbh', 'ag', 'limited'}:
        return False
    # Reject concatenated parent names as a catalog entry.
    universities = re.findall(r'\buniversit\w*\b|大学', value, re.I)
    institutes = re.findall(r'\binstitut\w*\b|研究院|研究所', value, re.I)
    if len(universities) > 1 or len(institutes) > 1 or (universities and institutes):
        return False
    if (universities or institutes) and (COMPANY.search(value) or re.search(r'\b(?:Inc|Ltd|Corporation)\b', value, re.I)):
        return False
    if ROOT.search(value) or COMPANY.search(value):
        return True
    return bool(re.fullmatch(r'(?:[A-Z][A-Z0-9:-]{1,12}(?:\s*\([A-Za-z]+\))?|(?:TU|UC|CTU|ETH|LMU|UNC) [\w -]+|[A-Z][a-z]+[A-Z][A-Za-z]*)', value))


def _label(name):
    # An explicit acronym shortens a long formal name without inventing one.
    acronym = re.search(r'\(([A-Z][A-Z0-9:-]{1,10})\)$', name)
    if acronym and len(name) > 52:
        return acronym.group(1)
    return name


def _academic_parent(name):
    return bool(re.search(r'\buniversit\w*\b|大学|\bpolytechnic\b|Institute of (?:Science and )?Technology\b|^(?:TU |UC |CTU |ETH |LMU |UNC |KAIST$|KAUST$|MIT$|EPFL$|HKUST|NTU$|NUS$|RPTU$|POSTECH$)|^(?:King.s College London|Imperial College London)$', name, re.I))


def _parent(name):
    return bool(_academic_parent(name) or COMPANY.search(name)
                or name.casefold() in {value.casefold() for value in COMPOUND_NAMES}
                or re.search(r'\b(?:BIGAI|DLR|CNRS|CAS|DFKI|RIKEN|BAAI)\b|Chinese Academy of Sciences', name))


def _dependent_unit(name):
    if _parent(name):
        return False
    return bool(re.search(r'\b(?:labs?|laborator\w*|centers?|centres?|group|college for)\b|^Institute (?:of|for)\b|Controls? Institute\b|^Cognitive Robotics$', name, re.I))


@lru_cache(maxsize=8)
def _catalog(records):
    names = {part for raw in records for part in _parts(_prepare(raw)) if _is_name(part)}
    names.update(match.group() for raw in records for match in COMPANY.finditer(_prepare(raw)))
    # A compound entry containing two independently recorded names is not one organization.
    for candidate in list(names):
        shorter = sorted((name for name in names if len(name) < len(candidate) and name in candidate), key=len, reverse=True)
        covered = candidate
        matches = 0
        for name in shorter:
            if name in covered:
                covered = covered.replace(name, '\0', 1)
                matches += 1
        if matches > 1:
            names.discard(candidate)
    ordered = sorted(names, key=len, reverse=True)
    pattern = re.compile(r'(?<![A-Za-z])(?:' + '|'.join(map(re.escape, ordered)) + r')(?![a-z])') if ordered else None
    return pattern


def compact_institutions(values, catalog_records=()):
    """Resolve distinct parent names before applying the two-name limit."""
    records = tuple(dict.fromkeys((*catalog_records, *values)))
    pattern = _catalog(records)
    output, seen = [], set()
    for raw in values:
        value = _prepare(raw)
        if not value or pattern is None:
            continue
        # Commas usually express hierarchy; semicolons delimit independent bylines.
        for block in re.split(r'[;；]', value):
            names = [match.group() for match in pattern.finditer(block)]
            # Collapse explicitly co-listed departments/labs to their parent.
            if any(_parent(name) for name in names):
                names = [name for name in names if not _dependent_unit(name)]
            elif len(names) > 1:
                # A generic R&D centre followed by a named company is a unit.
                names = [name for name in names if not re.fullmatch(r'R&D (?:Center|Centre)', name, re.I)]
            for name in names:
                label = _label(name)
                key = re.sub(r'[^\w]+|\bthe\b', '', label.casefold())
                if key not in seen:
                    seen.add(key)
                    output.append(label)
    return output[:2]
