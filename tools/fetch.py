#!/usr/bin/env python3
"""更新 data/：央行公告（公債、國庫券、定期存單的預定標售）＋另外兩個站每天整理好的官方資料。

用法: python3 tools/fetch.py（需要 pdftotext）
央行每次約 2–5 個請求。單一來源失敗沿用前值，最後以錯誤碼結束。
"""
import csv, datetime as dt, html, io, os, re, subprocess, sys, tempfile, time, unicodedata

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')
CBC = 'https://www.cbc.gov.tw'
RAW = 'https://raw.githubusercontent.com/jennycheng9191-code/'
SRC = {'issuance_master': ('tw-maturity-wall', ['bond_id', 'issue_date', 'maturity_date', 'issue_twd100m', 'repayment_note']), 'runs': ('tw-maturity-wall', ['source', 'data_date']),
       'tbills': ('tw-maturity-wall', ['bill_id', 'days', 'issue_date', 'maturity_date', 'issue_twd100m', 'discount_pct']),
       'auctions': ('tw-bond-auctions', ['auction_date', 'issue_date', 'bond', 'high_pct', 'cover', 'issued_twd100m']), 'ncd': ('tw-bond-auctions', ['tenor', 'issue_date', 'award_twd100m', 'avg_pct'])}
GOV = ['kind', 'id', 'tenor', 'reopen', 'auction_date', 'issue_date', 'offer_twd100m', 'plan_url', 'notice_url']
NCD = ['tenor', 'auction_date', 'issue_date', 'offer_twd100m', 'plan_url']

def get(url):
    p = subprocess.run(['curl', '-sSfL', '--compressed', '-m', '60', '-A', 'Mozilla/5.0', url], capture_output=True)
    if 'cbc.gov.tw' in url: time.sleep(1.5)
    if p.returncode: raise RuntimeError(p.stderr.decode(errors='replace')[:200])
    return p.stdout
def load(n):
    p = os.path.join(DATA, n + '.csv')
    if not os.path.exists(p): return []
    with open(p, encoding='utf-8', newline='') as f: return list(csv.DictReader(f))
def save(n, cols, rows):
    with open(os.path.join(DATA, n + '.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, cols, lineterminator='\n'); w.writeheader(); w.writerows(rows)
norm = lambda s: unicodedata.normalize('NFKC', s)
day = lambda y, m, d: dt.date(int(y) + 1911, int(m), int(d))
amt = lambda s: '%.10g' % float(s.replace(',', ''))

def rss(n):
    s = get(f'{CBC}/tw/rss-{n}-1.xml').decode('utf-8')
    R = re.findall(r'<item>\s*<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>\s*<link>(.*?)</link>', s, re.S)
    if not R: raise RuntimeError('RSS 沒有內容，格式可能改了')
    return [(norm(html.unescape(t)).strip(), u.strip()) for t, u in R]

def parse_plan(text):
    """季度「債券發行明細表」PDF 的文字 -> 公債與國庫券各期。表格每一列的項目由左到右對應同一期；個數對不上就報錯，不猜。"""
    t = norm(text); out = []
    for kind, word in (('公債', '中央公債發行明細表'), ('國庫券', '國庫券發行明細表')):
        m = re.search(rf'(\d{{3}}) *年度第 *(\d) *季[^\n]*{word}(.*?)(?=資料來源|\Z)', t, re.S)
        if not m: raise ValueError(f'找不到{word}')
        y, q, s = int(m[1]), int(m[2]), m[3]
        def find(rx, pick=None):              # 依左右位置排；pdftotext 版本不同，同一列可能被拆成上下兩行
            r = [(x.start() - s.rfind('\n', 0, x.start()), x) for x in re.finditer(rx, s)]
            return [x for part in ([r[:n], r[n:]] if pick else [r]) for _, x in sorted(part, key=lambda v: v[0])]
        ids = [''.join(x.groups()) for x in find(r'(\d{3}) *([甲乙]) *(\d+) *期')] if kind == '公債' else [f'財{x[1]}-{x[2]}' for x in find(r'財 *(\d{3})-(\d+) *期')]
        n = len(ids); ten = [x[1] for x in find(r'(\d+) *年期' if kind == '公債' else r'(\d+) *天期')]; a = [x[1] for x in find(r'([\d,]+) *億元')]
        D = [(int(x[1]), int(x[2])) for x in find(r'(\d+) *月 *(\d+) *日', True)]; W = [x[1] for x in find(r'\(([一二三四五六日])\)', True)]
        ty = [x[0] for x in find(r'新發行|增額發行')] if kind == '公債' else ['新發行'] * n
        if not len(ten) == len(a) == len(ty) == n or len(D) != 2 * n or len(W) != 2 * n: raise ValueError(f'{word}個數對不上：期別{n} 年期{len(ten)} 金額{len(a)} 類型{len(ty)} 日期{len(D)} 星期{len(W)}')
        for i in range(n):
            (m1, d1), (m2, d2) = D[i], D[n + i]; sold, iss = day(y, m1, d1), day(y + (m2 < m1), m2, d2)
            if ('一二三四五六日'[sold.weekday()], '一二三四五六日'[iss.weekday()]) != (W[i], W[n + i]): raise ValueError(f'{ids[i]} 日期和星期對不上：{sold}（{W[i]}）、{iss}（{W[n + i]}）')
            if not 0 <= (iss - sold).days <= 14 or (m1 - 1) // 3 + 1 != q: raise ValueError(f'{ids[i]} 日期不合理：標售 {sold} 發行 {iss}')
            out.append(dict(kind=kind, id=ids[i], tenor=ten[i], reopen=str(int(ty[i] == '增額發行')), auction_date=sold.isoformat(), issue_date=iss.isoformat(), offer_twd100m=amt(a[i]), plan_url='', notice_url=''))
    return out

def notice(title):
    """單次標售公告、發行順延公告的標題 -> 要更新的欄位"""
    t = re.sub(r'\s', '', title); D = r'(\d{3})年(\d+)月(\d+)日'
    m = re.search(rf'訂於{D}標售「?財(\d+-\d+)期(\d+)天期國庫券」?.*?([\d,]+)億元', t)
    if m: return dict(kind='國庫券', id='財' + m[4], tenor=m[5], reopen='0', auction_date=day(*m.groups()[:3]).isoformat(), offer_twd100m=amt(m[6]))
    m = re.search(rf'訂於{D}標售(\d+)年期(\d+)年度([甲乙])類第(\d+)期(.*?公債).*?([\d,]+)億元', t)
    if m: return dict(kind='公債', id=m[5] + m[6] + m[7], tenor=m[4], reopen=str(int('增額' in m[8])), auction_date=day(*m.groups()[:3]).isoformat(), offer_twd100m=amt(m[9]))
    m = re.search(rf'「?(\d+[甲乙]\d+)期」?公債順延至{D}發行', t)
    if m: return dict(kind='公債', id=m[1], issue_date=day(*m.groups()[1:]).isoformat())

def apply(plan, n, url):
    """把一則公告併進預定表。回傳是否有用到。"""
    near = lambda a, b, k: abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= k
    if 'auction_date' not in n:     # 順延發行
        c = [r for r in plan if r['id'] == n['id'] and near(r['issue_date'] or r['auction_date'], n['issue_date'], 15)]
        if c: c[-1].update(issue_date=n['issue_date'])
        return bool(c)
    c = [r for r in plan if r['kind'] == n['kind'] and r['id'] == n['id'] and r['reopen'] == n['reopen'] and near(r['auction_date'], n['auction_date'], 25)]
    if c:
        r = c[0]
        if r['auction_date'] != n['auction_date']: r['issue_date'] = ''        # 標售日改了，原本的發行日不能用
        r.update(n, notice_url=url)
    else: plan.append(dict.fromkeys(GOV, '') | n | dict(notice_url=url))
    return True

def parse_ncd(page):
    s = re.sub(r'\s', '', norm(html.unescape(re.sub(r'<[^>]+>', ' ', page)))); out = []; D = r'(\d{3})年(\d+)月(\d+)日'
    i = s.find('標售發行資訊如下'); s = s[i:s.find('三、', i)]
    for b in re.split(r'\([一二三]\)\d{3}年\d+月(?=項目)', s)[1:]:
        m = re.fullmatch(r'項目364天期2年期投/開標日期(.*?)發行日期(.*?)標售總額(.*)', b)
        if not m: raise ValueError('存單預定表格式看不懂：' + b[:80])
        col = re.findall(rf'{D}|(暫停發行)', m[1]); iss = re.findall(D, m[2]); a = re.findall(r'([\d,]+)億元', m[3]); on = [(t, c) for t, c in zip(('364天', '2年'), col) if not c[3]]
        if len(col) != 2 or not len(on) == len(iss) == len(a): raise ValueError('存單預定表個數對不上：' + b[:120])
        for (t, c), x, v in zip(on, iss, a):
            p, q = day(*c[:3]), day(*x)
            if not 0 <= (q - p).days <= 10: raise ValueError(f'存單日期不合理：{p} {q}')
            out.append(dict(tenor=t, auction_date=p.isoformat(), issue_date=q.isoformat(), offer_twd100m=amt(v), plan_url=''))
    if not out: raise ValueError('存單預定表是空的')
    return out

def pdf_text(url):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'a.pdf')
        with open(p, 'wb') as f: f.write(get(url))
        return subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', p, '-'], capture_output=True, check=True).stdout.decode('utf-8', 'replace')

def gov():
    plan = load('gov_plan'); seen = {r['plan_url'] for r in plan}; items = rss(459)
    for t, u in reversed(items):                 # 由舊到新，後面的公告蓋過前面的
        if '季債券發行明細表' in t and u not in seen:
            link = re.search(r'/tw/dl-[\w-]+\.html', get(u).decode('utf-8', 'replace'))
            if not link: raise ValueError('明細表頁面找不到附件：' + u)
            for r in parse_plan(pdf_text(CBC + link[0])):
                old = next((x for x in plan if (x['kind'], x['id'], x['reopen']) == (r['kind'], r['id'], r['reopen']) and x['auction_date'][:7] == r['auction_date'][:7]), None)
                if old and old['notice_url']: old['plan_url'] = u; old['issue_date'] = old['issue_date'] or r['issue_date']; continue
                if old: plan.remove(old)
                plan.append(r | dict(plan_url=u))
            print('新的季度明細表：', t)
    for t, u in reversed(items):
        n = notice(t)
        if n: apply(plan, n, u)
        elif re.search('公債|國庫券', t) and '發行明細表' not in t: print('沒處理的公告（請人工看）：', t, u)
    save('gov_plan', GOV, sorted(plan, key=lambda r: (r['auction_date'], r['id']))); return f'{len(plan)} 場'

def ncds():
    plan = load('ncd_plan'); seen = {r['plan_url'] for r in plan}
    for t, u in reversed([x for x in rss(302) if re.search('季中央銀行定期存單標售發行資訊', x[0])][:2]):
        if u in seen: continue
        new = [r | dict(plan_url=u) for r in parse_ncd(get(u).decode('utf-8', 'replace'))]; k = {(r['tenor'], r['issue_date'][:7]) for r in new}
        plan = [r for r in plan if (r['tenor'], r['issue_date'][:7]) not in k] + new; print('新的存單預定：', t)
    save('ncd_plan', NCD, sorted(plan, key=lambda r: (r['auction_date'], r['tenor']))); return f'{len(plan)} 場'

def overdue(today, gov_last, ncd_last, years):
    """下一季明細該公布卻沒進來、或隔年的年度計畫還沒補 -> 要提醒的事。公債約 3/6/9/12 月 23 日、存單約 25 日公布，多等 5 天。"""
    out = []
    if today.month % 3 == 0 and today.day >= 29 or today.month % 3 == 1:
        nxt = (today + dt.timedelta(days=5)).isoformat()[:7] if today.month % 3 == 0 else today.isoformat()[:7]
        if gov_last[:7] < nxt: out.append('下一季公債與國庫券明細還沒進來')
        if ncd_last[:7] < nxt: out.append('下一季存單預定還沒進來')
    y = today.year + (today.month == 12 and today.day >= 29)
    if y not in years: out.append(f'{y} 年的年度發行計畫要人工補進 data/year_plan.csv')
    return out

def source(n):
    repo, need = SRC[n]; b = get(f'{RAW}{repo}/main/data/{n}.csv'); R = list(csv.DictReader(io.StringIO(b.decode('utf-8')))); old = load(n)
    if not R or not set(need) <= set(R[0]) or len(R) < len(old) * .9: raise ValueError(f'{n} 不完整，不採用（{len(R)} 筆）')
    with open(os.path.join(DATA, n + '.csv'), 'wb') as f: f.write(b.replace(b'\r\n', b'\n'))
    return f'{len(R)} 筆'

def main():
    bad = []
    for name, fn in [('公債與國庫券預定', gov), ('存單預定', ncds)] + [(n, lambda n=n: source(n)) for n in SRC]:
        try: print(name, fn())
        except Exception as e: bad.append(name); print(f'✗ {name}：{type(e).__name__} {e}')
    now = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date(); g, n = [r['auction_date'] for r in load('gov_plan') if r['plan_url']], [r['issue_date'] for r in load('ncd_plan')]
    bad += overdue(now, max(g, default=''), max(n, default=''), {int(r['month'][:4]) for r in load('year_plan')})
    if len(bad) < 3:
        with open(os.path.join(DATA, 'checked.txt'), 'w', encoding='utf-8', newline='\n') as f: f.write(now.isoformat() + '\n')
    if bad: print('失敗來源：', '、'.join(bad))
    return 1 if bad else 0
def check_pdf():
    """雲端與本機的 pdftotext 版本不同，確認讀同一份 PDF 結果相同。"""
    with open(os.path.join(DATA, '..', 'tools', 'fixtures', 'plan_116q1.txt'), encoding='utf-8') as f: want = parse_plan(f.read())
    ok = parse_plan(pdf_text(CBC + '/tw/dl-231365-5b1587d578b84f039745867e00d1378b.html')) == want; print('PDF 解析一致' if ok else '✗ PDF 解析不一致'); return 0 if ok else 1
if __name__ == '__main__': sys.exit(check_pdf() if '--check-pdf' in sys.argv else main())
