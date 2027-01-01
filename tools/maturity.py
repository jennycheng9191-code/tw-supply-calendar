#!/usr/bin/env python3
"""把 data/issuance_master.csv 拆成「每檔債券哪一天還多少錢」（單位：億元）。

重點：分期還本的時程只寫在文字裡（例如「自發行日起屆滿第九、十年各還本50%」），這裡解析後分到各日期。
看不懂的文字不猜，視為到期一次還本並標記 parsed=False。
"""
import calendar, csv, datetime as dt, html, os, re, unicodedata

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
MASTER = os.path.join(ROOT, 'data', 'issuance_master.csv')
CN = dict(zip('一二三四五六七八九', range(1, 10)))
BULLET = re.compile(r'到期[一1]次|到期日依票面|買回|贖回|毋須還本|無到期日|依發行(辦法|要點)|詳見發行')
N = r'\d+(?:\.\d+)?'

def cn_num(s):
    """十四 -> 14、五 -> 5"""
    if '十' in s:
        a, b = s.split('十'); return (CN[a] if a else 1) * 10 + (CN[b] if b else 0)
    return CN[s]

def norm(s):
    s = unicodedata.normalize('NFKC', html.unescape(html.unescape(s)))
    s = s.replace('二分之一', '50%').replace('1/2', '50%').replace('⁄', '/')
    s = re.sub(r'百分之([一二三四五六七八九十]+)', lambda m: f'{cn_num(m[1])}%', s)
    s = re.sub(r'(?<![\d])十八個月', '18個月', s)
    s = re.sub(r'[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九]', lambda m: str(cn_num(m[0])), s)
    return re.sub(r'\s', '', s)

def add_months(d, m):
    y, k = divmod(d.month - 1 + m, 12); y += d.year; k += 1
    return dt.date(y, k, min(d.day, calendar.monthrange(y, k)[1]))

def months_and_shares(note):
    """回傳 [(第幾個月, 比例)]；到期一次還本回傳 []；看不懂回傳 None。"""
    s = norm(note)
    if not s or BULLET.search(s): return []
    s = re.sub(rf'\d+年期', '', s)
    m = re.search(rf'滿({N})(年|個月)第1次還本.*?每?半年還本1次.*?分(\d+)期', s)      # 滿5年第一次還本，之後每半年一次，分5期
    if m:
        a = float(m[1]) * (12 if m[2] == '年' else 1); n = int(m[3]); return [(round(a) + 6 * i, 1 / n) for i in range(n)]
    m = re.search(rf'滿({N})年開始每({N})年還本([\d.%,]+)', s)                          # 滿4.0年開始每1年還本50%,50%
    if m:
        p = [float(x) / 100 for x in re.findall(rf'({N})%', m[3])]
        return check([(round((float(m[1]) + float(m[2]) * i) * 12), x) for i, x in enumerate(p)])
    s = re.sub(r'(\d+)年至第?(\d+)年', r'\1~\2年', s)
    tok = re.compile(rf'(?P<pct>{N})%|(?P<a>\d+)~(?P<b>\d+)年|(?P<y>\d+)年(?P<mo>\d+)個月|(?P<ms>\d+)個月|(?P<ys>\d+(?:、第?\d+)*)年')
    out, T, P = [], [], []
    def flush():
        if not T and not P: return True
        if not T or not P: return False
        if len(P) == 1: out.extend((t, P[0]) for t in T)
        elif len(P) == len(T): out.extend(zip(T, P))
        else: return False
        T.clear(); P.clear(); return True
    for m in tok.finditer(s):
        if m['pct']: P.append(float(m['pct']) / 100); continue
        if P and not flush(): return None
        if m['a']: T.extend(12 * i for i in range(int(m['a']), int(m['b']) + 1))
        elif m['y']: T.append(12 * int(m['y']) + int(m['mo']))
        elif m['ms']: T.append(int(m['ms']))
        else: T.extend(12 * int(x) for x in re.findall(r'\d+', m['ys']))
    return check(out) if flush() else None

def check(x): return sorted(x) if x and abs(sum(p for _, p in x) - 1) < 1e-6 else None

def schedule(r, asof):
    """一檔債券在 asof 之後的還本：([(日期, 億元)], 註記)。無到期日回傳 ([], 'perpetual')。"""
    if not r['maturity_date']: return [], 'perpetual'
    mat, iss, out = r['maturity_date'], dt.date.fromisoformat(r['issue_date']), float(r['outstanding_twd100m'] or 0)
    ms = months_and_shares(r['repayment_note']) if r['repayment_code'] == '2' else []
    if ms is None: return [(mat, out)], 'unparsed'
    if not ms: return [(mat, out)], ''
    pay = [[add_months(iss, m).isoformat(), p * float(r['issue_twd100m'])] for m, p in ms]
    if abs((dt.date.fromisoformat(pay[-1][0]) - dt.date.fromisoformat(mat)).days) > 7: return [(mat, out)], 'unparsed'
    pay[-1][0] = mat
    left = [(d, a) for d, a in pay if d > asof]; plan = sum(a for _, a in left)
    if abs(plan - out) < 0.01: return left, ''
    # 官方餘額更新較慢：剛還掉的那期若還留在餘額裡，以時程為準
    late = sum(a for d, a in pay if (dt.date.fromisoformat(asof) - dt.timedelta(days=62)).isoformat() < d <= asof)
    if abs(plan + late - out) < 0.01: return left, 'lag'
    return [(d, a * out / plan) for d, a in left], 'scaled'      # 其他差異（例如部分買回）：按比例調到官方餘額

def kind(r): return '地方債' if r['bond_type'] == '公債' and not r['bond_id'].startswith('A') else r['bond_type']

def load(asof=None):
    with open(MASTER, encoding='utf-8', newline='') as f: rows = [r for r in csv.DictReader(f) if r['currency'] == '1']
    return rows
