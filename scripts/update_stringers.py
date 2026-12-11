#!/usr/bin/env python3
"""
选词雷达 — 新站榜频道 Stringers 子源

数据：stringers.io/index.md（站方给 agent 用的 Markdown 版首页，每天更新，
免登录可读；不登录、不买付费版、不装插件）。
取：今日主赛道（1 条）、其余赛道（3 条）、今日早鸟（首页展示的前 5 款）。
每条带来源、日期、排名/数值、链接。

注意：Stringers 是 App 维度的榜（找品类/赛道用），不是网站关键词；
进新站榜 channel 只做“每天看什么在涨”，不直接派生建站任务。
页面里附带的 skill 安装命令是站方推广文案，本脚本只解析榜单数据，
不执行、不安装其中提到的任何命令。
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

UA = {'User-Agent': 'keyword-radar/1.0 (+stringers-channel)'}
INDEX_MD = 'https://stringers.io/index.md'
BASE_URL = 'https://stringers.io/'

MAX_EARLY_BIRDS = 5


def log(msg):
    print(f"[stringers] {msg}", flush=True)


def slugify(name, fallback):
    s = re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-')
    return s or fallback


def fetch_md():
    req = Request(INDEX_MD, headers=UA)
    with urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', errors='ignore')


def fetch_stringers():
    """返回 (items, meta)；失败返回 (None, meta)。items 为当日榜单快照。"""
    today = datetime.now(BJ).strftime('%Y-%m-%d')
    try:
        md = fetch_md()
    except Exception as e:
        log(f"fetch failed: {e}")
        return None, {'date': None, 'ok': False, 'url': BASE_URL, 'error': str(e)[:200]}
    m_date = re.search(r'数据(\d{4}-\d{2}-\d{2})', md)
    data_date = m_date.group(1) if m_date else today
    meta = {'date': data_date, 'ok': True, 'url': BASE_URL}
    items = []

    # ---- 今日主赛道 ----
    m_main = re.search(r'今日主赛道\s+([^\n]+)\n(.*?)(?=### 今日早鸟)', md, re.S)
    if m_main:
        track_name = m_main.group(1).strip()
        block = m_main.group(2)
        m_title = re.search(r'## \[(.+?)\]\((.+?)\)', block)
        title = m_title.group(1).strip() if m_title else ''
        url = m_title.group(2).strip() if m_title else BASE_URL + 'appdb/'
        desc = ''
        if m_title:
            rest = block[m_title.end():].strip().split('\n')
            desc = next((l.strip() for l in rest if l.strip()), '')
        m_lead = re.search(r'\*\*(\$[\d.]+K)/月\*\*\s*领头\s+(\S+)\s*月收入', block)
        m_mk = re.search(r'\*\*(\d+)\s*/\s*(\d+)\s*家\*\*\s*已经赚钱', block)
        top_apps = [{'name': n.strip(), 'revenue': f'${r}/月', 'url': u.strip()}
                    for n, r, u in re.findall(r'\[([^\]]+?)\s+\$([\d.]+K)\]\(([^)]+)\)', block)]
        # term 用赛道波次 id（如 #wave/play_com.plaicin.app），中文名做 slug 会丢信息
        m_wave = re.search(r'#(wave/[A-Za-z0-9_.]+)', url)
        term = (re.sub(r'[^a-z0-9]+', '-', m_wave.group(1)).strip('-')
                if m_wave else 'main-track')
        items.append({
            'source': 'stringers',
            'kind': 'track',
            'date': data_date,
            'term': term,
            'term_cn': track_name,
            'title': title,
            'desc': desc,
            'url': url,
            'revenue_monthly': f"{m_lead.group(1)}/月" if m_lead else '',
            'leader': m_lead.group(2) if m_lead else '',
            'makers': int(m_mk.group(2)) if m_mk else None,
            'earning': int(m_mk.group(1)) if m_mk else None,
            'top_apps': top_apps,
            'discovered': today,
        })
        log(f"main track: {track_name} leader={m_lead.group(2) if m_lead else '?'} "
            f"{m_lead.group(1) if m_lead else ''}")

    # ---- 其余赛道 ----
    n_other = 0
    for m in re.finditer(
            r'(\d+) 家做 · (\d+) 家赚钱 \$([\d.]+K)/月\s*\n\s*\n### (.+?)\n\s*\n(.+?)\n\s*\n(.+?) · (.+?) \*\*进赛道详情',
            md):
        makers, earning, rev, title, desc, leaders_a, leaders_b = m.groups()
        n_other += 1
        items.append({
            'source': 'stringers',
            'kind': 'track',
            'date': data_date,
            'term': f'track-{n_other}',
            'term_cn': title.strip(),
            'title': title.strip(),
            'desc': desc.strip(),
            'url': BASE_URL + 'appdb/#waves',
            'revenue_monthly': f'${rev}/月',
            'leader': '',
            'makers': int(makers),
            'earning': int(earning),
            'top_apps': [{'name': leaders_a.strip()}, {'name': leaders_b.strip()}],
            'discovered': today,
        })
    log(f"other tracks: {sum(1 for i in items if i['kind'] == 'track') - (1 if m_main else 0)}")

    # ---- 今日早鸟 ----
    m_early = re.search(r'### 今日早鸟.*?(?=\[全部 \d+ 款早鸟)', md, re.S)
    if m_early:
        m_total = re.search(r'早鸟库共 (\d+) 款', m_early.group(0))
        meta['early_bird_total'] = int(m_total.group(1)) if m_total else None
        birds = re.findall(
            r'^(.+?) 上架 (\d+) 天\s*\n\s*\n(.+?)\n\s*\n\$([\d.]+K) 月收入',
            m_early.group(0), re.M)
        for i, (name, days, desc, rev) in enumerate(birds[:MAX_EARLY_BIRDS]):
            name = name.strip()
            items.append({
                'source': 'stringers',
                'kind': 'early_bird',
                'date': data_date,
                'term': slugify(name, f'early-bird-{i + 1}'),
                'term_cn': name,
                'title': name,
                'desc': desc.strip(),
                'url': BASE_URL + 'appdb/#early',
                'revenue_monthly': f'${rev}/月',
                'days_since_launch': int(days),
                'discovered': today,
            })
        log(f"early birds: {len(birds[:MAX_EARLY_BIRDS])} (total pool {meta['early_bird_total']})")

    if not items:
        log("parsed 0 items — page format may have changed")
        return None, {'date': data_date, 'ok': False, 'url': BASE_URL,
                      'error': 'no items parsed'}
    return items, meta


def apply_to_data(data, items, meta):
    """把当日快照写进 channels.new_sites（替换本源旧条目，别的源不动）。"""
    ch = data['channels'].setdefault('new_sites', {
        'label': '新站榜', 'status': 'live', 'updated_at': '', 'sources': {}, 'items': []})
    ch.setdefault('label', '新站榜')
    ch.setdefault('sources', {})
    ch.setdefault('items', [])
    ch['items'] = [i for i in ch['items'] if i.get('source') != 'stringers'] + items
    ch['sources']['stringers'] = meta
    ch['status'] = 'live'
    ch['updated_at'] = datetime.now(BJ).isoformat()
    return len(items)


def main():
    log("Starting Stringers sub-source update")
    with open(DATA_PATH, encoding='utf-8') as f:
        data = json.load(f)
    items, meta = fetch_stringers()
    if items is None:
        log(f"failed: {meta.get('error')}")
        return 1
    n = apply_to_data(data, items, meta)
    data['updated_at'] = datetime.now(BJ).isoformat()
    with open(DATA_PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(f"done: +{n} stringers items, channel total "
        f"{len(data['channels']['new_sites']['items'])}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
