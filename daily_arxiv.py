import os
import re
import json
import arxiv
import yaml
import logging
import argparse
import datetime
import requests
import html
from pathlib import Path
from zoneinfo import ZoneInfo
from paper_affiliations import author_affiliations, enrich_affiliations, institution_cell, institution_row
import paper_pagination as pagination
from paper_filters import driving_exclusion_reason, filter_driving_papers
from robot_free_data import TOPIC as ROBOT_FREE_TOPIC, robot_free_data_evidence, collect_robot_free_papers

logging.basicConfig(format='[%(asctime)s %(levelname)s] %(message)s',
                    datefmt='%m/%d/%Y %H:%M:%S',
                    level=logging.INFO)

base_url = "https://arxiv.paperswithcode.com/api/v0/papers/"
github_url = "https://api.github.com/search/repositories"
arxiv_url = "https://arxiv.org/"

# Shared arxiv client. A generous delay and many retries make the job robust
# against arxiv's HTTP 429 rate limiting (which is aggressive for CI runners).
arxiv_client = arxiv.Client(
    page_size=100,
    delay_seconds=10.0,
    num_retries=10,
)

def load_config(config_file:str) -> dict:
    with open(config_file, encoding='utf-8') as f:
        config = yaml.safe_load(f)
    config['kv'] = {
        topic: build_query(definition['filters'], config.get('search_scope', ''))
        for topic, definition in config['keywords'].items()
    }
    for name in ('lookback_days', 'bootstrap_days', 'max_results'):
        if name in config and (not isinstance(config[name], int) or config[name] < 1):
            raise ValueError(f'{name} must be a positive integer')
    for name in ('affiliations_per_run', 'affiliation_max_seconds'):
        if name in config and (not isinstance(config[name], int) or config[name] < 0):
            raise ValueError(f'{name} must be a non-negative integer')
    pagination.validate_page_size(config.get('web_page_size', 50))
    if type(config.get('exclude_driving', False)) is not bool:
        raise ValueError('exclude_driving must be a boolean')
    excluded_ids = config.get('driving_excluded_ids', [])
    if not isinstance(excluded_ids, list) or any(not isinstance(value, str) or not re.fullmatch(r'\d{4}\.\d{4,5}', value) for value in excluded_ids):
        raise ValueError('driving_excluded_ids must be a list of unversioned arXiv IDs')
    for definition in config['keywords'].values():
        seeds = definition.get('seed_ids', [])
        if not isinstance(seeds, list) or len(seeds) > 50 or any(not isinstance(value, str) or not re.fullmatch(r'\d{4}\.\d{4,5}', value) for value in seeds):
            raise ValueError('seed_ids must contain at most 50 unversioned arXiv IDs')
    return config 


def build_query(filters, scope=''):
    """Search phrases in titles/abstracts, with explicit Boolean boundaries."""
    if not filters:
        raise ValueError('Every topic needs at least one search phrase')
    terms = []
    for term in filters:
        if not isinstance(term, str) or not term.strip() or '"' in term:
            raise ValueError(f'Invalid search phrase: {term!r}')
        terms.append(f'(ti:"{term.strip()}" OR abs:"{term.strip()}")')
    query = '(' + ' OR '.join(terms) + ')'
    return f'({scope}) AND {query}' if scope else query


def read_json(filename):
    path = Path(filename)
    if not path.exists():
        return {}
    content = path.read_text(encoding='utf-8')
    return json.loads(content) if content.strip() else {}


def write_json(filename, data):
    """Replace one complete JSON file atomically."""
    path = Path(filename)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def topic_slug(topic):
    return re.sub(r'[^a-z0-9-]', '', topic.lower().replace(' ', '-'))


def matching_terms(result, filters):
    """Verify phrases locally: arXiv stemming can conflate agentic and agent."""
    text = ' '.join(re.findall(r'\w+', f'{result.title} {result.summary}'.casefold()))
    matches = []
    for term in filters:
        phrase = ' '.join(re.findall(r'\w+', term.casefold()))
        if phrase and re.search(r'(?<!\w)' + re.escape(phrase) + r's?(?!\w)', text):
            matches.append(term)
    return matches


def window_start(config, status, now, new_topic=False):
    days = config.get('lookback_days', 14)
    if new_topic:
        days = max(days, config.get('bootstrap_days', 30))
    start = now.date() - datetime.timedelta(days=days)
    # Catch up after missed scheduled runs, while retaining an indexing overlap.
    if status.get('last_successful_fetch'):
        previous = datetime.datetime.fromisoformat(status['last_successful_fetch'])
        start = min(start, previous.date() - datetime.timedelta(days=1))
    return start

def get_authors(authors, first_author = False, last_author = False):
    output = str()
    if first_author:
        output = authors[0]
    elif last_author:
        output = authors[-1]
    else:
        output = ", ".join(str(author) for author in authors)
    return output
def sort_papers(papers):
    output = dict()
    keys = list(papers.keys())
    keys.sort(reverse=True)
    for key in keys:
        output[key] = papers[key]
    return output    
import requests

def get_code_link(qword:str) -> str:
    """
    This short function was auto-generated by ChatGPT. 
    I only renamed some params and added some comments.
    @param qword: query string, eg. arxiv ids and paper titles
    @return paper_code in github: string, if not found, return None
    """
    # query = f"arxiv:{arxiv_id}"
    query = f"{qword}"
    params = {
        "q": query,
        "sort": "stars",
        "order": "desc"
    }
    r = requests.get(github_url, params=params)
    results = r.json()
    code_link = None
    if results["total_count"] > 0:
        code_link = results["items"][0]["html_url"]
    return code_link


def extract_code_link(result):
    """Prefer a repository URL; otherwise keep a project URL from arXiv comments."""
    comments = result.comment or ""
    summary = result.summary or ""
    def urls(text):
        return [url.rstrip(".,;:)]}") for url in re.findall(r'https?://[^\s<>"\\]+', text)]
    for url in urls(comments) + urls(summary):
        if re.match(r"https?://(?:www\.)?github\.com/[^/\s]+/[^/\s]+", url, re.IGNORECASE):
            return url
    for url in urls(comments):
        if not re.match(r"https?://(?:www\.)?(?:arxiv\.org|export\.arxiv\.org|doi\.org)(?:/|$)", url, re.IGNORECASE):
            return url
    return None
  
def get_daily_papers(topic,query="slam", max_results=2, start_date=None,
                     end_date=None, metadata=None, filters=None, affiliations=None,
                     exclude_driving=False, driving_excluded_ids=(), paper_ids=None):
    """
    @param topic: str
    @param query: str
    @return paper_with_code: dict
    """
    # output 
    content = dict() 
    content_to_web = dict()
    if start_date is not None and paper_ids is None:
        end_date = end_date or datetime.datetime.now(datetime.timezone.utc).date()
        query = (f'({query}) AND submittedDate:'
                 f'[{start_date:%Y%m%d}0000 TO {end_date:%Y%m%d}2359]')
    search_engine = arxiv.Search(
        query = query,
        id_list = list(paper_ids or []),
        # One extra result detects truncation rather than silently losing papers.
        max_results = max_results + 1,
        sort_by = arxiv.SortCriterion.SubmittedDate
    )

    for index, result in enumerate(arxiv_client.results(search_engine)):
        if index >= max_results:
            raise RuntimeError(f"'{topic}' exceeded max_results={max_results}; increase the limit or narrow the date window")
        matched = matching_terms(result, filters) if filters is not None else []
        if filters is not None and not matched:
            continue
        if topic == ROBOT_FREE_TOPIC and not robot_free_data_evidence(result.title, result.summary):
            continue

        if exclude_driving:
            paper_key = re.sub(r'v\d+$', '', result.get_short_id())
            reason = driving_exclusion_reason(result.title, result.summary, paper_key, driving_excluded_ids)
            if reason:
                logging.info('Excluded driving paper %s from %s: %s', paper_key, topic, reason)
                if metadata is not None:
                    metadata[paper_key] = {**metadata.get(paper_key, {}),
                        'title': result.title, 'abstract': result.summary,
                        'url': arxiv_url + 'abs/' + paper_key, 'content_exclusion': reason}
                continue

        paper_id            = result.get_short_id()
        paper_title         = html.escape(result.title).replace('|', '&#124;').replace('\n', ' ')
        paper_url           = result.entry_id
        code_url            = base_url + paper_id #TODO
        paper_abstract      = result.summary.replace("\n"," ")
        paper_authors       = get_authors(result.authors)
        paper_first_author  = get_authors(result.authors,first_author = True)
        primary_category    = result.primary_category
        publish_time        = result.published.date()
        update_time         = result.updated.date()
        comments            = result.comment

        logging.debug(f"Time = {update_time} title = {paper_title} author = {paper_first_author}")

        # eg: 2108.09112v1 -> 2108.09112
        ver_pos = paper_id.find('v')
        if ver_pos == -1:
            paper_key = paper_id
        else:
            paper_key = paper_id[0:ver_pos]    
        paper_url = arxiv_url + 'abs/' + paper_key
        if affiliations is not None and not affiliations.get(paper_key, {}).get('institutions'):
            institutions = author_affiliations(result.authors)
            if institutions:
                affiliations[paper_key] = {
                    'institutions': institutions, 'source_url': paper_url,
                    'method': 'arxiv_api_author_affiliation', 'status': 'found',
                    'checked_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
        institutions_display = institution_cell(paper_key, affiliations or {})
        
        repo_url = extract_code_link(result)
        if metadata is not None:
            previous = metadata.get(paper_key, {})
            tags = list(dict.fromkeys(previous.get('topics', []) + [topic]))
            evidence = {**previous.get('matched_terms', {}), topic: matched}
            repo_url = repo_url or previous.get('code_url')
            metadata[paper_key] = {
                'title': result.title,
                'abstract': paper_abstract,
                'authors': [str(author) for author in result.authors],
                'published': result.published.isoformat(),
                'updated': result.updated.isoformat(),
                'categories': result.categories,
                'url': paper_url,
                'code_url': repo_url or previous.get('code_url'),
                'topics': tags,
                'matched_terms': evidence,
            }
        
        # TODO: not found, two more chances  
        # if not repo_url:
        #    repo_url = get_code_link(paper_title)
        #    if repo_url is None:
        #        repo_url = get_code_link(paper_key)
        
        # 根据是否有代码链接来生成 content
        if repo_url is not None:
            content[paper_key] = "|**{}**|**{}**|{}|[{}]({})|**[link]({})**|\n".format(
                   publish_time,paper_title,institutions_display,paper_key,paper_url,repo_url)
            content_to_web[paper_key] = "- {}, **{}**, {}, Paper: [{}]({}), Code: **[{}]({})**".format(
                   publish_time,paper_title,institutions_display,paper_url,paper_url,repo_url,repo_url)
        else:
            content[paper_key] = "|**{}**|**{}**|{}|[{}]({})|null|\n".format(
                   publish_time,paper_title,institutions_display,paper_key,paper_url)
            content_to_web[paper_key] = "- {}, **{}**, {}, Paper: [{}]({})".format(
                   publish_time,paper_title,institutions_display,paper_url,paper_url)

        # TODO: select useful comments
        comments = None
        if comments != None:
            content_to_web[paper_key] += f", {comments}\n"
        else:
            content_to_web[paper_key] += f"\n"

    data = {topic:content}
    data_web = {topic:content_to_web}
    return data,data_web 

def update_paper_links(filename, link_cache=None):
    """Refresh missing links from current arXiv metadata without replacing known links.

    Queries are batched and cached across topics and output files. Network
    failures propagate to Actions instead of reporting a successful empty run.
    """
    if link_cache is None:
        link_cache = {}
    with open(filename, encoding="utf-8") as stream:
        content = stream.read()
    json_data = json.loads(content) if content.strip() else {}
    missing_rows = []
    for papers in json_data.values():
        for paper_id, row in papers.items():
            # Split from the right so pipes in paper titles remain intact.
            columns = str(row).rsplit("|", 2)
            if len(columns) == 3 and columns[1].strip().lower() == "null":
                key = re.sub(r"v\d+$", "", paper_id)
                missing_rows.append((papers, paper_id, key, columns))
    pending = sorted({key for _, _, key, _ in missing_rows if key not in link_cache})
    for offset in range(0, len(pending), 100):
        batch = pending[offset:offset + 100]
        logging.info("Refreshing arXiv metadata for %d missing code links", len(batch))
        search = arxiv.Search(id_list=batch, max_results=len(batch))
        for result in arxiv_client.results(search):
            key = re.sub(r"v\d+$", "", result.get_short_id())
            link_cache[key] = extract_code_link(result)
        for key in batch:
            link_cache.setdefault(key, None)
    updated = 0
    for papers, paper_id, key, columns in missing_rows:
        link = link_cache.get(key)
        if link:
            papers[paper_id] = f"{columns[0]}|**[link]({link})**|{columns[2]}"
            updated += 1
    if updated:
        with open(filename, "w", encoding="utf-8") as stream:
            json.dump(json_data, stream)
    logging.info("Updated %d missing code-link entries in %s", updated, filename)
    return updated

def update_json_file(filename,data_dict):
    '''
    daily update json file using data_dict
    '''
    json_data = read_json(filename)
    
    # update papers in each keywords         
    for data in data_dict:
        for keyword in data.keys():
            papers = data[keyword]

            if keyword in json_data.keys():
                # A temporary absence of a code URL must not erase a known link.
                for paper_id, new_row in papers.items():
                    old_row = json_data[keyword].get(paper_id, '')
                    old_columns = old_row.rsplit('|', 2)
                    if new_row.endswith('|null|\n') and len(old_columns) == 3 and '[link]' in old_columns[1]:
                        papers[paper_id] = new_row[:-7] + '|' + old_columns[1] + '|\n'
                json_data[keyword].update(papers)
            else:
                json_data[keyword] = papers

    write_json(filename, json_data)
    
def json_to_md(filename,md_filename,
               task = '',
               to_web = False, 
               use_title = True, 
               use_tc = True,
               show_badge = True,
               use_b2t = True,
               topics = None,
               fetch_status = None,
               affiliations = None,
               page_size = 50,
               exclude_driving = False,
               driving_excluded_ids = (),
               metadata = None):
    """
    @param filename: str
    @param md_filename: str
    @return None
    """
    def pretty_math(s:str) -> str:
        ret = ''
        match = re.search(r"\$.*\$", s)
        if match == None:
            return s
        math_start,math_end = match.span()
        space_trail = space_leading = ''
        if math_start and s[math_start - 1] not in ' *': space_trail = ' '
        if math_end < len(s) and s[math_end] not in ' *': space_leading = ' '
        ret += s[:math_start] 
        ret += f'{space_trail}${match.group()[1:-1].strip()}${space_leading}' 
        ret += s[math_end:]
        return ret
  
    configured_topics = topics is not None
    topics = topics or {}
    affiliations = affiliations or {}
    fetch_status = fetch_status or {}
    if to_web:
        pagination.validate_page_size(page_size)
    page_root = Path(md_filename).parent / 'papers'
    generated_pages = set()
    timestamp = fetch_status.get('last_successful_fetch')
    fetched = datetime.datetime.fromisoformat(timestamp) if timestamp else datetime.datetime.now(datetime.timezone.utc)
    DateNow = fetched.astimezone(ZoneInfo('Asia/Shanghai')).date()
    DateNow = str(DateNow)
    DateNow = DateNow.replace('-','.')
    
    with open(filename,"r") as f:
        content = f.read()
        if not content:
            data = {}
        else:
            data = json.loads(content)

    if ROBOT_FREE_TOPIC in topics:
        # Include matching historical rows without changing their original topics.
        data = {**data, ROBOT_FREE_TOPIC: collect_robot_free_papers(data, metadata)}

    if exclude_driving:
        data, excluded = filter_driving_papers(data, metadata, driving_excluded_ids)
        logging.info('Driving exclusions from rendered topics: %s',
                     {topic: len(items) for topic, items in excluded.items()
                      if items and (not configured_topics or topic in topics)})

    # Explicit configuration controls visibility; retired topics stay archived.
    ordered_topics = list(topics) if configured_topics else list(data)
    groups = {}
    for keyword in ordered_topics:
        if keyword in topics or data.get(keyword):
            group = topics.get(keyword, {}).get('group', 'Other topics')
            groups.setdefault(group, []).append(keyword)

    # clean README.md if daily already exist else create it
    with open(md_filename,"w+") as f:
        pass

    # write data into README.md
    with open(md_filename,"a+") as f:

        if (use_title == True) and (to_web == True):
            f.write("---\n" + "layout: default\n" + "---\n\n")
        if to_web:
            f.write(pagination.web_assets())
        
        if show_badge == True:
            f.write(f"[![Contributors][contributors-shield]][contributors-url]\n")
            f.write(f"[![Forks][forks-shield]][forks-url]\n")
            f.write(f"[![Stargazers][stars-shield]][stars-url]\n")
            f.write(f"[![Issues][issues-shield]][issues-url]\n\n")    
                
        if use_title == True:
            #f.write(("<p align="center"><h1 align="center"><br><ins>CV-ARXIV-DAILY"
            #         "</ins><br>Automatically Update CV Papers Daily</h1></p>\n"))
            f.write("## Updated on " + DateNow + "\n")
        else:
            f.write("> Updated on " + DateNow + "\n")

        usage_url = './README.html#usage' if to_web else './docs/README.md#usage'
        f.write(f"> Usage instructions: [here]({usage_url})\n\n")
        if topics:
            f.write('研究方向与任务标签可交叉归类；以下是本站自定义专题，非 arXiv 官方学科分类。\n\n')
            f.write('历史记录保留；新抓取按机器人相关范围筛选。标签基于标题和摘要关键词，供进一步阅读筛选。\n\n')
            f.write('Institutions are extracted from paper affiliations. Up to two distinct institutions are shown in affiliation order; see "Source" for full affiliations. Unavailable affiliations are marked "Unconfirmed". Historical records are enriched gradually, without inferring affiliations from author names.\n\n')
        if to_web:
            f.write(f'各栏目每页 {page_size} 篇，首页展示各栏目的第 1 页；使用页码或“下一页”浏览历史论文。\n\n')
        if timestamp:
            f.write(f"最近成功抓取：{fetched.astimezone(ZoneInfo('Asia/Shanghai')):%Y-%m-%d %H:%M}（北京时间）。\n\n")

        #Add: table of contents
        if use_tc == True:
            for group, members in groups.items():
                f.write(f'**{group}**\n\n')
                for keyword in members:
                    label = topics.get(keyword, {}).get('label', keyword)
                    count = sum(value is not None for value in data.get(keyword, {}).values())
                    f.write(f'- [{label}](#{topic_slug(keyword)}) ({count})\n')
                f.write('\n')
        
        for keyword in ordered_topics:
            day_content = {key: value for key, value in data.get(keyword, {}).items() if value is not None}
            definition = topics.get(keyword, {})
            # the head of each part
            label = html.escape(definition.get('label', keyword))
            f.write(f'<h2 id="{topic_slug(keyword)}">{label}</h2>\n\n')
            if definition.get('description'):
                f.write(definition['description'] + '\n\n')
            ordered = sort_papers(day_content)
            if to_web:
                reading = pagination.reading_box(topic_slug(keyword), definition.get('label', keyword),
                                                ordered, page_size)
                f.write(reading)
            if not day_content:
                f.write('当前抓取范围内暂无匹配论文。\n\n')
                continue

            rows = [pretty_math(institution_row(value, paper_id, affiliations)).rstrip('\n') + '\n'
                    for paper_id, value in ordered.items()]
            if to_web:
                nav = pagination.navigation(topic_slug(keyword), 1, len(rows), page_size, from_home=True)
                f.write(nav)
                f.write(pagination.table_start(topic_slug(keyword)))

            if use_title == True :
                if to_web == False:
                    f.write("|Publish Date|Title|Institutions|PDF|Code|\n" + "|---|---|---|---|---|\n")
                else:
                    f.write("| Publish Date | Title | Institutions | PDF | Code |\n")
                    f.write("|:---------|:-----------------------|:---------|:------|:------|\n")

            for row in rows[:page_size] if to_web else rows:
                f.write(row)

            f.write(f"\n")
            if to_web:
                f.write(pagination.TABLE_END)
                f.write(nav)
                updated = (f"最近成功抓取：{fetched.astimezone(ZoneInfo('Asia/Shanghai')):%Y-%m-%d %H:%M}（北京时间）。"
                           if timestamp else '最近成功抓取时间尚未记录。')
                generated_pages.update(pagination.write_topic_pages(
                    page_root, topic_slug(keyword), definition.get('label', keyword),
                    definition.get('description', ''), rows, page_size, updated, reading=reading,
                ))
            
            #Add: back to top
            if use_b2t:
                top_info = f"#Updated on {DateNow}"
                top_info = top_info.replace(' ','-').replace('.','')
                f.write(f"<p align=right>(<a href={top_info.lower()}>back to top</a>)</p>\n\n")
            
        if show_badge == True:
            # we don't like long string, break it!
            f.write((f"[contributors-shield]: https://img.shields.io/github/"
                     f"contributors/Vincentqyw/cv-arxiv-daily.svg?style=for-the-badge\n"))
            f.write((f"[contributors-url]: https://github.com/Vincentqyw/"
                     f"cv-arxiv-daily/graphs/contributors\n"))
            f.write((f"[forks-shield]: https://img.shields.io/github/forks/Vincentqyw/"
                     f"cv-arxiv-daily.svg?style=for-the-badge\n"))
            f.write((f"[forks-url]: https://github.com/Vincentqyw/"
                     f"cv-arxiv-daily/network/members\n"))
            f.write((f"[stars-shield]: https://img.shields.io/github/stars/Vincentqyw/"
                     f"cv-arxiv-daily.svg?style=for-the-badge\n"))
            f.write((f"[stars-url]: https://github.com/Vincentqyw/"
                     f"cv-arxiv-daily/stargazers\n"))
            f.write((f"[issues-shield]: https://img.shields.io/github/issues/Vincentqyw/"
                     f"cv-arxiv-daily.svg?style=for-the-badge\n"))
            f.write((f"[issues-url]: https://github.com/Vincentqyw/"
                     f"cv-arxiv-daily/issues\n\n"))
                
    if to_web:
        pagination.prune_generated_pages(page_root, generated_pages)
    logging.info(f"{task} finished")

def demo(**config):
    # TODO: use config
    data_collector = []
    data_collector_web= []
    link_cache = {}
    status = read_json(config['status_path']) if config.get('status_path') else {}
    metadata = read_json(config['json_metadata_path']) if config.get('json_metadata_path') else {}
    archive = read_json(config['json_readme_path'])
    affiliation_path = config.get('json_affiliations_path')
    affiliations = read_json(affiliation_path) if affiliation_path else {}
    affiliation_only = config.get('update_affiliations', False)
    now = datetime.datetime.now(datetime.timezone.utc)
    topic_status = {}
    
    keywords = config['kv']
    max_results = config['max_results']
    publish_readme = config['publish_readme']
    publish_gitpage = config['publish_gitpage']
    publish_wechat = config['publish_wechat']
    show_badge = config['show_badge']
    content_filter = {
        'exclude_driving': config.get('exclude_driving', False),
        'driving_excluded_ids': config.get('driving_excluded_ids', []),
    }

    b_update = config['update_paper_links']
    logging.info(f'Update Paper Link = {b_update}')
    if not config['update_paper_links'] and not config.get('render_only') and not affiliation_only:
        logging.info(f"GET daily papers begin")
        for topic, keyword in keywords.items():
            logging.info(f"Keyword: {topic}")
            start = window_start(config, status, now, new_topic=topic not in archive)
            # Do not write ANY output unless every topic was fetched completely.
            data, data_web = get_daily_papers(
                topic, query=keyword, max_results=max_results,
                start_date=start, end_date=now.date(), metadata=metadata,
                filters=config['keywords'].get(topic, {}).get('filters'),
                affiliations=affiliations,
                **content_filter,
            )
            definition = config['keywords'].get(topic, {})
            missing_seeds = [paper_id for paper_id in definition.get('seed_ids', [])
                             if paper_id not in archive.get(topic, {}) and paper_id not in data[topic]]
            if missing_seeds:
                seed_data, seed_web = get_daily_papers(
                    topic, query='', paper_ids=missing_seeds, max_results=len(missing_seeds),
                    metadata=metadata, affiliations=affiliations, **content_filter,
                )
                data[topic].update(seed_data[topic])
                data_web[topic].update(seed_web[topic])
            data_collector.append(data)
            data_collector_web.append(data_web)
            topic_status[topic] = {'fetched': len(data[topic]), 'since': start.isoformat()}
            logging.info('Fetched %d papers for %s since %s', len(data[topic]), topic, start)
        logging.info(f"GET daily papers end")
        status = {'last_successful_fetch': now.isoformat(), 'topics': topic_status}

    if affiliation_path and not config.get('render_only') and not config['update_paper_links']:
        combined = {topic: dict(papers) for topic, papers in archive.items()}
        for data in data_collector:
            for topic, papers in data.items():
                combined.setdefault(topic, {}).update(papers)
        if content_filter['exclude_driving']:
            combined, _ = filter_driving_papers(combined, metadata, content_filter['driving_excluded_ids'])
        enrich_affiliations(
            combined, affiliations, topics=config['keywords'],
            limit=config.get('affiliations_per_run', 150),
            max_seconds=config.get('affiliation_max_seconds', 600),
            metadata=metadata,
        )
        write_json(affiliation_path, affiliations)

    # 1. update README.md file
    if publish_readme:
        json_file = config['json_readme_path']
        md_file   = config['md_readme_path']
        # update paper links
        if config['update_paper_links']:
            update_paper_links(json_file, link_cache)
        elif not config.get('render_only') and not affiliation_only:
            # update json data
            update_json_file(json_file,data_collector)
        # json data to markdown
        json_to_md(json_file,md_file, task ='Update Readme', \
            show_badge = show_badge, topics=config['keywords'], fetch_status=status, affiliations=affiliations,
            metadata=metadata, **content_filter)

    # 2. update docs/index.md file (to gitpage)
    if publish_gitpage:
        json_file = config['json_gitpage_path']
        md_file   = config['md_gitpage_path']
        # TODO: duplicated update paper links!!!
        if config['update_paper_links']:
            update_paper_links(json_file, link_cache)
        elif not config.get('render_only') and not affiliation_only:
            update_json_file(json_file,data_collector)
        json_to_md(json_file, md_file, task ='Update GitPage', \
            to_web = True, show_badge = show_badge, \
            use_tc=True, use_b2t=False, topics=config['keywords'], fetch_status=status, affiliations=affiliations,
            page_size=config.get('web_page_size', 50), metadata=metadata, **content_filter)

    # 3. Update docs/wechat.md file
    if publish_wechat:
        json_file = config['json_wechat_path']
        md_file   = config['md_wechat_path']
        # TODO: duplicated update paper links!!!
        if config['update_paper_links']:
            update_paper_links(json_file, link_cache)
        elif not config.get('render_only') and not affiliation_only:
            update_json_file(json_file, data_collector_web)
        json_to_md(json_file, md_file, task ='Update Wechat', \
            to_web=False, use_title= False, show_badge = show_badge,
            topics=config['keywords'], fetch_status=status, affiliations=affiliations,
            metadata=metadata, **content_filter)

    if topic_status:
        if config.get('json_metadata_path'):
            write_json(config['json_metadata_path'], metadata)
        if config.get('status_path'):
            write_json(config['status_path'], status)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--config_path',type=str, default='config.yaml',
                            help='configuration file path')
    parser.add_argument('--update_paper_links', default=False,
                        action="store_true",help='whether to update paper links etc.')
    parser.add_argument('--lookback_days', type=int, help='override the rolling fetch window for a backfill')
    parser.add_argument('--render_only', action='store_true', help='render existing archives without network requests')
    parser.add_argument('--update_affiliations', action='store_true', help='enrich institutions and render without fetching papers')
    parser.add_argument('--affiliation_limit', type=int, help='maximum institution lookups in this run')
    args = parser.parse_args()
    config = load_config(args.config_path)
    if sum((args.update_paper_links, args.render_only, args.update_affiliations)) > 1:
        parser.error('Choose only one of --update_paper_links, --render_only, --update_affiliations')
    config = {**config, 'update_paper_links':args.update_paper_links, 'render_only':args.render_only,
              'update_affiliations': args.update_affiliations}
    if args.affiliation_limit is not None:
        if args.affiliation_limit < 0:
            parser.error('--affiliation_limit must be non-negative')
        config['affiliations_per_run'] = args.affiliation_limit
    if args.lookback_days is not None:
        if args.lookback_days < 1:
            parser.error('--lookback_days must be a positive integer')
        config['lookback_days'] = args.lookback_days
    demo(**config)

    # Git commits and pushes are managed by the workflow after all outputs succeed.
