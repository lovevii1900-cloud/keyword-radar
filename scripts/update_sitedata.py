#!/usr/bin/env python3
"""
选词雷达 — 新站榜频道 SiteData 子源

数据：sitedata.dev/fastest-growing-websites（每月最快增长域名榜，
服务端渲染 HTML，免登录可读；不登录、不买付费版、不装插件）。
免费档只显示前 5 名（第 6 名起域名显示为 "Unlock more"），只取这 5 条。
流量数字是估算值（非实测），以 traffic_estimated 标记；榜单月份一般滞后
约 1 个月（以页面标题月份为准，如 2026-10）。
盗版/成人域名照实记录但打 flag，不作可做机会推荐。
"""
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from urllib.request import Request, urlopen

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(REPO_DIR, 'data.json')
BJ = timezone(timedelta(hours=8))

UA = {'User-Agent': 'keyword-radar/1.0 (+sitedata-channel)'}
PAGE_URL = 'https://sitedata.dev/fastest-growing-websites'

# 用于从“域名+标题+分类”混在一起的单元格里切出标题
CATEGORIES = [
    'News & Media', 'Developer Tools', 'Content Site', 'Brand Site',
    'Marketplace', 'Ecommerce', 'Education', 'Entertainment', 'Marketing',
    'Community', 'Directory', 'Publisher', 'Platform', 'Finance', 'Health',
    'Travel', 'Gaming', 'Tool', 'App', 'Agency', 'SaaS', 'AI',
    'Free', 'Freemium', 'Subscription', 'Affiliate Program',
]
DOMAIN_RE = re.compile(r'^([a-z0-9][a-z0-9.-]*\.[a-z]{2,})')
FLAG_HINTS = ['pirate', 'torrent', 'porn', 'xxx', 'hentai', 'nsfw']
MONTHS = {'January': '01', 'February': '02', 'March': '03', 'April': '04',
          'May': '05', 'June': '06', 'July': '07', 'August': '08',
          'September': '09', 'October': '10', 'November': '11', 'December': '12'}


def log(msg):
    print(f"[sitedata] {msg}", flush=True)


def fetch_page():
    req = Request(PAGE_URL, headers=UA)
    with urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', errors='ignore')


def split_title(cell_text, domain):
    """cell1 = 域名 + 标题 + 分类词连在一起；标题取域名之后、第一个分类词之前。"""
    rest = cell_text[len(domain):]
    cut = len(rest)
    for cat in CATEGORIES:
        i = rest.find(cat)
        if 0 <= i < cut:
            cut = i
    return rest[:cut].strip()


def table_titles(html):
    """从去标签后的文本行里取“域名 → 标题”映射：表头之后每行依次是
    排名、域名、标题……标题单独成行，比从 <td> 混串里切更准。"""
    import html as html_lib
    text = re.sub(r'<script.*?</script>', ' ', html, flags=re.S)
    text = re.sub(r'<style.*?</style>', ' ', text, flags=re.S)
    text = re.sub(r'<[^>]+>', '\n', text)
    lines = [html_lib.unescape(l.strip()) for l in text.split('\n') if l.strip()]
    titles = {}
    try:
        start = lines.index('Registration Date')
    except ValueError:
        return titles
    i = start + 1
    while i + 2 < len(lines):
        if lines[i].isdigit() and DOMAIN_RE.match(lines[i + 1] or ''):
            titles[lines[i + 1]] = lines[i + 2]
            i += 3
        else:
            i += 1
    return titles


def fetch_sitedata():
    """返回 (items, meta)；失败返回 (None, meta)。"""
    today = datetime.now(BJ).strftime('%Y-%m-%d')
    try:
        html = fetch_page()
    except Exception as e:
        log(f"fetch failed: {e}")
        return None, {'month': None, 'ok': False, 'url': PAGE_URL, 'error': str(e)[:200]}

    m_title = re.search(r'<title>([A-Za-z]+ \d{4}) — Live Fastest Growing Websites', html)
    if m_title:
        mon_name, year = m_title.group(1).split()
        month = f"{year}-{MONTHS.get(mon_name, '??')}"
    else:
        month = None
    meta = {'month': month, 'ok': True, 'url': PAGE_URL}

    # JSON-LD ItemList：前 5 名域名（权威顺序）
    ld_domains = []
    for m in re.finditer(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        if isinstance(d, dict) and d.get('@type') == 'ItemList':
            for el in d.get('itemListElement') or []:
                if isinstance(el, dict) and el.get('name'):
                    ld_domains.append(el['name'])
            break
    log(f"JSON-LD top domains: {ld_domains}")

    trs = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.S)
    titles = table_titles(html)
    items = []
    for tr in trs:
        tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)
        if len(tds) != 10:
            continue
        cells = [re.sub(r'<[^>]+>', '', c).replace('&amp;', '&').strip() for c in tds]
        if not cells[0].isdigit():
            continue
        rank = int(cells[0])
        m_dom = DOMAIN_RE.match(cells[1])
        if not m_dom:
            continue  # 免费档第 6 名起显示 "Unlock more"，到此为止
        domain = m_dom.group(1)
        if rank <= len(ld_domains) and ld_domains[rank - 1] != domain:
            log(f"warn: rank {rank} table domain {domain} != "
                f"JSON-LD {ld_domains[rank - 1]}; trusting table")
        title = titles.get(domain) or split_title(cells[1], domain)
        try:
            dr = int(cells[6])
        except ValueError:
            dr = None
        flag = ''
        if any(h in domain for h in FLAG_HINTS):
            flag = '盗版站，非可做机会'
        items.append({
            'source': 'sitedata',
            'kind': 'domain',
            'date': today,
            'month': month,
            'rank': rank,
            'term': re.sub(r'[^a-z0-9]+', '-', domain.lower()).strip('-'),
            'term_cn': domain,
            'domain': domain,
            'url': f'https://{domain}',
            'title': title,
            'desc': title,
            'traffic_oct': cells[2],
            'traffic_sep': cells[3],
            'traffic_growth': cells[4],
            'growth_rate': cells[5],
            'domain_rating': dr,
            'adsense_sites': cells[7],
            'ads_sites': cells[8],
            'reg_date': cells[9],
            'traffic_estimated': True,
            'flag': flag,
            'discovered': today,
        })
        log(f"#{rank} {domain} {cells[2]} ({cells[5]}) DR={dr} reg={cells[9]}"
            + (f" FLAG:{flag}" if flag else ''))
        if rank >= 5:
            break

    if not items:
        log("parsed 0 items — page format may have changed")
        return None, {'month': month, 'ok': False, 'url': PAGE_URL,
                      'error': 'no items parsed'}
    meta['visible_rows'] = len(items)
    return items, meta


def apply_to_data(data, items, meta):
    """把当日快照写进 channels.new_sites（替换本源旧条目，别的源不动）。"""
    ch = data['channels'].setdefault('new_sites', {
        'label': '新站榜', 'status': 'live', 'updated_at': '', 'sources': {}, 'items': []})
    ch.setdefault('label', '新站榜')
    ch.setdefault('sources', {})
    ch.setdefault('items', [])
    ch['items'] = [i for i in ch['items'] if i.get('source') != 'sitedata'] + items
    ch['sources']['sitedata'] = meta
    ch['status'] = 'live'
    ch['updated_at'] = datetime.now(BJ).isoformat()
    return len(items)


def main():
    log("Starting SiteData sub-source update")
    with open(DATA_PATH, encoding='utf-8') as f:
        data = json.load(f)
    items, meta = fetch_sitedata()
    if items is None:
        log(f"failed: {meta.get('error')}")
        return 1
    n = apply_to_data(data, items, meta)
    data['updated_at'] = datetime.now(BJ).isoformat()
    with open(DATA_PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"done: +{n} sitedata items, channel total "
        f"{len(data['channels']['new_sites']['items'])}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
