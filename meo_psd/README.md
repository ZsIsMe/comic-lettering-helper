# Meo PSD 快速生成

在 Photoshop 的「檔案 → 指令碼／腳本 → 瀏覽」選擇 `MeoPSD.jsx`。可只攜帶此檔，執行時不需要 Python、Node 或舊版 LabelPlus。

1. 選擇 Meo JSON。預設輸出到 JSON 旁的 `output`，同名輸出會先詢問是否覆蓋。
2. 二選一。選「已有 PSD」會優先找旁邊的 `inpainted_psds`，複製整份文件後加入文字。選「圖片＋可選塗白圖」可使用 JPG、PNG、TIFF 等圖片，選填同尺寸的塗白圖目錄，同名匹配到的塗白圖會放在獨立圖層。
3. 以不含副檔名的檔名配對，只列出匹配頁，預設全選。按 Cmd 或 Ctrl 多選。執行後可在本頁完成時停止。自動保存介面設定。每批另存一份 TSV，列出每頁開檔、排版、儲存的時間和錯誤。
4. 「執行動作組」預設關閉。啟用時依序在底層執行 `_start`，每框依分組名執行動作，居中後整頁在底層執行 `_end`。不存在的動作略過。請使用不自行切換、儲存或關閉文件的動作。
5. 「合併歷史記錄」預設勾選，與動作組獨立。勾選時每頁排版及動作共用一筆歷史記錄，文字圖層仍可分別編輯。若動作需要復原到排版中間的步驟，可取消勾選。開始生成時會記住選擇。

文字保持可編輯。先建立含字符樣式與注釋的完整文字層，再旋轉、描邊、執行動作及居中。未填字體時使用分組字體。若本機缺少 DFPuDing-UB-HKP-BF，且分組指明华康布丁体W12.TTC，會嘗試該檔的 DFPBuDingW12。缺字依 Photoshop 字形替代機制處理。

## 測試紀錄

macOS Photoshop 2026，以 test4 副本在同一台機器實測。三頁為 2、9、20，共 36 框。時間為秒，排除驗收讀回和 UI 時間。舊版於開檔時建立分組，新版於排版時建立分組。

|版本|開檔|排版|存檔關閉|合計|
|---|---:|---:|---:|---:|
|LabelPlus 70b29be|4.709|33.766|2.357|40.832|
|原生 make，未合併歷史|1.089|11.448|2.125|14.662|
|原生 make，合併歷史，首輪|1.075|7.633|2.108|10.816|
|加入布丁字體對應後，整話取同三頁|1.610|9.753|2.290|13.653|
|整話 27 頁 169 框|18.530|48.790|20.502|87.822|

每個版本單次測量，執行順序、磁碟快取與主機負載會影響結果。核對了所有框的文字、分組、字級、方向、顏色、置中、自由連字與行距，及原有圖層的壓縮通道雜湊。5 框使用華康布丁 W12 別名，20 頁「嗶嗶…」因缺字由 Photoshop 回退 Adobe 黑體。重開第 9 頁可讀 9 個可編輯文字層。另測圖片來源及選配塗白、旋轉、描邊、著重號與注釋。讀取了本機動作清單，動作順序以模擬測試驗證。未在 Windows 實測。

## 開發

- 在專案根目錄執行 `python3 meo_psd/build.py` 更新 [frontend/public/downloads/MeoPSD.jsx](../frontend/public/downloads/MeoPSD.jsx)。執行 `node meo_psd/tests/io.test.js`、`node meo_psd/tests/ui.test.js`、`node meo_psd/tests/actions.test.js`。
- 測試專用目錄為 `/tmp/meo-fixture`，放置 input.json、JPG、inpainted_psds 和 tests/annotation.json，overlay/1.jpg 為同尺寸塗白測試檔。用 `python3 meo_psd/build.py --test` 產生 /tmp/meo-new/run.jsx，舊版使用 tests/legacy_bench.py。只在獨立測試目錄執行，會重寫測試輸出。
- tests/accept.jsxinc 與 tests/reopen.jsxinc 是整話與重開測試入口。以 build.py 的 bundle 函式組裝後在 Photoshop 依序執行。安裝 experiments/python/requirements.txt 後可用 tests/check_chapter.py 驗收 test4。Python 直接寫入實驗限研究使用，詳見 experiments/python/README.md。
- src/typography.jsxinc 改編自 LabelPlus PS-Script (Noodlefighter 等，GPL-2.0) 的 annotations.ts 及 importer.ts。授權見 LICENSE.txt。
