from __future__ import annotations
from strategies.api import resolve_backtest_window
from data.timing_readers import (
    read_index_for_timing,
)

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
from strategies.api import PANEL_SORTED_ATTR
import numpy as np
import pandas as pd
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_no_duplicate_dates, validate_required_columns
from strategies.api import apply_guardrails

"""Auto-generated bulk strategy 215: rsi reclaim."""

def _s(v):
    return v.astype("float64", copy=False) if isinstance(v,pd.Series) else pd.Series(v,dtype="float64")
def ema(x,n):
    x=_s(x); return x.ewm(span=n,adjust=False,min_periods=n).mean()
def rsi(x,n):
    x=_s(x); d=x.diff(); g=d.clip(lower=0.0); l=-d.clip(upper=0.0)
    ag=g.rolling(n,min_periods=n).mean(); al=l.rolling(n,min_periods=n).mean(); rs=ag/al.mask(al==0.0)
    return 100.0-(100.0/(1.0+rs))
def macd(x,f,s,g):
    x=_s(x); ef=x.ewm(span=f,adjust=False,min_periods=f).mean(); es=x.ewm(span=s,adjust=False,min_periods=s).mean(); m=ef-es; sig=m.ewm(span=g,adjust=False,min_periods=g).mean(); return m,sig
def atr(h,l,c,n):
    h=_s(h); l=_s(l); c=_s(c); p=c.shift(1); tr=pd.concat([h-l,(h-p).abs(),(l-p).abs()],axis=1).max(axis=1)
    return tr.rolling(n,min_periods=n).mean()

STRATEGY_META={"strategy_contract_version":"2.0","execution_mode":"panel","sort_spec":["-score"],"use_index_timing":False,"use_board_timing":False,"board_index_codes":[],"require_board_member":False,"portfolio_num_j":3,"portfolio_num_i":1,"generated_batch":"bulk_1000","generated_family":"rsi_reclaim","generated_ordinal":215}

def build_time_ok(stock_code):
    cfg,sd,ed=resolve_backtest_window(stock_code)
    idx=read_index_for_timing("000905.SH",pd.DataFrame(),start_date=sd,end_date=ed,columns=["trade_date","close","open","high","low","volume","amount"], cfg=cfg)
    if idx is None or idx.empty: raise ValueError("index data empty")
    idx=idx.copy(); idx["trade_date"]=pd.to_datetime(idx["trade_date"],errors="raise").dt.normalize(); idx=idx.sort_values("trade_date",kind="mergesort").reset_index(drop=True); idx["close"]=pd.to_numeric(idx["close"],errors="raise")
    idx["ef"]=idx["close"].ewm(span=5,adjust=False,min_periods=5).mean()
    idx["es"]=idx["close"].ewm(span=52,adjust=False,min_periods=52).mean()
    idx["time_ok"]=(idx["ef"]>idx["es"]) & (idx["close"]>idx["es"])
    idx["time_ok"]=idx["time_ok"].fillna(False).astype(bool)
    return idx[["trade_date","time_ok"]]

def _build_signal_frame(df):
    df=df.copy(); df=normalize_columns(df); df=parse_trade_date(df); df=df.sort_values(by="trade_date",kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df); validate_required_columns(df)
    df["em"]=ema(df["close"],32)
    df["es"]=ema(df["close"],52)
    df["rf"]=rsi(df["close"],4)
    df["rs"]=rsi(df["close"],24)
    df["r1"]=df["close"].pct_change(1)
    df["r5"]=df["close"].pct_change(5)
    lb=np.minimum(df["open"],df["close"])
    df["ls"]=((lb-df["low"])/df["close"]).clip(0.0,0.2)
    df["vm"]=df["volume"].rolling(14,min_periods=14).mean()
    df["vr"]=(df["volume"]/df["vm"]).replace([np.inf,-np.inf],np.nan)
    raw=((50.0-df["rf"])/50.0).clip(-0.5,1.0)+0.5*df["ls"].clip(0.0,0.12)+0.6*(df["em"]/df["es"]-1.0).clip(-0.08,0.18)+0.3*(-df["r1"]).clip(-0.08,0.12)
    df["score"]=raw.replace([np.inf,-np.inf],np.nan).fillna(-1e9).astype(float)
    buy_cond=(df["em"]>=df["es"]*0.98) & (df["rf"]>32) & (df["rf"].shift(1)<=32) & (df["rf"]>df["rs"]) & (df["r5"]>-0.12) & ((df["ls"]>0.008) | (df["close"]>df["open"])) & (df["vr"]>0.85)
    sell_cond=buy_cond.shift(7,fill_value=False) | (df["rf"]>58) | (df["close"]<df["em"]) | (df["r1"]<-0.05)
    buy_cond=buy_cond.fillna(False); sell_cond=sell_cond.fillna(False)
    return apply_guardrails(df,buy_cond,sell_cond,STRATEGY_META["sort_spec"])

def _apply_panel(panel):
    ordered=panel.sort_values(["stock_code","trade_date"],kind="mergesort")
    results=[_build_signal_frame(group.copy()) for _,group in ordered.groupby("stock_code",sort=False)]
    if not results:
        empty=pd.Series(dtype=bool); out=ordered.iloc[0:0].copy(); out.attrs[PANEL_SORTED_ATTR]=True
        return empty,empty.copy(),out
    buy_raw=pd.concat([result[0] for result in results],ignore_index=True)
    sell_raw=pd.concat([result[1] for result in results],ignore_index=True)
    out=pd.concat([result[2] for result in results],ignore_index=True)
    out.attrs[PANEL_SORTED_ATTR]=True
    return buy_raw,sell_raw,out

def _compute_stock_features(panel):
    return _apply_panel(panel)[2]

def _compute_stock_signals(panel):
    return _apply_panel(panel)

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_stock_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_stock_signals)
    build_time_ok = staticmethod(build_time_ok)
