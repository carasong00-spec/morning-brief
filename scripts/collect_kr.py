"""국내 시장 데이터 (collect.py에서 불러 씀).

  - yfinance : 코스피·코스닥·코스피200, 대형주, 업종 ETF 종가
  - 투자자별 매매동향 : 다음 금융 → 실패하면 네이버페이 증권 (flows_kr.csv에 매일 누적)
  - 한국은행 ECOS : 국고채 3년·10년 (ECOS_API_KEY 필요)
"""
from __future__ import annotations

import datetime as dt
import io
import sys

import numpy as np
import pandas as pd

# (티커, 이름, 그룹, 종류)
KR_UNIVERSE: list[tuple[str, str, str, str]] = [
    ("^KS11", "코스피", "국내 지수", "price"),
    ("^KQ11", "코스닥", "국내 지수", "price"),
    ("^KS200", "코스피200", "국내 지수", "price"),
    ("KTB3Y", "국고채 3년", "국내 금리", "yield"),
    ("KTB10Y", "국고채 10년", "국내 금리", "yield"),
    ("005930.KS", "삼성전자", "국내 대형주", "price"),
    ("000660.KS", "SK하이닉스", "국내 대형주", "price"),
    ("373220.KS", "LG에너지솔루션", "국내 대형주", "price"),
    ("207940.KS", "삼성바이오로직스", "국내 대형주", "price"),
    ("005380.KS", "현대차", "국내 대형주", "price"),
    ("012450.KS", "한화에어로스페이스", "국내 대형주", "price"),
    ("329180.KS", "HD현대중공업", "국내 대형주", "price"),
    ("105560.KS", "KB금융", "국내 대형주", "price"),
    ("035420.KS", "NAVER", "국내 대형주", "price"),
    ("068270.KS", "셀트리온", "국내 대형주", "price"),
    ("091160.KS", "반도체", "국내 업종", "price"),
    ("305720.KS", "2차전지", "국내 업종", "price"),
    ("091180.KS", "자동차", "국내 업종", "price"),
    ("139230.KS", "조선·중공업", "국내 업종", "price"),
    ("449450.KS", "방산", "국내 업종", "price"),
    ("091170.KS", "은행", "국내 업종", "price"),
    ("102970.KS", "증권", "국내 업종", "price"),
    ("266420.KS", "헬스케어", "국내 업종", "price"),
    ("117460.KS", "에너지화학", "국내 업종", "price"),
    ("117680.KS", "철강", "국내 업종", "price"),
    ("117700.KS", "건설", "국내 업종", "price"),
    ("228790.KS", "화장품", "국내 업종", "price"),
]
# 업종 행이 어떤 ETF인지 (표·대시보드 설명용)
KR_SECTOR_ETF = {
    "091160.KS": "KODEX 반도체", "305720.KS": "KODEX 2차전지산업", "091180.KS": "KODEX 자동차",
    "139230.KS": "TIGER 200 중공업", "449450.KS": "PLUS K방산", "091170.KS": "KODEX 은행",
    "102970.KS": "KODEX 증권", "266420.KS": "KODEX 헬스케어", "117460.KS": "KODEX 에너지화학",
    "117680.KS": "KODEX 철강", "117700.KS": "KODEX 건설", "228790.KS": "TIGER 화장품",
}
ECOS_ITEMS = {"KTB3Y": "010200000", "KTB10Y": "010210000"}  # 817Y002 시장금리(일별)
INVESTORS = ["개인", "외국인", "기관"]


# --------------------------------------------------------------------------- 국고채 (ECOS)
def fetch_ecos(api_key: str | None) -> tuple[pd.DataFrame, list[str]]:
    notes = []
    if not api_key:
        return pd.DataFrame(), ["ECOS_API_KEY 없음 - 국고채 건너뜀"]
    import requests

    end = dt.date.today().strftime("%Y%m%d")
    start = (dt.date.today() - dt.timedelta(days=760)).strftime("%Y%m%d")
    cols = {}
    for name, item in ECOS_ITEMS.items():
        url = f"https://ecos.bok.or.kr/api/StatisticSearch/{api_key}/json/kr/1/1000/817Y002/D/{start}/{end}/{item}"
        try:
            r = requests.get(url, timeout=30)
            js = r.json()
            rows = js.get("StatisticSearch", {}).get("row", [])
            if not rows:
                notes.append(f"ECOS {name}: {str(js)[:150]}")
                continue
            cols[name] = pd.Series({pd.Timestamp(x["TIME"]): float(x["DATA_VALUE"]) for x in rows})
        except Exception as e:  # noqa: BLE001
            notes.append(f"ECOS {name} 실패: {e}")
    return pd.DataFrame(cols), notes


# --------------------------------------------------------------------------- 투자자별 매매동향
def _flows_pykrx(market: str, days: int) -> pd.DataFrame:
    from pykrx import stock

    end = dt.date.today()
    start = end - dt.timedelta(days=days * 2 + 10)
    df = stock.get_market_trading_value_by_date(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"), market)
    if df is None or df.empty:
        raise RuntimeError("pykrx 빈 결과")
    out = pd.DataFrame({
        "개인": df["개인"], "외국인": df["외국인합계"], "기관": df["기관합계"],
    }) / 1e8  # 원 → 억원
    out.index = pd.to_datetime(out.index)
    return out.tail(days)


DEBUG_DIR = None  # collect.py가 docs/data/_debug 로 지정


def _naver_page(sosok: str, page: int) -> str:
    import requests

    bizdate = dt.date.today().strftime("%Y%m%d")
    url = (f"https://finance.naver.com/sise/investorDealTrendDay.naver"
           f"?bizdate={bizdate}&sosok={sosok}&page={page}")
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                                   "Referer": "https://finance.naver.com/sise/sise_trans_style.naver"}, timeout=20)
    r.encoding = "euc-kr"
    return r.text


def _parse_naver(text: str) -> pd.DataFrame:
    tables = pd.read_html(io.StringIO(text))
    t = max(tables, key=len)
    t.columns = [" ".join(str(x) for x in c) if isinstance(c, tuple) else str(c) for c in t.columns]
    first = t.columns[0]
    t = t[t[first].astype(str).str.match(r"\d{2}\.\d{2}\.\d{2}")]
    if t.empty:
        raise RuntimeError(f"날짜 행 없음, 열={list(t.columns)}")
    idx = pd.to_datetime(t[first], format="%y.%m.%d")
    pick = {}
    for want, keys in {"개인": ["개인"], "외국인": ["외국인"], "기관": ["기관계", "기관"]}.items():
        col = next((c for c in t.columns[1:] if any(k in c for k in keys)), None)
        if col is None:
            raise RuntimeError(f"{want} 열 없음, 열={list(t.columns)}")
        pick[want] = pd.to_numeric(t[col].astype(str).str.replace(",", ""), errors="coerce").values
    return pd.DataFrame(pick, index=idx)


def _flows_naver(market: str, days: int) -> pd.DataFrame:
    """네이버 금융 투자자별 매매동향 (일별, 단위 억원). sosok: 코스피 01, 코스닥 02."""
    sosok = {"KOSPI": "01", "KOSDAQ": "02"}[market]
    frames = []
    for page in (1, 2, 3):
        text = _naver_page(sosok, page)
        try:
            frames.append(_parse_naver(text))
        except Exception as ex:
            if DEBUG_DIR is not None and page == 1:
                DEBUG_DIR.mkdir(parents=True, exist_ok=True)
                (DEBUG_DIR / f"naver_{market}.html").write_text(text[:200000])
            raise RuntimeError(f"page {page}: {ex}") from ex
    out = pd.concat(frames).sort_index()
    out = out[~out.index.duplicated()]
    if out.dropna().empty:
        raise RuntimeError("값이 모두 비어 있음")
    return out.tail(days)


def _save_debug(name: str, text: str):
    if DEBUG_DIR is not None:
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        (DEBUG_DIR / name).write_text(text[:60000])


def _num(v):
    if v is None:
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).replace(",", "").replace("억", "").replace("+", "").strip()
    try:
        return float(t)
    except ValueError:
        return np.nan


def _find_records(obj):
    """JSON 안에서 투자자별 값이 들어 있는 dict 목록을 찾는다."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        keys = " ".join(obj[0].keys()).lower()
        if ("foreign" in keys) and ("institution" in keys or "organ" in keys):
            return obj
    if isinstance(obj, dict):
        for v in obj.values():
            r = _find_records(v)
            if r:
                return r
    if isinstance(obj, list):
        for v in obj:
            r = _find_records(v)
            if r:
                return r
    return None


def _records_to_df(recs) -> pd.DataFrame:
    k0 = recs[0].keys()
    def key(*subs, avoid=()):
        for k in k0:
            kl = k.lower()
            if any(s_ in kl for s_ in subs) and not any(a in kl for a in avoid):
                return k
        return None
    kd = key("bizdate", "date", "tradedate")
    kf = key("foreign")
    ki = key("institution", "organ")
    kp = key("personal", "individual", "indi")
    if not all([kd, kf, ki, kp]):
        raise RuntimeError(f"키를 못 찾음: {list(k0)}")
    rows = []
    for r in recs:
        d = str(r[kd]).replace("-", "").replace(".", "")[:8]
        rows.append({"date": pd.to_datetime(d, format="%Y%m%d", errors="coerce"),
                     "개인": _num(r[kp]), "외국인": _num(r[kf]), "기관": _num(r[ki])})
    df = pd.DataFrame(rows).dropna(subset=["date"]).set_index("date").sort_index()
    med = df.abs().median().median()
    if med > 1e8:      # 원 단위
        df = df / 1e8
    elif med > 1e5:    # 백만원 단위
        df = df / 100
    return df


def _flows_npay(market: str, days: int) -> pd.DataFrame:
    import requests

    url = f"https://m.stock.naver.com/api/index/{market}/integration"
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://m.stock.naver.com/"}, timeout=20)
    _save_debug(f"npay_{market}.json", r.text)
    recs = _find_records(r.json())
    if not recs:
        raise RuntimeError("투자자 목록 없음")
    return _records_to_df(recs).tail(days)


def _flows_daum(market: str, days: int) -> pd.DataFrame:
    import requests

    url = f"https://finance.daum.net/api/investor/{market}/days?page=1&perPage={days}"
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.daum.net/domestic/investors"}, timeout=20)
    _save_debug(f"daum_{market}.json", r.text)
    recs = _find_records(r.json())
    if not recs:
        raise RuntimeError("투자자 목록 없음")
    return _records_to_df(recs).tail(days)


def fetch_flows(days: int = 25) -> tuple[dict, list[str]]:
    res, notes = {}, []
    for mkt in ("KOSPI", "KOSDAQ"):
        # KRX(pykrx)는 2026년 12월 기준 빈 결과만 돌려줘서 뺌. 다음 금융 → 네이버페이 증권 순서로 시도
        for src, fn in (("다음 금융", _flows_daum), ("네이버페이 증권", _flows_npay)):
            try:
                df = fn(mkt, days)
                if not df.dropna().empty:
                    res[mkt] = {"source": src, "df": df}
                    break
                notes.append(f"{mkt} 수급 {src}: 빈 결과")
            except Exception as e:  # noqa: BLE001
                notes.append(f"{mkt} 수급 {src} 실패: {str(e)[:160]}")
    return res, notes


def merge_flow_history(flows: dict, path) -> dict:
    """받아 온 수급을 docs/data/flows_kr.csv에 쌓고, 쌓인 이력 전체를 돌려준다 (최근 며칠만 주는 출처 대비)."""
    old = pd.read_csv(path, parse_dates=["date"]) if path.exists() else pd.DataFrame(columns=["market", "date", *INVESTORS])
    new = [old]
    for mkt, v in flows.items():
        d = v["df"].reset_index()
        d.columns = ["date", *INVESTORS]
        d["market"] = mkt
        new.append(d)
    allf = pd.concat(new, ignore_index=True)
    allf["date"] = pd.to_datetime(allf["date"])
    allf = allf.drop_duplicates(["market", "date"], keep="last").sort_values(["market", "date"])
    allf[["market", "date", *INVESTORS]].to_csv(path, index=False, date_format="%Y-%m-%d")
    out = {}
    for mkt, v in flows.items():
        h = allf[allf["market"] == mkt].set_index("date")[INVESTORS]
        out[mkt] = {"source": v["source"], "df": h.tail(60)}
    return out


def flows_summary(flows: dict) -> dict:
    out = {}
    for mkt, v in flows.items():
        df = v["df"].dropna()
        if df.empty:
            continue
        last = df.iloc[-1]
        out[mkt] = {
            "source": v["source"], "unit": "억원", "date": df.index[-1].strftime("%Y-%m-%d"),
            "latest": {k: round(float(last[k])) for k in INVESTORS},
            "sum_5d": {k: round(float(df[k].tail(5).sum())) for k in INVESTORS} if len(df) >= 5 else None,
            "sum_20d": {k: round(float(df[k].tail(20).sum())) for k in INVESTORS} if len(df) >= 20 else None,
            "days_available": int(len(df)),
            "foreign_streak": _streak(df["외국인"]),
            "series": [{"date": d.strftime("%Y-%m-%d"), **{k: round(float(r[k])) for k in INVESTORS}}
                       for d, r in df.tail(20).iterrows()],
        }
    return out


def _streak(s: pd.Series) -> int:
    """외국인 연속 순매수(+)/순매도(-) 일수."""
    s = s.dropna()
    if s.empty or s.iloc[-1] == 0:
        return 0
    sign = np.sign(s.iloc[-1])
    n = 0
    for v in s.iloc[::-1]:
        if np.sign(v) != sign:
            break
        n += 1
    return int(n * sign)


# --------------------------------------------------------------------------- 샘플
def sample_kr(idx: pd.DatetimeIndex) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(11)
    base = {"^KS11": 4000, "^KQ11": 900, "^KS200": 540, "KTB3Y": 2.9, "KTB10Y": 3.2}
    cols = {}
    for t, *_ in KR_UNIVERSE:
        if t in ("KTB3Y", "KTB10Y"):
            cols[t] = np.clip(base[t] + np.cumsum(rng.normal(0, 0.03, len(idx))), 2, 4.5)
        else:
            vol = 0.022 if t in ("000660.KS", "091160.KS", "305720.KS") else 0.012
            cols[t] = base.get(t, rng.uniform(10000, 300000)) * np.exp(np.cumsum(rng.normal(0.0004, vol, len(idx))))
    flows = {}
    for mkt, scale in (("KOSPI", 4000), ("KOSDAQ", 1200)):
        d = idx[-25:]
        f = rng.normal(0, scale, len(d))
        i = rng.normal(0, scale * 0.6, len(d))
        flows[mkt] = {"source": "샘플", "df": pd.DataFrame({"개인": -(f + i), "외국인": f, "기관": i}, index=d)}
    return pd.DataFrame(cols, index=idx), flows


# --------------------------------------------------------------------------- 차트
def chart_flows(plt, flows: dict, asof: str, sample: bool, footer, colors, ink, chart_dir):
    if "KOSPI" not in flows:
        return
    df = flows["KOSPI"]["df"].dropna().tail(20)
    if len(df) < 3:
        return
    cum = df.cumsum() / 1e4  # 억원 → 조원
    fig, ax = plt.subplots(figsize=(8, 3.3))
    ends = []
    for k, col in zip(INVESTORS, colors):
        ax.plot(cum.index, cum[k], color=col, lw=2, label=k)
        ends.append((cum[k].iloc[-1], k, col))
    ax.axhline(0, color="#666666", lw=0.8)
    span = (ax.get_ylim()[1] - ax.get_ylim()[0]) or 1
    placed = []
    for v, k, col in sorted(ends):
        y = v
        for p in placed:
            if abs(y - p) < span * 0.08:
                y = p + span * 0.08
        placed.append(y)
        ax.annotate(f"{k} {v:+.1f}조", xy=(cum.index[-1], v), xytext=(6, (y - v) / span * 230),
                    textcoords="offset points", fontsize=8.5, color=ink, va="center")
    ax.set_xlim(cum.index[0], cum.index[-1] + (cum.index[-1] - cum.index[0]) * 0.18)
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%m/%d"))
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=3)
    ax.set_title(f"코스피 투자자별 누적 순매수 (최근 {len(df)}거래일, 조원)", loc="left", fontsize=11, color=ink)
    footer(fig, sample, asof, src=f"자료: {flows['KOSPI']['source']}")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(chart_dir / "kr_flows_20d.png")
    plt.close(fig)


def log(msg: str):
    print(msg, file=sys.stderr)
