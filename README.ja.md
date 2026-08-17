# claude-code-usage-notify

[Claude Code](https://claude.com/claude-code) が消費したトークン量を、
毎時の macOS 通知とメニューバーで確認するツール。

*[English README](README.md)*

出口は2つあり、どちらか片方だけでも使えます。

1. **毎時の通知**（`launchd`）— 直近1h / 本日 / 今週 / 今月
2. **メニューバー常駐**（[SwiftBar](https://github.com/swiftbar/SwiftBar)）
   — 同じ4つの窓に加えてモデル別内訳、通知の ON/OFF 切り替え

```
$236 ▾
──────────────────────────────────────────────
you@example.com
更新 17:52  /  メニューバー表示: 本日
──────────────────────────────────────────────
直近1h      76.2M tok  $     76.84   16:00–17:00   ▸
本日       257.2M tok  $    236.36   08/17         ▸ ─ opus-5     $145.79
今週       257.2M tok  $    236.36   08/17〜       ▸   fable-5     $90.57
今月         2.5B tok  $  2,115.94   2026-08       ▸   ───────────────────
──────────────────────────────────────────────       input          1.6K tok
金額は API 定価による換算値（参考額）です              output       756.3K tok
サブスクの実課金額ではありません                       cache write    4.6M tok
──────────────────────────────────────────────       cache read   251.8M tok
🔔 毎時通知: ON（クリックで OFF）
今すぐ通知を出す
アカウント切り替え                              ▸
──────────────────────────────────────────────
更新 / ログを開く
```

## 使用量をどこから読むか

Claude Code はセッションごとのトランスクリプトを
`<config ディレクトリ>/projects/*/*.jsonl` に書き出します。assistant メッセージ
ごとに `usage`（input / output / cache write 5m・1h / cache read）とモデル ID、
タイムスタンプが入っているので、これを集計します。

**ネットワークアクセスは一切しません。** API キーも不要で、テレメトリも送りません。
Claude Code が既に書いたファイルを読むだけです。

## 金額は請求額ではありません

サブスクリプション（Pro / Max / Team）を使っている場合、実際の支払いは定額なので、
表示される金額は**請求額ではありません**。答えているのは別の問いです —
「この使用量を Anthropic の公開 API 価格で換算するといくら相当か」。
セッション同士の比較、コストのかかっているループの発見、従量課金に載せる価値が
あるかの判断には使えますが、請求書との突き合わせには使えません。

価格は 2026-08-17 時点のスナップショットで、自動更新はされません。キャッシュは
input 単価からの倍率で算出します（**書込 5m TTL ×1.25 / 書込 1h TTL ×2.0 /
読込 ×0.1**）。

| モデル | input $/MTok | output $/MTok |
|---|---:|---:|
| `claude-fable-5`, `claude-mythos-5` | 10 | 50 |
| `claude-opus-5`, `claude-opus-4-8` 〜 `claude-opus-4-1` | 5 | 25 |
| `claude-sonnet-5`, `claude-sonnet-4-6`, `claude-sonnet-4-5` | 3 | 15 |
| `claude-haiku-4-5` | 1 | 5 |

モデル ID は前方一致で引きます。未知のモデルはトークン数には計上されますが金額は
0 になるので、新モデルが出たら設定の `pricing` に追記してください。
（`claude-sonnet-5` は 2026-08-31 まで導入価格 $2/$10 ですが、表は通常価格です。）

## 必要なもの

- macOS
- `/usr/bin/python3` — Xcode Command Line Tools 付属のシステム Python
  （`xcode-select --install`）。pip パッケージ不要、標準ライブラリのみ。
- 任意: [`terminal-notifier`](https://github.com/julienXX/terminal-notifier)
  （`brew install terminal-notifier`）。無ければ `osascript` にフォールバック。
- 任意: [SwiftBar](https://github.com/swiftbar/SwiftBar)
  （`brew install --cask swiftbar`）。メニューバー表示に必要。

## インストール

```sh
git clone https://github.com/mk0bayashi/claude-code-usage-notify.git
cd claude-code-usage-notify
./install.sh
```

`install.sh` は何度実行しても安全です。テンプレートから LaunchAgent を生成して
読み込み、SwiftBar のプラグインフォルダに symlink を張り、
`~/.config/cc-usage/config.json` が無ければ作ります（**既存の設定は上書きしません**）。

定期実行の1回目は次の正時です。すぐ結果を見たい場合:

```sh
/usr/bin/python3 ./cc_usage_notify.py --print
```

削除は `./uninstall.sh`（設定とログは残し、消し方を表示します）。

## コマンドライン

```sh
cc_usage_notify.py                       # 集計して通知（launchd が叩くもの）
cc_usage_notify.py --print               # 通知せず内訳を表示
cc_usage_notify.py --json                # 機械可読な出力（プラグインが使う）
cc_usage_notify.py --accounts            # 検出したアカウント一覧（* が対象）
cc_usage_notify.py --force               # 通知 OFF でも1回出す
cc_usage_notify.py --toggle-notifications
cc_usage_notify.py --set-account EMAIL
```

## 設定

`~/.config/cc-usage/config.json`

| キー | 説明 |
|---|---|
| `account_email` | 集計対象のアカウント。`null` ならアカウントが1つだけ見つかったときに自動選択 |
| `week_start` | `monday` または `sunday` |
| `config_dirs` | 走査する Claude Code の config ディレクトリ。複数アカウントなら `~/.claude-personal` 等を追加 |
| `notifier` | `terminal-notifier` または `osascript` |
| `notifications_enabled` | 毎時通知の ON/OFF。メニューバーのトグルがここを書き換える |
| `notify_windows` | 通知に載せる窓。既定は4つ全部 |
| `menubar_metric` | メニューバーに出す金額の窓。既定 `day` |
| `pricing` | 単価の上書き・新モデル追加。例: `{"claude-opus-6": {"input": 5.0, "output": 25.0}}` |

### 複数アカウント

Claude Code は `CLAUDE_CONFIG_DIR` でアカウントを分離するので、アカウントごとに
config ディレクトリが分かれます。

```sh
alias claude-work='CLAUDE_CONFIG_DIR=$HOME/.claude command claude'
alias claude-personal='CLAUDE_CONFIG_DIR=$HOME/.claude-personal command claude'
```

両方を `config_dirs` に書いてください。各ディレクトリの `.claude.json` にある
`oauthAccount.emailAddress` を読んで「アドレス → ディレクトリ」を解決するので、
対象の切り替えはメールアドレス単位でできます（メニュー / `--set-account` /
`account_email` の編集）。**指定したアドレスが見つからない場合はエラーで停止**し、
黙って別アカウントを集計することはありません。

## 実装メモ

自分で同種のものを書く場合、間違えやすいのは次の2点です。

**usage レコードは重複記録される。** 同一の `(message.id, requestId)` の組が
複数行に現れます。実測サンプルでは 14,901 行中 6,756 行（45%）が重複でした。
重複除去をしないと合計が2倍近くに水増しされます。

**タイムスタンプは UTC。** 時 / 日 / 週 / 月の境界を切る前に変換しないと、
日付の変わり目がずれます。

性能面では、トランスクリプトは「行数は少ないが1行が巨大」です（同じサンプルで
228MB / 81,809 行、平均 2.8KB/行）。`json.loads` の前に
`'"usage"' not in line` で安価に落とすと、1か月ぶん全走査でも約1.4秒に収まるので、
インクリメンタルなキャッシュは不要です。窓の開始より mtime が古いファイルは
スキップしますが、窓内のレコードを含むファイルは必ず mtime ≥ 窓開始になるため
取りこぼしは起きません。

## 制約

- **スリープ中・電源オフ中は発火しません。** `StartCalendarInterval` は起床・
  起動後に1回だけ catch-up します（逃した回数ぶんではありません）。その回の
  「直近1h」は停止していた時間帯なのでほぼゼロになりますが、日・週・月の累計は
  影響を受けません。
- **起動直後には通知しません。** `RunAtLoad` は意図的に付けていません。1回目は
  次の正時です。
- **メニューバー表示は SwiftBar が動いている必要があります。** 通知は独立した
  launchd ジョブで、ON/OFF の状態も設定ファイルにあるため、SwiftBar を終了しても
  通知は動き続けます。
- **メニューの更新は5分間隔**なので、最大5分前のスナップショットです。すぐ更新
  したいときはメニューの「更新」を押してください。間隔を変えるときは
  `plugin/cc-usage.5m.py` と symlink の**両方**をリネームします（SwiftBar は
  ファイル名から間隔を読むため）。
- トークン量はプランのレートリミット消費率とは別物です。上限の状況は Claude Code
  の `/usage` で確認してください。

## ライセンス

MIT — [LICENSE](LICENSE) を参照。
