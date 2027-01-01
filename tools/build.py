#!/usr/bin/env python3
"""把 data/ 合成行事曆 index.html（單一檔案）。不連網。單位：億元。"""
import csv, datetime as dt, json, os
import maturity as M

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
START = '2027-01-01'          # 更早的公債到期沒有完整名單，不做
D = dt.date.fromisoformat

def load(n):
    with open(os.path.join(ROOT, 'data', n + '.csv'), encoding='utf-8', newline='') as f: return list(csv.DictReader(f))
def workday(d):               # 週末到期順延到週一；國定假日不在這裡處理
    return d + dt.timedelta(days=max(0, 7 - d.weekday()) if d.weekday() > 4 else 0)
def quarter_end(d): y, q = d.year, (d.month - 1) // 3; return f'{y}-{q * 3 + 3:02d}'
def ncd_due(t, iss):
    i = D(iss); return i + dt.timedelta(364) if t == '364天' else M.add_months(i, 24)

def sales(plan, nplan, auctions, bills, ncd):
    """預定＋實際結果。實際有了就以實際金額為準；沒在預定表上的實際標售也補進來。"""
    act = {(a['bond'], a['auction_date']): a for a in auctions}; hist = {}; out = []
    for a in auctions: hist.setdefault(a['tenor_y'], []).append(a)
    bl = {b['bill_id']: b for b in bills}; nc = {(n['tenor'], n['issue_date']): n for n in ncd}
    def add(kind, id_, tenor, re, auc, iss, amt, url, done, res, last):
        out.append(dict(k=kind, id=id_, t=tenor, re=re, auc=auc, iss=iss or auc, guess=int(not iss), amt=float(amt), url=url, done=done, res=res, last=last))
    used = set()
    for p in plan:
        u = p['notice_url'] or p['plan_url']; st = int(bool(p['notice_url']))
        if p['kind'] == '公債':
            a = act.get((p['id'], p['auction_date'])); used.add((p['id'], p['auction_date'])); prev = [x for x in hist.get(p['tenor'], []) if x['auction_date'] < p['auction_date']]
            add(0, p['id'], p['tenor'] + ' 年', int(p['reopen']), p['auction_date'], a['issue_date'] if a else p['issue_date'], a['issued_twd100m'] if a else p['offer_twd100m'], a['url'] if a else u, 2 if a else st,
                f"最高 {float(a['high_pct']):.3f}%，{a['cover']} 倍" if a else '', f"{prev[-1]['auction_date']} 最高 {float(prev[-1]['high_pct']):.3f}%，{prev[-1]['cover']} 倍" if prev else '')
        else:
            b = bl.get(p['id']); prev = [x for x in bills if x['days'] == p['tenor'] and x['issue_date'] < p['auction_date']]
            add(1, p['id'], p['tenor'] + ' 天', 0, p['auction_date'], b['issue_date'] if b else p['issue_date'], b['issue_twd100m'] if b else p['offer_twd100m'], u, 2 if b else st,
                f"貼現率 {float(b['discount_pct']):.3f}%" if b else '', f"{prev[-1]['issue_date']} 發行，貼現率 {float(prev[-1]['discount_pct']):.3f}%" if prev else '')
    for k, a in act.items():
        if k not in used and a['issue_date'] >= START: add(0, a['bond'], a['tenor_y'] + ' 年', int(a['reopen']), a['auction_date'], a['issue_date'], a['issued_twd100m'], a['url'], 2, f"最高 {float(a['high_pct']):.3f}%，{a['cover']} 倍", '')
    ids = {p['id'] for p in plan if p['kind'] == '國庫券'}
    for b in bills:
        if b['bill_id'] not in ids and b['issue_date'] >= START: add(1, b['bill_id'], b['days'] + ' 天', 0, b['issue_date'], b['issue_date'], b['issue_twd100m'], '', 2, f"貼現率 {float(b['discount_pct']):.3f}%", '')
    for p in nplan:
        n = nc.get((p['tenor'], p['issue_date'])); prev = [x for x in ncd if x['tenor'] == p['tenor'] and x['issue_date'] < p['issue_date']]
        add(2, '', p['tenor'].replace('天', ' 天').replace('年', ' 年'), 0, p['auction_date'], p['issue_date'], n['award_twd100m'] if n else p['offer_twd100m'], p['plan_url'], 2 if n else 0,
            f"平均 {float(n['avg_pct']):.3f}%" if n else '', f"{prev[-1]['issue_date']} 發行，平均 {float(prev[-1]['avg_pct']):.3f}%" if prev else '')
    return sorted([s for s in out if s['iss'] >= START], key=lambda s: (s['auc'], s['k'], s['id']))

def dues(master, plan, bills, nplan, ncd):
    """到期：[付款日, 類別, 名稱, 億元, 原到期日, 是否來自尚未標售的券]"""
    out = []
    for r in master:
        if M.kind(r) != '公債' or not r['maturity_date']: continue
        if r['removed_on'] and (D(r['maturity_date']) - D(r['removed_on'])).days > 10: continue      # 提早消失的不算
        for d, a in M.schedule(r | dict(outstanding_twd100m=r['outstanding_twd100m'] if float(r['outstanding_twd100m'] or 0) else r['issue_twd100m']), '2026-12-31')[0]:
            out.append([d, 0, r['bond_name'], a, 0])
    have = set()
    for b in bills: have.add(b['bill_id']); out.append([b['maturity_date'], 1, f"{b['bill_id']}（{b['days']} 天）", float(b['issue_twd100m']), 0])
    for p in plan:
        if p['kind'] == '國庫券' and p['id'] not in have: out.append([((D(p['issue_date'] or p['auction_date'])) + dt.timedelta(int(p['tenor']))).isoformat(), 1, f"{p['id']}（{p['tenor']} 天）", float(p['offer_twd100m']), 1])
    have = set()
    for n in ncd: have.add((n['tenor'], n['issue_date'])); out.append([ncd_due(n['tenor'], n['issue_date']).isoformat(), 2, f"{n['tenor']}期存單", float(n['award_twd100m']), 0])
    for p in nplan:
        if (p['tenor'], p['issue_date']) not in have: out.append([ncd_due(p['tenor'], p['issue_date']).isoformat(), 2, f"{p['tenor']}期存單", float(p['offer_twd100m']), 1])
    res = [[workday(D(d)).isoformat(), k, n, round(a, 4), d, f] for d, k, n, a, f in out]
    return sorted([x for x in res if x[0] >= START], key=lambda x: (x[0], x[1], x[2]))

def build():
    plan, nplan, master, bills, ncd = load('gov_plan'), load('ncd_plan'), M.load(), load('tbills'), load('ncd')
    with open(os.path.join(ROOT, 'data', 'checked.txt'), encoding='utf-8') as f: checked = f.read().strip()
    S = sales(plan, nplan, load('auctions'), bills, ncd); U = dues(master, plan, bills, nplan, ncd); year = [[r['month'], int(r['tenor']), r['type']] for r in load('year_plan')]
    last = max(y[0] for y in year)
    return dict(checked=checked, start=START, end=dict(gov=quarter_end(D(max(p['auction_date'] for p in plan if p['plan_url']))), ncd=quarter_end(D(max(p['issue_date'] for p in nplan)))), last=last, sales=S, dues=[u for u in U if u[0][:7] <= last], year=year)

def main():
    d = build()
    with open(os.path.join(ROOT, 'tools', 'template.html'), encoding='utf-8') as f: t = f.read()
    assert t.count('/*DATA*/null') == 1
    js = '{' + ',\n'.join(f'"{k}":' + ('[\n' + ',\n'.join(json.dumps(x, ensure_ascii=False) for x in v) + '\n]' if isinstance(v, list) else json.dumps(v, ensure_ascii=False)) for k, v in d.items()) + '}'
    with open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8', newline='\n') as f: f.write(t.replace('/*DATA*/null', js.replace('</', '<\\/')))
    print('標售', len(d['sales']), '到期', len(d['dues']), d['end'])
if __name__ == '__main__': main()
