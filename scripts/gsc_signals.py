#!/usr/bin/env python3
"""
自家站 GSC 查询词 → 雷达信号源（Source 10）。

从 Search Console API 拉两站（modelpixlab.com / psdrawing.com）近 7 天 top 查询词
（按曝光排序），与前 7 天对比，提炼三类信号：

- near_strike：排名 11–30、有曝光（>=5）——做针对内容页最容易推上前 10 的词
- rising：曝光周环比 >=1.5x（基数>=5）——自家站需求在涨的词
- money_intent：含付费意图 token（alternative/pricing/vs/best/…）——赚钱线直连

brand_confusion（找另一家 modelpix.ai 的混淆词）直接剔除，不污染雷达。
（2026-10-24 实测：modelpixlab 近 7 天 18 次曝光里 10 次是这类错的人。）

输出 data/gsc_signals.json；daily_update.py 的 fetch_own_gsc() 调用 fetch_signals()。
失败抛异常，由调用方捕获（不致命，雷达照常跑其他源）。
"""
import json
import os
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gsc_fetch  # 复用：服务账号鉴权 + searchAnalytics/query

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(REPO_DIR, 'data', 'gsc_signals.json')

TOP_N = 50            # 每站每窗口拉取的查询词数（按曝光排序）
MIN_IMP = 5           # 信号门槛：近 7 天曝光
NEAR_STRIKE_POS = (11, 30)   # 临门一脚排名区间
RISING_RATIO = 1.5    # 曝光周环比门槛

MONEY_TOKENS = [
    'alternative', 'alternatives', 'pricing', 'price', 'cost',
    'best', 'free', 'review', 'reviews', 'cheap', 'discount',
    'coupon', 'trial', 'compare', 'comparison', 'how much',
]
VS_RE = re.compile(r'\bvs\b', re.IGNORECASE)


def slugify(q):
    return re.sub(r'[^a-z0-9]+', '-', q.lower()).strip('-')


def is_confusion(q):
    """找错店的品牌混淆词：含 modelpix 但不是 modelpixlab。"""
    ql = q.lower()
    return 'modelpix' in ql and 'modelpixlab' not in ql


def has_money_intent(q):
    ql = q.lower()
    if VS_RE.search(ql):
        return True
    return any(t in ql for t in MONEY_TOKENS)


def fetch_signals():
    with open(gsc_fetch.KEY_PATH, encoding='utf-8') as f:
        pem_text = f.read()
    token = gsc_fetch.access_token(pem_text)

    # GSC 数据延迟约 2-3 天，窗口以"今天-2天"为终点
    end = date.today() - timedelta(days=2)
    cur = (str(end - timedelta(days=6)), str(end))
    prev = (str(end - timedelta(days=13)), str(end - timedelta(days=7)))

    signals = []
    for site in gsc_fetch.SITES:
        domain = site.split(':', 1)[1]
        cur_rows = gsc_fetch.query(token, site, cur[0], cur[1], ['query'], TOP_N)
        prev_rows = gsc_fetch.query(token, site, prev[0], prev[1], ['query'], TOP_N)
        prev_map = {r['keys'][0].lower(): r.get('impressions', 0) for r in prev_rows}
        for r in cur_rows:
            q = r['keys'][0]
            imp = r.get('impressions', 0)
            if is_confusion(q):
                continue
            term = slugify(q)
            if len(term) < 3:
                continue
            pos = round(r.get('position', 99), 1)
            p_imp = prev_map.get(q.lower(), 0)
            sigs = []
            if NEAR_STRIKE_POS[0] <= pos <= NEAR_STRIKE_POS[1] and imp >= MIN_IMP:
                sigs.append('near_strike')
            if p_imp >= MIN_IMP and imp >= p_imp * RISING_RATIO:
                sigs.append('rising')
            money = has_money_intent(q)
            if money:
                sigs.append('money_intent')
            if not sigs:
                continue
            signals.append({
                'term': term,
                'query': q,
                'site': domain,
                'impressions': imp,
                'prev_impressions': p_imp,
                'clicks': r.get('clicks', 0),
                'position': pos,
                'signals': sigs,
                # daily_update 评分/建条目统一读 gsc_ 前缀字段
                'gsc_impressions': imp,
                'gsc_prev_impressions': p_imp,
                'gsc_clicks': r.get('clicks', 0),
                'gsc_position': pos,
                'gsc_signals': sigs,
                'gsc_site': domain,
                'gsc_money': money,
                'desc': f'自家站 GSC 查询词（{domain}）：{q}',
            })

    # 排序：付费意图 > 临门一脚 > 曝光量
    def _rank(s):
        sigs = s['signals']
        pri = 0 if 'money_intent' in sigs else 1 if 'near_strike' in sigs else 2
        return (pri, -s['impressions'])

    signals.sort(key=_rank)
    payload = {
        'generated_at': date.today().isoformat(),
        'window_end': str(end),
        'signals': signals,
    }
    try:
        os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
        with open(OUT_PATH, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except OSError:
        pass  # 缓存写失败不影响返回
    return signals


if __name__ == '__main__':
    sigs = fetch_signals()
    print(f'{len(sigs)} signal queries -> {OUT_PATH}')
    for s in sigs[:15]:
        print(f"  {s['term']} | imp={s['impressions']} pos={s['position']} "
              f"clicks={s['clicks']} site={s['site']} signals={','.join(s['signals'])}")
