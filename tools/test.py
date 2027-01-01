#!/usr/bin/env python3
"""離線測試：解析、公告併入、到期與淨供給。"""
import copy, datetime as dt, os
import build as B, fetch as F
H = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
rd = lambda n: open(os.path.join(H, n), encoding='utf-8').read()
p = F.parse_plan(rd('plan_116q1.txt')); g = [r for r in p if r['kind'] == '公債']; b = [r for r in p if r['kind'] == '國庫券']
assert [(r['id'], r['tenor'], r['auction_date'], r['issue_date'], r['offer_twd100m']) for r in g][::6] == [('116乙1', '20', '2027-01-06', '2027-01-11', '100'), ('116甲6', '20', '2027-03-09', '2027-03-12', '250')]
assert len(g) == len(b) == 7 and sum(float(r['offer_twd100m']) for r in g) == 1800 and sum(float(r['offer_twd100m']) for r in b) == 2050 and g[5]['issue_date'] == '2027-03-02'
q = F.parse_plan(rd('plan_115q4.txt')); assert [(r['id'], r['tenor'], r['reopen']) for r in q] == [('115乙4', '2', '0'), ('115甲9', '10', '0'), ('115甲10', '30', '0'), ('115甲9', '10', '1'), ('財115-7', '364', '0')]
assert F.parse_plan(rd('plan_116q1_poppler.txt')) == p and F.parse_plan(rd('plan_115q4_poppler.txt')) == q      # 雲端的 pdftotext 會把同一列拆成兩行
assert [r['tenor'] for r in g] == ['20', '5', '2', '5', '10', '5', '20']
try: F.parse_plan(rd('plan_116q1.txt').replace('300 億元', '', 1)); raise SystemExit('少一個金額應該要報錯')
except ValueError: pass
# 公告：一般、改日期、順延發行
n = F.notice('本行受財政部委託訂於116年1月12日標售「財116-2期273天期國庫券」新臺幣300億元'); assert n['id'] == '財116-2' and n['auction_date'] == '2027-01-12'
P = copy.deepcopy(p); F.apply(P, F.notice('本行受財政部委託訂於116年1月18日標售5年期116年度甲類第1期中央政府建設公債新臺幣250億元'), 'u'); r = next(x for x in P if x['id'] == '116甲1')
assert len(P) == len(p) and (r['auction_date'], r['issue_date'], r['offer_twd100m']) == ('2027-01-18', '', '250')
Q = copy.deepcopy(q); assert F.apply(Q, F.notice('「115甲9期」公債順延至115年10月27日發行'), 'u'); assert [x['issue_date'] for x in Q if x['id'] == '115甲9'] == ['2026-10-27', '2026-12-10']
# 存單：1 月 2 年期暫停
m = lambda d1, d2, i1, i2, a: f'項目 364天期 2年期 投/開標日期 {d1} {d2} 發行日期 {i1} {i2} 標售總額 {a}'
t = '二、116年第1季標售發行資訊如下，<p>(一)116年1月 ' + m('115年12月31日', '暫停發行', '116年1月4日', '', '800億元') + '(二)116年2月 ' + m('116年2月11日', '116年2月17日', '116年2月12日', '116年2月18日', '1,100億元 250億元') + '三、其他'
assert [(r['tenor'], r['issue_date'], r['offer_twd100m']) for r in F.parse_ncd(t)] == [('364天', '2027-01-04', '800'), ('364天', '2027-02-12', '1100'), ('2年', '2027-02-18', '250')]
# 週末到期順延、存單到期
assert B.workday(dt.date(2027, 2, 14)) == dt.date(2027, 2, 15) and B.workday(dt.date(2027, 3, 20)) == dt.date(2027, 3, 22) and B.workday(dt.date(2027, 3, 1)) == dt.date(2027, 3, 1)
assert B.ncd_due('364天', '2026-02-13') == dt.date(2027, 2, 12) and B.ncd_due('2年', '2025-03-20') == dt.date(2027, 3, 20)
# 標售後改用實際金額，不重複計算
pl = [dict(g[1], plan_url='x')]; a = [dict(bond='116甲1', auction_date='2027-01-15', issue_date='2027-01-20', tenor_y='5', reopen='0', issued_twd100m='280', high_pct='1.8', cover='1.50', url='y')]
s = B.sales(pl, [], a, [], []); assert len(s) == 1 and s[0]['amt'] == 280 and s[0]['done'] == 2
# 提醒
o = lambda y, m, d, gl, nl: F.overdue(dt.date(y, m, d), gl, nl, {2027})
assert o(2027, 1, 1, '2027-03-24', '2027-03-22') == [] and o(2027, 3, 24, '2027-03-24', '2027-03-22') == [] and len(o(2027, 3, 30, '2027-03-24', '2027-03-22')) == 2 and len(o(2027, 12, 30, '2028-03-01', '2028-03-01')) == 1
print('OK')
