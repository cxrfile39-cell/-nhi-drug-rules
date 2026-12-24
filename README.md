# 健保藥品給付規定 每日追蹤

網站：https://cxrfile39-cell.github.io/-nhi-drug-rules/

- **分科變動**：依條文內官方標註的生效日，整理各科新增、修訂、刪除的條文，列出原文。
- **章節全文**：通則與第一至十五節，可跨章搜尋。
- **版本差異**：健保署改檔後，新舊條文逐字對照（從第一次匯入起累積）。

## 為什麼要由自己的電腦抓檔

健保署網站會對 GitHub 的主機要求人機驗證（403），所以 GitHub 不能直接抓。改由你的電腦每天下載，推上來後 GitHub 自動解析、部署。程式若遇到人機驗證會停止，不會繞過。

## 設定每日更新（Windows，只需一次）

1. 安裝 [Git for Windows](https://git-scm.com/download/win)。
2. 下載 [`setup.bat`](setup.bat)（點開後按右上角下載圖示）並執行。第一次推送會跳出 GitHub 登入視窗。
3. 之後每天 09:10 自動查詢；電腦當時沒開，開機後補跑。紀錄在 `使用者資料夾\nhi-drug-rules\update.log`。

停用：在「工作排程器」刪除 `NHI-drug-rules`。

## 手動更新（任何電腦）

從[健保署頁面](https://www.nhi.gov.tw/ch/cp-7593-ad2a9-3397-1.html)下載有更新的章節（odt、doc、docx 都可以），拖進 [`inbox`](inbox) 資料夾後 Commit。檔名不拘，程式由內容辨識章節。

## 檔案

| 路徑 | 用途 |
| --- | --- |
| `scripts/update.ps1` | 每日下載並推送 |
| `scripts/build.py` | 解析條文、整理變動、比對版本 |
| `scripts/specialties.py` | 分科規則，可自行增修 |
| `data/text/` | 各章純文字 |

非官方整理。分科由關鍵字自動歸類，可能漏列或多列，請以健保署公告原文為準。
