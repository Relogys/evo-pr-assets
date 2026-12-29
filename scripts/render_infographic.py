"""PR 信息图渲染工具 零第三方依赖 输出 1920x1080 黑白蓝纯色平面 V2 版式"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ASSETS_ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ASSETS_ROOT / "assets" / "fonts"
EDGE_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]

W, H, SCALE = 1280, 720, 1.5
BADGE_MAX_W = 290
FS_MAX, FS_MIN = 17.0, 12.0
TITLE_FS_MAX, TITLE_FS_MIN = 32.0, 22.0

LEAK_PATTERNS = [
    ("内部编号", re.compile(r"(?<![A-Za-z0-9])M-\d{3,}(?![A-Za-z0-9])", re.IGNORECASE)),
]

PLACEHOLDER_MD = """## 信息图

<!-- PR_INFOGRAPHIC -->"""

LOGO_SVG = (
    '<svg class="logo" viewBox="256 240 512 544" aria-hidden="true">'
    '<path fill="#FFFFFF" d="M256 240L384 240L384 456L664 456L600 568L384 568L384 672L568 672L504 784L256 784Z"/>'
    '<path fill="#6B98F2" d="M384 240L768 240L704 352L384 352Z"/>'
    "</svg>"
)

CSS = """
@font-face { font-family: "Chakra Petch"; font-weight: 600; src: url("%(fonts)s/ChakraPetch-600.woff2") format("woff2"); }
@font-face { font-family: "Chakra Petch"; font-weight: 700; src: url("%(fonts)s/ChakraPetch-700.woff2") format("woff2"); }
:root {
  --black: #0A0B0D;
  --white: #FFFFFF;
  --blue: #0F47C4;
  --blue-hi: #6B98F2;
  --red: #FF5A5A;
  --panel: #F3F5F8;
  --ink-muted: rgba(10, 11, 13, 0.62);
  --border: rgba(10, 11, 13, 0.14);
  --border-strong: rgba(10, 11, 13, 0.24);
  --cut: 0.571;
  --fs: 16px;
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  width: %(w)dpx;
  height: %(h)dpx;
  overflow: hidden;
  position: relative;
  background: var(--white);
  color: var(--black);
  font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif;
  -webkit-font-smoothing: antialiased;
}
.mono, .num {
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-variant-numeric: tabular-nums;
}

.header {
  position: absolute;
  left: 0; right: 0; top: 0;
  height: 136px;
  background: var(--black);
  color: var(--white);
  padding: 20px 0 20px 48px;
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  gap: 28px;
}
.hdr-left {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.brand-row {
  display: flex;
  align-items: center;
  gap: 11px;
  flex-wrap: nowrap;
}
.logo { width: 20px; height: 22px; flex: none; }
.brand-name {
  font-family: "Chakra Petch", sans-serif;
  font-weight: 700;
  font-size: 16px;
  letter-spacing: 0.14em;
  line-height: 1;
  flex: none;
}
.slash {
  flex: none;
  display: inline-block;
  width: 0.85em;
  height: 0.68em;
  background: var(--blue-hi);
  clip-path: polygon(calc(0.68em * var(--cut)) 0, 100%% 0, calc(100%% - 0.68em * var(--cut)) 100%%, 0 100%%);
}
.kicker {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 0.14em;
  color: rgba(255, 255, 255, 0.74);
  margin-left: 4px;
  white-space: nowrap;
}
.author-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: 8px;
  padding: 3px 10px 3px 8px;
  border: 1px solid rgba(107, 152, 242, 0.52);
  color: var(--blue-hi);
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: 12px;
  letter-spacing: 0.08em;
  line-height: 1.2;
  white-space: nowrap;
}
.author-pill::before {
  content: "";
  width: 6px;
  height: 6px;
  background: var(--blue-hi);
  flex: none;
}
.title-row {
  margin-top: 10px;
  display: flex;
  align-items: center;
}
.pr-title {
  font-size: 32px;
  font-weight: 700;
  line-height: 1.22;
  letter-spacing: 0.015em;
  color: var(--white);
  text-wrap: balance;
}
.hdr-right {
  flex: none;
  display: flex;
  align-items: center;
  padding-left: 8px;
}
.badge {
  flex: none;
  font-family: "Chakra Petch", sans-serif;
  font-weight: 700;
  font-size: 62px;
  line-height: 0.9;
  letter-spacing: -0.01em;
  color: var(--white);
  white-space: nowrap;
}
.hdr-bar {
  flex: none;
  width: 70px;
  height: 30px;
  margin-left: 16px;
  background: var(--blue);
  clip-path: polygon(calc(30px * var(--cut)) 0, 100%% 0, 100%% 100%%, 0 100%%);
}

.fit {
  position: absolute;
  left: 0; right: 0;
  top: 136px;
  bottom: 64px;
  padding: 20px 48px 18px 48px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background: var(--white);
}
.fit-inner {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 16px;
}

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(var(--kpi-cols, 4), 1fr);
  border-top: 2px solid var(--black);
  border-bottom: 1px solid var(--border-strong);
  background: var(--panel);
}
.kpi-cell {
  padding: 13px 20px 13px 20px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  position: relative;
  border-right: 1px solid var(--border);
  min-width: 0;
}
.kpi-cell:last-child { border-right: none; }
.kpi-cell.accent {
  background: var(--white);
}
.kpi-cell.accent::before {
  content: "";
  position: absolute;
  left: 0; right: 0; top: -2px;
  height: 3px;
  background: var(--blue);
}
.kpi-val {
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: calc(var(--fs) * 1.62);
  line-height: 1.12;
  letter-spacing: -0.01em;
  color: var(--black);
  white-space: nowrap;
}
.kpi-arrow {
  display: inline-block;
  margin: 0 0.08em;
  font-size: 0.82em;
  color: var(--blue);
  vertical-align: 0.06em;
}
.kpi-cell.accent .kpi-val { color: var(--blue); }
.kpi-lbl {
  font-size: calc(var(--fs) * 0.78);
  font-weight: 600;
  color: var(--ink-muted);
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.main-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 43fr 57fr;
  gap: 24px;
  align-items: stretch;
}

.compare-col {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 0;
  min-height: 0;
}
.card {
  flex: 1;
  padding: calc(var(--fs) * 0.78) calc(var(--fs) * 0.96);
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: calc(var(--fs) * 0.44);
  min-height: 0;
}
.card-before {
  background: var(--white);
  border: 1px solid var(--border-strong);
  border-top: 3px solid var(--red);
}
.card-after {
  background: var(--panel);
  border: 1px solid var(--border);
  border-top: 3px solid var(--blue);
}
.compare-bridge {
  flex: none;
  height: 34px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 2px;
}
.bridge-line {
  flex: 1;
  height: 1px;
  background: var(--border-strong);
}
.bridge-tag {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 14px 3px 15px;
  background: var(--blue);
  color: var(--white);
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: 11px;
  letter-spacing: 0.14em;
  line-height: 1.3;
  clip-path: polygon(calc(20px * var(--cut)) 0, 100%% 0, calc(100%% - 20px * var(--cut)) 100%%, 0 100%%);
}
.tag {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  align-self: flex-start;
  padding: 0.22em 0.65em;
  font-size: calc(var(--fs) * 0.76);
  font-weight: 700;
  letter-spacing: 0.1em;
  line-height: 1.25;
}
.tag-before {
  background: var(--white);
  color: var(--black);
  border: 1.5px solid var(--red);
}
.tag-before::before {
  content: "";
  width: 6px;
  height: 6px;
  background: var(--red);
  flex: none;
}
.tag-after {
  background: var(--blue);
  color: var(--white);
}
.tag-black {
  background: var(--black);
  color: var(--white);
}
.card-text {
  font-size: calc(var(--fs) * 0.96);
  line-height: 1.52;
  font-weight: 600;
  color: var(--black);
}
.card-before .card-text {
  color: rgba(10, 11, 13, 0.82);
}

.changes-col {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--border);
  border-top: 3px solid var(--black);
  background: var(--white);
  padding: calc(var(--fs) * 0.72) calc(var(--fs) * 0.96);
  gap: calc(var(--fs) * 0.55);
  min-height: 0;
}
.sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.sec-count {
  font-family: "Chakra Petch", sans-serif;
  font-weight: 700;
  font-size: 12px;
  letter-spacing: 0.12em;
  color: var(--ink-muted);
}
.changes-list {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 0;
}
.chg-row {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: calc(var(--fs) * 0.34) 0;
  border-bottom: 1px solid var(--border);
}
.chg-row:first-child { padding-top: 2px; }
.chg-row:last-child { border-bottom: none; padding-bottom: 2px; }
.chg-idx {
  flex: none;
  width: 24px;
  font-family: "Chakra Petch", sans-serif;
  font-weight: 700;
  font-size: calc(var(--fs) * 0.92);
  line-height: 1.35;
  color: var(--blue);
  letter-spacing: 0.04em;
}
.chg-chip {
  flex: none;
  min-width: 194px;
  padding: 3px 9px;
  background: var(--panel);
  border: 1px solid var(--border-strong);
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: calc(var(--fs) * 0.78);
  line-height: 1.3;
  color: var(--black);
  white-space: nowrap;
}
.chg-body {
  flex: 1;
  min-width: 0;
  font-size: calc(var(--fs) * 0.92);
  line-height: 1.42;
  font-weight: 600;
  color: var(--black);
}

.specs-strip {
  display: grid;
  grid-template-columns: repeat(var(--spec-cols, 3), 1fr);
  gap: 8px;
  padding-top: calc(var(--fs) * 0.45);
  border-top: 1px solid var(--border-strong);
}
.spec-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 10px;
  background: var(--panel);
  border-left: 3px solid var(--blue);
  min-width: 0;
}
.spec-k {
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: 11px;
  letter-spacing: 0.1em;
  color: var(--blue);
  text-transform: uppercase;
}
.spec-v {
  font-family: "Chakra Petch", "Microsoft YaHei UI", sans-serif;
  font-weight: 700;
  font-size: calc(var(--fs) * 0.80);
  color: var(--black);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.checks-bar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  border-top: 1px solid var(--border-strong);
  padding-top: 12px;
}
.checks-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: nowrap;
}
.checks-label-tag {
  flex: none;
  padding: 0.28em 0.65em;
  background: var(--black);
  color: var(--white);
  font-size: calc(var(--fs) * 0.78);
  font-weight: 700;
  letter-spacing: 0.1em;
  line-height: 1.25;
}
.chk-badge {
  display: inline-flex;
  align-items: stretch;
  border: 1px solid var(--black);
  font-size: calc(var(--fs) * 0.80);
  font-weight: 700;
  line-height: 1.28;
  white-space: nowrap;
}
.chk-k {
  background: var(--black);
  color: var(--white);
  padding: 0.26em 0.65em;
}
.chk-v {
  background: var(--white);
  color: var(--blue);
  padding: 0.26em 0.68em;
}
.chk-single {
  background: var(--panel);
  color: var(--black);
  padding: 0.26em 0.7em;
}
.checks-note {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  font-size: calc(var(--fs) * 0.76);
  font-weight: 600;
  color: var(--ink-muted);
  text-align: right;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.note-mark {
  flex: none;
  width: 10px;
  height: 8px;
  background: var(--blue);
  clip-path: polygon(calc(8px * var(--cut)) 0, 100%% 0, calc(100%% - 8px * var(--cut)) 100%%, 0 100%%);
}

.footer {
  position: absolute;
  left: 0; right: 0; bottom: 0;
  height: 64px;
  display: flex;
  align-items: stretch;
  overflow: hidden;
  background: var(--black);
}
.ftr-meta {
  flex: 1;
  min-width: 0;
  background: var(--black);
  color: var(--white);
  padding: 0 46px 0 48px;
  display: flex;
  align-items: center;
  gap: 22px;
}
.ftr-item {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
  flex: none;
  white-space: nowrap;
}
.ftr-item.ftr-branch {
  flex: 0 1 270px;
  min-width: 140px;
  overflow: hidden;
}
.ftr-lbl {
  font-family: "Chakra Petch", sans-serif;
  font-weight: 700;
  font-size: 12px;
  letter-spacing: 0.12em;
  color: rgba(255, 255, 255, 0.54);
  flex: none;
}
.ftr-val {
  font-size: 14px;
  font-weight: 600;
  color: var(--white);
  white-space: nowrap;
}
.ftr-branch .ftr-val {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ftr-val.hi { color: var(--blue-hi); }
.ftr-val.muted { color: rgba(255, 255, 255, 0.72); }
.b {
  flex: none;
  width: 396px;
  margin-left: -36px;
  background: var(--blue);
  color: var(--white);
  padding: 0 48px 0 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  clip-path: polygon(calc(64px * var(--cut)) 0, 100%% 0, 100%% 100%%, 0 100%%);
}
.site {
  font-family: "Chakra Petch", sans-serif;
  font-weight: 700;
  font-size: 18px;
  letter-spacing: 0.08em;
}
.bars { display: flex; gap: 8px; }
.bars i {
  display: block;
  width: 40px;
  height: 13px;
  background: var(--white);
  clip-path: polygon(calc(13px * var(--cut)) 0, 100%% 0, calc(100%% - 13px * var(--cut)) 100%%, 0 100%%);
}
.bars i:nth-child(2) { opacity: 0.6; }
.bars i:nth-child(3) { opacity: 0.3; }
"""

FIT_JS = """
(function () {
  function run() {
    var b = document.querySelector('.badge'), maxW = %(badge_max)d;
    if (b && b.offsetWidth > maxW) {
      b.style.fontSize = (62 * maxW / b.offsetWidth) + 'px';
    }

    var hdr = document.querySelector('.header');
    var hdrLeft = document.querySelector('.hdr-left');
    var title = document.querySelector('.pr-title');
    var pickedTitle = %(title_min).1f;
    if (title && hdr && hdrLeft) {
      var maxHdrH = hdr.clientHeight - 36;
      for (var tfs = %(title_max).1f; tfs >= %(title_min).1f - 0.001; tfs -= 1.0) {
        title.style.fontSize = tfs + 'px';
        var lh = parseFloat(getComputedStyle(title).lineHeight) || (tfs * 1.22);
        if (title.offsetHeight <= lh * 2.15 && hdrLeft.scrollHeight <= maxHdrH + 0.5) {
          pickedTitle = tfs;
          break;
        }
      }
    }

    var box = document.querySelector('.fit');
    var inner = document.querySelector('.fit-inner');
    var root = document.documentElement;
    var availH = box.clientHeight - 38;
    var availW = inner.clientWidth;
    var picked = null;
    for (var fs = %(fs_max).1f; fs >= %(fs_min).1f - 0.001; fs -= 0.5) {
      root.style.setProperty('--fs', fs + 'px');
      var cardsOk = true;
      document.querySelectorAll('.card, .changes-col').forEach(function (el) {
        if (el.scrollHeight > el.clientHeight + 1.5 || el.scrollWidth > el.clientWidth + 1.5) {
          cardsOk = false;
        }
      });
      if (cardsOk && inner.scrollHeight <= availH + 1.0 && inner.scrollWidth <= availW + 1.0) {
        picked = fs;
        break;
      }
    }
    if (picked !== null) {
      document.body.dataset.fit = 'fs ' + picked + ' title ' + pickedTitle;
    } else {
      root.style.setProperty('--fs', '%(fs_min).1fpx');
      document.body.dataset.fit = 'overflow';
    }
  }
  document.fonts.ready.then(function () { setTimeout(run, 50); });
})();
"""


class InfographicError(Exception):
    """生成 PR 信息图失败"""


class OverflowInfographicError(InfographicError):
    """内容过多导致排版溢出"""


def check_leaks(fields: list[tuple[str, str]]) -> None:
    """扫描输入字段 拦截内部编号防止外泄"""
    extra_block = os.environ.get("INFOGRAPHIC_BLOCK_REGEX", "").strip()
    patterns = list(LEAK_PATTERNS)
    if extra_block:
        patterns.append(("受限标识", re.compile(extra_block, re.IGNORECASE)))
    for field_name, value in fields:
        if not value:
            continue
        for label, pattern in patterns:
            m = pattern.search(value)
            if m:
                raise InfographicError(
                    f"防泄漏拦截: 字段 [{field_name}] 命中 {label} {m.group(0)}"
                )


def clean_title(title: str) -> str:
    """去除主标题中的句中停顿标点与斜杠"""
    cleaned = re.sub(r"[，。；！？、,;!?/]+", " ", title)
    return re.sub(r"\s+", " ", cleaned).strip()


def rich(text: str) -> str:
    """HTML 转义 仅对纯数字比例小数片段套 Chakra Petch"""
    escaped = html.escape(text, quote=False)
    return re.sub(
        r"(?<![A-Za-z0-9_.])\d[\d:.]*(?![A-Za-z0-9_])",
        lambda m: f'<span class="num">{m.group(0)}</span>',
        escaped,
    )


def find_edge() -> Path:
    env_bin = os.environ.get("EDGE_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return Path(env_bin)
    for path in EDGE_CANDIDATES:
        if path.is_file():
            return path
    for name in ("msedge", "microsoft-edge", "chromium", "google-chrome"):
        which = shutil.which(name)
        if which:
            return Path(which)
    raise InfographicError("找不到 Edge 或 Chromium 无头浏览器")


def run_edge(tmp: Path, args: list[str]) -> str:
    cmd = [
        str(find_edge()),
        "--headless=new",
        "--disable-gpu",
        f"--user-data-dir={tmp / 'edge'}",
        "--hide-scrollbars",
        f"--window-size={W},{H}",
        f"--force-device-scale-factor={SCALE}",
        "--virtual-time-budget=3000",
        *args,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120)
    return res.stdout


def format_date(raw: str | None) -> str:
    if not raw:
        return date.today().strftime("%Y.%m.%d")
    normalized = raw.strip().replace(".", "-").replace("/", "-")
    return date.fromisoformat(normalized).strftime("%Y.%m.%d")


def normalize_metrics(raw_metrics: list | None) -> list[dict]:
    out = []
    for i, m in enumerate(raw_metrics or []):
        if isinstance(m, dict):
            out.append({
                "value": str(m.get("value", "")).strip(),
                "label": str(m.get("label", "")).strip(),
                "accent": bool(m.get("accent", i == 0)),
            })
        elif isinstance(m, str) and m.strip():
            parts = [p.strip() for p in m.split("|", 1)]
            out.append({
                "value": parts[0],
                "label": parts[1] if len(parts) > 1 else "",
                "accent": i == 0,
            })
    return [x for x in out if x["value"]]


def normalize_specs(raw_specs: list | None) -> list[tuple[str, str]]:
    out = []
    for item in raw_specs or []:
        if isinstance(item, dict):
            k = str(item.get("key") or item.get("label") or item.get("name") or "").strip()
            v = str(item.get("value") or item.get("text") or "").strip()
            if k or v:
                out.append((k, v))
        elif isinstance(item, str) and item.strip():
            sep = "：" if "：" in item else (":" if ":" in item else None)
            if sep:
                k, v = item.split(sep, 1)
                out.append((k.strip(), v.strip()))
            else:
                out.append(("SPEC", item.strip()))
    return out


def normalize_checks(raw_checks: list | None) -> list[tuple[str, str]]:
    out = []
    for item in raw_checks or []:
        if isinstance(item, dict):
            k = str(item.get("label") or item.get("key") or item.get("name") or "").strip()
            v = str(item.get("value") or item.get("status") or item.get("text") or "").strip()
            if k and v:
                out.append((k, v))
            elif k or v:
                out.append(("", k or v))
        elif isinstance(item, str) and item.strip():
            sep = "：" if "：" in item else (":" if ":" in item else None)
            if sep:
                k, v = item.split(sep, 1)
                out.append((k.strip(), v.strip()))
            else:
                out.append(("", item.strip()))
    return out


def split_change_item(item: object) -> tuple[str | None, str]:
    if isinstance(item, dict):
        head = str(item.get("chip") or item.get("label") or item.get("title") or item.get("key") or "").strip()
        body = str(item.get("body") or item.get("text") or item.get("value") or item.get("desc") or "").strip()
        if head and body and len(head) <= 38:
            return head, body
        text = f"{head}：{body}" if (head and body) else (body or head)
        return None, text
    text = str(item or "")
    for sep in ("：", ": "):
        if sep in text:
            head, body = text.split(sep, 1)
            head, body = head.strip(), body.strip()
            if head and body and len(head) <= 38:
                return head, body
    return None, text.strip()


def build_html(spec: dict) -> str:
    badge = spec.get("badge") or "PR"
    kicker = spec.get("kicker") or "PR 概览"
    author = str(spec.get("author") or "").strip()
    before_label = spec.get("before_label") or "改前"
    after_label = spec.get("after_label") or "改后"
    changes_label = spec.get("changes_label") or "主要改动"
    checks_label = spec.get("checks_label") or "验证"
    bridge_label = spec.get("bridge_label") or "UPGRADE"
    footer_site = str(spec.get("footer_site") or "Evo-Apex/Evo").strip()
    title = clean_title(spec["title"])
    before = spec["before"]
    after = spec["after"]
    changes = spec["changes"]
    checks = spec["checks"]
    metrics = normalize_metrics(spec.get("metrics"))
    specs = normalize_specs(spec.get("specs"))
    note = str(spec.get("note") or "").strip()
    day_str = format_date(spec.get("date"))

    author_html = f'<span class="author-pill">{html.escape(author)}</span>' if author else ""

    header_html = (
        f'<header class="header">'
        f'<div class="hdr-left">'
        f'<div class="brand-row">{LOGO_SVG}<span class="brand-name">EVO TRACKER</span>'
        f'<span class="kicker"><span class="slash"></span>{html.escape(kicker)}</span>'
        f'{author_html}</div>'
        f'<div class="title-row"><div class="pr-title">{rich(title)}</div></div>'
        f'</div>'
        f'<div class="hdr-right"><span class="badge">{html.escape(badge)}</span><span class="hdr-bar"></span></div>'
        f'</header>'
    )

    kpi_html = ""
    if metrics:
        cells = []
        for m in metrics:
            cls = "kpi-cell accent" if m["accent"] else "kpi-cell"
            norm_val = re.sub(r"\s*->\s*", " → ", m["value"])
            val_html = html.escape(norm_val).replace("→", '<span class="kpi-arrow">→</span>')
            cells.append(
                f'<div class="{cls}">'
                f'<div class="kpi-val">{val_html}</div>'
                f'<div class="kpi-lbl">{rich(m["label"])}</div>'
                f'</div>'
            )
        kpi_html = f'<section class="kpi-strip" style="--kpi-cols:{len(metrics)}">{"".join(cells)}</section>'

    change_rows = []
    for i, item in enumerate(changes, 1):
        chip, body = split_change_item(item)
        chip_html = f'<span class="chg-chip">{html.escape(chip)}</span>' if chip else ""
        change_rows.append(
            f'<div class="chg-row">'
            f'<span class="chg-idx">{i:02d}</span>'
            f'{chip_html}'
            f'<div class="chg-body">{rich(body)}</div>'
            f'</div>'
        )

    specs_html = ""
    if specs:
        spec_cells = [
            f'<div class="spec-item"><span class="spec-k">{html.escape(k)}</span>'
            f'<span class="spec-v">{html.escape(v)}</span></div>'
            for k, v in specs
        ]
        specs_html = f'<div class="specs-strip" style="--spec-cols:{len(specs)}">{"".join(spec_cells)}</div>'

    checks_items = []
    for k, v in normalize_checks(checks):
        if k:
            checks_items.append(
                f'<div class="chk-badge"><span class="chk-k">{rich(k)}</span>'
                f'<span class="chk-v">{rich(v)}</span></div>'
            )
        else:
            checks_items.append(f'<div class="chk-badge"><span class="chk-single">{rich(v)}</span></div>')

    note_html = (
        f'<div class="checks-note"><span class="note-mark"></span><span>{rich(note)}</span></div>'
        if note
        else ""
    )

    main_html = (
        f'<main class="fit"><div class="fit-inner">'
        f'{kpi_html}'
        f'<section class="main-grid">'
        f'<div class="compare-col">'
        f'<div class="card card-before"><span class="tag tag-before">{html.escape(before_label)}</span>'
        f'<div class="card-text">{rich(before)}</div></div>'
        f'<div class="compare-bridge"><span class="bridge-line"></span>'
        f'<span class="bridge-tag">{html.escape(bridge_label)}</span><span class="bridge-line"></span></div>'
        f'<div class="card card-after"><span class="tag tag-after">{html.escape(after_label)}</span>'
        f'<div class="card-text">{rich(after)}</div></div>'
        f'</div>'
        f'<div class="changes-col">'
        f'<div class="sec-head"><span class="tag tag-black">{html.escape(changes_label)}</span>'
        f'<span class="sec-count">{len(changes):02d} ITEMS</span></div>'
        f'<div class="changes-list">{"".join(change_rows)}</div>'
        f'{specs_html}'
        f'</div>'
        f'</section>'
        f'<section class="checks-bar">'
        f'<div class="checks-left"><span class="checks-label-tag">{html.escape(checks_label)}</span>'
        f'{"".join(checks_items)}</div>'
        f'{note_html}'
        f'</section>'
        f'</div></main>'
    )

    meta_items = []
    if spec.get("branch"):
        meta_items.append(
            f'<div class="ftr-item ftr-branch"><span class="ftr-lbl">BRANCH</span>'
            f'<span class="ftr-val mono">{html.escape(spec["branch"])}</span></div>'
        )
    if spec.get("module"):
        meta_items.append(
            f'<div class="ftr-item"><span class="ftr-lbl">SCOPE</span>'
            f'<span class="ftr-val">{html.escape(spec["module"])}</span></div>'
        )
    if spec.get("stats"):
        meta_items.append(
            f'<div class="ftr-item"><span class="ftr-lbl">DIFF</span>'
            f'<span class="ftr-val hi mono">{html.escape(spec["stats"])}</span></div>'
        )
    meta_items.append(
        f'<div class="ftr-item"><span class="ftr-lbl">DATE</span>'
        f'<span class="ftr-val muted mono">{day_str}</span></div>'
    )

    footer_html = (
        f'<footer class="footer">'
        f'<div class="ftr-meta">{"".join(meta_items)}</div>'
        f'<div class="b"><span class="site">{html.escape(footer_site)}</span><span class="bars"><i></i><i></i><i></i></span></div>'
        f'</footer>'
    )

    css = CSS % {"fonts": FONTS_DIR.as_uri(), "w": W, "h": H}
    js = FIT_JS % {
        "badge_max": BADGE_MAX_W,
        "fs_max": FS_MAX,
        "fs_min": FS_MIN,
        "title_max": TITLE_FS_MAX,
        "title_min": TITLE_FS_MIN,
    }
    return (
        f'<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head>'
        f'<body>{header_html}{main_html}{footer_html}<script>{js}</script></body></html>'
    )


def render_png(spec: dict, out: Path, keep: bool = False) -> str:
    fields: list[tuple[str, str]] = [
        ("badge", str(spec.get("badge", ""))),
        ("kicker", str(spec.get("kicker", ""))),
        ("author", str(spec.get("author", ""))),
        ("before_label", str(spec.get("before_label", ""))),
        ("after_label", str(spec.get("after_label", ""))),
        ("changes_label", str(spec.get("changes_label", ""))),
        ("checks_label", str(spec.get("checks_label", ""))),
        ("bridge_label", str(spec.get("bridge_label", ""))),
        ("title", str(spec.get("title", ""))),
        ("before", str(spec.get("before", ""))),
        ("after", str(spec.get("after", ""))),
        ("note", str(spec.get("note", ""))),
        ("stats", str(spec.get("stats", ""))),
        ("branch", str(spec.get("branch", ""))),
        ("module", str(spec.get("module", ""))),
        ("date", str(spec.get("date", ""))),
    ]
    for i, c in enumerate(spec.get("changes", []), 1):
        fields.append((f"change[{i}]", str(c)))
    for i, (k, v) in enumerate(normalize_checks(spec.get("checks")), 1):
        fields.append((f"check[{i}]", f"{k}: {v}" if k else v))
    for i, m in enumerate(normalize_metrics(spec.get("metrics")), 1):
        fields.append((f"metric[{i}].value", m["value"]))
        fields.append((f"metric[{i}].label", m["label"]))
    for i, (k, v) in enumerate(normalize_specs(spec.get("specs")), 1):
        fields.append((f"spec[{i}].key", k))
        fields.append((f"spec[{i}].value", v))
    check_leaks(fields)

    for required in ("title", "before", "after"):
        if not spec.get(required):
            raise InfographicError(f"缺少必填字段: {required}")
    if not spec.get("changes"):
        raise InfographicError("至少需要 1 条 changes 改动说明")
    if not spec.get("checks"):
        raise InfographicError("至少需要 1 条 checks 验证项")

    html_doc = build_html(spec)
    tmp = Path(tempfile.mkdtemp(prefix="evo_pr_info_"))
    try:
        page_file = tmp / "pr_infographic.html"
        page_file.write_text(html_doc, encoding="utf-8")
        dom_out = run_edge(tmp, ["--dump-dom", page_file.as_uri()])
        m = re.search(r'data-fit="([^"]*)"', dom_out)
        if not m:
            raise InfographicError("网页未完成排版检测 Edge 未执行完自适应脚本")
        fit_val = m.group(1)
        if fit_val == "overflow":
            raise OverflowInfographicError(
                f"内容过多导致溢出 最小字号 {FS_MIN}px 仍放不下"
            )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.unlink(missing_ok=True)
        run_edge(tmp, [f"--screenshot={out}", page_file.as_uri()])
        if not out.is_file() or out.stat().st_size == 0:
            raise InfographicError("Edge 未能写出有效 PNG 文件")
        return fit_val
    finally:
        if keep:
            print(f"[keep] html dir: {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="生成 1920x1080 PR 信息图 PNG")
    p.add_argument("--spec", type=Path, required=True, help="JSON 规格文件路径")
    p.add_argument("--out", type=Path, required=True, help="输出 PNG 路径")
    p.add_argument("--keep", action="store_true", help="保留临时 HTML 目录")
    return p.parse_args()


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass
    args = parse_args()
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    try:
        fit_val = render_png(spec, args.out, keep=args.keep)
    except InfographicError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"生成成功: {args.out} fit={fit_val}")


if __name__ == "__main__":
    main()
