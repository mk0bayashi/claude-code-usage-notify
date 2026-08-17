# claude-code-usage-notify

Track how many tokens your [Claude Code](https://claude.com/claude-code) sessions
burn — as an hourly macOS notification and as a menu bar item.

*[日本語版 README](README.ja.md)*

Two outputs, either of which you can use on its own:

1. **An hourly notification** (via `launchd`) with the last hour / today / this
   week / this month.
2. **A menu bar item** (via [SwiftBar](https://github.com/swiftbar/SwiftBar))
   showing the same four windows, with per-model breakdowns and a switch to
   turn the notification on and off.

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

## How it reads your usage

Claude Code writes a transcript for every session under
`<config dir>/projects/*/*.jsonl`. Each assistant message carries a `usage`
object (input / output / cache write 5m and 1h / cache read) plus the model ID
and a timestamp. This tool parses those files and aggregates them.

**It makes no network calls of any kind** — no API key, no telemetry, nothing
leaves your machine. It only reads files Claude Code already wrote.

## Costs are estimates, not your bill

If you are on a Claude subscription (Pro / Max / Team), you pay a flat fee and
these dollar figures are **not** what you are charged. They answer a different
question: *what would this usage have cost at Anthropic's published API
rates?* Useful for comparing sessions, spotting an expensive loop, or deciding
whether an API-metered workload is worth it — not for reconciling an invoice.

Prices are a snapshot taken on 2026-08-17 and do not auto-update. Cache tokens
are derived from the input rate: **write (5m TTL) ×1.25, write (1h TTL) ×2.0,
read ×0.1**.

| Model | input $/MTok | output $/MTok |
|---|---:|---:|
| `claude-fable-5`, `claude-mythos-5` | 10 | 50 |
| `claude-opus-5`, `claude-opus-4-8` … `claude-opus-4-1` | 5 | 25 |
| `claude-sonnet-5`, `claude-sonnet-4-6`, `claude-sonnet-4-5` | 3 | 15 |
| `claude-haiku-4-5` | 1 | 5 |

Model IDs match by prefix. An unknown model still contributes its tokens but
costs $0 — add it under `pricing` in the config when a new one ships.
(`claude-sonnet-5` has introductory pricing of $2/$10 through 2026-08-31; the
table uses the standard rate.)

## Requirements

- macOS
- `/usr/bin/python3` — the system Python, included with the Xcode Command Line
  Tools (`xcode-select --install`). No pip packages; standard library only.
- Optional: [`terminal-notifier`](https://github.com/julienXX/terminal-notifier)
  (`brew install terminal-notifier`) for nicer notifications. Falls back to
  `osascript`.
- Optional: [SwiftBar](https://github.com/swiftbar/SwiftBar)
  (`brew install --cask swiftbar`) for the menu bar item.

## Install

```sh
git clone https://github.com/mk0bayashi/claude-code-usage-notify.git
cd claude-code-usage-notify
./install.sh
```

`install.sh` is safe to re-run. It generates the LaunchAgent from a template,
loads it, symlinks the plugin into your SwiftBar plugin folder, and creates
`~/.config/cc-usage/config.json` if it does not already exist (it never
overwrites one).

The first scheduled notification arrives at the next top of the hour. To see
output immediately:

```sh
/usr/bin/python3 ./cc_usage_notify.py --print
```

To remove everything: `./uninstall.sh` (keeps your config and logs; prints how
to delete those too).

## Command line

```sh
cc_usage_notify.py                       # aggregate and notify (what launchd runs)
cc_usage_notify.py --print               # human-readable breakdown, no notification
cc_usage_notify.py --json                # machine-readable output (used by the plugin)
cc_usage_notify.py --accounts            # list detected accounts (* = current target)
cc_usage_notify.py --force               # notify even when notifications are off
cc_usage_notify.py --toggle-notifications
cc_usage_notify.py --set-account EMAIL
```

## Configuration

`~/.config/cc-usage/config.json`

| Key | Meaning |
|---|---|
| `account_email` | Which account to aggregate. `null` auto-detects when exactly one is found. |
| `week_start` | `monday` or `sunday`. |
| `config_dirs` | Claude Code config directories to scan. Add `~/.claude-personal` etc. if you run several accounts. |
| `notifier` | `terminal-notifier` or `osascript`. |
| `notifications_enabled` | Hourly notification on/off. The menu bar toggle writes this. |
| `notify_windows` | Which windows go in the notification. Default all four. |
| `menubar_metric` | Which window's cost shows in the menu bar. Default `day`. |
| `pricing` | Override rates or add a new model: `{"claude-opus-6": {"input": 5.0, "output": 25.0}}` |

### Multiple accounts

Claude Code separates accounts with `CLAUDE_CONFIG_DIR`, so each account has
its own config directory:

```sh
alias claude-work='CLAUDE_CONFIG_DIR=$HOME/.claude command claude'
alias claude-personal='CLAUDE_CONFIG_DIR=$HOME/.claude-personal command claude'
```

List both under `config_dirs`. The tool reads `oauthAccount.emailAddress` from
each directory's `.claude.json` to map an address to a directory, so you switch
targets by email — from the menu, with `--set-account`, or by editing
`account_email`. **If the configured address is not found the tool exits with an
error** rather than silently aggregating a different account.

## Implementation notes

Two things are easy to get wrong if you write your own version of this:

**Usage records are duplicated.** The same `(message.id, requestId)` pair
appears on several lines of a transcript. In one real sample, 6,756 of 14,901
usage lines (45%) were duplicates. Without de-duplication your totals come out
close to double.

**Timestamps are UTC.** Convert before slicing hour / day / week / month
boundaries, or the day rolls over at the wrong time.

On performance: transcripts have few lines but very large ones (81,809 lines
across 228 MB in that same sample — about 2.8 KB per line). Cheaply rejecting
lines with `'"usage"' not in line` before `json.loads` keeps a full month scan
around 1.4 s, so no incremental cache is needed. Files whose mtime predates the
window start are skipped; a file containing an in-window record always has
`mtime >= window start`, so nothing is missed.

## Limitations

- **Nothing fires while the Mac is asleep or off.** `StartCalendarInterval`
  runs the job once after wake or boot — a single catch-up, not one run per
  missed hour. That run's "last hour" covers a window the machine was down for,
  so it reads near zero; the day / week / month totals are unaffected.
- **No notification right after boot.** `RunAtLoad` is deliberately not set;
  the first one comes at the next top of the hour.
- **The menu bar item needs SwiftBar running.** The notification does not — it
  is a separate launchd job, and the on/off state lives in the config file, so
  it survives SwiftBar being closed.
- **The menu refreshes every 5 minutes**, so it can be up to 5 minutes stale.
  Use *更新* in the menu to refresh now. To change the interval, rename **both**
  `plugin/cc-usage.5m.py` and the symlink (SwiftBar reads the interval from the
  filename).
- Token counts are not the same thing as your plan's rate limit. Use
  Claude Code's `/usage` for limit status.

## License

MIT — see [LICENSE](LICENSE).
