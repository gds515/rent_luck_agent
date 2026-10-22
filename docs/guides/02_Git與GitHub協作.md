# 02｜Git 與 GitHub 協作

六個人同時改同一個專案，如果大家直接改同一份檔案，很快就會互相蓋掉。Git 就是用來避免這件事的。這份文件教你每天開發時要做的幾個固定動作。

---

## 先懂五個觀念

用「共同編輯一份期末報告」來比喻：

| Git 名詞 | 比喻 | 說明 |
| --- | --- | --- |
| **repository（repo）** | 整份報告的資料夾 | 就是這個專案。GitHub 上有一份，每個人電腦裡也各有一份。 |
| **branch（分支）** | 你自己的草稿副本 | 你在自己的分支上改，不會影響別人。 |
| **commit** | 按一次「存檔並寫備註」 | 每個 commit 都是一個可以回頭查看的存檔點。 |
| **push / pull** | 上傳 / 下載 | push：把你電腦的 commit 傳到 GitHub。pull：把 GitHub 上別人的新改動拿下來。 |
| **Pull Request（PR）** | 「我改好了，請大家看一下再合併」 | 在 GitHub 網站上申請把你的分支合併進共用的版本。 |

---

## 我們組的分支規則

照 [專案總規劃](../planning/租事大吉_00_專案總規劃.md) 第五章：

| 分支 | 用途 | 誰可以直接改 |
| --- | --- | --- |
| `main` | 展示用的穩定版 | **沒有人**，只能從 `dev` 用 PR 合併 |
| `dev` | 全組整合版，大家的成果都先合到這裡 | **沒有人**，只能用 PR 合併 |
| `feature/E編號-做什麼` | 你開發新功能用，例如 `feature/E4-cost-calculator` | 你自己 |
| `fix/E編號-修什麼` | 修 bug 用，例如 `fix/E3-missing-district` | 你自己 |

分支名稱用英文小寫，單字之間用 `-` 連接。

---

## 每天的開發流程

以下以 E4 要寫成本計算為例。指令都在 VS Code 的終端機輸入。

### 1. 開始前：先拿到最新的 dev

```bash
git checkout dev
git pull
```

`checkout` = 切換到某個分支；`pull` = 下載別人的新改動。

> 拉完如果有人改了套件（`pyproject.toml` 或 `uv.lock` 有變），記得再跑一次 `uv sync`。

### 2. 開一個自己的分支

```bash
git checkout -b feature/E4-cost-calculator
```

`-b` 代表「建立新分支並切過去」。同一個功能只需要開一次，之後回來繼續做用 `git checkout feature/E4-cost-calculator`（不加 `-b`）。

### 3. 改檔案，然後檢查

改完之後，送出之前一定先跑：

```bash
uv run python validate_examples.py
uv run pytest
```

都通過才往下做。

### 4. 存檔（commit）

```bash
git status
```

會列出你改了哪些檔案。紅色是還沒加入這次存檔的。確認清單裡**沒有 `.env`**，然後：

```bash
git add tools/calculator.py tests/test_cost.py
git commit -m "[E4] 新增月支出與入住資金計算"
```

- `git add` 後面放這次要存檔的檔案。也可以用 `git add .` 加入全部改動，但用之前請先看 `git status`，確定沒有不該上傳的東西。
- `-m` 後面是備註，格式建議 `[你的編號] 做了什麼`，用中文沒問題。

一個功能可以分成好幾次 commit，做完一小段就存一次。

### 5. 上傳到 GitHub（push）

第一次 push 這個分支：

```bash
git push -u origin feature/E4-cost-calculator
```

之後同一個分支再 push，只要打：

```bash
git push
```

### 6. 開 Pull Request

1. 到 GitHub 專案頁面，上方會出現黃色提示「feature/E4-cost-calculator had recent pushes」，按 **Compare & pull request**。
2. **把 base 改成 `dev`**（預設可能是 `main`，一定要改）。
3. 標題寫做了什麼，內容簡單說明：
   - 改了什麼
   - 怎麼測試的
   - 有沒有影響到別人（例如改到共用的 schema）
4. 右邊 Reviewers 選一位組員（改到誰的東西就選誰；不確定就選 E1）。
5. 按 **Create pull request**。

### 7. 被 review 之後合併

- Reviewer 留言要你改：在你的分支上繼續改 → commit → push，PR 會自動更新，不用重開。
- Reviewer 按 Approve 後，按 **Merge pull request** 合併。
- 合併後回到 dev 並更新：

  ```bash
  git checkout dev
  git pull
  ```

---

## 不想打指令？用 VS Code 的按鈕

VS Code 左邊工具列有一個「分支」圖示（Source Control），可以用滑鼠完成大部分操作：

- 左下角顯示目前分支名稱，點它可以切換或建立分支。
- 改過的檔案會列在 Source Control 面板，按檔案旁的 `+` 等於 `git add`。
- 上方輸入框寫備註，按「Commit」等於 `git commit`。
- 按「Sync Changes」或「Publish Branch」等於 push / pull。

指令和按鈕做的事情一樣，選你習慣的就好。

---

## 別人先合併了，我的分支落後怎麼辦？

在你自己的分支上執行：

```bash
git pull origin dev
```

這會把 dev 的最新內容合進你的分支。大多數情況會自動完成。

### 如果出現「衝突（conflict）」

代表你和別人改到同一個檔案的同一個地方，Git 不知道要留哪個。檔案裡會出現：

```text
<<<<<<< HEAD
你的版本
=======
別人的版本
>>>>>>> dev
```

處理方式：

1. 在 VS Code 打開該檔案，衝突處上方會有按鈕：「Accept Current（留你的）」「Accept Incoming（留別人的）」「Accept Both（兩個都留）」。
2. 選好之後確認 `<<<<<<<`、`=======`、`>>>>>>>` 這些符號都消失了。
3. 存檔，然後：

   ```bash
   git add 那個檔案
   git commit -m "解決與 dev 的衝突"
   ```

**不確定要留哪個，就先別動，找改那段的組員一起看。**

---

## 一定要遵守的規則

1. **不要直接在 `main` 或 `dev` 上 commit**，一律開自己的分支、送 PR。
2. **不要上傳 `.env`**（API 金鑰）、`*.db`（本地資料庫）、大型原始 CSV。
3. **不要用 `git push --force`**，它會把 GitHub 上別人的改動蓋掉。
4. **改 `json_schemas/` 要先跟受影響的組員講好**，並在 PR 說明裡寫清楚。見 [json_schemas/README.md](../../json_schemas/README.md)。
5. **送 PR 前先跑 `validate_examples.py` 和 `pytest`**，確認沒壞掉。

---

## 救命指令

| 狀況 | 指令 |
| --- | --- |
| 我現在在哪個分支？改了什麼？ | `git status` |
| 看最近的存檔紀錄 | `git log --oneline -10` |
| 某個檔案改爛了，想回到上次 commit 的樣子 | `git restore 檔案名稱`（⚠️ 沒存檔的改動會消失） |
| `git add` 錯了檔案，想拿出來 | `git restore --staged 檔案名稱` |
| 切換分支時說 `Your local changes would be overwritten` | 先 commit 目前的改動再切換 |

出現看不懂的訊息、或做了某個操作後覺得怪怪的，**先停下來截圖問人**，不要一直嘗試其他指令，越試越難救。
