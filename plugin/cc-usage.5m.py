#!/usr/bin/python3
# <bitbar.title>Claude Code Usage</bitbar.title>
# <bitbar.version>v1.0.0</bitbar.version>
# <bitbar.author>mk0bayashi</bitbar.author>
# <bitbar.author.github>mk0bayashi</bitbar.author.github>
# <bitbar.desc>Claude Code token usage (last hour / today / this week / this month) with a notification toggle.</bitbar.desc>
# <bitbar.dependencies>python3</bitbar.dependencies>
# <bitbar.abouturl>https://github.com/mk0bayashi/claude-code-usage-notify</bitbar.abouturl>
#
# SwiftBar プラグイン。ファイル名の ".5m." が更新間隔（5分）。
# システム python (/usr/bin/python3) を明示的に使う。SwiftBar から起動される
# ため PATH が対話シェルと異なり、pyenv の shim には依存できない。

import os
import sys
import traceback
import unicodedata

# symlink 経由で置かれるので実体パスから本体モジュールを引く
HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

CORE = os.path.join(ROOT, "cc_usage_notify.py")
PY = "/usr/bin/python3"

# メニュー行の桁揃え用（等幅フォント前提）
MONO = "font=Menlo size=12"
DIM = "color=#888888 size=11"


def dwidth(s):
    """全角を 2 桁として数えた表示幅。CJK ラベルの桁揃えに使う。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s, width):
    return s + " " * max(0, width - dwidth(s))


def action(label, *args):
    """クリックで cc_usage_notify.py を叩くメニュー行を組み立てる。"""
    params = " ".join("param{}={}".format(i + 1, a)
                      for i, a in enumerate((CORE,) + args))
    return "{} | bash={} {} terminal=false refresh=true".format(label, PY, params)


def main():
    import cc_usage_notify as core

    cfg = core.load_config()
    report = core.build_report(cfg)
    wins = report["windows"]
    enabled = report["notifications_enabled"]

    metric = cfg.get("menubar_metric", "day")
    if metric not in wins:
        metric = "day"
    head = wins[metric]

    # --- メニューバー本体 -------------------------------------------------
    icon = "chart.bar.xaxis" if enabled else "bell.slash"
    print("${:,.0f} | sfimage={}".format(head["cost"], icon))

    print("---")
    print("{} | {}".format(report["account_email"], DIM))
    gen = report["generated_at"][11:16]
    print("更新 {}  /  メニューバー表示: {} | {}".format(
        gen, core.WINDOW_LABELS[metric], DIM))
    print("---")

    # --- 4つの窓 ----------------------------------------------------------
    for name in ("hour", "day", "week", "month"):
        w = wins[name]
        print("{} {:>9s} tok  ${:>10,.2f}   {} | {}".format(
            pad(core.WINDOW_LABELS[name], 8), core.human_tokens(w["total"]),
            w["cost"], w["label"], MONO))
        for m in w["by_model"]:
            print("--{} ${:>10,.2f} | {}".format(
                pad(m["model"].replace("claude-", ""), 20), m["cost"], MONO))
        if w["by_model"]:
            print("-----")
        for key, caption in (("input", "input"), ("output", "output"),
                             ("cache_write", "cache write"),
                             ("cache_read", "cache read")):
            print("--{} {:>10s} tok | {}".format(
                pad(caption, 20), core.human_tokens(w[key]), MONO))

    print("---")
    print("金額は API 定価による換算値（参考額）です | {}".format(DIM))
    print("サブスクの実課金額ではありません | {}".format(DIM))
    print("---")

    # --- 操作 -------------------------------------------------------------
    print(action("{} 毎時通知: {}".format("🔔" if enabled else "🔕",
                                          "ON（クリックで OFF）" if enabled
                                          else "OFF（クリックで ON）"),
                 "--toggle-notifications"))
    print(action("今すぐ通知を出す", "--force"))

    accounts = core.discover_accounts(cfg["config_dirs"])
    print("アカウント切り替え")
    for email in accounts:
        mark = "✓ " if email == report["account_email"] else "   "
        print("--" + action("{}{}".format(mark, email), "--set-account", email))

    print("---")
    print("更新 | refresh=true")
    print("ログを開く | bash=/usr/bin/open param1=-a param2=Console "
          "param3={}/Library/Logs/cc-usage-notify.log terminal=false".format(
              os.path.expanduser("~")))


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        # resolve_config_dir などの設定エラー
        print("⚠️ CC | sfimage=exclamationmark.triangle color=red")
        print("---")
        for line in str(e).splitlines():
            print(line)
        print("---")
        print("更新 | refresh=true")
    except Exception:
        print("⚠️ CC | sfimage=exclamationmark.triangle color=red")
        print("---")
        for line in traceback.format_exc().splitlines()[-8:]:
            print(line.replace("|", "¦"))
        print("---")
        print("更新 | refresh=true")
