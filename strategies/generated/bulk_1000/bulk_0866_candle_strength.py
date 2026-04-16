from __future__ import annotations
from strategies.factory import create_strategy_class
import numpy as np
import pandas as pd
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_no_duplicate_dates, validate_required_columns
from core.market_timing import _should_apply_timing_in_trade_func, apply_timing_filter, read_index_cached
from strategies.templates.guardrails import apply_guardrails

"""Auto-generated bulk strategy 866: candle strength."""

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

STRATEGY_META={"sort_spec":["-score"],"use_index_timing":False,"use_board_timing":False,"board_index_codes":[],"require_board_member":False,"portfolio_num_j":4,"portfolio_num_i":1,"generated_batch":"bulk_1000","generated_family":"candle_strength","generated_ordinal":866}

def build_time_ok(stock_code):
    from config import get_config
    from data import compute_trade_date_offset
    cfg=get_config(); sd=str(cfg.backtest.start_time); ed=str(cfg.backtest.end_time); off=int(getattr(cfg.backtest,"offset_days",0) or 0)
    if off>0:
        sd,ed=compute_trade_date_offset(sd,ed,off,exchange=cfg.tushare.exchange,cal_start=cfg.tushare.trade_cal_start,cal_end=cfg.tushare.trade_cal_end,allow_clamp=True,stock_code=stock_code)
    idx=read_index_cached("000300.SH",pd.DataFrame(),start_date=sd,end_date=ed,columns=["trade_date","close","open","high","low","volume","amount"])
    if idx is None or idx.empty: raise ValueError("index data empty")
    idx=idx.copy(); idx["trade_date"]=pd.to_datetime(idx["trade_date"],errors="raise").dt.normalize(); idx=idx.sort_values("trade_date",kind="mergesort").reset_index(drop=True); idx["close"]=pd.to_numeric(idx["close"],errors="raise")
    idx["ef"]=idx["close"].ewm(span=11,adjust=False,min_periods=11).mean()
    idx["es"]=idx["close"].ewm(span=34,adjust=False,min_periods=34).mean()
    idx["time_ok"]=(idx["ef"]>idx["es"]) & (idx["close"]>idx["es"])
    idx["time_ok"]=idx["time_ok"].fillna(False).astype(bool)
    return idx[["trade_date","time_ok"]]

def trade_function(df):
    df=df.copy(); df=normalize_columns(df); df=parse_trade_date(df); df=df.sort_values(by="trade_date",kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df); validate_required_columns(df)
    df["em"]=ema(df["close"],21)
    df["es"]=ema(df["close"],46)
    pr=(df["high"]-df["low"]).replace(0.0,np.nan)
    us=(df["high"]-df[["open","close"]].max(axis=1)).clip(lower=0.0)
    df["cp"]=((df["close"]-df["low"])/pr).clip(0.0,1.0)
    df["br"]=((df["close"]-df["open"]).abs()/pr).clip(0.0,1.0)
    df["up"]=(us/pr).clip(0.0,1.0)
    df["gap"]=df["open"]/df["close"].shift(1)-1.0
    df["r1"]=df["close"].pct_change(1)
    df["r20"]=df["close"].pct_change(20)
    df["vm"]=df["volume"].rolling(19,min_periods=19).mean()
    df["vr"]=(df["volume"]/df["vm"]).replace([np.inf,-np.inf],np.nan)
    raw=df["cp"].clip(0.0,1.0)+0.5*df["br"].clip(0.0,1.0)+0.8*(df["em"]/df["es"]-1.0).clip(-0.08,0.18)+0.3*(df["vr"]-1.0).clip(-0.5,1.5)-0.8*(df["up"].clip(0.0,0.5)+df["gap"].abs().clip(0.0,0.05))
    df["score"]=raw.replace([np.inf,-np.inf],np.nan).fillna(-1e9).astype(float)
    if STRATEGY_META.get("use_index_timing") and _should_apply_timing_in_trade_func():
        time_ok=apply_timing_filter(df,build_time_ok=build_time_ok,use_index_timing=True,apply_filter=True)
    else:
        time_ok=pd.Series(True,index=df.index)
    buy_cond=(df["em"]>df["es"]) & (df["r20"]>0.02) & (df["cp"]>0.71) & (df["br"]>0.24) & (df["up"]<0.22) & df["vr"].between(0.95,2.5) & df["gap"].between(-0.02,0.04)
    sell_cond=buy_cond.shift(3).fillna(False) | (df["close"]<df["em"]) | (df["cp"]<0.35) | (df["r1"]<-0.045)
    buy_cond=buy_cond.fillna(False) & time_ok.fillna(False); sell_cond=sell_cond.fillna(False)
    df=apply_guardrails(df,buy_cond,sell_cond,STRATEGY_META["sort_spec"])
    return df

Strategy=create_strategy_class(trade_function=trade_function,strategy_meta=STRATEGY_META,build_time_ok=build_time_ok)
