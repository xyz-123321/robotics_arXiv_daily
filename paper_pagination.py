"""Generate real static pages, without downloading the whole archive at once."""

import html
import re
from pathlib import Path


GENERATED_HEADER = '---\nlayout: default\ngenerated_by: robotics-arxiv-pagination\n---\n\n'
TABLE_END = '\n</div>\n\n'
TABLE_HEADER = '| Publish Date | Title | Institutions | PDF | Code |\n|:---|:---|:---|:---|:---|\n'


def validate_page_size(page_size):
    if type(page_size) is not int or page_size < 1:
        raise ValueError('web_page_size must be a positive integer')


def web_assets(prefix='./'):
    return (f'<link rel="stylesheet" href="{prefix}assets/pagination.css">\n'
            f'<script defer src="{prefix}assets/reading.js"></script>\n\n')


def table_start(slug):
    return (f'<div class="paper-table" data-topic="{html.escape(slug)}" '
            'role="region" aria-label="论文列表" tabindex="0" markdown="1">\n\n')


def reading_box(slug, label, ordered_ids, page_size):
    """One boundary per page lets the browser locate a saved ID after new arrivals."""
    validate_page_size(page_size)
    ids = list(ordered_ids)  # Same descending arXiv ID order as the rendered rows.
    ends = [ids[min(start + page_size, len(ids)) - 1]
            for start in range(0, len(ids), page_size)]
    return (f'<section class="reading-box" data-topic="{html.escape(slug)}" '
            f'aria-label="{html.escape(label)} 阅读记录" '
            f'data-page-ends="{html.escape(" ".join(ends))}" hidden></section>\n\n')


def navigation(slug, page, count, page_size, *, from_home=False):
    validate_page_size(page_size)
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug):
        raise ValueError(f'Invalid topic slug: {slug!r}')
    total = max(1, (count + page_size - 1) // page_size)
    if not 1 <= page <= total:
        raise ValueError('Page number outside the archive')
    start = (page - 1) * page_size + 1 if count else 0
    end = min(page * page_size, count)
    prefix = f'./papers/{slug}/' if from_home else './'

    def link(number, label, relation=''):
        rel = f' rel="{relation}"' if relation else ''
        return f'<a href="{prefix}page-{number}.html"{rel}>{label}</a>'

    controls = []
    if page > 1:
        controls.append(link(page - 1, '上一页', 'prev'))
    # Bounded page links even for very large archives, with first/last access.
    numbers = sorted({1, total, *range(max(1, page - 2), min(total, page + 2) + 1)})
    previous = 0
    for number in numbers:
        if previous and number > previous + 1:
            controls.append('<span class="page-gap">…</span>')
        controls.append(f'<span aria-current="page">{number}</span>' if number == page else link(number, number))
        previous = number
    if page < total:
        controls.append(link(page + 1, '下一页', 'next'))
    if from_home:
        controls.append(link(1, '进入栏目'))
    return (
        f'<p class="page-summary">共 {count} 篇 · 第 {page} / {total} 页 · '
        f'显示 {start}–{end} 篇 · 每页 {page_size} 篇</p>\n\n'
        '<nav class="paper-pagination" aria-label="论文分页">\n'
        + '\n'.join(controls) + '\n</nav>\n\n'
    )


def write_topic_pages(root, slug, label, description, rows, page_size, updated, *, reading):
    """Return owned output paths. Input rows are already escaped Markdown."""
    validate_page_size(page_size)
    # Validate before using the slug as a directory component.
    navigation(slug, 1, len(rows), page_size)
    directory = Path(root) / slug
    if Path(root).is_symlink() or directory.is_symlink():
        raise ValueError('Refusing to write generated pages through a symlink')
    directory.mkdir(parents=True, exist_ok=True)
    outputs = set()
    total = max(1, (len(rows) + page_size - 1) // page_size)
    for page in range(1, total + 1):
        path = directory / f'page-{page}.md'
        if path.is_symlink() or (path.exists() and not path.read_text(encoding='utf-8').startswith(GENERATED_HEADER)):
            raise ValueError(f'Refusing to overwrite a non-generated page: {path}')
        nav = navigation(slug, page, len(rows), page_size)
        content = GENERATED_HEADER + web_assets('../../')
        content += f'[返回首页栏目](../../index.html#{slug}) · [使用说明](../../README.html#usage)\n\n'
        content += f'<h1>{html.escape(label)}</h1>\n\n'
        if description:
            content += description + '\n\n'
        content += updated + '\n\n'
        content += 'Up to two distinct institutions are shown in affiliation order. See "Source" for full affiliations. Unavailable affiliations are marked "Unconfirmed".\n\n'
        content += reading + nav
        chunk = rows[(page - 1) * page_size:page * page_size]
        if chunk:
            content += table_start(slug) + TABLE_HEADER + ''.join(chunk) + TABLE_END
        else:
            content += '当前抓取范围内暂无匹配论文。\n\n'
        content += nav
        path.write_text(content, encoding='utf-8')
        outputs.add(path)
    return outputs


def prune_generated_pages(root, expected):
    """Remove only obsolete, marked generator outputs, never source archives."""
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Refusing to prune generated pages through a symlink')
    for path in root.glob('*/page-*.md'):
        if path in expected or path.is_symlink() or path.parent.is_symlink():
            continue
        if not re.fullmatch(r'page-[1-9][0-9]*\.md', path.name):
            continue
        if path.read_text(encoding='utf-8').startswith(GENERATED_HEADER):
            path.unlink()
