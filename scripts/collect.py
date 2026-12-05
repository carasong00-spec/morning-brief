#!/usr/bin/env python3
"""미국 시장 데이터 수집기 (모닝 브리프용).

GitHub Actions에서 매 영업일 06:30 KST에 실행된다.
  - yfinance : 지수, ETF, 환율, 원자재, 국채 금리(^TNX 등) 종가와 2년치 이력
  - FRED     : 공식 국채 금리, 2년-10년 금리차, 하이일드 스프레드 (FRED_API_KEY 필요, 하루 늦게 반영될 수 있음)

출력 (모두 docs/ 아래 → GitHub Pages로 공개):
  docs/data/latest.json            오늘의 숫자와 수익률
  docs/data/prices.csv             2년치 종가 (대시보드용)
  docs/data/archive/YYYY-MM-DD.json  매일의 스냅샷
  docs/charts/*.png                메일·PDF용 차트

테스트:  python scripts/collect.py --sample   (네트워크 없이 가짜 데이터로 전체 흐름 실행)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_kr as kr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "docs" / "data"
CHART_DIR = ROOT / "docs" / "charts"
ARCHIVE_DIR = DATA_DIR / "archive"

ET = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")

# (티커, 이름, 그룹, 종류)  종류: price = 가격(수익률 %) / yield = 금리(변화 bp)
UNIVERSE: list[tuple[str, str, str, str]] = [
    ("^GSPC", "S&P 500", "지수", "price"),
    ("^IXIC", "나스닥", "지수", "price"),
    ("^DJI", "다우", "지수", "price"),
    ("^RUT", "러셀 2000", "지수", "price"),
    ("^SOX", "필라델피아 반도체", "지수", "price"),
    ("^VIX", "VIX", "변동성", "price"),
    ("DGS2", "미 국채 2년 (FRED)", "금리", "yield"),  # 야후에 믿을 만한 2년물이 없어 FRED 공식 금리 사용 (하루 늦을 수 있음)
    ("^FVX", "미 국채 5년", "금리", "yield"),
    ("^TNX", "미 국채 10년", "금리", "yield"),
    ("^TYX", "미 국채 30년", "금리", "yield"),
    ("DX-Y.NYB", "달러인덱스", "달러·환율", "price"),
    ("KRW=X", "USD/KRW", "달러·환율", "price"),
    ("JPY=X", "USD/JPY", "달러·환율", "price"),
    ("CL=F", "WTI", "원자재", "price"),
    ("GC=F", "금", "원자재", "price"),
    ("HG=F", "구리", "원자재", "price"),
    ("XLK", "기술", "섹터", "price"),
    ("XLC", "커뮤니케이션", "섹터", "price"),
    ("XLY", "경기소비재", "섹터", "price"),
    ("XLP", "필수소비재", "섹터", "price"),
    ("XLV", "헬스케어", "섹터", "price"),
    ("XLF", "금융", "섹터", "price"),
    ("XLI", "산업재", "섹터", "price"),
    ("XLE", "에너지", "섹터", "price"),
    ("XLB", "소재", "섹터", "price"),
    ("XLU", "유틸리티", "섹터", "price"),
    ("XLRE", "부동산", "섹터", "price"),
    ("VUG", "성장주 (VUG)", "스타일", "price"),
    ("VTV", "가치주 (VTV)", "스타일", "price"),
    ("RSP", "S&P 동일가중 (RSP)", "스타일", "price"),
    ("SPY", "S&P 시총가중 (SPY)", "스타일", "price"),
    ("IEF", "미 국채 7-10년 (IEF)", "채권·신용", "price"),
    ("TLT", "미 국채 20년+ (TLT)", "채권·신용", "price"),
    ("HYG", "하이일드 (HYG)", "채권·신용", "price"),
    ("AAPL", "애플", "빅테크", "price"),
    ("MSFT", "마이크로소프트", "빅테크", "price"),
    ("NVDA", "엔비디아", "빅테크", "price"),
    ("GOOGL", "알파벳", "빅테크", "price"),
    ("AMZN", "아마존", "빅테크", "price"),
    ("META", "메타", "빅테크", "price"),
    ("TSLA", "테슬라", "빅테크", "price"),
    ("BTC-USD", "비트코인", "기타", "price"),
]

FRED_SERIES = {
    "DGS2": "미 국채 2년 (공식)",
    "DGS10": "미 국채 10년 (공식)",
    "DGS30": "미 국채 30년 (공식)",
    "T10Y2Y": "10년-2년 금리차",
    "BAMLH0A0HYM2": "하이일드 스프레드 (OAS)",
}

# 한국식 표기: 상승 = 빨강, 하락 = 파랑
UP, DOWN, FLAT = "#ec4647", "#257de0", "#9c9c9c"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


# --------------------------------------------------------------------------- 데이터 가져오기
def fetch_yahoo(tickers: list[str]) -> pd.DataFrame:
    import yfinance as yf

    df = yf.download(tickers, period="2y", interval="1d", auto_adjust=False,
                     progress=False, threads=True, group_by="column")
    close = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]]
    close = close.copy()
    # 실패한 티커는 한 번 더 개별 시도
    missing = [t for t in tickers if t not in close.columns or close[t].dropna().empty]
    for t in missing:
        try:
            one = yf.download(t, period="2y", interval="1d", auto_adjust=False, progress=False)
            s = one["Close"]
            if isinstance(s, pd.DataFrame):
                s = s.iloc[:, 0]
            if not s.dropna().empty:
                close[t] = s
        except Exception as e:  # noqa: BLE001
            print(f"[warn] {t} 재시도 실패: {e}", file=sys.stderr)
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    return close.sort_index()


FRED_IN_TABLE = ["DGS2"]  # 표에 직접 넣는 FRED 시리즈 (UNIVERSE에 같은 이름으로 등록)


def fetch_fred_history(api_key: str | None, sid: str) -> pd.Series:
    if not api_key:
        return pd.Series(dtype=float)
    import requests

    start = (dt.date.today() - dt.timedelta(days=760)).isoformat()
    r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                     params={"series_id": sid, "api_key": api_key, "file_type": "json",
                             "observation_start": start}, timeout=30)
    r.raise_for_status()
    obs = [(o["date"], float(o["value"])) for o in r.json()["observations"] if o["value"] not in (".", "")]
    return pd.Series({pd.Timestamp(d): v for d, v in obs}, dtype=float)


def fetch_fred(api_key: str | None) -> dict:
    if not api_key:
        return {"_note": "FRED_API_KEY 없음 - 건너뜀"}
    import requests

    out = {}
    for sid, name in FRED_SERIES.items():
        try:
            r = requests.get(
                "https://api.stlouisfed.org/fred/series/observations",
                params={"series_id": sid, "api_key": api_key, "file_type": "json",
                        "sort_order": "desc", "limit": 10},
                timeout=20,
            )
            r.raise_for_status()
            obs = [o for o in r.json()["observations"] if o["value"] not in (".", "")]
            if len(obs) >= 2:
                v0, v1 = float(obs[0]["value"]), float(obs[1]["value"])
                out[sid] = {"name": name, "date": obs[0]["date"], "value": v0,
                            "chg_bp": round((v0 - v1) * 100, 1)}
        except Exception as e:  # noqa: BLE001
            out[sid] = {"name": name, "error": str(e)[:200]}
    return out


def sample_prices() -> pd.DataFrame:
    """네트워크 없이 흐름을 테스트하기 위한 가짜 데이터 (무작위 보행)."""
    rng = np.random.default_rng(7)
    end = pd.Timestamp.today().normalize()
    idx = pd.bdate_range(end=end - pd.offsets.BDay(1), periods=505)
    base = {"^GSPC": 6800, "^IXIC": 23000, "^DJI": 48000, "^RUT": 2400, "^SOX": 7000,
            "^VIX": 16, "DGS2": 3.6, "^FVX": 3.8, "^TNX": 4.2, "^TYX": 4.8,
            "DX-Y.NYB": 100, "KRW=X": 1400, "JPY=X": 150, "CL=F": 70, "GC=F": 3500,
            "HG=F": 5.0, "BTC-USD": 95000}
    cols = {}
    for t, *_ in UNIVERSE:
        start = base.get(t, rng.uniform(50, 500))
        if t in ("DGS2", "^FVX", "^TNX", "^TYX"):
            steps = rng.normal(0, 0.04, len(idx))
            cols[t] = np.clip(start + np.cumsum(steps), 2.5, 6)
        elif t == "^VIX":
            cols[t] = np.clip(start + np.cumsum(rng.normal(0, 0.8, len(idx))) * 0.3, 11, 40)
        else:
            vol = 0.02 if t in ("^SOX", "NVDA", "TSLA", "BTC-USD") else 0.01
            cols[t] = start * np.exp(np.cumsum(rng.normal(0.0004, vol, len(idx))))
    return pd.DataFrame(cols, index=idx)


# --------------------------------------------------------------------------- 지표 계산
def _ret(s: pd.Series, n: int) -> float | None:
    if len(s) <= n:
        return None
    return (s.iloc[-1] / s.iloc[-1 - n] - 1) * 100


def _bp(s: pd.Series, n: int) -> float | None:
    if len(s) <= n:
        return None
    return (s.iloc[-1] - s.iloc[-1 - n]) * 100


def _r(x, nd=2):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def compute_metrics(close: pd.DataFrame, universe=None) -> list[dict]:
    rows = []
    for t, name, group, kind in (universe or UNIVERSE):
        s = close[t].dropna() if t in close.columns else pd.Series(dtype=float)
        row = {"ticker": t, "name": name, "group": group, "kind": kind}
        if s.empty:
            row["error"] = "데이터 없음"
            rows.append(row)
            continue
        last_date = s.index[-1]
        prev_year = s[s.index.year < last_date.year]
        last_52w = s[s.index > last_date - pd.Timedelta(days=365)]
        row.update({"date": last_date.strftime("%Y-%m-%d"), "last": _r(s.iloc[-1], 4)})
        if kind == "yield":
            row.update({
                "chg_1d_bp": _r(_bp(s, 1), 1), "chg_5d_bp": _r(_bp(s, 5), 1),
                "chg_20d_bp": _r(_bp(s, 20), 1),
                "chg_ytd_bp": _r((s.iloc[-1] - prev_year.iloc[-1]) * 100, 1) if not prev_year.empty else None,
                "high_52w": _r(last_52w.max(), 3), "low_52w": _r(last_52w.min(), 3),
            })
        else:
            row.update({
                "chg_1d": _r(_ret(s, 1)), "chg_5d": _r(_ret(s, 5)), "chg_20d": _r(_ret(s, 20)),
                "chg_ytd": _r((s.iloc[-1] / prev_year.iloc[-1] - 1) * 100) if not prev_year.empty else None,
                "high_52w": _r(last_52w.max(), 4),
                "from_52w_high": _r((s.iloc[-1] / last_52w.max() - 1) * 100),
            })
        rows.append(row)
    return rows


def expected_session(now_et: dt.datetime) -> dt.date:
    """지금 시각 기준으로 '가장 최근에 끝났어야 하는' 미국 정규장 날짜 (휴일은 고려하지 않음)."""
    d = now_et.date()
    if now_et.time() < dt.time(16, 15):
        d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def summarize(rows: list[dict]) -> dict:
    def pick(group, key="chg_1d"):
        g = [r for r in rows if r["group"] == group and r.get(key) is not None]
        return sorted(g, key=lambda r: r[key], reverse=True)

    sectors = pick("섹터")
    big = pick("빅테크")
    sty = {r["ticker"]: r for r in rows if r["group"] == "스타일"}

    def spread(a, b, key):
        if a in sty and b in sty and sty[a].get(key) is not None and sty[b].get(key) is not None:
            return round(sty[a][key] - sty[b][key], 2)
        return None

    return {
        "sector_leaders": [(r["name"], r["chg_1d"]) for r in sectors[:3]],
        "sector_laggards": [(r["name"], r["chg_1d"]) for r in sectors[-3:][::-1]],
        "bigtech_best": (big[0]["name"], big[0]["chg_1d"]) if big else None,
        "bigtech_worst": (big[-1]["name"], big[-1]["chg_1d"]) if big else None,
        "growth_minus_value_1d": spread("VUG", "VTV", "chg_1d"),
        "growth_minus_value_20d": spread("VUG", "VTV", "chg_20d"),
        "equal_minus_cap_1d": spread("RSP", "SPY", "chg_1d"),
        "equal_minus_cap_20d": spread("RSP", "SPY", "chg_20d"),
    }


# --------------------------------------------------------------------------- 차트
def _setup_mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    families = {f.name for f in font_manager.fontManager.ttflist}
    for cand in ("Noto Sans CJK KR", "Noto Sans KR", "NanumGothic", "Noto Sans CJK JP"):
        if cand in families:
            plt.rcParams["font.family"] = cand
            break
    plt.rcParams.update({
        "axes.unicode_minus": False, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
        "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
        "grid.linewidth": 0.8, "font.size": 10, "figure.dpi": 150,
    })
    return plt


def _footer(fig, sample: bool, asof: str, src: str = "자료: Yahoo Finance"):
    txt = f"{src} · 기준일 {asof}"
    if sample:
        txt = "※ 샘플 데이터 (실제 시세 아님) · " + txt
    fig.text(0.01, 0.01, txt, fontsize=7.5, color=INK2, ha="left", va="bottom")


def chart_indices(plt, close, asof, sample, tick=None, fname="indices_6m.png", title="주요 지수 6개월 추이 (6개월 전 = 100)"):
    tick = tick or [("^GSPC", "S&P 500"), ("^IXIC", "나스닥"), ("^RUT", "러셀 2000"), ("^SOX", "반도체(SOX)")]
    start = close.index[-1] - pd.DateOffset(months=6)
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ends = []
    for (t, name), col in zip(tick, SERIES):
        if t not in close:
            continue
        s = close[t].dropna()
        s = s[s.index >= start]
        if s.empty:
            continue
        s = s / s.iloc[0] * 100
        ax.plot(s.index, s.values, color=col, lw=2, label=name)
        ends.append((s.iloc[-1], name, col, s.index[-1]))
    # 겹치지 않게 끝점 라벨 배치
    ends.sort()
    placed = []
    span = ax.get_ylim()[1] - ax.get_ylim()[0]
    for v, name, col, x in ends:
        y = v
        for p in placed:
            if abs(y - p) < span * 0.07:
                y = p + span * 0.07
        placed.append(y)
        ax.annotate(f"{name} {v - 100:+.1f}%", xy=(x, v), xytext=(6, (y - v) / span * 250),
                    textcoords="offset points", fontsize=8.5, color=INK, va="center")
    ax.axhline(100, color=INK2, lw=0.8, ls=(0, (3, 3)))
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=4)
    ax.margins(x=0.0)
    ax.set_xlim(ax.get_xlim()[0], ax.get_xlim()[1] + (ax.get_xlim()[1] - ax.get_xlim()[0]) * 0.2)
    ax.xaxis.set_major_locator(plt.matplotlib.dates.MonthLocator())
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%m월"))
    ax.set_xticks([t for t in ax.get_xticks() if t <= plt.matplotlib.dates.date2num(close.index[-1])])
    _footer(fig, sample, asof)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(CHART_DIR / fname)
    plt.close(fig)


def chart_sectors(plt, rows, asof, sample, group="섹터", fname="sectors_1d.png", title="S&P 500 섹터 ETF 전일 등락률"):
    sec = [r for r in rows if r["group"] == group and r.get("chg_1d") is not None]
    if not sec:
        return
    sec.sort(key=lambda r: r["chg_1d"])
    fig, ax = plt.subplots(figsize=(8, 3.3))
    vals = [r["chg_1d"] for r in sec]
    cols = [UP if v > 0 else DOWN if v < 0 else FLAT for v in vals]
    ax.barh([r["name"] for r in sec], vals, color=cols, height=0.62)
    lim = (max(abs(v) for v in vals) or 1) * 1.35
    ax.set_xlim(-lim, lim)
    for i, v in enumerate(vals):
        ax.text(v + (lim * 0.02 if v >= 0 else -lim * 0.02), i, f"{v:+.2f}%", va="center",
                ha="left" if v >= 0 else "right", fontsize=8.5, color=INK)
    ax.axvline(0, color=INK2, lw=0.8)
    ax.grid(axis="y", visible=False)
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    _footer(fig, sample, asof)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(CHART_DIR / fname)
    plt.close(fig)


def chart_macro(plt, close, asof, sample):
    """금리·달러·유가를 각각 다른 칸에 (축 하나씩)."""
    panels = [("^TNX", "미 국채 10년 (%)"), ("DX-Y.NYB", "달러인덱스"), ("CL=F", "WTI ($)")]
    start = close.index[-1] - pd.DateOffset(months=3)
    fig, axes = plt.subplots(1, 3, figsize=(8, 2.8))
    for ax, (t, name) in zip(axes, panels):
        if t not in close:
            ax.set_visible(False)
            continue
        s = close[t].dropna()
        s = s[s.index >= start]
        ax.plot(s.index, s.values, color=SERIES[0], lw=2)
        ax.scatter([s.index[-1]], [s.iloc[-1]], color=SERIES[0], s=22, zorder=3,
                   edgecolor="white", linewidth=1.5)
        ax.set_title(f"{name}\n{s.iloc[-1]:,.2f}", loc="left", fontsize=9.5, color=INK)
        ax.tick_params(axis="x", labelsize=7, rotation=0)
        ax.xaxis.set_major_locator(plt.matplotlib.dates.MonthLocator())
        ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%m월"))
    _footer(fig, sample, asof)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(CHART_DIR / "macro_3m.png")
    plt.close(fig)


def chart_heatmap(plt, rows, asof, sample):
    from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

    sec = [r for r in rows if r["group"] == "섹터" and r.get("chg_1d") is not None]
    sec.sort(key=lambda r: r.get("chg_20d") or 0, reverse=True)
    keys = [("chg_1d", "1일"), ("chg_5d", "5일"), ("chg_20d", "20일"), ("chg_ytd", "연초 대비")]
    m = np.array([[r.get(k) if r.get(k) is not None else np.nan for k, _ in keys] for r in sec])
    fig, ax = plt.subplots(figsize=(8, 3.9))
    cmap = LinearSegmentedColormap.from_list("kr", ["#1757ac", "#84b9f3", "#efefef", "#f4a3a3", "#c42f30"])
    # 열마다 크기가 달라서 열별로 정규화
    for j in range(m.shape[1]):
        col = m[:, j]
        lim = np.nanmax(np.abs(col)) or 1
        norm = TwoSlopeNorm(vmin=-lim, vcenter=0, vmax=lim)
        for i, v in enumerate(col):
            color = cmap(norm(v)) if not np.isnan(v) else "#ffffff"
            ax.add_patch(plt.Rectangle((j + 0.04, i + 0.06), 0.92, 0.88, color=color))
            dark = not np.isnan(v) and abs(norm(v) - 0.5) > 0.38
            ax.text(j + 0.5, i + 0.5, "-" if np.isnan(v) else f"{v:+.1f}%", ha="center", va="center",
                    fontsize=8.5, color="white" if dark else INK)
    ax.set_xlim(0, m.shape[1])
    ax.set_ylim(len(sec), 0)
    ax.set_xticks(np.arange(m.shape[1]) + 0.5, [n for _, n in keys])
    ax.set_yticks(np.arange(len(sec)) + 0.5, [r["name"] for r in sec])
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    ax.grid(False)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title("섹터 기간별 수익률 (20일 수익률 순, 색은 열마다 따로 맞춤)", loc="left",
                 fontsize=11, color=INK, pad=22)
    _footer(fig, sample, asof)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(CHART_DIR / "sector_heatmap.png")
    plt.close(fig)


# --------------------------------------------------------------------------- main
def chart_rotation(plt, rows, asof, sample):
    """섹터 로테이션 사분면: x = 20일 수익률, y = 5일 수익률."""
    sec = [r for r in rows if r["group"] == "섹터" and r.get("chg_5d") is not None and r.get("chg_20d") is not None]
    if len(sec) < 4:
        return
    fig, ax = plt.subplots(figsize=(7.8, 5.3), dpi=120)
    xs = [r["chg_20d"] for r in sec]; ys = [r["chg_5d"] for r in sec]
    xl = max(max(abs(v) for v in xs), 1) * 1.35
    ytop = max(max(ys), 1) * 1.38
    ybot = min(min(ys) * 1.38, -ytop * 0.35)
    ax.set_xlim(-xl, xl); ax.set_ylim(ybot, ytop)
    quads = [((0, 0), xl, ytop, "#fdecec", "계속 강함", (xl * 0.97, ytop * 0.96), "right", "top"),
             ((-xl, 0), xl, ytop, "#fff7e0", "최근 반등", (-xl * 0.97, ytop * 0.96), "left", "top"),
             ((-xl, ybot), xl, -ybot, "#eaf1fb", "계속 약함", (-xl * 0.97, ybot * 0.92), "left", "bottom"),
             ((0, ybot), xl, -ybot, "#f1f2f4", "최근 주춤", (xl * 0.97, ybot * 0.92), "right", "bottom")]
    for (x0, y0), w, h, c, lab, (tx, ty), ha, va in quads:
        ax.add_patch(plt.Rectangle((x0, y0), w, h, color=c, zorder=0))
        ax.text(tx, ty, lab, ha=ha, va=va, fontsize=17, fontweight="bold", color="#8a919b", zorder=1)
    ax.axhline(0, color="#9aa1ab", lw=1); ax.axvline(0, color="#9aa1ab", lw=1)
    # 눈에 띄는 섹터: 5일·20일 기준 상위·하위
    by5 = sorted(sec, key=lambda r: r["chg_5d"]); by20 = sorted(sec, key=lambda r: r["chg_20d"])
    hot = {by5[-1]["name"], by5[-2]["name"], by20[-1]["name"], by20[-2]["name"], by20[0]["name"]}
    texts = []
    for r in sec:
        h = r["name"] in hot
        ax.scatter(r["chg_20d"], r["chg_5d"], s=110 if h else 70, color="#0e3d7e" if h else "#8a919b",
                   edgecolor="white", linewidth=2, zorder=3)
        texts.append(ax.text(r["chg_20d"], r["chg_5d"], r["name"], fontsize=15 if h else 13,
                             fontweight="bold" if h else "normal", color="#15181d" if h else "#5b6470", zorder=4))
    try:
        from adjustText import adjust_text
        adjust_text(texts, ax=ax, expand=(1.3, 1.6), arrowprops=dict(arrowstyle="-", color="#b0b6be", lw=0.8))
    except Exception as ex:  # noqa: BLE001
        print(f"[warn] adjustText: {ex}", file=sys.stderr)
    ax.set_xlabel("← 최근 20일 수익률 (%) →", fontsize=14, color="#5b6470")
    ax.set_ylabel("← 최근 5일 수익률 (%) →", fontsize=14, color="#5b6470")
    ax.tick_params(labelsize=12)
    ax.grid(False)
    for sp in ax.spines.values():
        sp.set_visible(False)
    if sample:
        ax.text(0.5, 0.5, "샘플 데이터", transform=ax.transAxes, ha="center", va="center", fontsize=40, color="#00000015")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "rotation.png")
    plt.close(fig)


def chart_sparks(plt, close):
    """매크로 신호등용 3개월 미니 그래프 (한 달 전보다 높으면 빨강, 낮으면 파랑)."""
    for t, fname in (("^TNX", "spark_tnx.png"), ("DX-Y.NYB", "spark_dxy.png"), ("CL=F", "spark_wti.png")):
        if t not in close:
            continue
        s = close[t].dropna()
        s = s[s.index >= s.index[-1] - pd.DateOffset(months=3)]
        if len(s) < 5:
            continue
        up = s.iloc[-1] >= s.iloc[-21] if len(s) > 21 else s.iloc[-1] >= s.iloc[0]
        col = UP if up else DOWN
        fig, ax = plt.subplots(figsize=(3.4, 1.25), dpi=120)
        ax.plot(s.index, s.values, color=col, lw=2.4)
        ax.fill_between(s.index, s.values, s.min(), color=col, alpha=0.08)
        ax.scatter([s.index[-1]], [s.iloc[-1]], color=col, s=40, zorder=3, edgecolor="white", linewidth=1.5)
        ax.axis("off")
        ax.margins(x=0.02, y=0.12)
        fig.tight_layout(pad=0.1)
        fig.savefig(CHART_DIR / fname, transparent=True)
        plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true", help="가짜 데이터로 실행 (테스트용)")
    args = ap.parse_args()

    for d in (DATA_DIR, CHART_DIR, ARCHIVE_DIR):
        d.mkdir(parents=True, exist_ok=True)

    now_utc = dt.datetime.now(dt.timezone.utc)
    tickers = [t for t, *_ in UNIVERSE if t not in FRED_IN_TABLE]
    close = sample_prices() if args.sample else fetch_yahoo(tickers)
    if not args.sample:
        for sid in FRED_IN_TABLE:
            try:
                s = fetch_fred_history(os.environ.get("FRED_API_KEY"), sid)
                if not s.empty:
                    close = close.join(s.rename(sid), how="outer")
            except Exception as ex:  # noqa: BLE001
                print(f"[warn] FRED {sid} 실패: {ex}", file=sys.stderr)
    fred = {"_note": "샘플 모드"} if args.sample else fetch_fred(os.environ.get("FRED_API_KEY"))

    rows = compute_metrics(close)
    for r in rows:
        r["market"] = "US"
    spx = next(r for r in rows if r["ticker"] == "^GSPC")
    asof = spx.get("date", "확인 불가")
    exp = expected_session(now_utc.astimezone(ET))
    stale = asof == "확인 불가" or asof < exp.isoformat()

    # ---------------- 국내
    kr_notes = []
    if args.sample:
        close_kr, flows = kr.sample_kr(close.index)
    else:
        kr_tickers = [t for t, *_ in kr.KR_UNIVERSE if t not in kr.ECOS_ITEMS]
        try:
            close_kr = fetch_yahoo(kr_tickers)
        except Exception as ex:  # noqa: BLE001
            close_kr = pd.DataFrame()
            kr_notes.append(f"야후 국내 시세 실패: {ex}")
        ecos, n = kr.fetch_ecos(os.environ.get("ECOS_API_KEY"))
        kr_notes += n
        if not ecos.empty:
            close_kr = close_kr.join(ecos, how="outer")
        kr.DEBUG_DIR = DATA_DIR / "_debug"
        flows, n = kr.fetch_flows()
        kr_notes += n
        if flows:
            flows = kr.merge_flow_history(flows, DATA_DIR / "flows_kr.csv")
    rows_kr = compute_metrics(close_kr, kr.KR_UNIVERSE)
    for r in rows_kr:
        r["market"] = "KR"
        if r["ticker"] in kr.KR_SECTOR_ETF:
            r["etf"] = kr.KR_SECTOR_ETF[r["ticker"]]
    kospi = next(r for r in rows_kr if r["ticker"] == "^KS11")
    kr_asof = kospi.get("date", "확인 불가")
    exp_kr = (now_utc.astimezone(KST).date() - dt.timedelta(days=1))
    while exp_kr.weekday() >= 5:
        exp_kr -= dt.timedelta(days=1)
    kr_secs = sorted([r for r in rows_kr if r["group"] == "국내 업종" and r.get("chg_1d") is not None],
                     key=lambda r: r["chg_1d"], reverse=True)
    kr_big = sorted([r for r in rows_kr if r["group"] == "국내 대형주" and r.get("chg_1d") is not None],
                    key=lambda r: r["chg_1d"], reverse=True)

    failed = [r["ticker"] for r in rows if "error" in r]
    latest = {
        "generated_at_kst": now_utc.astimezone(KST).strftime("%Y-%m-%d %H:%M"),
        "us_session_date": asof,
        "expected_session_date": exp.isoformat(),
        "us_data_stale_or_holiday": stale,
        "sample": args.sample,
        "failed_tickers": failed,
        "summary": summarize(rows),
        "rows": rows,
        "fred": fred,
        "kr": {
            "session_date": kr_asof,
            "expected_session_date": exp_kr.isoformat(),
            "stale_or_holiday": kr_asof == "확인 불가" or kr_asof < exp_kr.isoformat(),
            "failed_tickers": [r["ticker"] for r in rows_kr if "error" in r],
            "notes": kr_notes,
            "rows": rows_kr,
            "flows": kr.flows_summary(flows),
            "summary": {
                "sector_leaders": [(r["name"], r["chg_1d"]) for r in kr_secs[:3]],
                "sector_laggards": [(r["name"], r["chg_1d"]) for r in kr_secs[-3:][::-1]],
                "bigcap_best": [(r["name"], r["chg_1d"]) for r in kr_big[:2]],
                "bigcap_worst": [(r["name"], r["chg_1d"]) for r in kr_big[-2:][::-1]],
            },
        },
        "sources": {"prices": "Yahoo Finance (yfinance)", "official_rates": "FRED, St. Louis Fed",
                    "kr_rates": "한국은행 ECOS", "kr_flows": "KRX(pykrx) 또는 네이버 금융"},
    }
    (DATA_DIR / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1))
    if not args.sample:
        (ARCHIVE_DIR / f"{now_utc.astimezone(KST).date().isoformat()}.json").write_text(json.dumps(latest, ensure_ascii=False))
        append_history(rows + rows_kr, now_utc.astimezone(KST).date().isoformat())
    close.round(4).to_csv(DATA_DIR / "prices.csv", index_label="date")
    close_kr.round(4).to_csv(DATA_DIR / "prices_kr.csv", index_label="date")
    meta = [{"ticker": t, "name": n, "group": g, "kind": k, "market": "US"} for t, n, g, k in UNIVERSE]
    meta += [{"ticker": t, "name": n, "group": g, "kind": k, "market": "KR"} for t, n, g, k in kr.KR_UNIVERSE]
    (DATA_DIR / "universe.json").write_text(json.dumps(meta, ensure_ascii=False))

    plt = _setup_mpl()
    chart_indices(plt, close, asof, args.sample)
    chart_sectors(plt, rows, asof, args.sample)
    chart_macro(plt, close, asof, args.sample)
    chart_heatmap(plt, rows, asof, args.sample)
    chart_rotation(plt, rows, asof, args.sample)
    chart_sparks(plt, close)
    if not close_kr.empty:
        chart_indices(plt, close_kr, kr_asof, args.sample,
                      tick=[("^KS11", "코스피"), ("^KQ11", "코스닥"), ("005930.KS", "삼성전자"), ("000660.KS", "SK하이닉스")],
                      fname="kr_indices_6m.png", title="국내 지수·대표주 6개월 추이 (6개월 전 = 100)")
        chart_sectors(plt, rows_kr, kr_asof, args.sample, group="국내 업종", fname="kr_sectors_1d.png",
                      title="국내 업종 ETF 전일 등락률")
    kr.chart_flows(plt, flows, kr_asof, args.sample, _footer, SERIES, INK, CHART_DIR)

    print(f"완료: 미국 {asof} (예상 {exp}) 실패 {failed} / 국내 {kr_asof} 실패 {latest['kr']['failed_tickers']} "
          f"수급 {list(latest['kr']['flows'])} / 메모 {kr_notes}")


def append_history(rows: list[dict], run_date: str):
    """매일의 숫자를 한 줄씩 쌓는 CSV (같은 실행일은 덮어씀)."""
    path = DATA_DIR / "history.csv"
    cols = ["run_date_kst", "market", "group", "ticker", "name", "date", "last",
            "chg_1d", "chg_5d", "chg_20d", "chg_ytd", "from_52w_high",
            "chg_1d_bp", "chg_5d_bp", "chg_20d_bp", "chg_ytd_bp"]
    new = pd.DataFrame([{**{c: r.get(c) for c in cols}, "run_date_kst": run_date} for r in rows if "error" not in r])[cols]
    if path.exists():
        old = pd.read_csv(path)
        old = old[old["run_date_kst"] != run_date]
        new = pd.concat([old, new], ignore_index=True)
    new.to_csv(path, index=False)


if __name__ == "__main__":
    main()
