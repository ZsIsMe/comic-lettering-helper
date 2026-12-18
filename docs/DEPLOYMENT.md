# CharSpot 預排版 OCR（本機整合，CUDA 待驗收）

先把官方 CharSpot-small revision `72ca29202673880ca9c67b1c02c107535be4472b` 的完整資產與授權檔放入 `<COMIC_PRELAYOUT_MODEL_ROOT>/manga-ocr-charspot-small/`，再在隔離推理環境安裝更新的 `backend/requirements-prelayout.txt`。資產與 SHA-256 清單見 [MODEL_GUIDE.md](MODEL_GUIDE.md)。權重為 CC BY-NC-SA 4.0，程式為 Apache-2.0。

本機設定 `COMIC_PRELAYOUT_DEVICE=mps`、`COMIC_PRELAYOUT_OCR_ENGINE=charspot`、`COMIC_PRELAYOUT_CHARSPOT_DEVICE=cpu`。本機啟動器只連結 CTD 與校準共用資產，mit48 權重與 v5 字表保留在原位置，其載入連結程式已註釋。CharSpot 預檢會驗證自己的字表與執行檔。

```bash
PYTHONPATH=backend /path/to/inference/python -m prelayout_core.check --model-root /path/to/models --device mps --ocr-engine charspot --ocr-device cpu
```

CUDA 環境以 `--device cuda --ocr-device cuda --require-cuda` 驗證，並執行真實推理驗收。更新服務前依既有規則確認無活動任務，再重啟 6008 讀入引擎設定。mit48 推理入口已停用，設為該引擎或執行舊 mit48 任務時會明確回報。已完成的舊量測繼續可讀，已有項目需重新建立 CharSpot 偵測及明確套用才能取得新字級。

## 預排版依賴與鏡像驗收

由開發者先選用符合目標環境的 PyTorch／torchvision，在隔離環境安裝 `backend/requirements-prelayout.txt`，再按 6008 的配置準備及驗證資產。下面示範 CUDA 交付環境。

```bash
export COMIC_PRELAYOUT_MODEL_ROOT=/root/models/comic-prelayout
export COMIC_PRELAYOUT_PYTHON=/root/comic-prelayout-venv/bin/python
export COMIC_PRELAYOUT_DEVICE=cuda
python deploy/setup-prelayout-models.py --apply
python deploy/verify.py --app-root "$PWD" --prelayout-only
```

資產工具預設只查檔案與雜湊，`--apply` 才安裝驗證通過的缺項。已有檔案會重新校驗，內容不符時保留現況並列出路徑。離線建置時可加 `--source-dir` 使用預先下載的同名資產。需要 MangaLens 時加 `--with-mangalens`，並用 `COMIC_MANGALENS_MODEL` 或 `COMIC_DETECTION_CONFIG` 設定目標位置。

含預排版功能的完整鏡像以原有 `deploy/verify.py` 參數加上 `--with-prelayout` 驗收。`deploy/install-app.sh` 會在配置了預排版模型目錄或推理 Python 時執行此檢查，沿用應用 `.env`。依賴檢查可在無卡環境完成，核對模型、套件與所選 PyTorch 後端；另在目標 GPU 上執行真實推理。模型資產的來源與授權見 [模型說明](MODEL_GUIDE.md)。

## OCR 原文匯出

同步更新預排版 worker、6008 後端和正式前端資產。服務空閒時重啟 6008，再以「辨識原文並估字級」完成偵測。核對偵測輸出保留 `measure_ocr.json`，並從「匯入／匯出 → 匯出 OCR 原文」下載 `OCR_LP.txt` 和 `OCR_Meo.json`。兩份文件須保留同一批頁面、框號、識別原文及可確認的框內換行。使用已保存的舊偵測結果驗收原有換行、斜排列、窄標點及 CTD 漏列，重新匯出即可核對。缺少原文檔時下載會提示重跑。

已支援 `OCR_Meo.json` 匯出的服務，可更新前端建置資產以加入「用 OCR 原文試排」。用已有 OCR 的測試項目驗收，先取消並核對舊文字，再確認匯入並核對文字、換行和位置。

更新頂欄分組時，重新建置並載入前端資產。驗收「偵測與匹配」、「匯入／匯出」中的 OCR 格式選擇和排版匯入，以及修圖的「只偵測沒有 Mask 的頁面」入口。

跨行列單字框的字級校正隨預排版 worker 更新。它在新 OCR 偵測中使用本次 CTD 中間資料，已發布的量測沿用保存值。可用保留的遮罩、CTD 框及 OCR 結果重播計算，核對斜排案例和正常文字框。

## 單框斷句功能的部署

WebMCP 斷句候選的讀取工具隨前端建置發布。已具備單框斷句功能的服務只需替換建置後的前端資產並重新載入工作台。

匯入格式與斷句預設由 6008 後端處理，LP.txt 和 Meo.json 的套用選項位於前端確認視窗。部署時同步更新兩者。

在 6008 的 Web Python 環境按 `backend/requirements.txt` 安裝 `jieba==0.42.1` 與 `opencc-python-reimplemented==0.1.7`，同步後端與新建置的前端，並在服務空閒時重啟 6008。同步更新 CTD worker，讓新量測保存原文行數。詞典隨 Web 套件安裝，在首次產生候選時載入。舊鏡像的線上更新器會核對 requirements 雜湊，發行更新包時需搭配含此依賴的相容執行環境。

# 預排版字色修正（未部署）

更新後端後，新啟動的預排版偵測任務會使用修正的判色規則。已有項目若要套用新測量，須重新偵測，再將測量樣式套用到目標文字框。

# 預排版固定描邊（2026-11-16，未部署）

同步更新預排版匹配後端與正式前端資產，讓自動匹配與點選 OCR 測量框套用樣式在原字有描邊或需要去字修補時均固定使用 4px，其餘匹配文字為 0。已有文字不自動改寫；無模型、工作流或資料格式變更。部署前完成 lint、build 與後端測試；僅更新／重啟 6008，依既有安全規則確認無活動任務，不重啟 6006。

# 1.0.0 更新範圍

此版需要同步更新 6008 後端與正式前端資產，仍使用既有 `qwen21-native-int8-v1` 更新契約，不變更模型或推理參數。新預排版任務只產生 NPZ 修補層；舊 PNG 修補層不支援讀取，也不自動遷移或刪除項目。部署前保留既有項目備份；已有 NPZ 項目沿用原圖、排版及修訂資料。

本次發布 GitHub／Gitee 同包 Release，未執行 AutoDL 部署、重啟或鏡像發布。已有本機 MPS CTD／OCR 與正式 API 匯入驗證；不將這些結果視為 AutoDL CUDA 回歸。

# Python 預排版匯入工具

Windows 本機可使用 `.venv\Scripts\python.exe` 啟動匯入工具。獨立 CUDA 預排版可設定 `COMIC_PRELAYOUT_COMFY_MODE=standalone`，沿用本機模型和隔離推理 Python。其他程序的 GPU 使用須由各自的應用協調。Windows Web 環境按 `backend/requirements.txt` 安裝 `psutil`。

`scripts/import_prelayout.py` 與 `.agents/skills/prelayout-import/` 隨工程保存，使用專案 `.venv/bin/python` 和既有 Pillow／預排版解析器，無需新增模型或 MCP 服務。先啟動既有 6008；本機入口為 `./scripts/start-local.sh --no-open`。預設連線 `http://127.0.0.1:6008`，`--base-url` 可指定已有服務，不自行開關 AutoDL 或重啟服務。

圖片路徑與可選譯稿路徑屬於執行腳本的機器，檔案經既有 multipart API 上傳。`--check-only` 先檢查輸入及 OCR／GPU 可用性；無卡或 GPU 忙碌時停止，不降低計算方式。續作紀錄在本機忽略目錄 `var/prelayout-imports/`，應與該次輸入一起保留；未知寫入結果不得靠刪紀錄重跑。工具不需要部署前後端資產、不變更 ComfyUI，也不代表 AutoDL CUDA 推理已驗證。

# 0.2.20 多區塊修復裁切（2026-10-08，未部署）

前後端需同步更新：修復範圍新增多條水平／垂直線及點亮格子，僅選中裁切工具可操作；各格尺寸顯示在右下方外側，切頁保留 F1／F2／F3 模式。每個點亮格子是獨立推理輸入，全部完成後回貼並發布原尺寸成品，續跑保留已完成區塊。舊矩形設定與任務維持相容，JSON 匯入／匯出接受多線選格資料。沒有改模型工作流或推理參數。本版以同包 GitHub／Gitee 雙 Release 發布，AutoDL 部署尚未執行；涉及新裁切編排，目標 GPU 回歸仍須在部署前執行。

本機驗證：後端完整測試 427 項通過、1 項跳過。最終裁切／引擎／進度相關測試共 102 項通過；包含三流程的機械性分塊與回貼、部分區塊續跑、空選與全黑直通、不可變快照、JSON 交換、檔名碰撞及不重複編碼。`verify-local` 通過。前端 203 項測試、lint 與正式 build 通過；瀏覽器確認多線拉出／移動、點亮多格與雙側尺寸、20% 縮放邊線命中、跨頁保存、空選／整頁、保存失敗導航保護，以及切回 F2 後可編輯 Mask 且不改範圍。

# AutoDL 部署與重建手冊

## 0.2.21 Flux 白色標記（2026-10-11）

本次只將指定伺服器 `/root/comic-inpaint/workflows/` 內的批量與手塗 Flux 工作流 node 284 改為白色 `#FFFFFF`，node 295 標題與 `config/components.json` 對應 SHA-256 同步。先備份原檔，再確認 `active_job_id: null` 後原子替換；ComfyUI 使用者工作流為指向應用檔案的符號連結，無需另行覆蓋。原提示詞與其他參數完全保留，未更新前後端、未重啟 6006／6008、未修改使用者資料或開啟 GPU。

網頁新提交任務會讀取更新後的應用模板；已開啟的 ComfyUI 畫布需要重新載入工作流。伺服器目前為無卡模式，白色填充的實際生成效果尚未驗證；需在目標 GPU 上使用同一組原圖／非全黑 Mask 與相同 seed 對照修改前後結果。完整應用版本仍須透過正式更新包部署，本次窄範圍同步不代表完整 0.2.21 已部署。

## 0.2.19 裁切 JSON 導出與初始化匯入（未部署）

2026-10-07 新增獨立檔案交換：前端工具列「導出裁切 JSON」與新建項目「導入裁切 JSON」需配合新版後端的 JSON export 端點及可選 `repair_scope_file`。部署時需更新前後端；既有內部 `repair_scope.json` 仍用 page_id、不需遷移，完整項目 ZIP 仍排除範圍設定。外部檔用完整圖片檔名映射新 page_id，範圍以原圖像素驗證，不自動縮放；未知 JSON 檔名略過，無效範圍對應圖片與 Mask 不匯入，建立進度和檢測按保留頁面計算。略過報告保存於 project.json 並在前端展示。JSON 匯入是可選項，未選時沿用原本流程。此功能已在無 GPU 的本機環境驗證，0.2.19 更新包含正式前端构建；尚未部署 AutoDL 或製作鏡像。

## 0.2.19 新建項目匯入進度（未部署）

需同時同步後端 `backend/app` 與正式 `frontend/dist`，提供上傳位元組進度及伺服器逐檔驗證／逐頁建立進度查詢。沿用單一應用進程的部署方式，暫存進度登記位於該進程記憶體；既有項目不需遷移。只更新 6008，遵守無活動任務才部署的規則。此改動不涉及 GPU 模型或推理輸入，使用本機多頁上傳驗證即可；自動檢測仍需原有偵測環境。

## 選頁重跑與跨輪次比較（本地修改，未部署）

正式項目工作台新增部分頁提交與項目級輪次合成，部署需同步 `backend/app` 及完整正式 `frontend/dist`，保留已有 `projects`、`jobs`、模型與工作流 JSON。新任務只複製所選頁到 uploads；舊任務及單 run 合成 API 繼續可讀。頁面選擇、輪次候選、像素分配和輸出封存均是持久資料，不可只部署其中一端。

部署前先按現行規則確認沒有活動任務；更新 6008 不應重啟 6006。目標 GPU 回歸需用多頁、非全黑 Mask 各選部分頁與多套工作流，核對只執行所選頁、未選頁不產生候選、本輪 PDF 與下載範圍、失敗後續跑、跨輪次原尺寸採用及完整成品導出；另驗證全黑 Mask 直通和完整項目封存匯入。GPU 驗收完成前不宣稱已上線。

2026-09-24 本機迭代：工具列收緊並重新命名範圍按鈕，未設定頁面的預設範圍改為四邊內縮 10px。前後端均須更新以保持預覽與快照一致；既有 `repair_scope.json` 不修改、不遷移。

2026-09-24 手動四線作用範圍：前後端及任務輸入／回貼編排均有變更，需要同步後端與正式 frontend build；三套固定工作流 JSON 和模型參數未改。旧項目沒有 `repair_scope.json` 時預設關閉，不需資料遷移。編輯範圍只在本地項目內保存，既有封存匯入不套用外部範圍。

此功能目前僅完成本機開發，未部署。因涉及模型輸入裁切，部署驗收需在目標 GPU 上以非整頁矩形及非全黑 Mask 對所選三流程各做一次 smoke test，檢查輸入尺寸、原尺寸回貼、外圍像素與續跑；另涵蓋裁切後全黑 Mask 直通。只做輸入和機械性尺寸／回貼驗證，不作模型輸出品質拒收。遠端操作仍須先確認無 active job，6008 更新不得連帶重啟 6006；未驗證前不可宣稱 GPU 驗收完成。

## 工作流輪次介面預覽

輪次列表先切換選中，再點「前往比較合成」進入；準備頁「下一步」加大為醒目的主色按鈕。

本地使用 `npm --prefix frontend run preview:rounds`，監聽 127.0.0.1:5175，詳見 [素材準備與啟動](ROUNDS_PREVIEW.md)。此入口不需要 ComfyUI，不代理生成 API，不納入正式生產入口，也不需重啟現有 6008 服務。

預排版左右字級標示只顯示數字，不加「目前」或「計算」前綴；缺少數值時仍顯示「—」。

直排方向鍵及換行位置修正只涉及前端；本機驗收涵蓋不等長欄、最外欄邊界、連續換行、原生 Enter 後保存／重開。重建後在已開啟的頁面按 ⌘R 重新載入。`make start-local` 不會刷新瀏覽器已有分頁。

Safari／WebKit 已知限制：多欄直排的實際插入位置可能正確，但原生游標繪製向下偏移。2026-09-20 以相同字型、文字和程式在 Safari 重現；Chrome 測試頁與正式第 7 頁、300% 縮放下，「和」字後按 ↑ 正確停在「曾」字後。現階段直排原位編輯建議使用 Chrome；重啟後端不會修正 Safari 的繪製問題。參考 [WebKit 286961](https://bugs.webkit.org/show_bug.cgi?id=286961) 與 [310592](https://bugs.webkit.org/show_bug.cgi?id=310592)。

2026-09-20 原位文字編輯：Esc 改為保存並結束編輯，與 ⌘／Ctrl＋Enter 使用同一保存路徑；中文組字期間不攔截 Esc。預排版雙擊橫排／直排文字可直接輸入。這是前端變更，重新執行 `npm --prefix frontend run build` 後刷新本機頁面即可使用，不需要模型或後端資料遷移。尚未同步遠端；遠端更新仍依本文既有部署程序。

新工作台的新建項目使用標準資料夾輸入與多圖輸入，不依賴 `showDirectoryPicker`，配合單一匯入選單。瀏覽器可能枚舉子目錄，但只匯入第一層圖片；拖放資料夾則不枚舉子目錄。舊版批次的資料夾按鈕仍需安全上下文及 File System Access 支援，可改用拖入或多圖。部署後檢查原圖／可選 Mask 選取、第一層過濾與取消行為；確認編輯頁只顯示「自動檢測」，沒有外部 Mask 匯入。此次為靜態頁變更，不需重啟模型服務。

**2026-09-12 狀態：**新的項目工作台、第一／第三部分畫布及封存功能已完成本機實作整合，尚未部署到 AutoDL、未建立新 Tag／鏡像；RF＋MangaLens CUDA 與切換顯存仍待真實 GPU 驗收。不要把下面保留的三工作流歷史基線，或本機 CPU 測試，視為新偵測環境已可發布。

目前程式和資料契約見 [ARCHITECTURE.md](ARCHITECTURE.md)，需求基線見 [PROJECT_WORKBENCH_PLAN.md](PROJECT_WORKBENCH_PLAN.md)，偵測配置及已知依賴例外見 [DETECTION_MODELS.md](DETECTION_MODELS.md)。

本機測試可由 `COMIC_DETECTION_CONFIG` 指向未提交的配置，明確設 `device: "mps"` 或 `"cpu"`，並設定已有的模型路徑與 `COMIC_DETECTION_PYTHON`。不需要安裝 ComfyUI 才能測第一部分；正式 AutoDL 配置維持 `cuda:0`。更新第一部分雙畫布或模型装置支援後，先建置前端，再重啟本機服務以載入配置；保留原 `COMIC_DATA_ROOT`，不清除試用項目。Apple Silicon 可先複製 `scripts/local.env.example` 為 `var/local/start.env`，再執行 `make start-local`。該入口只綁定 `127.0.0.1:6008`、使用 `var/` 與 `mps`，不執行 `deploy/start-web.sh`，也不啟動 6006。

這份文件同時服務兩種情境，請先確認自己走哪一條路：

- **一般使用者：使用已發佈鏡像。** 鏡像內已包含 ComfyUI、三套正式工作流、依賴與 Web 應用；開機後直接打開 Web 頁面，不需要從零安裝。
- **維護者：從零重建或更新鏡像。** 需要重新核對模型來源、ComfyUI／節點版本、工作流、批次器與 GPU 回歸結果，再保存成新的 AutoDL 鏡像。

兩者不要混在一起。一般使用者不應執行從零安裝、拉取最新節點或改動模型連結。

## 新項目工作台：更新後的使用入口

本節描述本次程式更新後的介面，**不是既有遠端鏡像已更新的聲明**。6008 首頁是項目列表；每個項目必須先有原圖，可同時匯入 Mask。從項目進入「準備與編輯／批量修復／比較合成」，亦可由首頁「舊版批次與歷史」使用下節保留的原三步向導。

- 已有同名 Mask：建立項目後直接進第二部分，不要求先裝偵測模型。提交以不可變底圖＋Mask 快照執行，後續編輯不改變已提交輸入。
- 準備與編輯：筆刷／矩形、純色填充、待修補範圍、擦除、縮放／平移、撤銷／重做和自動保存；可單獨下載配對。RF＋MangaLens 需維護者另外配置權重與獨立 Python。
- 比較合成：只讀本項目完成任務的候選；同步比較、局部或整組採用、恢復底圖、保存來源分配與逐頁確認。羽化以保存後的伺服器預覽及導出為準。只需候選時，可跳過此步下載原第二部分結果。
- 導出項目：穩定保存點打包原圖、編輯、快照、候選及合成記錄；重新匯入分配新 ID，不覆蓋原項目、不恢復 GPU 任務。只導出成品則僅含確認後的 PNG。
- 刪除：先顯示名稱及用量並確認；活動任務／下載期間不能刪除。僅移除該項目和它擁有的 jobs，不影響舊版獨立任務或模型。

項目保存在 `<COMIC_DATA_ROOT>/projects/`，修復任務仍在 `jobs/`。關閉網頁不會刪掉保存內容。全黑 Mask 頁沿用提交底圖；整批全黑不等待 ComfyUI，不載入修復模型，也不建立空比較 PDF。無卡模式可以使用項目管理、畫布、已有候選的合成，以及全黑整批直通；不能執行 RF／MangaLens 或非空修補 GPU 推理。

## A. 既有批次版鏡像：一般使用者啟動即用

### 1. 選擇機型並開機

正式三工作流以單張 32 GB GPU 為目標。已驗證的機器是 RTX 4080 SUPER 32 GB；Qwen 和 Flux 的峰值分別達 31,505 MiB 和 31,699 MiB，顯存餘量很小。不要把「可在這張 32 GB 卡跑通」推廣成任意較小顯存卡也可用。

AutoDL 的無卡模式只適合查看文件、安裝 Web 依賴、核對磁碟和盤點模型／節點，**不能做 ComfyUI GPU 推理或三工作流驗證**。

### 2. 打開使用者頁面

鏡像啟動腳本應同時啟動：

- ComfyUI：`0.0.0.0:6006`，保留為 AutoDL `WebUI-6006` 原生調試入口；後端仍在本機用 `127.0.0.1:6006` 連接；
- 漫畫去字工作台：`0.0.0.0:6008`，作為 AutoDL 自定義服務對外入口。

在 AutoDL 控制台打開映射到 6008 的服務地址。非全黑的修復批次需要 Web 與 ComfyUI 均就緒；新版工作台的項目編輯和整批全黑直通不依賴 ComfyUI 可用。

若需要手動管理服務，使用倉庫的統一入口：

```bash
cd /root/comic-inpaint
./deploy/start.sh
./deploy/health-check.sh
```

無卡模式若只想預覽 6008 網站，不啟動 ComfyUI，可單獨執行 `./deploy/start-web.sh`；舊版頁面會顯示「等待推理引擎」，此時不能執行 GPU 推理；新版工作台仍可操作項目與 CPU 畫布。正式有卡使用執行 `start.sh`，它會依序啟動 6006 與 6008。

在 AutoDL 實例的「設定開機命令」中保存以下命令，之後由該實例製作的發行鏡像便可在有卡開機後自動啟動兩個入口：

```bash
bash /root/comic-inpaint/deploy/autodl-start.sh
```

`autodl-start.sh` 會分別嘗試啟動 6008 網站與 6006 ComfyUI；即使其中一項失敗，另一項仍會被嘗試。每次開機結果會追加到 `/root/autodl-tmp/comic-inpaint/logs/startup.log`，便於判斷開機命令是否真正執行，以及哪個服務啟動失敗。手動管理仍使用 `start.sh`，可直接在終端看到結果。

`install-app.sh` 以 root 執行時也會把同一入口安裝為 `/etc/autodl.sh`。這是鏡像內的後備入口：AutoDL 的容器開機程序會嘗試執行該文件，即使控制台沒有在本次開機正確注入自定義命令，鏡像仍能啟動服務。控制台命令與 `/etc/autodl.sh` 最終使用相同、可重複執行的啟動邏輯，不會因此建立第二套 ComfyUI。

不要另外在不同端口重複啟動第二套 ComfyUI。停止本應用時使用：

```bash
cd /root/comic-inpaint
./deploy/stop.sh
```

### 3. 提交批次（新版首頁的「舊版批次與歷史」入口）

1. 在第一步選擇原圖與黑白 Mask。兩邊均可選整個文件夾，或一次多選若干圖片。
2. 確認頁數配對無誤，再進入第二步選擇工作流；預設只選 Flux2 Klein，選一、二或三套均會生成比較 PDF（整批全黑 Mask 除外）。實際串行順序為 Flux、FireRed、Qwen。
3. 第三步輸入任務名稱。選擇原圖文件夾時會自動帶入文件夾名，提交時再追加 `_月日_時分秒`，例如 `第89話_0911_221530`。
4. 提交後設定向導會隱藏，頁面只顯示進度、目前結果下載及經警告確認的放棄按鈕。等待完成後下載一個 ZIP。

文件以 stem 配對，例如 `001.jpg` 對 `001.png`。文件夾模式只讀取第一層圖片並忽略子文件夾；文件夾或多選圖片模式再次選擇都會整批取代上一次選擇，不會累加。Mask 必須是 PNG，尺寸與原圖相同。使用者提供原圖與獨立 Mask；Qwen 2.1 工作流負責補洞、擴張 8px，再將修復 RGB 區域回貼。

多張圖片和多套模型會串行運行。瀏覽器顯示的「批量」不是同時把多張圖片塞進顯存；關閉或刷新頁面不會取消後端任務，重新打開後會恢復目前進度。任務運行時鎖定其他輸入，只能下載已完成結果或經警告確認後放棄任務。

### 4. 下載結果

完整三工作流下載包的預期結構是：

```text
inpaint_workflows/firered/
inpaint_workflows/qwen2511_lanpaint/
inpaint_workflows/flux2klein_lanpaint/
inpaint_workflows/<批次名>-三工作流對比.pdf
logs/
```

全黑 Mask 對應頁面會沿用當次底圖（舊版直接提交時為該次原圖），結果文件數仍完整，但比較 PDF 不包含該頁；新版整批全黑不生成空 PDF。
只選一套或兩套時，下載包只包含選中的工作流目錄，PDF 分別命名為 `<批次名>-單工作流對比.pdf` 或 `<批次名>-雙工作流對比.pdf`，欄位為原圖 + Mask 及選中的結果。

成功與已放棄但有結果的任務會保留在網站列表以及 `/root/autodl-tmp/comic-inpaint/jobs/<job-id>/`。6008 與 JupyterLab 都經過瀏覽器代理，大文件下載可能很慢；優先從 AutoDL 控制台取得 SSH 地址與端口，使用 `scp`、FileZilla 或 WinSCP 走 SFTP 下載網站顯示的 `download.zip` 完整路徑。2026-09-11 在參考實例上，同一張約 4 MB 圖片的 SSH 實測約為 1.44 MB/s，而當時瀏覽器代理只有十幾 KB/s；此數字只反映當次線路。JupyterLab 文件欄下載保留為備用方式。

### 5. 常見狀態

- **Web 可打開但 ComfyUI 未就緒**：先看健康檢查與 ComfyUI 日誌，不要重複提交任務。
- **任務長時間停在第一張**：大型模型冷載入可能暫時阻塞 ComfyUI HTTP；批次器會繼續輪詢。先查 GPU 和日誌，不要中途重啟服務。
- **輸入配對失敗**：檢查 stem、重複文件名、Mask PNG 和尺寸，不要靠文件夾排序修正。
- **顯存不足**：確認沒有其他 GPU 進程，也沒有並行啟動第二個任務或第二套 ComfyUI。

## B. 從零重建：維護者手冊

### 1. 重建原則

從零重建的目標不是「安裝最新版本」，而是重現一組經過 GPU 實測的相容環境。任何以下變更都視為環境變更，需要重新測試：

- ComfyUI、Python、PyTorch 或 CUDA 組合；
- 任一 custom node 或其 Python 依賴；
- 模型／LoRA／文本編碼器／VAE 文件；
- 工作流 JSON；
- LanPaint RGBA、裁切拼接或批次輸入邏輯。

不要僅依工作流 JSON 的節點 metadata 猜測實際安裝版本，也不要為求方便直接拉取 custom node 的最新分支。

### 2. 已驗證基線

2026-09-09 的成功基線如下：

| 項目 | 已驗證值 |
|---|---|
| 實例 | `pro-788873e1ad26` |
| GPU | NVIDIA GeForce RTX 4080 SUPER |
| 可見顯存 | 32,760 MiB |
| ComfyUI | 0.34.0 |
| Python | 3.12.3 |
| PyTorch | 2.8.0+cu128 |
| comfy-cli | 1.20.0 |
| 顯存模式 | NORMAL_VRAM |
| Attention | PyTorch attention |
| Async weight offloading | 開啟，2 streams |
| Pinned memory | 開啟 |

當時 PyTorch 為 CUDA 12.8，ComfyUI 日誌提示 `comfy_kitchen` 的 CUDA/Triton 優化後端未啟用並建議 CUDA 13.0 或以上。該次測試沒有升級，因為目的在驗證鏡像原狀；重建時若升級 CUDA／PyTorch，必須把它當成新基線重新回歸，而不能沿用上述性能結論。

### 3. 鎖定組件版本

2026-09-11 已從參考鏡像完成實際盤點。完整來源、commit、目錄樹 SHA256 及三份工作流 JSON SHA256 以 [`config/components.json`](../config/components.json) 為唯一版本記錄；本文只列易讀摘要：

| 組件 | 已驗證版本／修訂 | 安裝形態 |
|---|---|---|
| ComfyUI-Inpaint-CropAndStitch | 3.0.14 | 參考鏡像內的 archive；以 tree SHA256 鎖定 |
| LanPaint | 2.1.0 | `LanPaint-2.1.0.zip`；以 tree SHA256 鎖定 |
| ComfyUI-KJNodes | commit `6c996e1` | Git |
| rgthree-comfy | commit `2c5342a` | Git |
| ComfyUI-Easy-Use | 1.4.1 | 參考鏡像內的 archive；以 tree SHA256 鎖定 |
| ComfyUI_LayerStyle | Gitee commit `b1b7a6c` | Git |

短 commit 只方便閱讀；安裝和驗證必須使用 `config/components.json` 中的完整值。對 archive 安裝，版本號相同仍不足以證明內容相同，必須核對整個節點目錄的 tree SHA256。LanPaint 的已驗證來源是本地 archive，不能用名稱相近的 Git 倉庫替代。

每次建立新基線或在釋放／覆蓋參考鏡像以前，仍應用無卡模式完成只讀盤點：

- 保存 `ComfyUI/custom_nodes` 的目錄清單；
- 對 Git 安裝的節點記錄 remote URL、commit SHA 和 dirty 狀態；
- 對非 Git／ZIP 安裝的節點記錄來源包、版本文件及整個目錄校驗摘要；
- 記錄 ComfyUI 本體版本、Python 版本和依賴鎖定清單；
- 核對每個模型符號連結的最終來源、文件大小與可取得的 SHA256。

無卡模式可以做這些盤點與安裝，但不能完成最後的 GPU 驗證。新加入而尚未取證的組件不得在文件或設定中虛構為已鎖定版本。

### 4. 準備文件系統

建議固定以下布局：

```text
/root/ComfyUI/                         # ComfyUI 與 custom nodes
/root/comic-inpaint/                   # 本倉庫發行內容
/root/autodl-tmp/comic-inpaint/jobs/   # 使用者修復任務、候選與日誌
/root/autodl-tmp/comic-inpaint/projects/ # 原圖、編輯修訂、快照、合成及封存
```

更新程式時只傳送已建置的前端、後端、配置與發行腳本；不要直接複製含 `var/`、`projects/`、`jobs/`、封存或使用者圖片的整個開發目錄。保留現有 `COMIC_DATA_ROOT`，不要用程式同步覆蓋伺服器資料。新資料結構依 project/job ID 分開保存，不要求遷移既有獨立 jobs。

部署前檢查系統盤與資料盤可用空間。2026-09-11 參考實例在無卡模式下的 `/root/ComfyUI` 所在環境顯示約 30 GB、已用 6.6 GB、可用 23 GB；這只是當時快照，不是最低硬盤需求。公共模型庫或其他掛載的佔用方式可能不同，應以當前實例的實際掛載與模型文件大小重新計算。

應用程式預設放到 `/root/comic-inpaint`。安裝入口負責建立 Python 虛擬環境、安裝後端依賴、構建前端和建立資料目錄。參考鏡像沒有預裝 Node.js，因此正式發行包應帶上已通過本地建置的 `frontend/dist`；腳本在有 npm 時會重新構建，沒有 npm 時使用該預構建版本：

```bash
cd /root/comic-inpaint
./deploy/install-app.sh
```

環境變數以 `.env.example` 為基礎，不把密鑰寫進 `.env`：

```bash
COMIC_APP_ROOT=/root/comic-inpaint
COMFY_ROOT=/root/ComfyUI
COMFY_URL=http://127.0.0.1:6006
COMFY_LISTEN=0.0.0.0
APP_PYTHON=/root/miniconda3/bin/python
COMIC_DATA_ROOT=/root/autodl-tmp/comic-inpaint
COMIC_WEB_HOST=0.0.0.0
COMIC_WEB_PORT=6008
COMIC_MAX_UPLOAD_MB=2048
```

### 5. 安裝 ComfyUI 與 custom nodes

1. 安裝與基線一致的 ComfyUI、Python、PyTorch/CUDA 組合。
2. 按盤點記錄安裝六個 custom nodes 的精確版本。
3. 安裝各節點在該版本聲明的依賴。
4. 把 `workflows/` 的三份正式 JSON 複製到 `/root/ComfyUI/user/default/workflows/`。
5. 不改動提示詞、採樣步數、CFG、LoRA 和 crop/stitch 參數。

LanPaint、CropAndStitch 與 Easy-Use 的參考鏡像內容不是以可 checkout 的 Git commit 鎖定。必須取得已驗證的同一 archive／目錄內容並通過 tree SHA256；只有版本文字相同不能替代內容校驗。若 archive 不在重建材料中，重建在此處視為被依賴來源阻塞，應先從受信任的發佈材料補齊，不能自行換成最新版本。

### 6. 準備模型連結

模型目標與已使用的來源候選記錄在 `config/models.json`。當前清單包括：

| 類別 | 目標文件名 |
|---|---|
| FireRed 主模型 | `diffusion_models/FireRed-Image-Edit-1.1_fp8mixed_comfy.safetensors` |
| FireRed Lightning LoRA | `loras/FireRed-Image-Edit-1.1-Lightning-8steps-v1.2.safetensors` |
| Qwen 2.1 INT8 主模型 | `diffusion_models/qwen_image_2.1_int8_convrot.safetensors` |
| Qwen3VL 8B INT8 編碼器 | `text_encoders/qwen3vl_8b_int8_convrot.safetensors` |
| Qwen 2.1 BF16 VAE | `vae/qwen_image_2.1_vae_bf16.safetensors` |
| FireRed 使用的 Qwen 2.5 VL 編碼器 | `text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors` |
| FireRed 使用的 Qwen Image VAE | `vae/qwen_image_vae.safetensors` |
| Flux2 Klein 9B FP8 | `diffusion_models/flux-2-klein-9b-fp8.safetensors` |
| Qwen3 文本編碼器 | `text_encoders/qwen_3_8b_fp8mixed.safetensors` |
| Flux2 VAE | `vae/flux2-vae.safetensors` |

執行模型準備工具前，先確認每個 `source_candidates` 在當前 AutoDL 環境中是實際文件。公共庫的物件路徑是已驗證實例的記錄，不保證在另一個地區、鏡像或帳戶中永遠相同；不存在時應停止並補充正確來源，不要建立失效連結，也不要悄悄下載另一個同名模型。

```bash
cd /root/comic-inpaint
/root/miniconda3/bin/python deploy/setup-models.py --comfy-root /root/ComfyUI
# 確認 PLAN 與來源無誤後才建立缺少的連結
/root/miniconda3/bin/python deploy/setup-models.py --comfy-root /root/ComfyUI --apply
```

目前工具會檢查來源候選、既有目標、失效連結及指向不同來源的衝突；預設只顯示計畫，只有 `--apply` 會建立缺少的連結。模型準備必須遵守：

- 先建立 `models/diffusion_models`、`models/loras`、`models/text_encoders`、`models/vae`；
- 同名普通文件存在時不覆蓋；
- 同名符號連結指向不同來源時不覆蓋；
- 建立後另以最終解析路徑、文件大小及已知校驗值驗證；工具會核對設定中的測試文件大小，已提供 SHA256 的文件再由 `verify.py` 核對；
- 目前只有 FireRed Lightning LoRA 在設定中記錄了已知 SHA256；其他文件沒有可靠 SHA256 時必須明確顯示「未提供」，不能偽造成功校驗。

### 6a. 可選 RF／MangaLens 偵測環境

本步新增第一部分偵測能力，不替代前節的三工作流模型準備。權重由使用者或維護者上傳；應用不下載。`config/detection-models.json` 記錄兩個模型的來源、預設路徑與參考 SHA-256；可用 `COMIC_RF_MODEL` 和 `COMIC_MANGALENS_MODEL` 覆寫路径。預設目標如下：

```text
/root/autodl-tmp/models/koharu-layout-rfdetr-seg-2xl-1152/model.safetensors
/root/autodl-tmp/models/mangalens.pt
```

另建偵測專用 Python 3.12 環境，按 [DETECTION_MODELS.md](DETECTION_MODELS.md) 的候選依賴及明示例外安裝，再把 `COMIC_DETECTION_PYTHON` 設為其 Python 絕對路徑。`requirements-detection.txt` 不是已通過 CUDA 驗證的完整鎖定檔：RF-DETR 與 supervision 的 pyDeprecate metadata 存在已知衝突，文件記錄了參考環境採用的獨立 `--no-deps` RF 安裝方式。不要把這套依賴裝進 ComfyUI 或 Web 的 `.venv`，也不要無聲更改原三流程環境。

例如，完成獨立環境準備後，可在啟動配置中設定：

```bash
COMIC_DETECTION_PYTHON=/root/comic-detection-venv/bin/python
COMIC_DETECTION_CONFIG=/root/comic-inpaint/config/detection-models.json
```

未設 Python、缺權重或配置不符時，`GET /api/detection/availability` 顯示原因；只有偵測按鈕不可用。此端點的 `available` 只代表基本檔案準備，不代表 CUDA 已驗證；真正工作進程還要核對權重雜湊、全部頁面輸入、CUDA 及可用顯存。

偵測和修復共用 GPU gate。偵測開始前檢查 ComfyUI 無外部工作並卸載閒置模型，然後依次運行全批 RF、全批 MangaLens、CPU 分類。不要在偵測保留期間手工向 6006 提交工作，也不要為清顯存重啟 ComfyUI。偵測的取消會等待子進程退出；重啟後仍有舊程序時會阻擋新 GPU 任務，待程序退出後使用恢復操作。

### 7. 靜態預檢（無卡可做）

在啟動 GPU 前執行部署檢查：

```bash
cd /root/comic-inpaint
/root/miniconda3/bin/python deploy/verify.py --comfy-root /root/ComfyUI
```

目前 `verify.py` 自動確認：

- ComfyUI 主程序和前端構建入口存在；
- 六個 custom node 目錄存在，Git 安裝核對 commit，archive 安裝核對可重現的目錄 tree SHA256；
- 倉庫內與 ComfyUI 內三份工作流的 SHA256 均符合 `config/components.json`；
- 九個模型目標都能解析到存在的普通文件。

節點 Python 依賴、ComfyUI input/output 可寫性、端口占用、Git dirty 狀態與敏感資料掃描目前不在 `verify.py` 的自動範圍，維護者仍需按本手冊逐項人工核對。

靜態預檢通過只表示相應的原第二部分文件準備完整，不表示三套模型能成功推理，也不驗證 RF／MangaLens CUDA 環境。新偵測環境另按前節與偵測模型文件檢查。

### 8. GPU 回歸測試

從零重建必須開 GPU 完成實際測試。因為模型、節點或環境已變更，先各用一組非全黑 Mask 做一次 smoke test；通過後再運行預定的完整測試批次。對已建立且未變更的正式鏡像，日常批次則不需要每次先跑 smoke test。

測試必須遵循：

- 先驗證全部 source/Mask 的 stem、尺寸與 Mask 方向；
- Qwen 2.1 走 `run_qwen21_batch.py`：原圖與原始 Mask 分離，補洞後擴張 8px，RGB 單成品；
- 三套工作流串行運行；
- 每套工作流一次跑完所有待處理頁，再切換模型；
- 每秒採樣顯存，保存 CSV、摘要、批次器與 ComfyUI 日誌；
- 以輸出文件數與預期 stem 逐一核對成功，不只看退出碼；
- 不對 Qwen 輸出做內容分數、自動篩選或拒絕。

已驗證基線的兩頁結果是 2/2、2/2、2/2 成功，三套監控時段合計 303.223 秒，無 OOM。新的回歸結果應另建帶日期的記錄，不覆寫舊基線。

新增工作台還須完成以下針對性驗收；不因原第二部分曾經成功，就跳過新增輸入及排程邊界：

- 權重到位後，先一頁 RF＋MangaLens CUDA smoke test，再小批次確認原尺寸文字／氣泡分割、分類與人工 edited 保護。
- 核對全批模型順序、子進程退出、載入／推理耗時與顯存；確認偵測→ComfyUI 修復，以及修復→偵測切換不並行佔卡。
- 從項目 Mask 直入及第一部分輸出各建立快照，按受影響流程測試配對、Qwen 補洞／擴張及遮罩外像素保持；全黑整批應在 ComfyUI 未啟動時仍完整輸出。
- 以完成候選驗收第三部分局部來源、尺寸拒絕、羽化伺服器預覽與成品一致；確認未確認／缺頁不被標為完整成品。
- 封存移到另一資料目錄再匯入，重開編輯及合成；測試活動任務／下載時刪除受阻，以及舊版 jobs 仍可讀取下載。

上述新工作台的目標 GPU 與遠端集成驗收在本次本機實作階段尚未完成。

### 9. 比較 PDF 與交付驗證

選中的一、二或三套工作流全部完成後，在遠端主機直接生成比較 PDF，並與圖片、日誌一起打成單一下載包。PDF 欄位先是原圖 + Mask，再依 Flux、FireRed、Qwen 的順序放入選中的工作流；全黑 Mask 頁面省略，整批全黑不生成 PDF。

原第二部分的候選結果交付包只包含：

- 實際選中的 `inpaint_workflows/<workflow>/`；
- 有非全黑 Mask 頁時的比較 PDF；
- 獨立頂層 `logs/`。

不要把 `raw_*`、ComfyUI 臨時輸入或任務中間工作流混入結果目錄。

完整項目封存和最終成品 ZIP 是另外兩種下載：完整項目可包含原圖、修訂、快照、候選與合成來源；只導出成品只含全部已確認 PNG。不要用原候選包的清单限制完整項目封存，也不要把候選 ZIP 說成最終人工成品。

### 10. 發佈前清理與保存鏡像

先確認沒有活動修復／偵測／下載，且必要項目和結果已另存，再停止兩個應用服務並查看清理計畫：

```bash
cd /root/comic-inpaint
./deploy/stop.sh
./deploy/prepublish-clean.sh
```

新版清理計畫必須涵蓋本應用的 **projects／jobs／logs／run**、`web_*` ComfyUI 暫存和 Qwen RGBA 暫存。projects 內含原圖、人工編輯、快照、偵測快取、候選引用、合成與封存；不能只清 jobs 就保存公開鏡像。先核對實際清單及資料根目錄，確認必要資料已取回、列出的目標確實可刪，再明確套用：

```bash
./deploy/prepublish-clean.sh --apply
```

清理完成後再次執行靜態預檢，並確認：

- 沒有 AutoDL Token、SSH 密鑰、密碼或 API Key；
- 沒有使用者項目、原圖、人工編輯、快照、偵測快取、成品／候選、完整封存、比較 PDF、顯存／ComfyUI 日誌；
- 沒有 macOS `._*` 文件；
- 正式工作流、批次器、前端構建、後端依賴與模型連結仍完整；若發布第一部分偵測，另確認獨立偵測環境及上傳權重仍完整；
- 啟動腳本保持 6006 為原生 ComfyUI、6008 為批量網站；
- 實例處於乾淨、停止服務的狀態，再在 AutoDL 控制台保存鏡像。

公開鏡像不是把本地 Docker Image 推給 AutoDL，而是從已配置並清理過的 AutoDL 實例保存。公共模型應盡量保留為平台公共庫的有效符號連結，避免把可共享的大模型重複烘焙進系統盤；本地自有且無公共來源的模型／LoRA 則必須確認發佈授權與存放位置。

## C. 發佈後維護

- 每個發佈版本記錄鏡像 ID、日期、硬件、ComfyUI／Python／PyTorch、custom node 精確版本、模型校驗和與回歸批次。
- 版本升級在新實例中完成，不直接破壞唯一的已驗證鏡像。
- 更新前以 `/api/health` 確認 `active_job_id` 與 `gpu_owner` 都為空，並核對沒有活動項目操作；只更新 Web 程式時先完成 lint／build／後端測試，再同步已建置 `frontend/dist` 和確定 commit 的程式，以 `deploy/restart-web.sh` 只重啟 6008，確認 6006 PID 未改變。
- 若只修改 Web UI 且不影響輸入與批次器，可做 API／介面回歸；若觸及工作流、節點、模型或格式轉換，按受影響邊界做真實 GPU 回歸。新增 RF／MangaLens 不能沿用三修復模型的歷史結論，須独立驗收並測試共享 GPU 切換。
- 若 AutoDL 公共庫路徑失效，先更新來源映射並驗證實際文件，再建立新鏡像版本；不要在使用者啟動時臨時下載數十 GB 模型。
- 保留每次成功基線的測試報告，速度比較始終分開記錄冷載入與暖機推理。

React 19 的確認視窗使用受控 Modal 或 Modal.useModal。更新前端構建後應檢查刪除視窗能開啟及取消；不需重啟後端或模型服務。

第一部分工具更新只需重新構建前端；不更改權重或執行 GPU。部署後檢查矩形／畫筆操作、魔法棒四種模式與預覽、套索 Enter／Esc、右鍵與 Cmd／Ctrl＋右鍵、局部範圍套用／取消／撤銷。長按拖曳使用 Pointer Capture，瀏覽器畫布右鍵選單停用。局部視窗先保存副本，只有套用後主頁才保存到伺服器；詳見 [EDITOR_TOOLS.md](EDITOR_TOOLS.md)。

工具列整理後須檢查 F1／F2 常駐按鈕、重新開頁保留選擇與互換提示；分別確認 F1／F2 下同一框內的純色填充與待修補 Mask 互換結果一致，空白和框外不變；互換僅由 Cmd／Ctrl＋右鍵拖框觸發，沒有按鈕或 F12 綁定。仍只更新靜態前端，不重啟模型。


### 氣泡分類及重新檢測驗收

需同時更新前端與後端。重啟 Web 服務前確認 `/api/health` 沒有 active job／GPU owner；保留原資料目錄和偵測環境。確認自動檢測彈窗顯示項目名稱、全部頁數、覆蓋人工修改與匯入 Mask，取消不提交，確認送 `replace_existing: true`。舊項目不在升級時自動重新分類或執行模型。

分類同步已通過真實第 2 頁快取對照及純影像測試；未更換 RF／MangaLens 權重、依賴、推理參數或三套修復工作流。這不是新的 AutoDL CUDA 驗收。使用者要套用新分類時，可在頁面確認後重跑自動檢測。

### 自動檢測設定驗收（2026-09-12）

需同步更新後端與前端，Web 重啟前確認沒有執行中的任務。新建視窗的圖片匯入區下方應顯示四項設定；建立時依「建立後立即自動檢測」選擇啟動模型或只保存設定。重新開啟項目後，檢測視窗應帶回設定，並在同一視窗提示覆蓋範圍；取消不得提交。匯出／重新匯入項目應保留設定。關閉氣泡辨識後，缺少 MangaLens 不應阻擋 RF；既有裝置選擇仍由伺服器配置決定。


## 預排版部署準備

頁碼導覽位於頂部工具列下方，橫向排列並自動換行，不佔左側欄位；頁數較多時導覽區最高佔視窗 25%，其餘頁碼可在區內捲動。既有點頁跳轉、目前頁高亮、連續捲動與顯示切換邏輯保留。

更新前端後，重新載入預排版工作區，開啟「偵測原圖文字」即可核對「用 MangaLens 泡身質心定位」預設已勾選。

更新看圖介面時一併重建正式與離線前端。在 iPad Safari 開啟多頁項目，滑動漫畫確認網址列收合，再收起頂部並用左下箭頭來回翻頁。切換右上角的等高模式，確認轉向後整張圖仍與可視區等高，並從左上角開啟下一篇。

在預排版的「編輯」列開啟「懸浮工具欄」，核對分組及排列按鈕。拖動標題列、收起頂部，確認浮窗仍可操作並能關閉。

替換分組範本需同步更新後端與前端。用測試項目核對重排前後的文字框對應，確認未對應的使用中分組會阻止保存。

更新前端後可在測試項目匯入同話 Koharu 結果，檢查保存後的字體與分組、未匹配框及跨頁撤銷。

「上傳去字圖」目前只隱藏前端入口，底層 API 與既有圖片保留。此介面調整只需更新前端構建，不需重啟後端或重新生成底圖。

原圖對照改為左編輯、右原圖；單字框提示需要本次前後端一起更新。舊偵測資料的 `page-characters/` 快取由首次頁面讀取建立，不須重新跑模型；服務帳號須能寫入預排版資料目錄。驗收單字框座標與縮放、W／H／FS、hover 不修改文字、關閉偵測框及多頁連續捲動。

文字快捷鍵更新只需重建前端，不增加模型、Python 依賴或資料遷移。先執行 `npm --prefix frontend run test:prelayout-shortcuts`、lint、build 及既有後端測試；同步前端後在目標瀏覽器人工確認方向鍵 1／10／50 px、字級 2／10、旋轉 1°／5°、Option／Alt 符號鍵與滾輪、多選差值、輸入框／組字避讓、長按撤銷及普通上下捲動；選框上方字級按鈕須確認增減 2／10，下方旋轉按鈕須確認 1°／5°，並檢查多選、縮放後點擊大小及不誤觸拖曳。離線邏輯測試不代表各平台瀏覽器的原生保留鍵已驗收。

本次頂部快捷鍵說明與文字框剪貼也只需重建前端，沒有資料遷移。部署後確認說明位於標題列下方、工具列上方，初次開啟即顯示全部三組內容，25vh 內可捲動並可收起；窄畫面不可遮住操作按鈕。另驗收非編輯狀態的單框 ⌘／Ctrl＋C 不改系統剪貼簿、⌘／Ctrl＋V 完整貼上、⌘／Ctrl＋P 保留系統純文字換行與框樣式，且貼上中心使用左側編輯畫布指標。多選、無快照與無有效指標須只提示不新增；原位編輯中的 C／V 與 P 維持原生行為。Mac 另驗收 ⌘＋單擊，其他平台不宣稱支援此入口。

預排版排版輸出只提供 `Meo.json`，不提供項目 ZIP 匯出或 `/export/archive` API。更新後確認頂部僅有「匯出 Meo.json」，下載前完成保存；關閉及重新開啟網頁仍從伺服器恢復原有項目。既有封存匯入保留相容性，修圖模組的匯出行為不受此設定影響。

預排版保存單陣列 NPZ overlay，前端原圖／透明層／文字分層渲染，不建立磁碟 JPEG 預覽快取。此項需更新前後端，先完成正式 frontend build，再依既有空閒檢查重啟6008；不需要重啟6006。驗收 NPZ 型別／尺寸、全透明與半透明、原圖及 overlay 獨立接口、差異高亮、局部對比、大頁分塊與載入失敗重試，並確認操作後沒有 `previews/` 或修補 PNG。

偵測完成後保留正式量測及精簡單字框，清除 OCR/debug/progressing，驗收重新匯入譯稿與匹配仍可用、封存往返不丟單字框、缺少正式資料會報錯。輸入副本只在結果成功存入項目且程序退出後回收；失敗／取消及不完整結果保留。不遷移其他既有項目或提供舊 PNG inpainted 兼容分支。真實模型／MPS 測試與 CUDA 驗收分開記錄，來源素材不改。

本地模型測試與鏡像驗收分開：可用工程外已有 CTD／OCR、字型及 Python，Apple Silicon 明確設定 `COMIC_PRELAYOUT_DEVICE=mps`，執行 `prelayout_core.check --device mps` 後，透過網頁 API 測試完整流程。這種模式保持 GPU 任務互斥，不需要啟動 CUDA ComfyUI，也不會自動回退 CPU。鏡像使用預設 `COMIC_PRELAYOUT_DEVICE=cuda`，仍須完成下列 CUDA 和顯存交接驗收；本地 MPS 結果不能代替。資產清單及設定集中於 [README](../README.md#預排版模型與配套資產)。

本節是本地開發完成後的準備清單，尚未在 AutoDL 執行。預排版與圖片修復共用 6008 服務，模型與資料各自位於工程外。模型資產、來源、精確雜湊和環境變數以 [README 的預排版區塊](../README.md#預排版模型與配套資產)為準。

1. 確認本地工作樹驗證結果，依使用者的發布安排選定 `codex/prelayout-web` 的明確 commit；本次僅本地提交，未推送或部署。發行內容使用該 commit 的原始碼與成功構建的 `frontend/dist`，不要直接同步整個開發目錄。排除 `.venv`、`node_modules`、`var-test`、測試圖片、報告、日誌及模型；保留核心來源授權文件。
2. 將 README 列出的五項資產直接上傳到 `/root/models/comic-prelayout`，不經 Git。保留所用模型、字型的來源授權材料。單字框偵測只要求 CTD；要提供預設 OCR 字級功能，必須準備全部五項。
3. 在 `/root/comic-prelayout-venv` 建立隔離環境。先按 [PyTorch 官方安裝說明](https://pytorch.org/get-started/locally/)選擇與目標驅動／Python 相容的 CUDA PyTorch 和 torchvision，再安裝 `backend/requirements-prelayout.txt`。這份檔案是本機 macOS 來源版本記錄，目標 Linux wheel 或依賴不相容時需在此隔離環境調整並重新驗證，不能改 ComfyUI 環境或宣稱已具備可重建的 CUDA 鎖定組合。系統須提供 `ps`／程序群組信號能力。
4. 在服務 `.env` 設定三個 `COMIC_PRELAYOUT_*` 變數；資料根預設 `/root/autodl-tmp/comic-inpaint/prelayout`。確認服務帳號可讀模型與字型、執行外部 Python、寫入預排版資料目錄。不要使用修圖 projects／jobs 目錄作預排版根目錄。
5. 執行 README 的 `prelayout_core.check --require-cuda`；必須同時通過五項資產雜湊、核心依賴、字型指標與 CUDA。再執行既有 `deploy/verify.py` 檢查 ComfyUI／工作流資源。兩個工具責任不同，都不是實際推理成功證據。
6. 同步程式前讀取 `/api/health`，確認 `active_job_id`、`gpu_owner` 都為空，並確認沒有活動預排版工作／下載。Web 更新只用 `deploy/restart-web.sh`，核對 6008 回應與新前端資產，確認 6006 PID 沒有改變。
7. 在新環境先以一頁真實漫畫做 CTD＋OCR smoke test，再測兩種字級方法及含無文字頁的多頁批次。保存任務日誌，核對全部頁面、量測位置、字級、顏色、方向與 BT 匹配，測試重新偵測不覆蓋人工排版。
8. 驗收預排版偵測 → 修復 → 預排版偵測、RF／MangaLens → 預排版的互斥與切換；記錄 CUDA、顯存、模型載入與階段耗時。測試取消、worker 異常退出和 Web 重啟，確認子程序退出後才允許下一個 GPU 任務。不要在此期間繞過應用向 6006 手動提交。
9. 在 6008 真實瀏覽器測試連續捲動、移動／旋轉、固定字型、弱網保存與封存重開。完成後保存 Python／pip／CUDA 環境清單、資產雜湊和測試報告，再按發行流程決定 Tag／鏡像。

發布公開鏡像前，先取回使用者資料，停止服務並執行清理預覽。`deploy/prepublish_clean.py` 現在也列出預排版 `projects/`、`preferences/` 和暫存 `prelayout-*.zip`，不刪除外置模型；自訂資料根使用同一個 `COMIC_PRELAYOUT_DATA_ROOT` 或 `--prelayout-root`。此腳本不自動載入 `.env`，需在執行環境提供實際資料根，核對列出的精確路徑後才按既有規則 `--apply`。本次只以臨時合成資料測試清理契約，未清理任何使用者或遠端資料。

若 GPU／CUDA 驗收尚未完成，仍可部署供測試的人工預排版介面並保持模型功能不可用；不能將該狀態發布為「CTD／OCR 已可用」的完整鏡像。
## 邊緣塗白頁面

本功能沿用單一 6008 FastAPI 服務，無需新增模型、Swift 環境、GPU 任務或對外端口。部署需包含新增的 `backend/app/edgewhite*.py`、`backend/imaging/edgewhite.py` 及完整前端正式建置；建置會產生獨立 `guide-snap.worker-*.js`，不可只更新主 JS 而遺漏 Worker。

資料目錄新增 `<COMIC_DATA_ROOT>/edgewhite/`，應可持久寫入，並納入備份與發布前的使用者資料清理範圍。原件、草稿與輸出皆屬使用者資料，不能帶入公開鏡像。不要將本機測試目錄或來源 Mac 工程路徑部署上線。

一般資料夾選取使用瀏覽器支援的目錄 API；不支援時用拖入資料夾或多選圖片。讀取只到第一層，不使用 `webkitdirectory`。反向代理須允許既有 `/api/*`、multipart 請求及靜態 Worker 資產。Hash 路由不需要額外服務端 SPA 路徑回退。

這次僅完成本機開發；實際部署仍須按既有規範先檢查 GPU 空閒、建置成功，僅重啟 6008，並驗證 6006 未受影響。


### 2026-09-12 匯入入口修訂（取代此前非遞歸選取器方案）

使用者已允許瀏覽器掃描子目錄。新建集合改為單一匯入區：點擊唯一匯入區後，在選單選擇「多張圖片」或「單個資料夾」，也可直接拖入；資料夾模式使用標準 `input webkitdirectory`，不再呼叫 `showDirectoryPicker`。瀏覽器可列舉子目錄，應用只匯入第一層圖片，避免包含 deal 成品。因瀏覽器原生檔案選擇器區分圖片多選及目錄模式，兩種模式由同一入口的選單選取，不再有獨立資料夾按鈕。

內建瀏覽器實測：經資料夾選擇器指定第 82 話目錄，顯示 21 張並略過 1 個子資料夾；點擊主區開啟多選選擇器，選入 2 張測試圖片成功。此前 showDirectoryPicker 的阻塞不再適用於新版入口。lint、build、18 項前端及 61 項後端測試通過。

## 三個工作區合併（2026-09-12）

`codex/prelayout-web`（8cdc3c7）及 `codex/edgewhite-web`（74b4ec8）合入 `codex/project-workbench`。修圖仍為預設入口，首頁增加預排版和邊緣塗白；三部分沒有強制前後依賴。統一的 hash 路由在離開編輯頁前保存，失敗則留在原頁。修圖頁保持掛載並在隱藏時禁止互動，返回時保留原圖片與步驟；附加模組按需載入。

資料分別位於 `<COMIC_DATA_ROOT>/projects`、`prelayout`、`edgewhite`，API 使用獨立路徑；合併不搬移其他工作樹的試用資料。預排版自訂根目錄不得重疊修圖、jobs 或 edgewhite。CTD／OCR 與修圖偵測／ComfyUI 共用 ResourceGate，程序恢復時保留全部仍存活的佔用。原修圖工作流、批次器、輸入轉換與合成核心未改。

整合驗收：前端 lint／build 與 58 項測試通過；後端 194 項測試通過。隔離瀏覽器使用合成圖片驗證三個入口與編輯頁、預排版文字修改跨模組返回後仍保存、返回修圖仍停在批量修復步驟。三個 API 清單各只包含自己的測試項目；無 GPU 任務。`make verify-local` 的倉庫工作流與前端通過，本機 /root/ComfyUI 缺 19 項外部環境；未做新的 CUDA 驗收。

## 手塗工作流副本

新增「Flux手塗去字」、「FireRed手塗去字」、「Qwen手塗去字」，使用 ComfyUI 原生遮罩編輯器。原三套生產工作流及網頁批次配置保持不變；使用與部署方式見[手塗工作流說明](../workflows/handpaint/README.md)。目前完成結構檢查，GPU 推理驗收待有卡環境執行。


<!-- comparison-view-review -->
比較合成交互更新：第一張為唯一成品預覽，成功顯示即確認；切頁保留視圖設定，候選面板直接選取採用。所有頁面已確認才可輸出，匯出不代替瀏覽確認。詳細行為見 `docs/COMPARISON_PARITY.md`。本輪僅本地構建與測試，尚未部署遠端。


比較合成提供「多圖對比」「整體＋局部」「區域卡片」，同一瀏覽器記住上次模式。三種方式共用 uint16 像素來源分配、保存、羽化及輸出；切換前保存，失敗時保留原模式。新區域模式使用現有候選及差異 Mask，無新增模型或 GPU 流程；只更新前端構建即可。詳見 `docs/COMPARISON_PARITY.md`。

項目頁右上常駐「導出結果」，與「導出項目」並排。導出先保存並讀取最新合成狀態；仍有待確認頁面時顯示數量並前往第一張待確認頁，不自動替使用者確認整批。全部確認後下載結果 ZIP。僅前端更新。


### 2026-09-13 新建與匯入觸發時機

新建預排版上傳完成後立即詢問 CTD 識別；LP.txt 確認匯入時，若已有完成的 CTD 結果，自動匹配本次匯入頁面並一併保存，其他頁面保持原狀。塗白新建項目可選「建立後立即自動檢測」（預設勾選），上傳建立成功即提交；勾選時明示會取代匯入 Mask。啟動失敗保留已建立項目並顯示可重試錯誤。


### 0.2.1 應用更新檢查

新增所有工作區共用「檢查更新」，目前應用版本 0.2.1；按鈕只查詢固定 GitHub 倉庫的正式數字 Tag，按語義版本比較，排除預覽版，不自動安裝。結果快取 60 秒，網路失敗明示無法檢查。此次應用升級包含新建時啟動檢測及 LP 匯入自動匹配；版本以 0.2.1 Tag 對應此次應用發布。部署更新 backend/app 及前端 dist，保留模型、環境、使用者資料；確認無活動任務後只重啟 Web。

無卡開機的 nvidia-smi 可能拋出 OSError（Exec format error）；健康檢查將其視為 GPU 不可用，仍回傳正常應用狀態。驗證：lint、build、62 項前端測試、199 項後端測試通過；AutoDL 無卡 6008 重啟及健康檢查正常，未執行新 GPU 推理。


### 0.2.2 網頁升級

0.2.2 加入 6008 網頁安裝器：保存編輯後確認升級，只接受固定 GitHub 倉庫的較新正式 Tag。獨立程序下載 application.zip 與 SHA-256，逐檔校驗並檢查執行環境需求；只更新 backend/app、backend/imaging、backend/prelayout_core、frontend/dist，不覆蓋模型、環境、設定或資料。更新時封鎖其他應用 API，已有請求／GPU 任務時拒絕；備份後只重啟 6008，新版啟動失敗自動回復。狀態與備份存於資料根 updates/。發布前先 build，再用 deploy/build-update.py 產生更新附件並上傳該 Tag 的 Release。0.2.1 需先部署此安裝器一次，後續由網頁更新。

平台代理可將公開 `Origin` 轉送至不同的內部 `Host`。更新與 ComfyUI 重啟以瀏覽器 `Sec-Fetch-Site: same-origin` 判斷同頁請求；舊瀏覽器則需代理保留 `X-Forwarded-Host`。部署後應從實際公開 WebUI 網址各測一次更新提交與 ComfyUI 重啟入口，跨站 Origin 測試仍須回傳 403。

發布 0.2.8 起，先同步 `backend/app/updates.py` 與 `config/runtime.json` 的版本並提交，再建立同版本 Tag，最後在乾淨工作樹執行 `deploy/build-update.py`；任一條件不符時建置器會停止。Git Tag 本身不足以供網頁升級，必須建立 GitHub Release 並上傳 `application.zip` 與 `application.zip.sha256`。


### 0.2.3 批量修復計時

批量修復顯示每秒更新的「已運行」，從任務建立起包含準備、模型載入、生成與打包；完成、失敗、放棄時固定「總耗時」。後端保存 finished_at，之後修改其他 metadata 不會延長耗時，舊紀錄使用 updated_at 相容。計時由模擬任務測試驗證，不需要實際執行 ComfyUI；此版作為 0.2.2 → 0.2.3 網頁升級驗收目標。


### 輸出完整性修復（2026-09-17）

ComfyUI 輸出先複製到暫存檔，通過 PNG 完整性與解碼檢查後才發布；流程結束重新同步完整原檔，修復過早複製的副本。比較 PDF 為附加輸出，失敗仍打包圖片與日誌並完成任務，完成訊息保留警告。此修復只需部署後端並重啟 6008，不重啟 ComfyUI。

0.2.4：項目工作台「建立新的修復版本」預設勾選 Flux2 Klein 與 FireRed，Qwen 可自行勾選；舊版批次預設不變。此版本一併包含 PNG 完整性與 PDF 非阻斷修復。

0.2.5：6008 網頁增加 ComfyUI 狀態及手動重啟按鈕。操作保留日誌並核對受管理的 6006 PID，與生成、偵測及升級共用 GPU 互斥；無 GPU 或有任務時拒絕重啟，不自動重跑失敗任務。反覆退出原因仍待定位，此功能是恢復入口。

服務連續失聯時終止批次等待、保存服務日誌並最多自動重啟一次；同一任務恢復次數持久保存，再次失敗由使用者決定。6008 可下載部分結果、手動續跑或明確接受已有候選進入合成；缺少候選會標示，沒有任何候選的待修補頁仍阻止完整導出。手動續跑沿用原任務不可變輸入，只補算缺少／檔案損壞的輸出。


### 0.2.6 新建項目保留上傳 Mask

漫畫修圖項目接受部分頁面的同檔名 Mask；拒絕多餘 Mask、重複檔名與尺寸不一致。新建時只自動檢測缺少 Mask 的頁面，已提供的 Mask（包含全黑）保持不變；全部已有 Mask 時不啟動檢測。檢測未啟動或未完成可按「補充缺少的 Mask」重試；原有明確確認的重新檢測仍可取代圖層。此版只本地測試並發布 GitHub 更新包，未部署遠端、未執行 GPU 推理，無新增模型或依賴。

僅修改「OCR 對齊逐字計算」：CTD 階段同時計算並保留既有單字框字級（相同基準／步長），OCR 校準後取 max（單字框字級，OCR 字級）。measure 保留 font_size_char_box、font_size_ocr 及各自方法，最終方法為 max_char_box_ocr_aligned；缺少可靠 OCR 時保留單字框結果，無可靠單字框時沿用原回退／OCR 結果。OCR 跨行同字的字框 IoU ≥ 0.8 時保留較完整的可靠字框，重複樣本標記 duplicate_overlapping_character 後再做原有 MAD 篩選。獨立「單字框計算」算法保持不變。 更新後新啟動的偵測 worker 會載入新算法；既有 measure 與逐頁快取不自動改寫，需重新偵測才能在介面取得新計算值。

## 修圖選區 Worker 資產

選區改造的正式前端構建會額外產生 `raster-worker-*.js`。部署時同步完整 `frontend/dist/`，包含 Worker chunk；代理和 CSP 必須允許同源 module Worker，Worker URL 必須回傳 JavaScript 而不是 SPA HTML。瀏覽器需支援 Worker 內 OffscreenCanvas 2D、transferToImageBitmap 與 convertToBlob；不支援時顯示錯誤，不回退到阻塞主執行緒的像素計算。本版不使用 SharedArrayBuffer，因此無須為此增加 COOP／COEP 標頭。

發布前在實際代理 URL 和目標瀏覽器檢查載入、框選、畫筆、魔法棒、撤銷、保存與重開；本機驗證不能代替 AutoDL 代理驗收。此分支尚未部署，沒有新增 GPU 或後端依賴。

選區驗收補充：檢查魔法棒預覽開關、快速移動／離開不殘留舊預覽，正式選區不被懸停取消；檢查畫筆大小滑塊及 `[`／`]`。本機測試頁人工延遲預設 0 ms；勾選「模擬慢速回覆（1 秒）」只用於隔離壓力測試，日常試用請關閉。

魔法棒啟用時，`[`／`]` 改為減少／增加容差，每次 1，限制在 0–100；工具列顯示對應提示，容差改變後重新計算懸停預覽。畫筆仍每次調整 4 px；輸入框與 Ctrl／Cmd／Alt 組合不攔截。

第二輪回歸增加：快速 hover 後立即點擊、舊預覽取消、局部 patch 經撤銷／重做／保存重開後仍與全圖一致；切換顯示比例／顏色應觸發全圖刷新。部署仍只需完整前端 dist（含 Worker），未新增 WASM、GPU 或後端依賴。

原圖預載驗收：第一部分相鄰切頁後確認原圖正確、已保存圖層未回退；前後預載遵守目前篩選結果，快取限 64 MiB，退出項目後清理。檢查矩形、畫筆、魔法棒游標互異且熱點與落筆位置一致。此功能只需完整前端構建，不新增後端服務或 GPU 依賴。

切頁 Worker 重用須與新版主 bundle／Worker chunk 一起部署，保持 init copyInputs 協定一致。驗收包含連續前後切頁只保留一個主 Worker、畫筆後立即切頁先保存、返回筆畫仍在、退出編輯階段釋放 Worker。DEV 測試頁 `tests/page-navigation-browser.html?pageLoadMode=baseline` 保留舊生命週期及複製路徑作 A/B；正式構建不開放 baseline 開關。

預排版文字快捷切換與原位分割僅需更新前端正式構建；本機 build 完成後重新整理頁面載入。驗收黑／白與其他顏色切換及對應描邊、描邊 0／4、多選逐框操作、橫豎排切換、分割保留選取、原中心不移動、新框位於右側、樣式繼承與一次撤銷／重做／保存重開。既有文字不會在更新時自動改色或分割。

預排版增加 ⌘＋單擊文字直接原位編輯，更新前端構建後重新整理即可；驗收普通單擊仍選取／拖曳、⌘＋單擊直接編輯、框旁控制不被攔截、跨文字框保存草稿，以及 Esc 保存結束。

## Qwen 2.1 與雙 Release 整合（待 GPU 驗收）

此次使用者授權將 Qwen 2511 批量與手塗兩入口替換為 Qwen Image 2.1 INT8。Flux、FireRed 模型與工作流參數保留。相容鍵／結果目錄 `qwen2511_lanpaint` 保留，介面顯示新模型；舊工作流另存本地備份，不作新工作流載入。舊章節中的 Qwen 2511 效能與 RGBA 規則僅適用歷史版本。

整合環境採已有的 ComfyUI 0.37.0 原生 Qwen2.1 程式與 PyTorch 2.14.0+cu130 隔離環境，仍只開正式 6006 服務。`COMFY_PYTHON` 指向 `/root/comfy-qwen21-venv/bin/python`；啟動指定 BF16 text encoder／VAE 計算，DiT 及文字編碼器權重仍為 INT8。公共庫模型優先復用。不能把修改 JSON 當成舊 0.34 鏡像已具備新模型支援。

雙平台發布及更新規則見 [DUAL_RELEASE.md](DUAL_RELEASE.md)：同一份更新包與 SHA-256 同步 GitHub／Gitee，環境不符時拒絕套用。此次以 0.2.11 同包發布，GPU 回歸由使用者發布後開機測試。無卡檢查不能替代 GPU 驗收；有卡後先一組非空 Mask，再驗證三模型串行切換、黑 Mask 直通、時間／顯存記錄及下載。

## ComfyUI 圖片清理

頁面上方的「清理 ComfyUI 圖片」可查看 input／output／temp 的圖片數量、容量與預覽。已完成且成品完整保存到網頁項目的副本可整批清理；手動／未知圖片按日期篩選及選取後另行確認。清理採使用者掃描時的檔案清單與簽章，刪除前重新核對，不會順帶刪除掃描後新產生的圖片。未完成任務副本、模型、工作流、網頁項目內成品均不屬獨立清理範圍。

刪除網頁項目時先清除該項目確切 job ID 所屬的 ComfyUI 副本；清理失敗保留項目供重試。舊版沒有任務前綴的 Qwen RGBA 不自動推斷歸屬，留在未知圖片清單。應用 GPU gate、修復佇列及 ComfyUI 原生佇列任一忙碌即拒絕清理；直接操作原生 ComfyUI 的維護者也應避免在清理過程提交新工作。


## 0.2.12：各工作流進度與耗時（2026-09-21）

批次及修圖項目共用每工作流進度摘要：等待執行、準備中、運行中、已完成，以及完成張數、首張生成耗時（含模型載入）、非首張平均、工作流累計耗時和動態剩餘估算。網頁及後端狀態文字使用 Qwen Image 2.1 INT8 等顯示名稱，保留內部相容鍵。

耗時取自各批次器成功生成的逐張紀錄，失敗、跳過及全黑 Mask 直通不列入平均。至少兩張生成成功後，以非首張平均乘剩餘生成張數估算，扣除當前張已運行時間；各張尺寸不同時估算可有偏差。累計涵蓋批次器啟動、模型載入、生成及結果同步，續跑累加活動時間、不計停機間隔；同 stem 的既有成功耗時不重複計算。已完成流程凍結數據；舊任務缺少統計時明示未記錄。此修改依使用者授權以 0.2.12 發布 GitHub／Gitee 同包 Release；未部署或更改伺服器。


## 0.2.13：修復完成流程統計被覆寫

流程完成後整理輸出改為重新讀取最新任務紀錄，只更新輸出列表，避免開始前的舊快照覆寫已保存的完成狀態、張數、耗時與時間戳。新增無 ComfyUI／GPU 的三工作流串行整合測試：模擬子程序輸出，保留實際圖片同步、耗時解析與磁碟保存；每次切換流程及全部完成後重新讀取任務，核對統計不變。測試已在修復前重現「已完成退回準備中、耗時清空」。依使用者授權提交並發布 GitHub／Gitee 雙 Release，未部署或修改伺服器；不處理已被舊版本覆寫的歷史摘要。


## 比較 PDF 中文執行報告首頁（未發布）

三工作流比較 PDF 在原圖片對照前加入一頁白底黑字、逐行列示的精簡中文首頁，列任務／日期／圖片數、生成機器 GPU／總顯存／系統記憶體，以及各模型的繪圖模型檔名、首圖耗時、非首圖平均、總耗時和峰值顯存。繪圖模型檔名讀取該批成品內保存的 prompt 中繼資料，不使用目前設定冒充歷史模型；每套模型統計下列當次實際正向提示詞，非空負向提示詞亦列出；原文取自成品 prompt 中繼資料，保持白底黑字，不列其他工作流詳情。黑 Mask 仍不產生圖片對照頁，固定四欄順序保持不變。

`runtime-tools/make_three_model_inpaint_compare_pdf.py` 新增可選 `--logs-dir`、`--job-file`、`--environment-file`；未指定時讀輸入根下 `logs/` 和 `job.json`。環境 JSON 支援 cpu_model、ram_total_mib、os、app_version、comfyui_version、pytorch_version、cuda_version、driver_version。監控器在生成開始前保存每流程 `*_environment.json`，只讀本機及內部 ComfyUI 資訊，不載入 PyTorch／模型；PDF 只讀保存的快照，不探測製作 PDF 的電腦。

逐張平均排除失敗／跳過／直通；資料缺失顯示未記錄，不以零或目前環境代填。日誌優先於任務進度摘要，顯存為整卡採樣占用；有自動續跑備份時合併成功圖片紀錄並註明總耗時及顯存只涵蓋最近一次執行。此修改提交並推送，未打 Tag 或發布 Release，未同步正式應用。曾在伺服器獨立報告目錄使用既有結果生成 PDF，不修改任務資料。依專案約定不渲染或驗證生成 PDF；測試使用合成日誌和保存呼叫攔截，驗證統計及首頁插入流程。

PDF 中文字型：支援 `CJK_FONT_PATH` 及腳本旁 `fonts/SourceHanSansTC-Regular.otf`；缺少中文字型時明確停止，不再退回預設字型輸出亂碼。

2026-09-21 提示詞調整：三套批量與手塗工作流統一移除普通文字、擬聲詞、效果字及殘留筆畫，保持原有色彩與氣泡；移除黑白漫畫限定及灰綠色定位措辭。執行腳本備用提示詞同步更新。此變更尚待 GPU 品質回歸，未新增網頁提示詞編輯功能。

2026-09-22：三套正式流程（批量與手塗）均在模型採樣前接入 `ModelAttentionBackend`，選擇 `comfy kitchen attention`。當前 ComfyUI 0.37.0 環境已用兩組彩圖測試三套模型；僅更換 Attention 後端，提示詞與採樣參數不變。現有伺服器更新工作流 JSON 即可，新任務生效；已開啟的 ComfyUI 畫布需重新載入，無需升級鏡像或重啟服務。其他環境需確認該節點與 Kitchen 後端可用。速度測試不代表輸出品質已人工驗收。

三套網頁批次統一讀取應用 `workflows/` 內嵌模板；FireRed 指定 `FIRERED_BASE_WORKFLOW`，Flux 指定 `--workflow-override`，Qwen 指定 API JSON。應用更新無需覆蓋 ComfyUI 使用者工作流副本；後者僅供原生畫布使用。

## 0.2.14：內嵌工作流加速與英文 PDF

三套內嵌模板啟用 Kitchen Attention、統一保留色彩和氣泡的去字提示詞；網頁直接讀應用模板。比較 PDF 改為英文並使用 Pillow 內附字型，不再依賴中文字型。當前統一提示詞顯示標示的英文翻譯，歷史非英文內容以 Unicode escapes 保留；原文及統計另存同名 `.report.json`，不修改推理提示詞。舊鏡像（ComfyUI 0.37.0／comfy-kitchen 0.2.35）5090 上兩張彩圖、三套共六次生成通過；其他環境不在本次驗收範圍。

## 0.2.15：預排版分組、差異高亮與固定字級

本版只更新應用程式程式碼與前端資產，不新增模型、ComfyUI 節點或 runtime contract。固定字級模式仍需要 CTD 模型與既有推理 Python，但不需要 OCR checkpoint、字表或校準字型；OCR 對齊模式的既有依賴不變。分組整理與差異高亮均不新增伺服器端資料檔。

## 預排版逐頁校對工具（尚未部署）

新增精簡頁碼導覽、起迄範圍、完成狀態、專注模式、X／Y 像素輸入、局部前後對比與 WebMCP 操作入口。部署需同時更新 6008 後端與正式前端構建；舊項目沒有完成欄位可直接讀取，資料不需遷移。部署前依既有規則檢查活動任務，更新後驗收文字保存與完成標記、修改後失效、範圍導航、原圖對比及人工操作。此功能無新增 GPU 模型或 6006 變更。

頂部狀態列改為單行並在預排版專注模式隱藏；此介面調整只需重新構建前端，沒有後端或資料遷移。

### WebMCP 分割工具驗收

`prelayout_split_item` 為前端工具擴充，無資料遷移、後端或 6006 變更。正式前端構建完成後重載已保存的 6008 工作台，確認工具重新註冊；驗收無效／過期請求不改資料、分割字元保留、撤銷還原、保存及重載一致。

### WebMCP 背景保存驗收

背景保存只需更新正式前端構建，無後端、模型或資料遷移變更。重載前先完成既有保存，重載後讀取最新工具 schema。以合成多頁項目驗收：中間頁 `wait:false` 配合 `next_page_id` 在前頁保存尚未回覆時仍能進入指定頁；最後一頁等待保存須涵蓋全部背景寫入與完成標記。另測慢回覆、斷線重試、409 修訂衝突及保存期間再編輯，確認不誤標新版完成、失敗保留草稿、錯誤可見；工作區切換與匯出仍須等待成功。省略新參數的舊工具呼叫保持相容。此項尚未部署，不涉及 6006。

### WebMCP 檢視模式驗收

三種檢視模式與高亮樣式控制只需重新構建前端，重載已保存的工作台後工具重新註冊，不需重啟 6006、資料遷移或新模型。驗收同頁依序切換疊合比較、原文查看、成品驗收，核對縮放、捲動定位、譯文顯示與高亮樣式；切換前後文字內容、頁面修訂與完成標記須一致。另檢查缺少去字底圖及無效參數的回應。

### WebMCP 排版候選預覽驗收

重建正式前端，保存工作台後重載並重新取得 WebMCP schema。在同一請求提交單框多候選與一組含多框的候選，確認接觸表一次顯示原圖、現況及全部方案，同組裁切一致。預覽前後核對草稿、修訂及完成標記，再用正式批次修改套用所選方案並驗證保存。另驗收過期 token 和無效 patch。

### 全項目譯文批量替換

需同時更新 6008 後端與正式前端構建，依既有規則先確認沒有活動任務；不涉及模型或 6006。舊項目可直接使用，首次替換才建立操作紀錄，無資料遷移。驗收使用合成項目：限制校對範圍後仍命中未開啟頁面、預覽不改資料、取消部分勾選後只替換選取框、字面符號與空替換、刷新後整批撤銷及樣式保留。過期預覽須拒絕且不部分保存；斷線重試沿用原操作 ID。受影響頁面需重新校對，現有 Meo.json 匯出格式不變。

### 預排版符號顯示替換

重建正式前端並重載已保存的工作台，無後端或資料遷移變更。預覽保留原始引號、標點、數字、空格與換行；已停用 `「」→｢｣`、`“”→‶〟`、ASCII 標點轉全形及直排數字轉全形等字元替換。直排預覽僅對 `“”` 設定正向樣式，其他字元保持原有方向。畫布、局部對比及尺寸量測共用顯示設定；原位編輯保留瀏覽器的原生純文字 DOM 和方向處理，不在輸入或組字期間插入格式節點。保存及 Meo.json 匯出維持原文。 驗收橫／直排的字元原樣顯示及 OpenType 樣式；未編輯離開後頁面修訂不變。

### 獨立預覽字型與自由連字

更新後端及正式前端構建。網頁預設使用內建工具箱黑體簡繁 DemiBold v2.7；完整 TTF 隨 Git 和 `frontend/dist/assets/` 進入更新包，不需另裝字型或提供 OCR Noto。Vite 檔名包含內容雜湊以更新瀏覽器快取。若要覆蓋內建字型，將外部 TTF／OTF 放在服務可讀目錄並設定 `COMIC_PRELAYOUT_DISPLAY_FONT`；本機設定放 `var/local/start.env`，由 `scripts/start-local.sh` 傳入，個人絕對路徑及其他自訂字型不進 Git。空設定使用內建字型；明確指定但缺失的檔案回報不可用，font API 回傳 404。OCR Noto 與 ink-metrics 保留原檔，不需重新生成。依活動任務檢查流程只重啟 6008，不涉及 6006。

預覽同時預設啟用 OpenType `onum` 舊樣式；橫排啟用 `palt` 比例間距、關閉 `vpal`，直排啟用 `vpal` 比例間距、關閉 `palt`。畫布、原位編輯、局部對比和離屏量測共用設定；實際字形及壓縮幅度依字型實作，不修改 JSON 或自動調整既有中心、字級。

验收無外部字型及無 OCR 字型時的內建資產下載、載入與 OpenType 效果，以及指定外部字型的 bytes、MIME、版本快取與載入狀態；以支援 `dlig` 的字型核對橫／直排 `！！`、`！？`、`？！`、`？？`，以及主畫面、原位編輯、局部對比和分割量測。啟用連字可能改變字形佔位；既有文字、中心、字級及 JSON 不自動改動。未收錄字形沿用字型堆疊的後備字型。

## 疑問記錄（0.2.22）

疑問記錄需同步更新前端構建及 6008 後端，再重啟 6008；不涉及 6006 或模型。舊項目讀取時預設無記錄，首次保存才在原 project.json 的 template.questionRecords 寫入，不需批量資料遷移。驗收新增、修改、刪除、刷新恢復、預設折疊與 Meo.json／ZIP 匯入匯出，以及版本衝突與斷線重試。

## 預排版工作區工具整理（未發布）

頂部依次為項目操作、編輯、顯示和頁面導航四列緊湊工具。獨立「匯入與準備」選單包含開啟 Meo.json、匯入 LP.txt、匯出 Meo.json、偵測與字級和配套 PS 腳本；分組、批量替換及疑問記錄直接顯示於編輯列。縮放、原圖對照、去字底圖、譯文、偵測框、差異高亮、顏色、透明度與局部前後對比在顯示列直接操作。服務狀態按需展開，左側保留文字編輯、本頁文字與常用框，右側固定顯示疑問記錄。僅需更新前端構建，無資料遷移。本項尚未發布。

左側文字編輯欄使用 240px 寬度（窄屏 220／200px），縮小標題、分組、欄位與文字列表間距；文字輸入區按內容在 3–7 行間自動增高，本頁文字共用側欄滾動。

預排版畫布支援 Shift 點選跨頁加入／取消文字框，滾動與頁面導航保留選取，Esc 或「清除」取消全部。字級、旋轉、方向、文字色、描邊與分組套用全部選中框；文字內容、座標、拖曳、複製與刪除僅作用於最後選取頁面。左欄顯示選取頁數／框數及不同樣式的混合狀態。跨頁樣式修改可整批撤銷／重做；若有較晚的單頁編輯，先撤銷該操作以免覆蓋。保存仍逐頁進行，失敗顯示頁名並保留草稿供重試；僅保留可視頁面與最後選取頁，避免全部選中頁持續繪製。

右側疑問記錄面板直接提供疑問輸入框與「添加記錄」，使用畫布全部選取（含跨頁）的當前文字快照保存，無需打開疑問記錄視窗。成功後清空疑問與原選取；失敗保留內容並可重試，並保留其他視窗新增的記錄。記錄隨原項目 JSON 保存／匯出，仍可從「疑問記錄」管理。

畫布右側新增疑問與疑問記錄彈窗均按文本選取順序保存，跨頁交錯選取亦保留順序；取消後重選排到最後。「全選」保留已選順序，未選項依畫面順序追加；既有記錄內的文本引用不重排。

疑問記錄每次開啟定位目前畫布頁，先完成當前／前一頁／後一頁的讀取，再以每批最多 6 頁載入其餘文本；使用現有頁面快取，避免載入未操作頁面時恢復或保存草稿。背景更新以首條可見文本作位置錨點，定位不等待全量完成，載入進度、讀取失敗提示與重試按鈕統一置於右側；標題與左側列表上方維持固定布局，減少列表抖動。

## macOS 雙擊啟動入口（0.2.23）

雙擊 `啟動預排版.command` 後，確認系統預設瀏覽器開啟本機預排版頁，終端顯示區網網址。同網路的另一台設備可使用該網址連線。再次雙擊時，已開放區網的服務應維持原 PID。背景啟動以 60 秒總時限檢查本機健康端點，程序提早退出或檢查逾時會顯示錯誤。此入口只適用本機。

## 預排版譯稿附加資訊保留（0.2.23）

完整 JSON 首次匯入、編輯保存及 Meo.json 匯出均保留未知附加欄位。再次匯入 TXT 或精簡 JSON 時，來源未提供的文件附加資訊沿用既有內容；同頁且來源編號明確、唯一的文本保留缺少的原文、術語註釋及其他附加欄位。新文本、缺失或重複編號不猜測對應，不回填舊座標、樣式或偵測匹配結果。來源明確提供的值（含空值）優先，非空物件合併未提供的子欄位，空物件可清空原物件。`page_summary` 隨圖片 stem 配對統一為工程頁面檔名；`questionRecords` 沿用既有版本與歷史引用處理。缺少資料的新工程不補造 OCR、概括或註釋，既有工程已遺失的來源資料不會憑空恢復。

新增疑問時也保存所選文本已有的原始附加資訊快照及頁面概括，隨疑問一起寫入與匯出 Meo.json；舊記錄維持可讀，不憑空補原文。問題快照保留點選順序，後續文字修改不改寫記錄當時的原始資訊。

預排版工具列提供兩個獨立功能：「疑問記錄」開啟管理視窗，用於新增、修改及刪除問題；「導出疑問記錄」直接下載 Markdown。Meo.json 匯出仍在「匯入與準備」中，保留完整項目資料。

工作台匯出 Meo JSON 的下載名為 `項目名_Meo.json`。此命名變更僅需更新前端構建，無資料遷移；驗收時確認下載名包含當前項目名且內容可正常匯入。

獨立討論稿匯出：`python3 scripts/export-discussion.py Meo.json discussion.md --title 項目名稱`；只測一頁可加 `--page 8`。來源完整時保留原文、每頁概括與註釋，疑問統一置前，頁內編號列出，文字換行以字面 `\n` 表示；不含使用者資料或模型。

## 0.2.24：本機字體與分組字體

更新應用後端及正式前端資產；沒有新增 Python 套件、模型、ComfyUI 節點或資料遷移。舊項目沒有 font／分組預設時維持原預覽；使用者選定後按原 JSON 保存 PostScript 名稱。本機 macOS 使用系統 CoreText，Linux 遠端服務不枚舉其自身字體；瀏覽器列出客戶端字體需要支援 Local Font Access 並授權。中文字體名稱取自已安裝字體，沒有中文名時使用原名。

列表快取保存在當前瀏覽器來源的 localStorage，重新整理頁面即可沿用，安裝新字體後手動更新。換電腦仍須安裝 JSON 所引用的字體；應用更新包不包含使用者字體或快取。全組字體保存更新全部命中頁面，完成標記失效，舊撤銷記錄不再適用。字體功能與 OCR 字級估算所用校準模型分離，不改推理參數。本版僅發布 GitHub／Gitee 同包 Release，未部署 AutoDL 或製作鏡像。

## 疑問 Markdown 匯出（待發布）

需同步更新後端與前端構建並重啟 6008，無資料遷移。驗收工具列兩個獨立入口：管理視窗可正常保存問題，下載按鈕取得最新 Markdown 附件；疑問及引用順序、頁碼、原文、註解與每頁概括保留，排版資訊省略。保存失敗或結果未確認時不得下載舊稿；Meo.json 匯出保持獨立。舊工程缺失的原始資訊不會憑空恢復。

驗收補充：兩種匯出都測試疑問保存中、失敗待重試、flush 等待及下載期間狀態變動；舊工程測試 JPG／PNG 頁名及無法對應的歷史介紹鍵，Markdown 全部保留且不虛構頁碼。既有資料缺失時不自動猜測或覆寫，需要以完整原稿和經核實的文本對應個別補回；不是批量資料遷移。

預排版「文字編輯」面板移至畫布左側，保留 240px 寬度與窄屏 220／200px 設定；專注模式仍隱藏面板並讓畫布佔滿工作區。重新構建前端並重新整理頁面即可生效，無資料遷移。

對齊／分佈僅更新前端正式構建，重新整理頁面後生效，無後端與資料遷移。驗收同頁 2 框的六向對齊、3 框以上水平／垂直等間距及中心等距，含不同字級、直排、橫排、旋轉和描邊；每次操作可一次撤銷／重做。確認未選文字及其他頁面不變，字型量測等待期間改變選取或文字時不套用過時位置。

疑問記錄按建立時間由舊到新排列，編號依序 1、2、3，新記錄接在最後；修改內容不改變排序，同一建立時間保留原有先後。既有倒序記錄在讀取及匯出時轉為正序，Meo JSON 與 Markdown 順序一致，每條記錄內的文本引用順序保留；無需批量遷移工程。此變更需更新前後端並重新整理頁面。

右側「疑問記錄」固定展開，整合添加疑問與精簡記錄列表。點選記錄將內容帶入上方輸入框，更新只改疑問內容，保留原文本引用與建立時間；可取消修改或刪除記錄。每條記錄按引用順序顯示 1、2、3 等數字定位按鈕，點擊後跳至對應頁面及文字框。引用以穩定 ID 定位，文字框已刪除時顯示提示並保留記錄，不按舊框號誤選其他文字。原疑問管理視窗保留，新增與更新仍以版本檢查處理並發，保存結果未確認時持續阻擋匯出。僅需更新前端構建，無資料遷移。

疑問記錄改為固定展開的右側獨立面板，與左側文字編輯等寬並列，畫布位於中央；兩側各自滾動，專注模式同時隱藏兩側面板。新增、修改、刪除與數字引用定位沿用原操作，不再使用折疊區塊。僅需重新構建前端，無資料遷移。

疑問記錄的刪除按鈕（右側面板與管理視窗）改為點擊即刪除，不再二次確認；保留版本檢查與失敗重試。

## 預排版全局顯示偏好驗收

僅更新正式前端構建，無後端、6006、模型或伺服器資料遷移。先保存工作，再重新整理工作台載入新資產。驗收縮放、原圖對照、去字底圖、顯示譯文、偵測框、差異高亮、顏色、透明度、專注模式、服務狀態及頂部收合。修改後依序切換舊項目、開新項目、重新整理，均應沿用全局偏好；其他項目的舊 localStorage 不得覆蓋它。

使用右下角懸浮按鈕收起頂部，確認頁面導覽、上方工具列及已開啟的服務狀態列一起隱藏，畫布可用高度增加，左右側欄繼續可用。重新整理後仍收起，再用同一按鈕展開。專注模式下，按鈕仍可控制頁面導覽。

首次無全局值時，確認舊顯示設定及高亮樣式能初始化；另驗收錯誤 JSON、無效值與瀏覽器儲存不可用。無去字底圖時不重設全局高亮偏好，退出專注模式仍可使用 Esc。頁碼範圍及捲動／閱讀位置繼續各項目獨立，檢查文字修訂與完成狀態未改。此項尚未部署。

驗收底圖透明度時，開啟原圖對照，將滑桿依序調至 100%、50% 與 0%，確認左右底圖同步變化，譯文、差異高亮及偵測框維持各自的顯示狀態。切換項目和重新整理後確認數值保留，調整滑桿不會產生頁面編輯或改變 Meo.json 匯出。

驗收主題時，在項目列表切換至深色，再開啟項目與快捷鍵視窗，確認編輯工具、側欄及彈窗一起切換。重新整理後確認主題保留。將底圖透明度調低，確認左右預覽露出灰底，切回淺色後顯示白底。圖像及文字顏色依原設定渲染。

在深色主題將底圖依次設為 0%、50% 和 100%，確認黑字框的矩形襯底分別顯示為實色、半透明和透明。開啟差異高亮，確認襯底上仍可看見高亮，譯文位於最上方。切到淺色主題應隱藏該襯底，文字描邊及 Meo.json 匯出照原設定。

## 預排版首頁列表模式驗收

重新建置前端後重新整理預排版首頁。依次開啟四個不同項目，返回列表應只看到最近三個，再開啟其中一個會移到首位。檢查搜尋、名稱中的數字排序與窄螢幕顯示，確認三個封面與標題同列可見，沒有獨立捲軸。

篩選同一系列後開啟其中一篇，進入專注模式，修改文字並立即點擊頁碼與檔名右側的「下一篇」。確認開啟搜尋結果中的下一篇，並重新開啟原項目確認修改已保存。最後一篇應隱藏按鈕。另以測試項目製造保存失敗，確認仍留在原項目並顯示錯誤。

離線預排版匯出使用正式前端建置產生的 `frontend/dist/offline/editor.js` 與 `editor.css`。部署時須同時提供這兩份檔案及支援 `/export/offline` 的後端。收件人的電腦只需解壓 ZIP 和開啟瀏覽器。
