# Python PSD 分支實驗

本分支只用於研究與唯讀驗收。文字生成仍需 Photoshop 原生驗證。

使用 psd-tools 1.28.0 實測，`TypeLayer` 沒有 `new` 建構 API，`text` 沒有 setter。`probe_type_writer.py` 從既有文字模板嘗試底層修改 `Txt `，儲存再讀取後，新文字雖已出現在描述符，EngineData 的 Editor.Text 仍為舊文字，像素快取也未重排。這份原型無法作為可靠生成器。

`probe_report.json` 保存實驗結果。輸出原型位於 `/tmp/meopy-type-prototype.psd`，沒有經過 Photoshop 開啟驗證。

目前 psd-tools 可用於驗收。`audit_psd.py` 會比對輸出頁數、原始圖層特徵及壓縮通道資料雜湊、可編輯文字層數和非標註全文。標註可能改變字串內容，因此另外列出需原生驗證的數量。此工具不會渲染圖片，也不能證明位置、字形、注釋與著重號正確。

安裝 requirements.txt 後執行以下命令。

```sh
python audit_psd.py --meo '/path/chapter_Meo.json' --output '/path/output' --source '/path/inpainted_psds' > report.json
python -m unittest discover -s . -p 'test_*.py'
```

`--source` 可省略，適用於圖片來源模式。任何缺頁、缺譯文、可編輯文字層數不符或原圖層資料變化，都會以非零狀態退出。

官方 API 限制見 [TypeLayer 文件](https://psd-tools.readthedocs.io/en/latest/reference/psd_tools.api.layers.html#psd_tools.api.layers.TypeLayer)。

`audit_typography.py` 讀取已存檔的 TySh 方向與 EngineData 中 StyleRun 的字型、字級、顏色及 ParagraphRun.AutoLeading。對同文異字級的重複文字以候選消耗配對，避免只用文字字串作為唯一鍵。它會輸出差異，不對注釋轉換文字、旋轉與座標作視覺保證。

```sh
python audit_typography.py --meo /path/Meo.json --output /path/output --pages 2 9 20 > typography.json
```
