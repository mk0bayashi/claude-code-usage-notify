#!/usr/bin/env python3
"""Claude Code のトークン使用量を集計する。

データソースは Claude Code のローカルトランスクリプト
(`<config_dir>/projects/*/*.jsonl`)。各 assistant メッセージの `usage` を
集計する。API へのアクセスは行わない。

対象アカウントは設定ファイル (`~/.config/cc-usage/config.json`) の
`account_email` で指定する。各 config ディレクトリの `.claude.json` にある
`oauthAccount.emailAddress` と突き合わせて、読むディレクトリを決定する。

金額はサブスクリプションの実課金額ではなく、**API 定価で換算した参考額**。

使い方:
    cc_usage_notify.py                     # 集計して通知（launchd から毎時実行）
    cc_usage_notify.py --print             # 通知せず標準出力に表示（動作確認用）
    cc_usage_notify.py --json              # 機械可読な集計結果（SwiftBar 用）
    cc_usage_notify.py --accounts          # 検出したアカウント一覧
    cc_usage_notify.py --toggle-notifications  # 通知の ON/OFF を反転
    cc_usage_notify.py --set-account EMAIL     # 対象アカウントを切り替え
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import os
import shutil
import subprocess
import sys

JST = dt.timezone(dt.timedelta(hours=9))

CONFIG_PATH = os.path.expanduser("~/.config/cc-usage/config.json")

# Claude Code の config ディレクトリ候補。ここに無いものは config の
# `config_dirs` で追加できる。
DEFAULT_CONFIG_DIRS = ["~/.claude", "~/.claude-personal"]

# $/MTok。cache は input 単価に対する倍率で算出する（write 5m = x1.25,
# write 1h = x2.0, read = x0.1）。モデル ID の前方一致で引く。
#
# Anthropic の公開価格のスナップショット（2026-08-17 時点）。価格改定や新モデル
# には追随しないので、ズレたら config.json の `pricing` で上書きする。
# claude-sonnet-5 は 2026-08-31 まで導入価格 $2/$10 だが、ここは通常価格を採用。
DEFAULT_PRICING = {
    "claude-fable-5":    {"input": 10.0, "output": 50.0},
    "claude-mythos-5":   {"input": 10.0, "output": 50.0},
    "claude-opus-5":     {"input": 5.0,  "output": 25.0},
    "claude-opus-4-8":   {"input": 5.0,  "output": 25.0},
    "claude-opus-4-7":   {"input": 5.0,  "output": 25.0},
    "claude-opus-4-6":   {"input": 5.0,  "output": 25.0},
    "claude-opus-4-5":   {"input": 5.0,  "output": 25.0},
    "claude-opus-4-1":   {"input": 5.0,  "output": 25.0},
    "claude-sonnet-5":   {"input": 3.0,  "output": 15.0},
    "claude-sonnet-4-6": {"input": 3.0,  "output": 15.0},
    "claude-sonnet-4-5": {"input": 3.0,  "output": 15.0},
    "claude-haiku-4-5":  {"input": 1.0,  "output": 5.0},
}

CACHE_WRITE_5M_MULT = 1.25
CACHE_WRITE_1H_MULT = 2.0
CACHE_READ_MULT = 0.1

WINDOW_LABELS = {"hour": "直近1h", "day": "本日", "week": "今週", "month": "今月"}

DEFAULT_CONFIG = {
    # None なら自動検出（アカウントが1つだけ見つかればそれを使う）
    "account_email": None,
    "week_start": "monday",           # monday | sunday
    "config_dirs": DEFAULT_CONFIG_DIRS,
    "notifier": "terminal-notifier",  # terminal-notifier | osascript
    "notifications_enabled": True,
    "notify_windows": ["hour", "day", "week", "month"],
    "menubar_metric": "day",          # メニューバーに出す窓: hour|day|week|month
    "pricing": {},                    # DEFAULT_PRICING への上書き
}


# --------------------------------------------------------------------------
# 設定
# --------------------------------------------------------------------------

def read_config_file() -> dict:
    if not os.path.exists(CONFIG_PATH):
        return {}
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_config_file(data: dict) -> None:
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, CONFIG_PATH)


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(read_config_file())
    pricing = dict(DEFAULT_PRICING)
    pricing.update(cfg.get("pricing") or {})
    cfg["pricing"] = pricing
    return cfg


def discover_accounts(config_dirs: list) -> dict:
    """config ディレクトリを走査して {メールアドレス: ディレクトリ} を返す。"""
    found = {}
    for raw in config_dirs:
        d = os.path.expanduser(raw)
        meta = os.path.join(d, ".claude.json")
        if not os.path.exists(meta):
            continue
        try:
            with open(meta) as f:
                email = ((json.load(f).get("oauthAccount") or {})
                         .get("emailAddress"))
        except (OSError, ValueError):
            continue
        if email:
            found.setdefault(email, d)
    return found


def resolve_config_dir(cfg: dict):
    """(メールアドレス, config ディレクトリ) を返す。

    `account_email` が未設定なら自動検出する。候補が1つだけならそれを使い、
    複数あるなら明示指定を促してエラーにする（黙って別アカウントを集計しない）。
    """
    accounts = discover_accounts(cfg["config_dirs"])
    email = cfg.get("account_email")

    if not email:
        if len(accounts) == 1:
            return next(iter(accounts.items()))
        if not accounts:
            raise SystemExit(
                "Claude Code のアカウントが見つかりません。\n"
                "探した場所: {}\n"
                "Claude Code にログイン済みか、{} の config_dirs を確認してください。"
                .format(", ".join(cfg["config_dirs"]), CONFIG_PATH))
        raise SystemExit(
            "アカウントが複数見つかりました。集計対象を指定してください。\n"
            "  {}\n"
            "指定方法: cc_usage_notify.py --set-account <EMAIL>\n"
            "          または {} の account_email".format(
                "\n  ".join(accounts), CONFIG_PATH))

    if email not in accounts:
        raise SystemExit(
            "アカウント {!r} が見つかりません。\n"
            "検出できたアカウント: {}\n"
            "{} の account_email を確認してください。".format(
                email, ", ".join(accounts) or "(なし)", CONFIG_PATH))
    return email, accounts[email]


# --------------------------------------------------------------------------
# 集計
# --------------------------------------------------------------------------

def lookup_price(model, pricing: dict):
    if not model or model.startswith("<"):
        return None
    for prefix, p in pricing.items():
        if model.startswith(prefix):
            return p
    return None


def split_cache_writes(usage: dict):
    """(5分TTL書込, 1時間TTL書込) を返す。内訳が無ければ全て 5m 扱い。"""
    cc = usage.get("cache_creation") or {}
    w5m = cc.get("ephemeral_5m_input_tokens", 0)
    w1h = cc.get("ephemeral_1h_input_tokens", 0)
    if not (w5m or w1h):
        w5m = usage.get("cache_creation_input_tokens", 0)
    return w5m, w1h


def entry_cost(model, usage: dict, pricing: dict) -> float:
    p = lookup_price(model, pricing)
    if not p:
        return 0.0
    w5m, w1h = split_cache_writes(usage)
    pin, pout = p["input"], p["output"]
    total = (
        usage.get("input_tokens", 0) * pin
        + usage.get("output_tokens", 0) * pout
        + w5m * pin * CACHE_WRITE_5M_MULT
        + w1h * pin * CACHE_WRITE_1H_MULT
        + usage.get("cache_read_input_tokens", 0) * pin * CACHE_READ_MULT
    )
    return total / 1_000_000


def collect(config_dir: str, since: dt.datetime, pricing: dict) -> list:
    """since 以降の usage レコードを重複除去して返す。

    同一 (message.id, requestId) が複数行に記録されるため dedupe が必須。
    これを怠ると使用量が 2 倍近く水増しされる。
    """
    seen = set()
    records = []
    # mtime での足切り。in-window のレコードを含むファイルは必ず
    # mtime >= window開始 になるので取りこぼさない。時刻ずれ用に 6h の余裕。
    mtime_floor = since.timestamp() - 6 * 3600

    pattern = os.path.join(config_dir, "projects", "*", "*.jsonl")
    for path in glob.glob(pattern):
        try:
            if os.stat(path).st_mtime < mtime_floor:
                continue
            fh = open(path, errors="ignore")
        except OSError:
            continue
        with fh:
            for line in fh:
                # 1行が数KBあるので、JSON パース前に安価な絞り込みをかける
                if '"usage"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                msg = row.get("message") or {}
                usage = msg.get("usage")
                ts = row.get("timestamp")
                if not usage or not ts:
                    continue
                key = (msg.get("id"), row.get("requestId"))
                if key in seen:
                    continue
                seen.add(key)
                try:
                    when = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if when < since:
                    continue
                w5m, w1h = split_cache_writes(usage)
                model = msg.get("model")
                records.append({
                    "at": when.astimezone(JST),
                    "model": model,
                    "input": usage.get("input_tokens", 0),
                    "output": usage.get("output_tokens", 0),
                    "cache_write": w5m + w1h,
                    "cache_read": usage.get("cache_read_input_tokens", 0),
                    "cost": entry_cost(model, usage, pricing),
                })
    return records


def summarize(records: list, start: dt.datetime, end: dt.datetime) -> dict:
    agg = {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0, "cost": 0.0}
    by_model = collections.Counter()
    for r in records:
        if not (start <= r["at"] < end):
            continue
        for k in ("input", "output", "cache_write", "cache_read", "cost"):
            agg[k] += r[k]
        by_model[r["model"] or "unknown"] += r["cost"]
    agg["total"] = agg["input"] + agg["output"] + agg["cache_write"] + agg["cache_read"]
    agg["by_model"] = by_model
    return agg


def windows(now: dt.datetime, week_start: str) -> dict:
    """窓名 -> (ラベル, 開始, 終了)。直近1hは「1つ前の正時から1時間」。"""
    hour = now.replace(minute=0, second=0, microsecond=0)
    prev_hour = hour - dt.timedelta(hours=1)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    offset = (day.weekday() + 1) % 7 if week_start == "sunday" else day.weekday()
    week = day - dt.timedelta(days=offset)
    month = day.replace(day=1)
    return {
        "hour":  ("{:%H:%M}–{:%H:%M}".format(prev_hour, hour), prev_hour, hour),
        "day":   ("{:%m/%d}".format(day), day, now),
        "week":  ("{:%m/%d}〜".format(week), week, now),
        "month": ("{:%Y-%m}".format(month), month, now),
    }


def build_report(cfg: dict) -> dict:
    email, config_dir = resolve_config_dir(cfg)
    now = dt.datetime.now(JST)
    wins = windows(now, cfg["week_start"])
    since_utc = min(s for _, s, _ in wins.values()).astimezone(dt.timezone.utc)
    records = collect(config_dir, since_utc, cfg["pricing"])

    out = {}
    for name, (label, start, end) in wins.items():
        s = summarize(records, start, end)
        out[name] = {
            "label": label,
            "total": s["total"],
            "input": s["input"],
            "output": s["output"],
            "cache_write": s["cache_write"],
            "cache_read": s["cache_read"],
            "cost": round(s["cost"], 4),
            "by_model": [{"model": m, "cost": round(c, 4)}
                         for m, c in s["by_model"].most_common() if c > 0],
        }
    return {
        "account_email": email,
        "config_dir": config_dir,
        "generated_at": now.isoformat(),
        "notifications_enabled": bool(cfg["notifications_enabled"]),
        "windows": out,
    }


# --------------------------------------------------------------------------
# 出力
# --------------------------------------------------------------------------

def human_tokens(n: int) -> str:
    for unit, div in (("B", 1_000_000_000), ("M", 1_000_000), ("K", 1_000)):
        if n >= div:
            return "{:.1f}{}".format(n / div, unit)
    return str(n)


def notify(cfg: dict, title: str, subtitle: str, message: str) -> None:
    if cfg["notifier"] == "terminal-notifier" and shutil.which("terminal-notifier"):
        subprocess.run(
            ["terminal-notifier",
             "-title", title,
             "-subtitle", subtitle,
             "-message", message,
             "-group", "cc-usage-notify"],
            check=False,
        )
        return
    script = (
        "display notification {} with title {} subtitle {}".format(
            json.dumps(message), json.dumps(title), json.dumps(subtitle))
    )
    subprocess.run(["osascript", "-e", script], check=False)


def cmd_toggle_notifications() -> int:
    raw = read_config_file()
    current = raw.get("notifications_enabled", DEFAULT_CONFIG["notifications_enabled"])
    raw["notifications_enabled"] = not current
    write_config_file(raw)
    print("notifications_enabled = {}".format(raw["notifications_enabled"]))
    return 0


def cmd_set_account(email: str) -> int:
    cfg = load_config()
    accounts = discover_accounts(cfg["config_dirs"])
    if email not in accounts:
        print("不明なアカウント: {} (候補: {})".format(email, ", ".join(accounts)),
              file=sys.stderr)
        return 1
    raw = read_config_file()
    raw["account_email"] = email
    write_config_file(raw)
    print("account_email = {}".format(email))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", dest="print_only", action="store_true",
                    help="通知を出さず標準出力に表示する")
    ap.add_argument("--json", action="store_true",
                    help="集計結果を JSON で出力する（SwiftBar 用）")
    ap.add_argument("--accounts", action="store_true",
                    help="検出したアカウント一覧を表示して終了")
    ap.add_argument("--toggle-notifications", action="store_true",
                    help="通知の ON/OFF を反転して終了")
    ap.add_argument("--set-account", metavar="EMAIL",
                    help="対象アカウントを切り替えて終了")
    ap.add_argument("--force", action="store_true",
                    help="notifications_enabled が false でも通知する")
    args = ap.parse_args()

    if args.toggle_notifications:
        return cmd_toggle_notifications()
    if args.set_account:
        return cmd_set_account(args.set_account)

    cfg = load_config()

    if args.accounts:
        for email, d in discover_accounts(cfg["config_dirs"]).items():
            mark = "*" if email == cfg["account_email"] else " "
            print("{} {}\t{}".format(mark, email, d))
        return 0

    report = build_report(cfg)
    wins = report["windows"]

    if args.json:
        json.dump(report, sys.stdout, ensure_ascii=False)
        sys.stdout.write("\n")
        return 0

    if args.print_only:
        print("アカウント: {}  ({})".format(report["account_email"], report["config_dir"]))
        print("集計時刻:   {} JST".format(
            dt.datetime.fromisoformat(report["generated_at"]).strftime("%Y-%m-%d %H:%M")))
        print("通知:       {}".format("ON" if report["notifications_enabled"] else "OFF"))
        for name in ("hour", "day", "week", "month"):
            w = wins[name]
            print("  {:>4s} {:<14s} {:>8s} tok  ${:>10,.2f}"
                  "   in {} / out {} / cw {} / cr {}".format(
                      WINDOW_LABELS[name], w["label"], human_tokens(w["total"]), w["cost"],
                      human_tokens(w["input"]), human_tokens(w["output"]),
                      human_tokens(w["cache_write"]), human_tokens(w["cache_read"])))
            top = ", ".join("{} ${:,.2f}".format(m["model"].replace("claude-", ""), m["cost"])
                            for m in w["by_model"][:3])
            if top:
                print("{:>25s}{}".format("", top))
        print("\n※ 金額は API 定価による換算値（参考額）で、"
              "サブスクリプションの実課金額ではありません。")
        return 0

    now_str = dt.datetime.fromisoformat(report["generated_at"]).strftime("%Y-%m-%d %H:%M:%S")
    lines = ["{}: {} tok / ${:,.2f}".format(
                 WINDOW_LABELS[n], human_tokens(wins[n]["total"]), wins[n]["cost"])
             for n in cfg["notify_windows"] if n in wins]

    if not report["notifications_enabled"] and not args.force:
        print("[{}] notifications disabled — skipped".format(now_str))
        return 0

    notify(cfg, "Claude Code 使用量", report["account_email"], "\n".join(lines))
    print("[{}] {} | {}".format(now_str, report["account_email"], " | ".join(lines)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
