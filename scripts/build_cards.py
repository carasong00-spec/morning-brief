#!/usr/bin/env python3
"""모닝 브리프 카드뉴스 + PDF + 메일 본문 생성기.

  입력  docs/data/latest.json, docs/charts/*.png, commentary.json (형식: report/commentary_sample.json)
  출력  out/cards/card_01.png ...               카드 (1080×1350)
        out/email_cards.html                     Gmail htmlBody (카드 = cid:att0~, 모닝 코멘트는 텍스트)
        out/attachments.json                     첨부 순서 = 카드 순서 (평일 9장, 월요일 10장 = 주간 리뷰 포함)
  마지막 줄에 LAYOUT_OK 또는 LAYOUT_PROBLEMS(글이 넘친 카드·필드)를 출력한다.

사용법:  python scripts/build_cards.py --commentary commentary.json [--out out]
렌더링: HTML → (weasyprint) PDF 한 쪽 = 카드 한 장 → (pypdfium2) PNG
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data" / "latest.json"
CHARTS = ROOT / "docs" / "charts"
UP, DOWN, FLAT = "#d93a3b", "#1b64be", "#8a8a8a"
NAVY = "#0e3d7e"
W, H = 1080, 1350
e = html.escape

CSS = f"""
@page {{ size: {W}px {H}px; margin: 0; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: "Noto Sans CJK KR", "Noto Sans KR", sans-serif; color: #15181d; }}
.card {{ width: {W}px; height: {H}px; padding: 72px 72px 64px; position: relative; overflow: hidden; break-after: page; background: #fff; }}
.card.cover {{ background: {NAVY}; color: #fff; }}
.top {{ display: flex; justify-content: space-between; align-items: center; font-size: 24px; color: #6b7280; letter-spacing: .04em; }}
.cover .top {{ color: rgba(255,255,255,.7); }}
.tag {{ display: inline-block; font-size: 26px; font-weight: 700; color: {NAVY}; background: #e8eef8; padding: 8px 18px; border-radius: 999px; }}
.cover .tag {{ background: rgba(255,255,255,.14); color: #fff; }}
h1 {{ font-size: 62px; line-height: 1.25; font-weight: 800; letter-spacing: -0.02em; margin: 30px 0 0; }}
h2 {{ font-size: 50px; line-height: 1.25; font-weight: 800; letter-spacing: -0.02em; margin: 22px 0 18px; }}
.kp {{ margin-top: 40px; }}
.kp li {{ list-style: none; font-size: 30px; line-height: 1.5; padding: 18px 0; border-top: 1px solid rgba(255,255,255,.18); }}
.foot {{ position: absolute; left: 72px; right: 72px; bottom: 44px; display: flex; justify-content: space-between; font-size: 21px; color: #9aa1ab; }}
.cover .foot {{ color: rgba(255,255,255,.55); }}
.page {{ font-weight: 700; }}
.take {{ background: {NAVY}; color: #fff; border-radius: 22px; padding: 24px 30px; font-size: 30px; line-height: 1.45; font-weight: 700; margin-bottom: 22px; }}
.take small {{ display: block; font-size: 23px; font-weight: 400; opacity: .82; margin-top: 8px; line-height: 1.45; }}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
.tile {{ background: #f5f7fa; border-radius: 18px; padding: 14px 22px; }}
.tile .n {{ font-size: 22px; color: #5b6470; }}
.tile .v {{ font-size: 38px; font-weight: 800; letter-spacing: -0.02em; margin-top: 2px; font-variant-numeric: tabular-nums; }}
.tile .d {{ font-size: 23px; font-weight: 700; font-variant-numeric: tabular-nums; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 16px; }}
.kv {{ background: #f5f7fa; border-radius: 18px; padding: 18px 22px; }}
.kv .n {{ font-size: 22px; color: #5b6470; }} .kv .v {{ font-size: 36px; font-weight: 800; margin-top: 2px; }}
.kv .s {{ font-size: 20px; color: #5b6470; margin-top: 4px; line-height: 1.4; }}
.pill {{ display: inline-block; font-size: 19px; font-weight: 700; padding: 3px 11px; border-radius: 999px; margin-left: 8px; vertical-align: 4px; }}
.pill.bad {{ background: #fdeceb; color: #b42318; }} .pill.good {{ background: #e7f6ee; color: #067647; }} .pill.mid {{ background: #fef3c7; color: #b45309; }}
.up {{ color: {UP}; }} .down {{ color: {DOWN}; }} .flat {{ color: {FLAT}; }}
img.chart {{ width: 100%; display: block; border-radius: 14px; object-fit: contain; }}
.bul li {{ list-style: none; font-size: 28px; line-height: 1.5; padding: 14px 0 14px 30px; position: relative; border-bottom: 1px solid #e6e9ee; }}
.bul li::before {{ content: ""; position: absolute; left: 0; top: 30px; width: 12px; height: 12px; border-radius: 3px; background: {NAVY}; }}
table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ font-size: 25px; padding: 11px 6px; text-align: right; border-bottom: 1px solid #e6e9ee; }}
th {{ font-size: 22px; color: #6b7280; font-weight: 500; }}
th:first-child, td:first-child {{ text-align: left; }}
.cal td {{ font-size: 24px; }} .cal td.ev {{ text-align: left; }}
.line {{ font-size: 24px; background: #f5f7fa; border-radius: 16px; padding: 16px 22px; margin-top: 14px; line-height: 1.5; }}
.line b {{ color: {NAVY}; }}
.howto {{ font-size: 21px; color: #6b7280; margin-top: 12px; line-height: 1.45; }}
.scn {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 14px; }}
.scn div {{ border-radius: 18px; padding: 20px 22px; font-size: 24px; line-height: 1.5; }}
.scn .hot {{ background: #fdeceb; }} .scn .cold {{ background: #eaf2fd; }}
.scn b {{ display: block; font-size: 26px; margin-bottom: 6px; }}
.mrow {{ display: grid; grid-template-columns: 1fr 300px; gap: 10px; align-items: center; background: #f5f7fa; border-radius: 22px; padding: 22px 26px; margin-top: 18px; }}
.mrow .n {{ font-size: 24px; color: #5b6470; }} .mrow .v {{ font-size: 46px; font-weight: 800; letter-spacing: -.02em; }}
.mrow .d {{ font-size: 24px; font-weight: 700; }} .mrow .sig {{ font-size: 25px; margin-top: 10px; line-height: 1.45; }}
.mrow .sig b {{ color: {NAVY}; }} .mrow img {{ width: 300px; }}
.warn {{ font-size: 22px; background: rgba(251,179,21,.18); color: #fff3cf; border-left: 6px solid #fbb315; padding: 10px 16px; margin-top: 16px; line-height: 1.4; }}
"""


# ----------------------------------------------------------------------------- 공통
def cls(v):
    return "flat" if v is None or v == 0 else ("up" if v > 0 else "down")


def pct(v, unit="%", d=2):
    if v is None:
        return "–"
    arrow = "▲" if v > 0 else "▼" if v < 0 else ""
    return f"{arrow}{abs(v):,.{d}f}{unit}" if arrow else f"{v:,.{d}f}{unit}"


def num(v, d=2):
    return "–" if v is None else f"{v:,.{d}f}"


def pill(text, kind):
    return f'<span class="pill {kind}">{e(text)}</span>'


def tile(r):
    if r is None or r.get("error"):
        nm = (r or {}).get("name", "?")
        return f'<div class="tile"><div class="n">{e(nm)}</div><div class="v">–</div><div class="d flat">확인 불가</div></div>'
    if r["kind"] == "yield":
        v, d, dt = f'{num(r["last"], 3)}%', r.get("chg_1d_bp"), pct(r.get("chg_1d_bp"), "bp", 1)
    else:
        dec = 0 if r.get("market") == "KR" and r["group"] in ("국내 대형주", "국내 업종") else 2
        v, d, dt = num(r["last"], dec), r.get("chg_1d"), pct(r.get("chg_1d"))
    return f'<div class="tile"><div class="n">{e(r["name"])}</div><div class="v">{v}</div><div class="d {cls(d)}">{dt}</div></div>'


def take(C, key):
    t = C.get("take", {}).get(key) or {}
    if not t.get("main"):
        return ""
    sub = f"<small>{e(t['sub'])}</small>" if t.get("sub") else ""
    return f'<div class="take">{e(t["main"])}{sub}</div>'


def img(name, h=None):
    p = CHARTS / name
    if not p.exists():
        return '<p class="howto">차트 없음</p>'
    st = f' style="height:{h}px"' if h else ""
    return f'<img class="chart" src="file://{p.resolve()}"{st}>'


def bullets(items):
    return "<ul class='bul'>" + "".join(f"<li>{e(x)}</li>" for x in items) + "</ul>"


# ----------------------------------------------------------------------------- 신호등 규칙
def sig_vix(v):
    if v is None:
        return "", ""
    if v >= 25:
        return pill("위험 구간", "bad"), "25 넘으면 공포 심리 확대"
    if v >= 20:
        return pill("경계 구간", "mid"), "20 넘으면 불안 심리 확대"
    return pill("안정", "good"), "20 아래는 비교적 안정"


def sig_up_bad(chg, bad_txt, good_txt):
    if chg is None:
        return ""
    return pill(bad_txt, "bad") if chg > 0 else pill(good_txt, "good")


# ----------------------------------------------------------------------------- 카드
def lookup(L):
    by = {r["ticker"]: r for r in L["rows"]}
    for r in L.get("kr", {}).get("rows", []):
        by.setdefault(r["ticker"], r)
    return by


def build_cards(L, C):
    by = lookup(L)
    K = L.get("kr", {})
    F = K.get("flows", {})
    g = lambda t: by.get(t, {})  # noqa: E731
    cards = []

    # 1 표지
    notes = list(C.get("data_notes", []))
    if L.get("sample"):
        notes.insert(0, "샘플 데이터 시안 · 실제 시세 아님")
    warn = "".join(f'<div class="warn">⚠ {e(n)}</div>' for n in notes[:2])
    cards.append(("MORNING BRIEF", f"""<span class="tag">오늘의 핵심</span>
<h1>{e(C['headline'])}</h1>
<ul class="kp">{''.join(f'<li>{e(x)}</li>' for x in C.get('key_points', [])[:4])}</ul>{warn}""", True))

    # 2 미국 한눈에
    vix, tnx = g("^VIX"), g("^TNX")
    vp, vs = sig_vix(vix.get("last"))
    cards.append(("US MARKET", f"""<span class="tag">🇺🇸 미국 시장</span>
<h2>간밤 미국 증시 한눈에</h2>
{take(C, 'us')}
<div class="grid">{''.join(tile(by.get(t)) for t in ['^GSPC', '^IXIC', '^DJI', '^SOX'])}</div>
<div class="two">
  <div class="kv"><div class="n">VIX (공포지수) {vp}</div><div class="v">{num(vix.get('last'))}</div><div class="s">하루 {pct(vix.get('chg_1d'))} · {vs}</div></div>
  <div class="kv"><div class="n">미 국채 10년 {sig_up_bad(tnx.get('chg_20d_bp'), '주식에 부담', '주식에 우호')}</div><div class="v">{num(tnx.get('last'))}%</div><div class="s">5일 {pct(tnx.get('chg_5d_bp'), 'bp', 0)} · 한 달 {pct(tnx.get('chg_20d_bp'), 'bp', 0)}</div></div>
</div>
<p class="howto">미국장 {e(L['us_session_date'])} 종가 · 상승 빨강, 하락 파랑</p>""", False))

    # 3 미국 왜 움직였나
    cards.append(("US MARKET", f"""<span class="tag">🇺🇸 미국 시장</span>
<h2>왜 움직였나</h2>
{take(C, 'us_why')}
{bullets(C.get('why_moved', [])[:3])}
<div style="height:14px"></div>
{img('sectors_1d.png', 430)}""", False))

    # 4 섹터 로테이션
    cards.append(("US MARKET", f"""<span class="tag">🇺🇸 섹터 로테이션</span>
<h2>돈은 어느 섹터로 움직였나</h2>
{take(C, 'rotation')}
{img('rotation.png')}
<p class="howto">읽는 법: 오른쪽 = 한 달(20일)간 강했던 섹터 · 위쪽 = 최근 1주일(5일) 강했던 섹터</p>""", False))

    # 5 매크로 신호등 (규칙 기반 자동 문구)
    dxy, wti = g("DX-Y.NYB"), g("CL=F")
    t20, d20, w20 = tnx.get("chg_20d_bp"), dxy.get("chg_20d"), wti.get("chg_20d")
    near_hi = ""
    if tnx.get("high_52w") and tnx.get("last") and tnx["last"] >= tnx["high_52w"] - 0.25:
        near_hi = f" · 52주 고점 {num(tnx['high_52w'])}% 근접"
    dxy_hi = " · 52주 최고" if dxy.get("from_52w_high") == 0 else ""
    rows = [
        ("미 국채 10년 금리", sig_up_bad(t20, "주식에 부담", "주식에 우호"), f"{num(tnx.get('last'))}%",
         f"한 달 {pct(t20, 'bp', 0)}{near_hi}", cls(t20),
         "<b>금리 ↑</b> → 미래 이익의 현재가치 ↓ → 성장주·반도체 밸류에이션 부담" if (t20 or 0) > 0
         else "<b>금리 ↓</b> → 할인율 부담 완화 → 성장주·반도체에 우호적", "spark_tnx.png"),
        ("달러인덱스", sig_up_bad(d20, "한국에 부담", "한국에 우호"), num(dxy.get("last"), 1),
         f"한 달 {pct(d20)}{dxy_hi}", cls(d20),
         "<b>달러 ↑</b> → 신흥국 통화 약세 → 외국인의 한국 주식 매도 압력" if (d20 or 0) > 0
         else "<b>달러 ↓</b> → 원화 강세 기대 → 외국인 수급에 우호적", "spark_dxy.png"),
        ("WTI 유가", pill("물가에 우호", "good") if (w20 or 0) < 0 else pill("물가에 부담", "bad"),
         f"${num(wti.get('last'), 1)}", f"한 달 {pct(w20)}", cls(w20),
         "<b>유가 ↓</b> → 인플레 부담 완화 · 항공·화학 원가 ↓, 정유주에는 부정적" if (w20 or 0) < 0
         else "<b>유가 ↑</b> → 인플레 부담 · 정유·에너지 우호, 항공·화학 원가 부담", "spark_wti.png"),
    ]
    mrows = "".join(
        f'<div class="mrow"><div><div class="n">{n}{p}</div><div class="v">{v}</div><div class="d {c}">{d}</div>'
        f'<div class="sig">{sig}</div></div>{img(sp)}</div>' for n, p, v, d, c, sig, sp in rows)
    cards.append(("US MARKET", f"""<span class="tag">🇺🇸 매크로 신호등</span>
<h2>금리·달러·유가가 말해주는 것</h2>
{mrows}
<p class="howto">그래프는 최근 3개월 흐름 · 빨강 = 한 달 전보다 상승, 파랑 = 하락</p>""", False))

    # 6 빅테크·스타일
    big = [r for r in (by.get(t) for t in ["NVDA", "MSFT", "META", "AAPL", "AMZN", "GOOGL", "TSLA"]) if r and not r.get("error")]
    brows = "".join(
        f'<tr><td>{e(r["name"])}</td><td class="{cls(r.get("chg_1d"))}">{pct(r.get("chg_1d"))}</td>'
        f'<td class="{cls(r.get("chg_20d"))}">{pct(r.get("chg_20d"))}</td><td class="{cls(r.get("from_52w_high"))}">{pct(r.get("from_52w_high"))}</td></tr>'
        for r in big)
    s = L.get("summary", {})
    eq = s.get("equal_minus_cap_20d")
    hy = L.get("fred", {}).get("BAMLH0A0HYM2", {})
    hyp = (pill("불안 확대", "bad") if (hy.get("chg_bp") or 0) > 0 else pill("안정", "good")) if hy.get("value") is not None else ""
    cards.append(("US MARKET", f"""<span class="tag">🇺🇸 빅테크·스타일</span>
<h2>빅테크와 시장의 폭</h2>
{take(C, 'bigtech')}
<table><tr><th>종목</th><th>1일</th><th>20일</th><th>고점 대비</th></tr>{brows}</table>
<div class="two">
  <div class="kv"><div class="n">동일가중 − 시총가중 (20일) {pill('상승 확산', 'good') if (eq or 0) > 0 else pill('대형주 쏠림', 'mid')}</div><div class="v {cls(eq)}">{pct(eq, '%p')}</div><div class="s">플러스 = 상승이 대형주 밖으로 퍼짐</div></div>
  <div class="kv"><div class="n">하이일드 스프레드 {hyp}</div><div class="v">{num(hy.get('value'))}%p</div><div class="s">FRED {e(hy.get('date', ''))} · 높을수록 신용 불안</div></div>
</div>""", False))

    # 7 국내 한눈에
    frows = ""
    for nm, mkt, key in (("코스피 전일", "KOSPI", "latest"), ("코스피 5일", "KOSPI", "sum_5d"), ("코스닥 전일", "KOSDAQ", "latest")):
        v = F.get(mkt, {}).get(key)
        if v:
            frows += f"<tr><td>{nm}</td>" + "".join(f'<td class="{cls(v.get(k))}">{v.get(k):+,}</td>' for k in ("개인", "외국인", "기관")) + "</tr>"
    ftbl = (f'<table style="margin-top:10px"><tr><th>순매수 (억원)</th><th>개인</th><th>외국인</th><th>기관</th></tr>{frows}</table>'
            f'<p class="howto">수급: 다음 금융 집계 · 거래소 발표와 조금 다를 수 있음</p>') if frows else '<p class="howto">수급 데이터를 가져오지 못했어요.</p>'
    krw, ktb = g("KRW=X"), g("KTB3Y")
    cards.append(("KOREA MARKET", f"""<span class="tag">🇰🇷 국내 시장</span>
<h2>전일 국내 증시 한눈에</h2>
{take(C, 'kr')}
<div class="grid">{''.join(tile(by.get(t)) for t in ['^KS11', '^KQ11', '005930.KS', '000660.KS'])}</div>
<div class="line">💱 원/달러 <b>{num(krw.get('last'))}원</b> ({pct(krw.get('chg_1d'))}) · 국고채 3년 <b>{num(ktb.get('last'), 3)}%</b> ({pct(ktb.get('chg_1d_bp'), 'bp', 1)})</div>
{ftbl}""", False))

    # 8 국내 왜 움직였나
    secs = sorted([r for r in K.get("rows", []) if r["group"] == "국내 업종" and r.get("chg_1d") is not None], key=lambda r: r["chg_1d"])
    sec_line = ""
    if secs:
        lo = " · ".join(f'{r["name"]} {r["chg_1d"]:+.1f}%' for r in secs[:3])
        hi = " · ".join(f'{r["name"]} {r["chg_1d"]:+.1f}%' for r in secs[::-1][:2])
        sec_line = f'<div class="line">📉 약한 업종 <b>{e(lo)}</b><br>📈 강한 업종 <b>{e(hi)}</b></div>'
    cards.append(("KOREA MARKET", f"""<span class="tag">🇰🇷 국내 시장</span>
<h2>전일 국내 시장, 왜 움직였나</h2>
{take(C, 'kr_why')}
{bullets(C.get('kr_why', [])[:3])}
{sec_line}
<div style="height:10px"></div>
{img('kr_flows_20d.png', 380)}""", False))

    # 9 오늘 체크
    cal = "".join(
        f'<tr><td>{e(x.get("time", ""))}</td><td class="ev">[{e(x.get("country", ""))}] {e(x["event"])}</td>'
        f'<td>{e(x.get("consensus", "–"))}</td><td>{e(x.get("previous", "–"))}</td></tr>' for x in C.get("calendar", [])[:4])
    sc = C.get("scenario") or {}
    scn = (f'<div class="scn"><div class="hot"><b>{e(sc.get("a_title", ""))}</b>{e(sc.get("a", ""))}</div>'
           f'<div class="cold"><b>{e(sc.get("b_title", ""))}</b>{e(sc.get("b", ""))}</div></div>') if sc.get("a") else ""
    cards.append(("SCHEDULE", f"""<span class="tag">👀 오늘 체크</span>
<h2>오늘 이것만 보면 된다</h2>
{take(C, 'today')}
<table class="cal"><tr><th>시각</th><th style="text-align:left">이벤트</th><th>예상</th><th>이전</th></tr>{cal}</table>
{scn}""", False))
    return cards


def build_weekly(L, C):
    by = lookup(L)
    K = L.get("kr", {})
    wk = [("^GSPC", "S&P 500"), ("^IXIC", "나스닥"), ("^SOX", "반도체(SOX)"), ("^KS11", "코스피"), ("^KQ11", "코스닥")]
    wrows = "".join(f'<tr><td>{n}</td><td class="{cls(by[t].get("chg_5d"))}">{pct(by[t].get("chg_5d"))}</td>'
                    f'<td class="{cls(by[t].get("chg_20d"))}">{pct(by[t].get("chg_20d"))}</td></tr>' for t, n in wk if t in by)
    secs = sorted([r for r in L["rows"] if r["group"] == "섹터" and r.get("chg_5d") is not None], key=lambda r: r["chg_5d"])
    f5 = K.get("flows", {}).get("KOSPI", {}).get("sum_5d") or {}
    best = f'{secs[-1]["name"]} {pct(secs[-1]["chg_5d"])}' if secs else "–"
    return ("WEEKLY", f"""<span class="tag">📅 주간 리뷰</span>
<h2>지난주 시장 성적표</h2>
{take(C, 'weekly')}
<table><tr><th>지수</th><th>주간 (5일)</th><th>한 달 (20일)</th></tr>{wrows}</table>
<div class="two">
  <div class="kv"><div class="n">美 섹터 주간 1위</div><div class="v up">{e(best)}</div></div>
  <div class="kv"><div class="n">코스피 외국인 주간</div><div class="v {cls(f5.get('외국인'))}">{f5.get('외국인', 0):+,}억</div></div>
</div>""", False)


def render(cards, date, out_pdf, label="count"):
    n = len(cards)
    body = ""
    for i, (tag, b, cover) in enumerate(cards, 1):
        pg = f"{i} / {n}" if label == "count" else label
        body += (f'<section class="card{" cover" if cover else ""}"><div class="top"><span>{e(tag)}</span><span>{e(date)}</span></div>'
                 f'<div style="margin-top:30px">{b}</div><div class="foot"><span>모닝 브리프 · 미국·국내 시장</span><span class="page">{pg}</span></div></section>')
    doc = f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>'
    from weasyprint import HTML
    HTML(string=doc, base_url=str(ROOT)).write_pdf(out_pdf)


def to_png(pdf_path: Path, out_dir: Path, prefix="card") -> list[Path]:
    import pypdfium2 as pdfium

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{prefix}_*.png"):
        old.unlink()
    doc = pdfium.PdfDocument(str(pdf_path))
    paths = []
    for i in range(len(doc)):
        page = doc[i]
        im = page.render(scale=W / page.get_width()).to_pil().convert("RGB")
        p = out_dir / f"{prefix}_{i + 1:02d}.png"
        im.save(p, optimize=True)
        paths.append(p)
    return paths


# ----------------------------------------------------------------------------- 메일
def email_html(C, n, L):
    imgs = "".join(
        f'<img src="cid:att{i}" width="540" alt="카드 {i + 1}" style="width:100%;max-width:540px;display:block;margin:0 auto 14px;border-radius:12px">'
        for i in range(n))
    kw = "".join(f'<li style="margin:0 0 8px"><b style="color:{NAVY}">{e(k["term"])}</b> — {e(k["desc"])}</li>' for k in C.get("keywords", [])[:3])
    mc = e(C.get("morning_comment", "")).replace("\n", "<br>")
    src = "".join(f'<li><a href="{e(s["url"])}" style="color:{NAVY}">{e(s["title"])}</a></li>' for s in C.get("sources", []))
    dash = C.get("dashboard_url")
    weekly = " · 마지막 장은 주간 리뷰" if C.get("weekday") == "월" else ""
    return f"""<!DOCTYPE html><html><body style="margin:0;background:#eef1f5">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef1f5"><tr><td align="center" style="padding:18px 10px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;font-family:'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR',sans-serif;color:#15181d">
<tr><td style="padding:0 10px 14px;font-size:14px;color:#5b6470">{e(C['date_kst'])}({e(C['weekday'])}) 모닝 브리프 · 카드 {n}장{weekly}<br>미국장 {e(L['us_session_date'])} · 국내장 {e(L.get('kr', {}).get('session_date', '–'))}</td></tr>
<tr><td style="padding:0 10px">{imgs}</td></tr>
<tr><td style="padding:8px 10px 0">
<div style="background:#fef9e7;border:2px solid #f3e2a9;border-radius:14px;padding:18px 20px">
<div style="font-size:15px;font-weight:700;margin-bottom:8px">✍️ 오늘의 모닝 코멘트 예시</div>
<div style="font-size:14px;line-height:1.7">{mc}</div></div>
<div style="background:#ffffff;border-radius:14px;padding:16px 20px;margin-top:12px">
<div style="font-size:15px;font-weight:700;margin-bottom:8px">📚 오늘의 키워드</div>
<ul style="margin:0;padding-left:18px;font-size:13.5px;line-height:1.6">{kw}</ul></div>
</td></tr>
<tr><td style="padding:14px 14px;font-size:12.5px;color:#5b6470;line-height:1.6">
{f'📊 <a href="{e(dash)}" style="color:{NAVY}">누적 대시보드 열기</a><br>' if dash else ''}
<b>출처</b><ul style="margin:4px 0 0;padding-left:18px">{src}</ul>
<p style="margin:10px 0 0">숫자: Yahoo Finance, FRED, 한국은행 ECOS, 다음 금융 · 해설은 Claude가 자동 작성 · 학습용 자료이며 투자 권유가 아닙니다.</p>
</td></tr></table></td></tr></table></body></html>"""


LIMITS = {"headline": 48, "key_points": 46, "take.main": 48, "take.sub": 52, "why_moved": 36, "kr_why": 36}


def check_lengths(C):
    """카드에 들어갈 글이 너무 긴지 미리 경고."""
    warn = []
    if len(C.get("headline", "")) > LIMITS["headline"]:
        warn.append(f"headline {len(C['headline'])}자")
    for k in ("key_points", "why_moved", "kr_why"):
        for i, x in enumerate(C.get(k, [])):
            if len(x) > LIMITS[k]:
                warn.append(f"{k}[{i}] {len(x)}자")
    for k, t in (C.get("take") or {}).items():
        for part in ("main", "sub"):
            if len(t.get(part, "") or "") > LIMITS[f"take.{part}"]:
                warn.append(f"take.{k}.{part} {len(t[part])}자")
    return warn


def check_overflow(cards, date):
    """렌더링 결과에서 본문이 꼬리말(하단 1262px) 아래로 내려간 카드를 찾는다."""
    from weasyprint import HTML

    body = "".join(f'<section class="card{" cover" if c else ""}"><div class="top"><span>{e(t)}</span><span>{e(date)}</span></div>'
                   f'<div class="content" style="margin-top:30px">{b}</div></section>' for t, b, c in cards)
    doc = HTML(string=f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>',
               base_url=str(ROOT)).render()
    bad = []
    for n, page in enumerate(doc.pages, 1):
        bottom = 0
        stack = [page._page_box]
        while stack:
            b = stack.pop()
            el = getattr(b, "element", None)
            if el is not None and "content" in (el.get("class") or "").split():
                bottom = max(bottom, b.position_y + b.margin_height())
            stack.extend(getattr(b, "children", []) or [])
        if bottom > 1262:
            bad.append(f"카드 {n}: 본문 끝 {bottom:.0f}px (한도 1262px)")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commentary", required=True)
    ap.add_argument("--out", default=str(ROOT / "out"))
    args = ap.parse_args()
    L = json.loads(DATA.read_text())
    C = json.loads(Path(args.commentary).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    date = f"{C['date_kst']}({C['weekday']})"

    cards = build_cards(L, C)
    monday = C.get("weekday") == "월"
    if monday:
        cards.append(build_weekly(L, C))  # 월요일: 주간 리뷰를 10번째 카드로
    render(cards, date, out / "cards.pdf")
    paths = to_png(out / "cards.pdf", out / "cards")

    (out / "email_cards.html").write_text(email_html(C, len(paths), L))
    att = [{"path": str(p.resolve()), "filename": f"MorningBrief_{C['date_kst']}_{i + 1:02d}.png", "mimeType": "image/png", "inline": True}
           for i, p in enumerate(paths)]
    (out / "attachments.json").write_text(json.dumps(att, ensure_ascii=False, indent=1))

    problems = check_overflow(cards, date)  # 실제로 꼬리말을 침범한 카드만 문제로 봄 (글자 수는 참고용)
    print(f"완료: 카드 {len(paths)}장{' (주간 리뷰 포함)' if monday else ''}, 첨부 {len(att)}개")
    if problems:
        print("LAYOUT_PROBLEMS: " + " | ".join(problems))
        print("→ 해당 필드를 줄이고 다시 실행하세요. (해당 카드 PNG만 열어 확인)")
    else:
        print("LAYOUT_OK")


if __name__ == "__main__":
    main()
