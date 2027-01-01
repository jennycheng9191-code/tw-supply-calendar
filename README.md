# 台債供給行事曆

公債、國庫券、央行定期存單（364 天、2 年）的預定標售與到期，以及每週、每月淨供給。

- 預定標售：央行電子公布欄轉載的季度發行明細（PDF）、單次標售公告、每季存單預定新聞稿
- 到期與標售結果：直接讀 `tw-maturity-wall` 與 `tw-bond-auctions` 每天整理好的 `data/`
- 不抓國庫署網站的 `/download/`（robots 禁止），改用央行轉載的同一份檔案
- 每年 12 月底人工補 `data/year_plan.csv`（年度計畫）；其他全自動
- 本機重做：`python tools/fetch.py`，再 `python tools/build.py`；測試 `python tools/test.py`
- `index.html` 由程式產生，版面改 `tools/template.html`

資料依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。淨供給為自行計算，非官方數字。僅供參考，不是投資建議。
