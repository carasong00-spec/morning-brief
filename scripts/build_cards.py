#!/usr/bin/env python3
"""모닝 브리프 카드뉴스 생성기 (1080×1350 PNG 여러 장 + 메일 본문).

  입력  docs/data/latest.json, docs/charts/*.png, commentary.json
  출력  out/cards/card_01.png ...       카드 이미지
        out/email_cards.html            Gmail htmlBody (카드를 cid:att0~attN-1 순서로 넣음. Gmail은 첨부 위치를 0부터 셈)
        out/attachments.json            메일 첨부 순서 (전부 inline 이미지)

사용법:  python scripts/build_cards.py --commentary commentary.json [--out out]
렌더링: HTML → (weasyprint) PDF 한 쪽 = 카드 한 장 → (pypdfium2) PNG
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data" / "latest.json"
CHARTS = ROOT / "docs" / "charts"
UP, DOWN, FLAT = "#d93a3b", "#1b64be", "#8a8a8a"
NAVY = "#0e3d7e"
e = html.escape

W, H = 1080, 1350  # px

CSS = f"""
@page {{ size: {W}px {H}px; margin: 0; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: "Noto Sans CJK KR", "Noto Sans KR", sans-serif; color: #15181d; }}
.card {{ width: {W}px; height: {H}px; padding: 72px 72px 64px; position: relative; overflow: hidden;
        break-after: page; background: #ffffff; }}
.card.cover {{ background: {NAVY}; color: #fff; }}
.top {{ display: flex; justify-content: space-between; align-items: center; font-size: 24px; color: #6b7280; letter-spacing: .04em; }}
.cover .top {{ color: rgba(255,255,255,.7); }}
.tag {{ display: inline-block; font-size: 26px; font-weight: 700; color: {NAVY}; background: #e8eef8; padding: 8px 18px; border-radius: 999px; }}
.cover .tag {{ background: rgba(255,255,255,.14); color: #fff; }}
h1 {{ font-size: 64px; line-height: 1.25; font-weight: 800; letter-spacing: -0.02em; margin: 34px 0 0; }}
h2 {{ font-size: 50px; line-height: 1.25; font-weight: 800; letter-spacing: -0.02em; margin: 26px 0 30px; }}
.kp {{ margin-top: 48px; }}
.kp li {{ list-style: none; font-size: 31px; line-height: 1.5; padding: 20px 0 20px 34px; position: relative;
          border-top: 1px solid rgba(255,255,255,.18); }}
.kp li::before {{ content: ""; position: absolute; left: 0; top: 36px; width: 14px; height: 14px; border-radius: 50%; background: #7fb2ff; }}
.foot {{ position: absolute; left: 72px; right: 72px; bottom: 44px; display: flex; justify-content: space-between;
         font-size: 21px; color: #9aa1ab; }}
.cover .foot {{ color: rgba(255,255,255,.55); }}
.page {{ font-weight: 700; }}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
.tile {{ background: #f5f7fa; border-radius: 22px; padding: 26px 28px; }}
.tile .n {{ font-size: 25px; color: #5b6470; }}
.tile .v {{ font-size: 50px; font-weight: 800; letter-spacing: -0.02em; margin-top: 4px; font-variant-numeric: tabular-nums; }}
.tile .d {{ font-size: 28px; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }}
.compact .tile {{ padding: 18px 26px; }} .compact .v {{ font-size: 42px; }} .compact .d {{ font-size: 25px; }}
.up {{ color: {UP}; }} .down {{ color: {DOWN}; }} .flat {{ color: {FLAT}; }}
img.chart {{ width: 100%; display: block; border-radius: 14px; }}
.cap {{ font-size: 26px; font-weight: 700; margin: 18px 0 10px; color: #2b3138; }}
.bul li {{ list-style: none; font-size: 31px; line-height: 1.5; padding: 18px 0 18px 32px; position: relative; border-bottom: 1px solid #e6e9ee; }}
.bul li::before {{ content: ""; position: absolute; left: 0; top: 34px; width: 12px; height: 12px; border-radius: 3px; background: {NAVY}; }}
.issue {{ background: #f5f7fa; border-radius: 20px; padding: 24px 28px; margin-top: 20px; }}
.issue b {{ display: block; font-size: 29px; margin-bottom: 6px; }}
.issue p {{ font-size: 26px; line-height: 1.5; color: #39414b; }}
table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ font-size: 27px; padding: 14px 8px; text-align: right; border-bottom: 1px solid #e6e9ee; }}
th {{ font-size: 23px; color: #6b7280; font-weight: 500; }}
th:first-child, td:first-child {{ text-align: left; }}
.note {{ font-size: 22px; color: #6b7280; margin-top: 12px; line-height: 1.45; }}
.strategy {{ font-size: 32px; line-height: 1.6; background: #f1f5fb; border-left: 8px solid {NAVY}; padding: 30px 34px; border-radius: 0 20px 20px 0; }}
.cal td {{ font-size: 25px; }} .cal td.ev {{ text-align: left; }}
.warn {{ font-size: 22px; background: rgba(251,179,21,.16); border-left: 6px solid #fbb315; padding: 10px 16px; margin-top: 16px; line-height: 1.4; }}
.cover .warn {{ background: rgba(251,179,21,.18); color: #fff3cf; }}
"""


def cls(v):
    return "flat" if v is None or v == 0 else ("up" if v > 0 else "down")


def pct(v, unit="%", d=2):
    if v is None:
        return "–"
    arrow = "▲" if v > 0 else "▼" if v < 0 else ""
    return f"{arrow}{abs(v):,.{d}f}{unit}" if arrow else f"{v:,.{d}f}{unit}"


def num(v, d=2):
    return "–" if v is None else f"{v:,.{d}f}"


def tile(r, name=None):
    if r is None or r.get("error"):
        return f'<div class="tile"><div class="n">{e(name or (r or {}).get("name", "?"))}</div><div class="v">–</div><div class="d flat">확인 불가</div></div>'
    if r["kind"] == "yield":
        v, d = f'{num(r["last"], 3)}%', r.get("chg_1d_bp")
        dtxt = pct(d, "bp", 1)
    else:
        dec = 0 if r.get("market") == "KR" and r["group"] in ("국내 대형주", "국내 업종") else 2
        v, d = num(r["last"], dec), r.get("chg_1d")
        dtxt = pct(d)
    return (f'<div class="tile"><div class="n">{e(name or r["name"])}</div><div class="v">{v}</div>'
            f'<div class="d {cls(d)}">{dtxt}</div></div>')


def chart(n, cap=None):
    p = CHARTS / n
    if not p.exists():
        return ""
    c = f'<div class="cap">{e(cap)}</div>' if cap else ""
    return f'{c}<img class="chart" src="file://{p.resolve()}">'


def bullets(items):
    return "<ul class='bul'>" + "".join(f"<li>{e(x)}</li>" for x in items) + "</ul>"


def cards_html(L, C):
    by = {r["ticker"]: r for r in L["rows"]}
    K = L.get("kr", {})
    for r in K.get("rows", []):
        by.setdefault(r["ticker"], r)
    date = f"{C['date_kst']}({C['weekday']})"
    pages = []

    def card(body, tag, cover=False):
        pages.append((body, tag, cover))

    notes = list(C.get("data_notes", []))
    if L.get("sample"):
        notes.insert(0, "샘플 데이터 시안 · 실제 시세 아님")
    warn = "".join(f'<div class="warn">⚠ {e(n)}</div>' for n in notes[:2])

    # 1 표지
    card(f"""<span class="tag">오늘의 핵심</span>
<h1>{e(C['headline'])}</h1>
<ul class="kp">{''.join(f'<li>{e(x)}</li>' for x in C.get('key_points', []))}</ul>{warn}""", "MORNING BRIEF", cover=True)

    # 2 미국 숫자
    us = ["^GSPC", "^IXIC", "^DJI", "^SOX", "^VIX", "^TNX", "DX-Y.NYB", "CL=F"]
    card(f"""<span class="tag">🇺🇸 미국 시장</span>
<h2>간밤 미국 증시 한눈에</h2>
<div class="grid">{''.join(tile(by.get(t)) for t in us)}</div>
<p class="note">미국장 {e(L['us_session_date'])} 종가 · 금리는 bp 변화 · 상승 빨강, 하락 파랑</p>""", "US MARKET")

    # 3 미국 차트
    card(f"""<span class="tag">🇺🇸 미국 시장</span>
<h2>지수 흐름과 섹터</h2>
{chart('indices_6m.png')}
<div style="height:22px"></div>
{chart('sectors_1d.png')}""", "US MARKET")

    # 4 미국 해설
    iss = "".join(f'<div class="issue"><b>{e(i["title"])}</b><p>{e(i["body"])}</p></div>' for i in C.get("issues", [])[:2])
    card(f"""<span class="tag">🇺🇸 미국 시장</span>
<h2>왜 움직였나</h2>
{bullets(C.get('why_moved', [])[:4])}
{iss}""", "US MARKET")

    # 5 국내 숫자 + 수급
    kr = ["^KS11", "^KQ11", "KTB3Y", "KRW=X", "005930.KS", "000660.KS"]
    f = K.get("flows", {})
    frows = ""
    for mkt, nm in (("KOSPI", "코스피"), ("KOSDAQ", "코스닥")):
        if mkt in f:
            v = f[mkt]["latest"]
            frows += f"<tr><td>{nm}</td>" + "".join(
                f'<td class="{cls(v.get(k))}">{v.get(k):+,}</td>' for k in ("개인", "외국인", "기관")) + "</tr>"
    ftbl = (f'<div class="cap" style="margin-top:26px">투자자별 순매수 (억원)</div>'
            f'<table><tr><th>시장</th><th>개인</th><th>외국인</th><th>기관</th></tr>{frows}</table>'
            f'<p class="note">기준일 {e(f["KOSPI"]["date"]) if "KOSPI" in f else "–"} · 다음 금융 집계</p>') if frows else ""
    card(f"""<span class="tag">🇰🇷 국내 시장</span>
<h2>전일 국내 증시 한눈에</h2>
<div class="grid compact">{''.join(tile(by.get(t)) for t in kr)}</div>
{ftbl}""", "KOREA MARKET")

    # 6 국내 차트
    card(f"""<span class="tag">🇰🇷 국내 시장</span>
<h2>업종과 수급 흐름</h2>
{chart('kr_sectors_1d.png')}
<div style="height:22px"></div>
{chart('kr_flows_20d.png')}""", "KOREA MARKET")

    # 7 국내 해설
    kiss = "".join(f'<div class="issue"><b>{e(i["title"])}</b><p>{e(i["body"])}</p></div>' for i in C.get("kr_issues", [])[:2])
    card(f"""<span class="tag">🇰🇷 국내 시장</span>
<h2>전일 국내 시장, 왜 움직였나</h2>
{bullets(C.get('kr_why', [])[:3])}
{kiss}""", "KOREA MARKET")

    # 8 일정 + 전략
    cal = "".join(
        f'<tr><td>{e(x.get("time", ""))}</td><td class="ev">[{e(x.get("country", ""))}] {e(x["event"])}</td>'
        f'<td>{e(x.get("consensus", "–"))}</td><td>{e(x.get("previous", "–"))}</td></tr>'
        for x in C.get("calendar", [])[:6])
    card(f"""<span class="tag">오늘의 전략</span>
<h2>오늘 체크할 것</h2>
<table class="cal"><tr><th>시각</th><th style="text-align:left">이벤트</th><th>예상</th><th>이전</th></tr>{cal}</table>
<div style="height:34px"></div>
<div class="strategy">{e(C.get('strategy', ''))}</div>
<p class="note" style="margin-top:22px">자료: Yahoo Finance, FRED, 한국은행 ECOS, 다음 금융 · 해설은 Claude 자동 작성 · 학습용, 투자 권유 아님</p>""", "STRATEGY")

    n = len(pages)
    body = ""
    for i, (b, tag, cover) in enumerate(pages, 1):
        body += (f'<section class="card{" cover" if cover else ""}">'
                 f'<div class="top"><span>{e(tag)}</span><span>{e(date)}</span></div>'
                 f'<div style="margin-top:34px">{b}</div>'
                 f'<div class="foot"><span>모닝 브리프 · 미국·국내 시장</span><span class="page">{i} / {n}</span></div></section>')
    return f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>', n


def email_html(C, n, L):
    imgs = "".join(
        f'<img src="cid:att{i}" width="540" alt="카드 {i + 1}" style="width:100%;max-width:540px;display:block;margin:0 auto 14px;border-radius:12px">'
        for i in range(n))
    src = "".join(f'<li><a href="{e(s["url"])}" style="color:{NAVY}">{e(s["title"])}</a></li>' for s in C.get("sources", []))
    dash = C.get("dashboard_url")
    return f"""<!DOCTYPE html><html><body style="margin:0;background:#eef1f5">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef1f5"><tr><td align="center" style="padding:18px 10px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;font-family:'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR',sans-serif;color:#15181d">
<tr><td style="padding:0 10px 14px;font-size:14px;color:#5b6470">{e(C['date_kst'])}({e(C['weekday'])}) 모닝 브리프 · 카드 {n}장 · 미국장 {e(L['us_session_date'])} · 국내장 {e(L.get('kr', {}).get('session_date', '–'))}</td></tr>
<tr><td style="padding:0 10px">{imgs}</td></tr>
<tr><td style="padding:10px 14px;font-size:12.5px;color:#5b6470;line-height:1.6">
{f'📊 <a href="{e(dash)}" style="color:{NAVY}">누적 대시보드 열기</a><br>' if dash else ''}
<b>출처</b><ul style="margin:4px 0 0;padding-left:18px">{src}</ul>
<p style="margin:10px 0 0">숫자: Yahoo Finance, FRED, 한국은행 ECOS, 다음 금융 · 해설은 Claude가 자동 작성 · 학습용 자료이며 투자 권유가 아닙니다.</p>
</td></tr></table></td></tr></table></body></html>"""


def render_png(pdf_path: Path, out_dir: Path) -> list[Path]:
    import pypdfium2 as pdfium

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("card_*.png"):
        old.unlink()
    doc = pdfium.PdfDocument(str(pdf_path))
    paths = []
    for i in range(len(doc)):
        page = doc[i]
        scale = W / page.get_width()  # 1080px 폭으로 맞춤
        img = page.render(scale=scale).to_pil().convert("RGB")
        p = out_dir / f"card_{i + 1:02d}.png"
        img.save(p, optimize=True)
        paths.append(p)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commentary", required=True)
    ap.add_argument("--out", default=str(ROOT / "out"))
    args = ap.parse_args()
    L = json.loads(DATA.read_text())
    C = json.loads(Path(args.commentary).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    doc, n = cards_html(L, C)
    (out / "cards.html").write_text(doc)
    from weasyprint import HTML
    HTML(string=doc, base_url=str(ROOT)).write_pdf(out / "cards.pdf")
    paths = render_png(out / "cards.pdf", out / "cards")
    (out / "email_cards.html").write_text(email_html(C, len(paths), L))
    att = [{"path": str(p.resolve()), "filename": f"MorningBrief_{C['date_kst']}_{p.stem[-2:]}.png",
            "mimeType": "image/png", "inline": True} for p in paths]
    (out / "attachments.json").write_text(json.dumps(att, ensure_ascii=False, indent=1))
    big = [p.name for p in paths if p.stat().st_size > 1_500_000]
    print(f"완료: 카드 {len(paths)}장 ({sum(p.stat().st_size for p in paths) / 1e6:.1f}MB){' · 큰 파일 ' + str(big) if big else ''}")


if __name__ == "__main__":
    main()
