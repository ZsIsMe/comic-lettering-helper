# Meo 字級樣式

`transMap[圖片檔名]` 的每筆正文都可選填 `customStyles`。一筆仍代表一個文字框。以下為節錄。

```json
{
  "text": "這就是劍橋大學",
  "customStyles": {
    "annotations": [
      { "type": "emphasis", "start": 0, "end": 3 },
      { "type": "ruby", "start": 3, "end": 7, "text": "CAMBRIDGE" }
    ]
  }
}
```

- `start` 從 0 起算，`end` 不包含在內，對應原始正文的 UTF-16 單位。換行也計數，LF 佔 1，CRLF 佔 2。請勿切開代理對。
- `emphasis` 標示著重號，`ruby` 的 `text` 為注釋。半形英文字母在呈現時轉為全形，JSON 保留原輸入。跨行注釋按各行可標字數比例分配。相同範圍可同時套用兩者。
- 新樣式可放在 `customStyles` 下與 `annotations` 並列。刪除最後一個標註會移除空陣列，其他樣式保留。舊檔不必補欄位。
- 雙擊正文並選字後按「著重號」可加點或取消。按「注釋」輸入小字，Enter 確認，Esc 取消。選到既有注釋會編輯該段，清空後確認可移除。
- 分割時整段選中的注釋隨選字移動，部分選中則留在原框。著重號會分到兩框。匯入帶標註的文字時保留原斷行，仍可在預排版手動選擇斷句。
- Photoshop 把標註排進同一文字圖層的額外行。InDesign 使用原生 Kenten 與 Ruby。Web 使用瀏覽器測量字形位置。三者字型、行距與字距可能不同。

共用測試檔見 [annotations-Meo.json](../frontend/tests/fixtures/annotations-Meo.json)。在 frontend 下執行 `node tests/build-caret-browser.mjs` 並以本機 HTTP 服務開啟產生的 regression.html，附加 `?annotations` 可查看五框樣本。
