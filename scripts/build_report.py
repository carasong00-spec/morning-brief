#!/usr/bin/env python3
"""모닝 브리프 리포트 생성기: HTML 메일 본문 + PDF.

예약 작업(Claude)이 매일 아침 실행한다.
  입력  docs/data/latest.json   (GitHub Actions가 수집한 숫자)
        docs/charts/*.png       (차트)
        commentary.json         (Claude가 그날 쓴 해설·리포트 요약·일정)
  출력  out/email.html          (Gmail htmlBody, 차트는 cid:att1~att3)
        out/MorningBrief_YYYY-MM-DD.pdf
        out/attachments.json    (메일 첨부 순서: 0=PDF, 1~3=본문 차트)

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
EMAIL_CHARTS = ["indices_6m.png", "sectors_1d.png", "macro_3m.png"]  # cid:att1, att2, att3

SNAPSHOT = [  # 메일·PDF 첫 표에 들어갈 항목
    ("지수", ["^GSPC", "^IXIC", "^DJI", "^RUT", "^SOX"]),
    ("변동성·금리", ["^VIX", "DGS2", "^TNX", "^TYX"]),
    ("달러·원자재", ["DX-Y.NYB", "KRW=X", "CL=F", "GC=F", "HG=F"]),
]

e = html.escape


def fmt(v, d=2):
    return "–" if v is None else f"{v:,.{d}f}"


def chg(v, unit="%", d=2, plain=False):
    if v is None:
        return "–"
    color = UP if v > 0 else DOWN if v < 0 else INK2
    arrow = "▲" if v > 0 else "▼" if v < 0 else ""
    txt = f"{arrow}{abs(v):,.{d}f}{unit}" if arrow else f"{v:,.{d}f}{unit}"
    return txt if plain else f'<span style="color:{color}">{txt}</span>'


def row_cells(r):
    """한 자산의 (이름, 수준, 1일, 5일, 연초대비) 셀."""
    if r is None or r.get("error"):
        name = r["name"] if r else "?"
        return [e(name), "확인 불가", "–", "–", "–"]
    if r["kind"] == "yield":
        return [e(r["name"]), f'{fmt(r["last"], 3)}%', chg(r.get("chg_1d_bp"), "bp", 1),
                chg(r.get("chg_5d_bp"), "bp", 1), chg(r.get("chg_ytd_bp"), "bp", 1)]
    return [e(r["name"]), fmt(r["last"]), chg(r.get("chg_1d")), chg(r.get("chg_5d")), chg(r.get("chg_ytd"))]


def bullets(items, style=""):
    return "".join(f'<li style="margin:0 0 6px;{style}">{e(x)}</li>' for x in items)


# ============================================================================ 메일
def build_email(L, C) -> str:
    by = {r["ticker"]: r for r in L["rows"]}
    snap = ""
    for grp, ticks in SNAPSHOT:
        snap += f'<tr><td colspan="5" class="g">{grp}</td></tr>'
        for t in ticks:
            c = row_cells(by.get(t))
            snap += f'<tr><td class="l">{c[0]}</td>' + "".join(f"<td>{x}</td>" for x in c[1:]) + "</tr>"

    notes = []
    if L.get("sample"):
        notes.append("이 메일은 <b>샘플 데이터</b>로 만든 시안입니다. 숫자는 실제 시세가 아닙니다.")
    if L.get("us_data_stale_or_holiday"):
        notes.append(f"예상 기준일({L['expected_session_date']}) 데이터가 없습니다. 미국 휴장일이거나 수집이 지연됐을 수 있어요.")
    if L.get("failed_tickers"):
        notes.append("가져오지 못한 항목: " + ", ".join(L["failed_tickers"]))
    notes += [e(n) for n in C.get("data_notes", [])]
    warn = "".join(f'<div class="w">⚠ {n}</div>' for n in notes)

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

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:{BG}}}
.c{{max-width:640px;width:100%;background:#fff;border-radius:10px;font-family:'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR',sans-serif;color:{INK};line-height:1.6}}
.hd{{background:{ACCENT};color:#fff;padding:18px 24px;border-radius:10px 10px 0 0}}
.bd{{padding:20px 24px 28px}}
h2{{font-size:16px;margin:28px 0 10px;padding-bottom:6px;border-bottom:2px solid {ACCENT};color:{INK}}}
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
  <div style="font-size:12px;opacity:.8">US MARKET MORNING BRIEF</div>
  <div style="font-size:20px;font-weight:700">미국 시장 모닝 브리프</div>
  <div style="font-size:12.5px;opacity:.85">{e(C['date_kst'])}({e(C['weekday'])}) · 미국장 기준일 {e(L['us_session_date'])}</div>
</td></tr>
<tr><td class="bd">
{warn}
<div style="font-size:18px;font-weight:700;line-height:1.45;margin:4px 0 10px">{e(C['headline'])}</div>
<ul>{bullets(C.get('key_points', []))}</ul>
<h2>마켓 스냅샷</h2>
<table class="t" role="presentation"><tr><th class="l">자산</th><th>종가</th><th>1일</th><th>5일</th><th>연초 대비</th></tr>{snap}</table>
<p class="small" style="margin:6px 0 0">금리는 bp(0.01%p) 변화 · 상승 빨강, 하락 파랑</p>
<img class="ch" src="cid:att1" width="592" alt="주요 지수 6개월 추이">
<h2>간밤 시장: 왜 움직였나</h2>
<ul>{bullets(C.get('why_moved', []))}</ul>
<img class="ch" src="cid:att2" width="592" alt="섹터 등락률">
<img class="ch" src="cid:att3" width="592" alt="금리·달러·유가 3개월">
<h2>증권사 리포트 요약</h2>
{research}
<h2>오늘의 일정 (KST)</h2>
<table class="t" role="presentation"><tr><th class="l">시각</th><th class="l">이벤트</th><th>예상</th><th>이전</th></tr>{cal}</table>
<h2>전략 코멘트</h2>
<p style="font-size:14px;margin:0">{e(C.get('strategy', ''))}</p>
<div class="box" style="margin-top:26px;font-size:13px">📎 전체 리포트는 첨부한 <b>PDF</b>에 있어요.{dash_link}</div>
<div class="small" style="margin-top:22px"><b>출처</b><ul style="font-size:11.5px">{src}</ul>
<p style="margin:10px 0 0">숫자: Yahoo Finance, FRED · 해설과 요약은 Claude가 자동 작성 · 학습용 자료이며 투자 권유가 아닙니다.</p></div>
</td></tr></table>
</td></tr></table></body></html>"""


# ============================================================================ PDF
PDF_CSS = """
@page { size: A4; margin: 14mm 13mm 14mm 13mm;
  @bottom-left { content: "US Market Morning Brief · 학습용 자료, 투자 권유 아님"; font-size: 7.5pt; color: #888; }
  @bottom-right { content: counter(page) " / " counter(pages); font-size: 7.5pt; color: #888; } }
* { box-sizing: border-box; }
body { font-family: "Noto Sans CJK KR", "Noto Sans KR", sans-serif; font-size: 9.2pt; color: #191919; line-height: 1.5; margin: 0; }
.band { background: #0e3d7e; color: #fff; padding: 9pt 12pt; display: flex; justify-content: space-between; align-items: flex-end; }
.band .t { font-size: 17pt; font-weight: 700; letter-spacing: -0.01em; white-space: nowrap; }
.band .k { font-size: 7.5pt; opacity: .8; letter-spacing: .08em; }
.band .d { text-align: right; font-size: 8.5pt; }
.headline { font-size: 13.5pt; font-weight: 700; margin: 12pt 0 4pt; line-height: 1.4; }
.cols { display: flex; gap: 12pt; }
.cols > div { flex: 1; min-width: 0; }
h2 { font-size: 10.5pt; color: #0e3d7e; border-bottom: 1.2pt solid #0e3d7e; padding-bottom: 2pt; margin: 12pt 0 6pt; }
ul { margin: 0; padding-left: 12pt; } li { margin-bottom: 3pt; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { padding: 1.7pt 4pt; border-bottom: 0.5pt solid #e0e0e0; text-align: right; white-space: nowrap; font-size: 8.4pt; }
th { color: #666; font-weight: 500; } th:first-child, td:first-child { text-align: left; }
tr.g td { font-weight: 700; color: #666; font-size: 7.8pt; padding-top: 6pt; border-bottom: none; }
img { width: 100%; display: block; object-fit: contain; }
.c-idx { height: 60mm; } .c-sec { height: 52mm; } .c-heat { height: 66mm; } .c-mac { height: 44mm; }
.p2 h2 { margin-top: 7pt; }
.box { background: #f4f6f9; border-radius: 4pt; padding: 6pt 8pt; margin-bottom: 7pt; break-inside: avoid; }
.box .m { font-size: 7.6pt; color: #666; } .box .t { font-weight: 700; margin: 1pt 0 3pt; }
.warn { background: #fff8e6; border-left: 3pt solid #fbb315; padding: 3pt 8pt; font-size: 8pt; margin-top: 5pt; }
.small { font-size: 7.6pt; color: #666; }
.pb { break-before: page; }
.tight th, .tight td { font-size: 7.2pt; padding: 0.9pt 2.5pt; }
.tight tr.g td { padding-top: 3pt; }
.strategy { background: #f4f6f9; border-left: 3pt solid #0e3d7e; padding: 8pt 10pt; font-size: 9.4pt; }
"""


def build_pdf_html(L, C) -> str:
    by = {r["ticker"]: r for r in L["rows"]}

    def tbl(groups):
        h = "<table><tr><th>자산</th><th>종가</th><th>1일</th><th>5일</th><th>연초</th></tr>"
        for g, ticks in groups:
            h += f'<tr class="g"><td colspan="5">{g}</td></tr>'
            for t in ticks:
                c = row_cells(by.get(t))
                h += "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
        return h + "</table>"

    full_groups = []
    for g in ["섹터", "스타일", "채권·신용", "빅테크", "기타"]:
        full_groups.append((g, [r["ticker"] for r in L["rows"] if r["group"] == g]))

    notes = []
    if L.get("sample"):
        notes.append("샘플 데이터로 만든 시안입니다. 숫자는 실제 시세가 아닙니다.")
    if L.get("us_data_stale_or_holiday"):
        notes.append(f"예상 기준일({L['expected_session_date']}) 데이터 없음: 휴장 또는 수집 지연 가능")
    notes += C.get("data_notes", [])
    warn = "".join(f'<div class="warn">⚠ {e(n)}</div>' for n in notes)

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
    src = "".join(f'<li>{e(s["title"])} — {e(s["url"])}</li>' for s in C.get("sources", []))
    fred = L.get("fred", {})
    fred_rows = "".join(
        f'<tr><td>{e(v["name"])}</td><td>{fmt(v.get("value"), 2)}%</td><td>{chg(v.get("chg_bp"), "bp", 1)}</td><td>{e(v.get("date",""))}</td></tr>'
        for k, v in fred.items() if not k.startswith("_") and "value" in v)
    fred_tbl = (f'<h2>공식 금리·스프레드 (FRED, 하루 늦게 반영)</h2><div class="tight"><table><tr><th>지표</th><th>수준</th><th>변화</th><th>기준일</th></tr>{fred_rows}</table></div>') if fred_rows else ""
    chart = lambda n, c="": f'<img class="{c}" src="file://{(CHARTS / n).resolve()}">'

    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{PDF_CSS}</style></head><body>
<div class="band"><div><div class="k">US MARKET MORNING BRIEF</div><div class="t">미국 시장 모닝 브리프</div></div>
<div class="d">{e(C['date_kst'])}({e(C['weekday'])})<br>미국장 기준일 {e(L['us_session_date'])}</div></div>
{warn}
<div class="headline">{e(C['headline'])}</div>
<ul>{bullets(C.get('key_points', []))}</ul>
<div class="cols">
  <div><h2>마켓 스냅샷</h2>{tbl(SNAPSHOT)}<p class="small">금리는 bp 변화 · 상승 빨강, 하락 파랑</p></div>
  <div><h2>간밤 시장: 왜 움직였나</h2><ul>{bullets(C.get('why_moved', []))}</ul>
       <h2>주요 이슈</h2>{issues}</div>
</div>

<div class="pb p2">
<h2>주요 지수 추이</h2>{chart('indices_6m.png', 'c-idx')}
<h2>섹터 등락</h2>{chart('sectors_1d.png', 'c-sec')}
<h2>섹터 기간별 수익률</h2>{chart('sector_heatmap.png', 'c-heat')}
<h2>금리·달러·유가 (3개월)</h2>{chart('macro_3m.png', 'c-mac')}
</div>

<div class="pb"></div>
<div class="cols">
  <div><h2>증권사 리포트 요약</h2>{research}
       <h2>전략 코멘트</h2><div class="strategy">{e(C.get('strategy', ''))}</div>
       <h2>출처</h2><ul class="small">{src}<li>시세: Yahoo Finance (yfinance) · 공식 금리: FRED, St. Louis Fed</li></ul>
       <p class="small" style="margin-top:6pt">자동 수집 데이터와 Claude가 작성한 해설로 만든 학습용 자료이며, 특정 종목의 매매를 권유하지 않습니다.
       증권사 리포트 요약은 원문을 대신하지 않으니 중요한 내용은 원문을 확인하세요.</p></div>
  <div><h2>오늘의 일정 (KST)</h2>
       <table><tr><th style="text-align:left">시각</th><th style="text-align:left">이벤트</th><th>예상</th><th>이전</th></tr>{cal}</table>
       {fred_tbl}
       <h2>섹터·스타일·빅테크</h2><div class="tight">{tbl(full_groups)}</div></div>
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

    (out / "email.html").write_text(build_email(L, C))
    pdf_html = build_pdf_html(L, C)
    (out / "report.html").write_text(pdf_html)

    from weasyprint import HTML
    pdf_name = f"MorningBrief_{C['date_kst']}.pdf"
    HTML(string=pdf_html, base_url=str(ROOT)).write_pdf(out / pdf_name)

    att = [{"path": str((out / pdf_name).resolve()), "filename": pdf_name, "mimeType": "application/pdf", "inline": False}]
    att += [{"path": str((CHARTS / n).resolve()), "filename": n, "mimeType": "image/png", "inline": True} for n in EMAIL_CHARTS]
    (out / "attachments.json").write_text(json.dumps(att, ensure_ascii=False, indent=1))
    print(f"완료: {out/'email.html'}, {out/pdf_name}")


if __name__ == "__main__":
    main()
