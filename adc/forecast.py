"""Forecasting: 30 and 90 day projections with a band and a backtest error.

The model is deliberately simple and stated in one sentence: a log-linear trend
plus day-of-week seasonality, fitted by least squares on the daily series. The
band comes from the model's own residuals, or from how wrong the model was when
it was re-fitted on older data and asked to predict days it had never seen
(rolling-origin backtest). Nothing here is a black box and no number is typed in.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

BAND_Z = 1.2816  # 80% interval for a normal error
MIN_TRAIN = 45
MAX_WINDOWS = 6


@dataclass
class Horizon:
    days: int
    total: float
    low: float
    high: float
    mape: float | None
    windows: int
    daily: pd.DataFrame = field(default_factory=pd.DataFrame)
    band_source: str = "model"
    sigma: float = 0.0


@dataclass
class Forecast:
    ok: bool = False
    reason: str = ""
    history: pd.DataFrame | None = None
    horizons: dict = field(default_factory=dict)
    orders: dict = field(default_factory=dict)
    method_ar: str = ""
    method_en: str = ""
    last_date: pd.Timestamp | None = None
    trend_pct_month: float | None = None
    zero_share: float = 0.0


def _dow_factors(values: np.ndarray, dates: pd.DatetimeIndex, window_days: int = 56) -> np.ndarray:
    """Multiplicative day-of-week factors from the most recent weeks."""
    if len(values) > window_days:
        tail = values[-window_days:]
        tail_dates = dates[-window_days:]
    else:
        tail = values
        tail_dates = dates
    weekday = tail_dates.weekday.to_numpy()
    table = pd.Series(tail).groupby(weekday).median()
    overall = float(np.median(tail)) if len(tail) else 0.0
    if overall <= 0:
        return np.ones(7)
    factors = (table / overall).reindex(range(7)).fillna(1.0)
    return np.clip(factors.to_numpy(dtype="float64"), 0.2, 5.0)


def _fit(series: pd.Series):
    dates = pd.DatetimeIndex(series.index)
    values = series.to_numpy(dtype="float64")
    factors = _dow_factors(values, dates)
    deseasonalised = values / factors[dates.weekday.to_numpy()]
    y = np.log1p(np.clip(deseasonalised, 0, None))
    t = (dates - dates[0]).days.to_numpy(dtype="float64")
    X = np.column_stack([np.ones(len(y)), t])
    if len(y) < 20:
        return None
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    sigma = float(np.sqrt(float(np.sum(resid ** 2)) / max(len(y) - 2, 1)))
    return coef, sigma, factors, dates[0], len(y)


def _predict(fit, future: pd.DatetimeIndex):
    coef, sigma, factors, origin, n_train = fit
    t = (future - origin).days.to_numpy(dtype="float64")
    level = coef[0] + coef[1] * t
    steps = np.arange(1, len(future) + 1, dtype="float64")
    spread = sigma * np.sqrt(1 + steps / max(n_train, 1))
    # expm1 of a log-space fit gives the median; the correction gives the mean,
    # which is what a revenue total needs.
    base = np.expm1(level) * np.exp(0.5 * spread ** 2)
    weekday = future.weekday.to_numpy()
    return base * factors[weekday], spread


def _daily_series(frame: pd.DataFrame, roles: dict, value: str) -> pd.Series | None:
    date_col = roles.get("date")
    if not date_col or date_col not in frame.columns:
        return None
    dates = pd.to_datetime(frame[date_col], errors="coerce")
    if value == "orders":
        order_col = roles.get("order")
        if not order_col or order_col not in frame.columns:
            return None
        base = frame[order_col]
        tmp = pd.DataFrame({"d": dates, "v": base}).dropna(subset=["d"])
        series = tmp.groupby(tmp["d"].dt.normalize())["v"].nunique().sort_index()
        return series.astype("float64")
    if "revenue" in roles and roles["revenue"] in frame.columns:
        revenue = pd.to_numeric(frame[roles["revenue"]], errors="coerce")
    elif roles.get("_derived_revenue"):
        revenue = (
            pd.to_numeric(frame[roles["quantity"]], errors="coerce")
            * pd.to_numeric(frame[roles["price"]], errors="coerce")
        )
    else:
        return None
    tmp = pd.DataFrame({"d": dates, "v": revenue}).dropna(subset=["d"])
    return tmp.groupby(tmp["d"].dt.normalize())["v"].sum().sort_index()


def _backtest(series: pd.Series, days: int) -> list[float]:
    errors: list[float] = []
    last = series.index.max()
    for step in range(MAX_WINDOWS):
        hold_end = last - pd.Timedelta(days=days * step)
        hold_start = hold_end - pd.Timedelta(days=days - 1)
        train = series[series.index < hold_start]
        actual_window = series[(series.index >= hold_start) & (series.index <= hold_end)]
        if len(train) < MIN_TRAIN or actual_window.empty:
            break
        future = pd.date_range(hold_start, hold_end, freq="D")
        fit = _fit(train)
        if fit is None:
            break
        point, _spread = _predict(fit, future)
        predicted_total = float(np.sum(point))
        actual_total = float(actual_window.sum())
        if actual_total > 0:
            errors.append((predicted_total - actual_total) / actual_total)
    return errors


def _project(series: pd.Series, days: int) -> Horizon | None:
    last = series.index.max()
    future = pd.date_range(last + pd.Timedelta(days=1), periods=days, freq="D")
    fit = _fit(series)
    if fit is None:
        return None
    point, spread = _predict(fit, future)
    sigma = fit[1]
    total = float(np.sum(point))
    low_daily = np.clip(point * np.exp(-BAND_Z * spread), 0, None)
    high_daily = point * np.exp(BAND_Z * spread)
    errors = _backtest(series, days)
    mape = float(np.mean(np.abs(errors)) * 100) if errors else None
    if len(errors) >= 3:
        low_q, high_q = np.percentile(errors, [10, 90])
        low = max(total * (1 + float(low_q)), 0.0)
        high = max(total * (1 + float(high_q)), total)
        band_source = "backtest"
    else:
        low = float(np.sum(low_daily))
        high = float(np.sum(high_daily))
        band_source = "model"
    daily = pd.DataFrame(
        {
            "date": future,
            "forecast": point,
            "low": low_daily,
            "high": high_daily,
        }
    )
    return Horizon(
        days=days,
        total=total,
        low=low,
        high=high,
        mape=mape,
        windows=len(errors),
        daily=daily,
        band_source=band_source,
        sigma=sigma,
    )


def _trend_per_month(series: pd.Series) -> float | None:
    fit = _fit(series)
    if fit is None:
        return None
    slope = float(fit[0][1])
    return float((np.exp(slope * 30) - 1) * 100)


def build(frame: pd.DataFrame, roles: dict, lang: str = "ar") -> Forecast:
    result = Forecast()
    series = _daily_series(frame, roles, "revenue")
    if series is None or len(series) < 30:
        result.reason = (
            "السلسلة الزمنية قصيرة: محتاج 30 يوم على الأقل عشان أعمل توقع."
            if lang == "ar" else
            "The time series is too short: at least 30 days are needed to forecast."
        )
        return result
    full_index = pd.date_range(series.index.min(), series.index.max(), freq="D")
    series = series.reindex(full_index, fill_value=0.0)
    result.zero_share = float((series <= 0).mean())
    if result.zero_share > 0.4:
        result.reason = (
            "أيام كتير في الملف بدون أي مبيعات، فالتوقع هيكون تخمين. ارفع فترة أطول أو أكمل البيانات."
            if lang == "ar" else
            "Too many days with no sales in the file, so a projection would be a guess."
        )
        return result

    horizons = {}
    for days in (30, 90):
        horizon = _project(series, days)
        if horizon is not None:
            horizons[days] = horizon
    if not horizons:
        result.reason = (
            "مش قادر يبني نموذج على السلسلة دي (بيانات قليلة أو بدون تغير)."
            if lang == "ar" else
            "Could not fit a model on this series (too little data or no variation)."
        )
        return result

    orders_series = _daily_series(frame, roles, "orders")
    orders = {}
    if orders_series is not None and len(orders_series) >= 30:
        orders_series = orders_series.reindex(full_index, fill_value=0.0)
        for days in (30, 90):
            horizon = _project(orders_series, days)
            if horizon is not None:
                orders[days] = horizon

    result.ok = True
    result.history = pd.DataFrame({"date": series.index, "value": series.to_numpy()})
    result.horizons = horizons
    result.orders = orders
    result.last_date = series.index.max()
    result.trend_pct_month = _trend_per_month(series)
    result.method_ar = (
        "اتجاه خطي على اللوجاريتم بعد فصل موسمية أيام الأسبوع، بأقل المربعات، على الإيراد اليومي. "
        "الشريط جاي من أخطاء النموذج نفسه لما اتعاد تدريبه على بيانات أقدم واتطلب منه يتوقع أيام مشافهاش."
    )
    result.method_en = (
        "Log-linear trend plus day-of-week seasonality, fitted by least squares on daily revenue. "
        "The band comes from the model's own errors when it was re-fitted on older data and asked to predict unseen days."
    )
    return result
