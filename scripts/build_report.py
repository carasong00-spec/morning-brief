#!/usr/bin/env python3
"""모닝 브리프 리포트 생성기: HTML 메일 본문 + PDF (미국·국내).

예약 작업(Claude)이 매일 아침 실행한다.
  입력  docs/data/latest.json   (GitHub Actions가 수집한 숫자, 미국 rows + 국내 kr)
        docs/charts/*.png       (차트)
        commentary.json         (Claude가 그날 쓴 해설·리포트 요약·일정)
  출력  out/email.html          (Gmail htmlBody, 차트는 cid:att1~attN)
        out/MorningBrief_YYYY-MM-DD.pdf
        out/attachments.json    (메일 첨부 순서: 0=PDF, 1~N=본문 차트. 이 순서 그대로 보내야 함)

사용법:  python scripts/build_report.py --commentary commentary.json [--out out]
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data" / "latest.json"
CHARTS = ROOT / "docs" / "charts"

UP, DOWN, INK, INK2, LINE, BG, ACCENT = "#dc3c3d", "#1b64be", "#191919", "#666666", "#e6e6e6", "#f7f7f5", "#0e3d7e"
# 메일 본문 차트 (있는 파일만 순서대로 cid:att1, att2 ...)
EMAIL_CHARTS = ["indices_6m.png", "sectors_1d.png", "macro_3m.png", "kr_indices_6m.png", "kr_flows_20d.png"]

SNAPSHOT = [
    ("지수", ["^GSPC", "^IXIC", "^DJI", "^RUT", "^SOX"]),
    ("변동성·금리", ["^VIX", "DGS2", "^TNX", "^TYX"]),
    ("달러·원자재", ["DX-Y.NYB", "KRW=X", "CL=F", "GC=F", "HG=F"]),
]
KR_SNAPSHOT = [
    ("지수", ["^KS11", "^KQ11"]),
    ("금리·환율", ["KTB3Y", "KTB10Y", "KRW=X"]),
    ("대형주", ["005930.KS", "000660.KS", "373220.KS", "207940.KS", "005380.KS",
             "012450.KS", "329180.KS", "105560.KS", "035420.KS", "068270.KS"]),
]

e = html.escape


def fmt(v, d=2):
    return "–" if v is None else f"{v:,.{d}f}"


def chg(v, unit="%", d=2):
    if v is None:
        return "–"
    color = UP if v > 0 else DOWN if v < 0 else INK2
    arrow = "▲" if v > 0 else "▼" if v < 0 else ""
    txt = f"{arrow}{abs(v):,.{d}f}{unit}" if arrow else f"{v:,.{d}f}{unit}"
    return f'<span style="color:{color}">{txt}</span>'


def won(v):
    """억원 정수 → 색 있는 문자열."""
    if v is None:
        return "–"
    color = UP if v > 0 else DOWN if v < 0 else INK2
    return f'<span style="color:{color}">{v:+,}</span>'


def row_cells(r):
    """한 자산의 (이름, 수준, 1일, 5일, 연초대비) 셀."""
    if r is None or r.get("error"):
        name = r["name"] if r else "?"
        return [e(name), "확인 불가", "–", "–", "–"]
    if r["kind"] == "yield":
        return [e(r["name"]), f'{fmt(r["last"], 3)}%', chg(r.get("chg_1d_bp"), "bp", 1),
                chg(r.get("chg_5d_bp"), "bp", 1), chg(r.get("chg_ytd_bp"), "bp", 1)]
    d = 0 if r.get("market") == "KR" and r["group"] in ("국내 대형주", "국내 업종") else 2
    return [e(r["name"]), fmt(r["last"], d), chg(r.get("chg_1d")), chg(r.get("chg_5d")), chg(r.get("chg_ytd"))]


def bullets(items):
    return "".join(f"<li>{e(x)}</li>" for x in items)


def lookup(L):
    by = {r["ticker"]: r for r in L["rows"]}
    for r in L.get("kr", {}).get("rows", []):
        by.setdefault(r["ticker"], r)
    return by


def notes_for(L, C):
    notes = []
    if L.get("sample"):
        notes.append("샘플 데이터로 만든 시안입니다. 숫자는 실제 시세가 아닙니다.")
    if L.get("us_data_stale_or_holiday"):
        notes.append(f"미국: 예상 기준일({L['expected_session_date']}) 데이터 없음 (휴장 또는 수집 지연 가능)")
    k = L.get("kr", {})
    if k.get("stale_or_holiday"):
        notes.append(f"국내: 예상 기준일({k.get('expected_session_date')}) 데이터 없음 (휴장 또는 수집 지연 가능)")
    failed = L.get("failed_tickers", []) + k.get("failed_tickers", [])
    if failed:
        notes.append("가져오지 못한 항목: " + ", ".join(failed))
    if k and not k.get("flows"):
        notes.append("국내 투자자별 수급을 가져오지 못했어요.")
    return notes + C.get("data_notes", [])


def flows_rows(L, cls_l="l"):
    f = L.get("kr", {}).get("flows", {})
    h = ""
    for mkt in ("KOSPI", "KOSDAQ"):
        if mkt not in f:
            continue
        v = f[mkt]
        name = "코스피" if mkt == "KOSPI" else "코스닥"
        for label, key in (("전일", "latest"), ("5일 누적", "sum_5d"), ("20일 누적", "sum_20d")):
            if not v.get(key):
                continue
            h += (f'<tr><td class="{cls_l}">{name} {label}</td>'
                  + "".join(f"<td>{won(v[key].get(k))}</td>" for k in ("개인", "외국인", "기관")) + "</tr>")
    return h


def flows_meta(L):
    f = L.get("kr", {}).get("flows", {})
    if "KOSPI" not in f:
        return ""
    v = f["KOSPI"]
    s = v.get("foreign_streak", 0)
    word = "순매수" if s > 0 else "순매도"
    streak = (f" · 외국인 코스피 {word} 전환" if abs(s) == 1 else f" · 외국인 코스피 {abs(s)}일 연속 {word}") if s else ""
    return f"단위 억원 · 기준일 {v['date']} · 자료 {v['source']}{streak}"


def kr_sector_line(L):
    s = L.get("kr", {}).get("summary", {})
    up = ", ".join(f"{n} {v:+.2f}%" for n, v in s.get("sector_leaders", []))
    dn = ", ".join(f"{n} {v:+.2f}%" for n, v in s.get("sector_laggards", []))
    return f"상위 {up} / 하위 {dn}" if up else ""


# ============================================================================ 메일
def build_email(L, C, cid: dict) -> str:
    by = lookup(L)

    def snap_tbl(groups):
        h = ""
        for grp, ticks in groups:
            h += f'<tr><td colspan="5" class="g">{grp}</td></tr>'
            for t in ticks:
                c = row_cells(by.get(t))
                h += f'<tr><td class="l">{c[0]}</td>' + "".join(f"<td>{x}</td>" for x in c[1:]) + "</tr>"
        return h

    def img(name, alt):
        return f'<img class="ch" src="cid:{cid[name]}" width="592" alt="{alt}">' if name in cid else ""

    warn = "".join(f'<div class="w">⚠ {e(n)}</div>' for n in notes_for(L, C))
    if C.get("research"):
        research = "".join(
            f'<div class="box"><div class="m">{e(r.get("house",""))} · {e(r.get("analyst",""))} · {e(r.get("type",""))}</div>'
            f'<div class="bt">{e(r["title"])}</div><ul>{bullets(r.get("points", []))}</ul>'
            + (f'<div class="imp"><b>시사점</b> {e(r["implication"])}</div>' if r.get("implication") else "")
            + "</div>" for r in C["research"])
    else:
        research = f'<p class="mute">{e(C.get("research_note", "오늘 수신된 증권사 리포트가 없습니다."))}</p>'
    cal = "".join(
        f'<tr><td class="l mute">{e(x.get("time",""))}</td><td class="l wrap">[{e(x.get("country",""))}] {e(x["event"])}</td>'
        f'<td>{e(x.get("consensus","–"))}</td><td>{e(x.get("previous","–"))}</td></tr>'
        for x in C.get("calendar", []))
    src = "".join(f'<li><a href="{e(s["url"])}">{e(s["title"])}</a></li>' for s in C.get("sources", []))
    dash = C.get("dashboard_url")
    dash_link = f' · 📊 <a href="{e(dash)}">누적 대시보드 열기</a>' if dash else ""
    k = L.get("kr", {})
    fl = flows_rows(L)
    flows_html = (f'<table class="t" role="presentation"><tr><th class="l">투자자별 순매수</th><th>개인</th><th>외국인</th><th>기관</th></tr>{fl}</table>'
                  f'<p class="small" style="margin:6px 0 0">{e(flows_meta(L))}</p>') if fl else ""
    sec_line = kr_sector_line(L)

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:{BG}}}
.c{{max-width:640px;width:100%;background:#fff;border-radius:10px;font-family:'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR',sans-serif;color:{INK};line-height:1.6}}
.hd{{background:{ACCENT};color:#fff;padding:18px 24px;border-radius:10px 10px 0 0}}
.bd{{padding:20px 24px 28px}}
h1{{font-size:13px;letter-spacing:.06em;color:{ACCENT};margin:34px 0 0;padding:6px 10px;background:#eef2f8;border-radius:6px}}
h2{{font-size:16px;margin:24px 0 10px;padding-bottom:6px;border-bottom:2px solid {ACCENT};color:{INK}}}
ul{{margin:0;padding-left:18px;font-size:14px}} li{{margin:0 0 6px}}
table.t{{width:100%;border-collapse:collapse}}
.t td,.t th{{padding:6px;border-bottom:1px solid {LINE};font-size:13px;text-align:right;white-space:nowrap}}
.t th{{color:{INK2};font-weight:500;font-size:12px}}
.t .l{{text-align:left}} .t .wrap{{white-space:normal}}
.t td.g{{padding:12px 6px 4px;font-size:12px;font-weight:700;color:{INK2};text-align:left;border-bottom:none}}
.mute{{color:{INK2}}} .small{{font-size:11.5px;color:{INK2}}}
.w{{margin:0 0 8px;padding:9px 12px;background:#fff8e6;border-left:4px solid #fbb315;font-size:12.5px}}
.box{{margin:0 0 14px;padding:12px 14px;background:{BG};border-radius:8px}}
.box .m{{font-size:12px;color:{INK2}}} .box .bt{{font-weight:700;margin:2px 0 6px}} .imp{{margin-top:6px;font-size:13px}}
img.ch{{width:100%;max-width:592px;display:block;margin:14px 0 0}}
a{{color:{ACCENT}}}
</style></head><body>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG}"><tr><td align="center" style="padding:16px 8px">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" class="c">
<tr><td class="hd">
  <div style="font-size:12px;opacity:.8">MORNING BRIEF · US &amp; KOREA</div>
  <div style="font-size:20px;font-weight:700">모닝 브리프</div>
  <div style="font-size:12.5px;opacity:.85">{e(C['date_kst'])}({e(C['weekday'])}) · 미국장 {e(L['us_session_date'])} · 국내장 {e(k.get('session_date', '–'))}</div>
</td></tr>
<tr><td class="bd">
{warn}
<div style="font-size:18px;font-weight:700;line-height:1.45;margin:4px 0 10px">{e(C['headline'])}</div>
<ul>{bullets(C.get('key_points', []))}</ul>

<h1>🇺🇸 미국 시장</h1>
<h2>마켓 스냅샷</h2>
<table class="t" role="presentation"><tr><th class="l">자산</th><th>종가</th><th>1일</th><th>5일</th><th>연초 대비</th></tr>{snap_tbl(SNAPSHOT)}</table>
<p class="small" style="margin:6px 0 0">금리는 bp(0.01%p) 변화 · 상승 빨강, 하락 파랑</p>
{img('indices_6m.png', '미국 주요 지수 6개월 추이')}
<h2>간밤 시장: 왜 움직였나</h2>
<ul>{bullets(C.get('why_moved', []))}</ul>
{img('sectors_1d.png', '미국 섹터 등락률')}
{img('macro_3m.png', '금리·달러·유가 3개월')}

<h1>🇰🇷 국내 시장</h1>
<h2>마켓 스냅샷</h2>
<table class="t" role="presentation"><tr><th class="l">자산</th><th>종가</th><th>1일</th><th>5일</th><th>연초 대비</th></tr>{snap_tbl(KR_SNAPSHOT)}</table>
<p class="small" style="margin:6px 0 0">{e('업종 ETF ' + sec_line) if sec_line else ''}</p>
{flows_html}
{img('kr_indices_6m.png', '국내 지수·대표주 6개월 추이')}
<h2>전일 국내 시장: 왜 움직였나</h2>
<ul>{bullets(C.get('kr_why', []))}</ul>
{img('kr_flows_20d.png', '코스피 투자자별 누적 순매수')}

<h2>증권사 리포트 요약</h2>
{research}
<h2>오늘의 일정 (KST)</h2>
<table class="t" role="presentation"><tr><th class="l">시각</th><th class="l">이벤트</th><th>예상</th><th>이전</th></tr>{cal}</table>
<h2>전략 코멘트</h2>
<p style="font-size:14px;margin:0">{e(C.get('strategy', ''))}</p>
<div class="box" style="margin-top:26px;font-size:13px">📎 전체 리포트는 첨부한 <b>PDF</b>에 있어요.{dash_link}</div>
<div class="small" style="margin-top:22px"><b>출처</b><ul style="font-size:11.5px">{src}</ul>
<p style="margin:10px 0 0">숫자: Yahoo Finance, FRED, 한국은행 ECOS, {e(flows_src(L))} · 해설과 요약은 Claude가 자동 작성 · 학습용 자료이며 투자 권유가 아닙니다.</p></div>
</td></tr></table>
</td></tr></table></body></html>"""


def flows_src(L):
    f = L.get("kr", {}).get("flows", {})
    return f["KOSPI"]["source"] if "KOSPI" in f else "KRX"


# ============================================================================ PDF
PDF_CSS = """
@page { size: A4; margin: 14mm 13mm 14mm 13mm;
  @bottom-left { content: "Morning Brief · 학습용 자료, 투자 권유 아님"; font-size: 7.5pt; color: #888; }
  @bottom-right { content: counter(page) " / " counter(pages); font-size: 7.5pt; color: #888; } }
* { box-sizing: border-box; }
body { font-family: "Noto Sans CJK KR", "Noto Sans KR", sans-serif; font-size: 9.2pt; color: #191919; line-height: 1.5; margin: 0; }
.band { background: #0e3d7e; color: #fff; padding: 9pt 12pt; display: flex; justify-content: space-between; align-items: flex-end; }
.band .t { font-size: 17pt; font-weight: 700; letter-spacing: -0.01em; white-space: nowrap; }
.band .k { font-size: 7.5pt; opacity: .8; letter-spacing: .08em; }
.band .d { text-align: right; font-size: 8.5pt; }
.sec { font-size: 8pt; letter-spacing: .06em; color: #0e3d7e; background: #eef2f8; padding: 3pt 7pt; border-radius: 3pt; margin: 0 0 2pt; font-weight: 700; }
.headline { font-size: 13.5pt; font-weight: 700; margin: 12pt 0 4pt; line-height: 1.4; }
.cols { display: flex; gap: 12pt; }
.cols > div { flex: 1; min-width: 0; }
h2 { font-size: 10.5pt; color: #0e3d7e; border-bottom: 1.2pt solid #0e3d7e; padding-bottom: 2pt; margin: 11pt 0 5pt; }
ul { margin: 0; padding-left: 12pt; } li { margin-bottom: 3pt; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { padding: 1.7pt 4pt; border-bottom: 0.5pt solid #e0e0e0; text-align: right; white-space: nowrap; font-size: 8.4pt; }
th { color: #666; font-weight: 500; } th:first-child, td:first-child { text-align: left; }
tr.g td { font-weight: 700; color: #666; font-size: 7.8pt; padding-top: 6pt; border-bottom: none; }
img { width: 100%; display: block; object-fit: contain; }
.c-idx { height: 60mm; } .c-sec { height: 52mm; } .c-heat { height: 66mm; } .c-mac { height: 44mm; }
.c-kidx { height: 56mm; } .c-half { height: 48mm; }
.p2 h2 { margin-top: 7pt; }
.box { background: #f4f6f9; border-radius: 4pt; padding: 6pt 8pt; margin-bottom: 7pt; break-inside: avoid; }
.box .m { font-size: 7.6pt; color: #666; } .box .t { font-weight: 700; margin: 1pt 0 3pt; }
.warn { background: #fff8e6; border-left: 3pt solid #fbb315; padding: 3pt 8pt; font-size: 8pt; margin-top: 5pt; }
.small { font-size: 7.6pt; color: #666; }
.pb { break-before: page; }
.fig { break-inside: avoid; }
.tight th, .tight td { font-size: 7.2pt; padding: 0.9pt 2.5pt; }
.tight tr.g td { padding-top: 3pt; }
.strategy { background: #f4f6f9; border-left: 3pt solid #0e3d7e; padding: 8pt 10pt; font-size: 9.4pt; }
"""


def build_pdf_html(L, C) -> str:
    by = lookup(L)
    k = L.get("kr", {})

    def tbl(groups, cls=""):
        h = f'<div class="{cls}"><table><tr><th>자산</th><th>종가</th><th>1일</th><th>5일</th><th>연초</th></tr>'
        for g, ticks in groups:
            h += f'<tr class="g"><td colspan="5">{g}</td></tr>'
            for t in ticks:
                c = row_cells(by.get(t))
                h += "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
        return h + "</table></div>"

    kr_sec = [("업종 (ETF 기준)", [r["ticker"] for r in k.get("rows", []) if r["group"] == "국내 업종"])]

    warn = "".join(f'<div class="warn">⚠ {e(n)}</div>' for n in notes_for(L, C))
    research = "".join(
        f'<div class="box"><div class="m">{e(r.get("house",""))} · {e(r.get("analyst",""))} · {e(r.get("type",""))}</div>'
        f'<div class="t">{e(r["title"])}</div><ul>{bullets(r.get("points", []))}</ul>'
        + (f'<div style="margin-top:3pt"><b>시사점</b> {e(r["implication"])}</div>' if r.get("implication") else "")
        + "</div>" for r in C.get("research", [])
    ) or f'<p class="small">{e(C.get("research_note", "오늘 수신된 증권사 리포트가 없습니다."))}</p>'
    cal = "".join(
        f'<tr><td style="text-align:left">{e(x.get("time",""))}</td>'
        f'<td style="text-align:left;white-space:normal">[{e(x.get("country",""))}] {e(x["event"])}</td><td>{e(x.get("consensus","–"))}</td><td>{e(x.get("previous","–"))}</td></tr>'
        for x in C.get("calendar", []))
    issues = "".join(f'<div class="box"><div class="t">{e(i["title"])}</div><div>{e(i["body"])}</div></div>' for i in C.get("issues", []))
    kr_issues = "".join(f'<div class="box"><div class="t">{e(i["title"])}</div><div>{e(i["body"])}</div></div>' for i in C.get("kr_issues", []))
    from urllib.parse import urlparse
    src = "".join(f'<li>{e(s["title"])} ({e(urlparse(s["url"]).netloc.replace("www.", ""))})</li>' for s in C.get("sources", []))
    fred = L.get("fred", {})
    fred_rows = "".join(
        f'<tr><td>{e(v["name"])}</td><td>{fmt(v.get("value"), 2)}%</td><td>{chg(v.get("chg_bp"), "bp", 1)}</td><td>{e(v.get("date",""))}</td></tr>'
        for kk, v in fred.items() if not kk.startswith("_") and "value" in v)
    fred_tbl = (f'<h2>미국 공식 금리·스프레드 (FRED, 하루 늦게 반영)</h2><div class="tight"><table><tr><th>지표</th><th>수준</th><th>변화</th><th>기준일</th></tr>{fred_rows}</table></div>') if fred_rows else ""
    fl = flows_rows(L)
    flows_html = (f'<h2>투자자별 순매수</h2><table><tr><th>구분</th><th>개인</th><th>외국인</th><th>기관</th></tr>{fl}</table>'
                  f'<p class="small">{e(flows_meta(L))}</p>') if fl else '<h2>투자자별 순매수</h2><p class="small">수급 데이터를 가져오지 못했어요.</p>'

    def chart(n, c=""):
        p = CHARTS / n
        return f'<img class="{c}" src="file://{p.resolve()}">' if p.exists() else '<p class="small">차트 없음</p>'

    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{PDF_CSS}</style></head><body>
<div class="band"><div><div class="k">MORNING BRIEF · US &amp; KOREA</div><div class="t">모닝 브리프</div></div>
<div class="d">{e(C['date_kst'])}({e(C['weekday'])})<br>미국장 {e(L['us_session_date'])} · 국내장 {e(k.get('session_date', '–'))}</div></div>
{warn}
<div class="headline">{e(C['headline'])}</div>
<ul>{bullets(C.get('key_points', []))}</ul>
<div class="cols">
  <div><h2>미국 스냅샷</h2>{tbl(SNAPSHOT)}</div>
  <div><h2>국내 스냅샷</h2>{tbl(KR_SNAPSHOT, 'tight')}</div>
</div>
<p class="small">금리는 bp 변화 · 상승 빨강, 하락 파랑</p>
<h2>전략 코멘트</h2><div class="strategy">{e(C.get('strategy', ''))}</div>

<div class="pb"></div>
<div class="sec">🇺🇸 미국 시장</div>
<div class="cols">
  <div><h2>간밤 시장: 왜 움직였나</h2><ul>{bullets(C.get('why_moved', []))}</ul></div>
  <div><h2>주요 이슈</h2>{issues}</div>
</div>
<div class="fig"><h2>주요 지수 추이</h2>{chart('indices_6m.png', 'c-idx')}</div>
<div class="fig"><h2>섹터 등락</h2>{chart('sectors_1d.png', 'c-sec')}</div>
<div class="fig"><h2>금리·달러·유가 (3개월)</h2>{chart('macro_3m.png', 'c-mac')}</div>
<div class="fig"><h2>미국 섹터 기간별 수익률</h2>{chart('sector_heatmap.png', 'c-heat')}</div>

<div class="fig"><div class="sec" style="margin-top:10pt">🇰🇷 국내 시장</div>
<div class="cols">
  <div><h2>전일 국내 시장: 왜 움직였나</h2><ul>{bullets(C.get('kr_why', []))}</ul>{('<h2>국내 이슈</h2>' + kr_issues) if kr_issues else ''}</div>
  <div>{flows_html}</div>
</div></div>
<div class="fig"><h2>국내 지수·대표주 추이</h2>{chart('kr_indices_6m.png', 'c-kidx')}</div>
<div class="cols fig">
  <div><h2>국내 업종 등락</h2>{chart('kr_sectors_1d.png', 'c-half')}</div>
  <div><h2>코스피 투자자별 누적 순매수</h2>{chart('kr_flows_20d.png', 'c-half')}</div>
</div>
<div class="cols">
  <div><h2>증권사 리포트 요약</h2>{research}
       <h2>오늘의 일정 (KST)</h2>
       <table><tr><th style="text-align:left">시각</th><th style="text-align:left">이벤트</th><th>예상</th><th>이전</th></tr>{cal}</table>
       <h2>출처</h2><ul class="small">{src}<li>시세: Yahoo Finance · 미국 공식 금리: FRED · 국고채: 한국은행 ECOS · 수급: {e(flows_src(L))}</li></ul>
       <p class="small" style="margin-top:6pt">자동 수집 데이터와 Claude가 작성한 해설로 만든 학습용 자료이며, 특정 종목의 매매를 권유하지 않습니다.
       증권사 리포트 요약은 원문을 대신하지 않으니 중요한 내용은 원문을 확인하세요.</p></div>
  <div>{fred_tbl}
       <h2>국내 업종 ETF</h2>{tbl(kr_sec, 'tight')}
       <p class="small">미국 섹터·스타일·빅테크 전체 표는 누적 대시보드에서 볼 수 있어요.</p></div>
</div>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commentary", required=True)
    ap.add_argument("--out", default=str(ROOT / "out"))
    args = ap.parse_args()

    L = json.loads(DATA.read_text())
    C = json.loads(Path(args.commentary).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    charts = [n for n in EMAIL_CHARTS if (CHARTS / n).exists()]
    cid = {n: f"att{i + 1}" for i, n in enumerate(charts)}
    (out / "email.html").write_text(build_email(L, C, cid))
    pdf_html = build_pdf_html(L, C)
    (out / "report.html").write_text(pdf_html)

    from weasyprint import HTML
    pdf_name = f"MorningBrief_{C['date_kst']}.pdf"
    HTML(string=pdf_html, base_url=str(ROOT)).write_pdf(out / pdf_name)

    att = [{"path": str((out / pdf_name).resolve()), "filename": pdf_name, "mimeType": "application/pdf", "inline": False}]
    att += [{"path": str((CHARTS / n).resolve()), "filename": n, "mimeType": "image/png", "inline": True} for n in charts]
    (out / "attachments.json").write_text(json.dumps(att, ensure_ascii=False, indent=1))
    from pypdf import PdfReader
    print(f"완료: {out/'email.html'}, {out/pdf_name} ({len(PdfReader(out / pdf_name).pages)}쪽), 첨부 {len(att)}개")


if __name__ == "__main__":
    main()
