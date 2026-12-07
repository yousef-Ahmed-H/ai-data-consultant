"""Charts. Five decisions a business owner actually makes, five figures."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .kpis import Kpis
from .textutil import human_money, human_number

PRIMARY = "#0F766E"
ACCENT = "#14B8A6"
WARN = "#F59E0B"
BAD = "#DC2626"
COOL = "#6366F1"
PALETTE = [PRIMARY, ACCENT, WARN, COOL, "#8B5CF6", "#EC4899", "#0EA5E9", "#84CC16"]

FONT = "Noto Sans Arabic, Segoe UI, Tahoma, Arial, sans-serif"


def _style(fig: go.Figure, title: str, lang: str = "ar") -> go.Figure:
    fig.update_layout(
        title=dict(
            text=title,
            font=dict(size=17, family=FONT, color="#111827"),
            x=1.0 if lang == "ar" else 0.0,
            xanchor="right" if lang == "ar" else "left",
        ),
        font=dict(family=FONT, size=13, color="#374151"),
        template="plotly_white",
        margin=dict(l=60, r=30, t=60, b=50),
        height=340,
        showlegend=False,
        hoverlabel=dict(font=dict(family=FONT, size=13)),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False, linecolor="#E5E7EB", tickfont=dict(size=12))
    fig.update_yaxes(gridcolor="#F1F5F9", zeroline=False, tickfont=dict(size=12))
    return fig


def trend_figure(kpis: Kpis, lang: str = "ar") -> go.Figure | None:
    if kpis.monthly is None or kpis.monthly.empty:
        return None
    data = kpis.monthly.copy()
    fmt = "%m/%Y" if kpis.trend_freq == "MS" else "%d/%m/%Y"
    labels = data["date"].dt.strftime(fmt)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=labels,
            y=data["revenue"],
            mode="lines+markers",
            line=dict(color=PRIMARY, width=3, shape="spline", smoothing=0.6),
            marker=dict(size=7, color=PRIMARY, line=dict(color="white", width=2)),
            fill="tozeroy",
            fillcolor="rgba(15,118,110,0.08)",
            hovertemplate="%{x}<br>" + ("%{y:,.0f} ج.م" if lang == "ar" else "%{y:,.0f} EGP") + "<extra></extra>",
            name="الإيراد" if lang == "ar" else "Revenue",
        )
    )
    title = "الإيراد على مدار الوقت" if lang == "ar" else "Revenue over time"
    fig = _style(fig, title, lang)
    fig.update_yaxes(tickformat=",.0f")
    # Full dates do not fit on a phone: keep the ticks short and angled so they
    # never run into each other at 360 px.
    step = 1 if len(labels) <= 6 else 2
    short = data["date"].dt.strftime("%m/%y")
    fig.update_xaxes(
        tickmode="array",
        tickvals=list(labels[::step]),
        ticktext=list(short[::step]),
        tickangle=-30,
        tickfont=dict(size=10),
        automargin=True,
    )
    fig.update_layout(margin=dict(l=60, r=40, t=60, b=45))
    return fig


def top_products_figure(kpis: Kpis, lang: str = "ar", top: int = 7) -> go.Figure | None:
    if kpis.top_products is None or kpis.top_products.empty:
        return None
    data = kpis.top_products.head(top).iloc[::-1]
    fig = go.Figure(
        go.Bar(
            x=data["revenue"],
            y=data["name"].astype(str),
            orientation="h",
            marker=dict(color=ACCENT, line=dict(width=0)),
            text=[human_money(v, lang) for v in data["revenue"]],
            textposition="auto",
            cliponaxis=False,
            insidetextanchor="start",
            textfont=dict(family=FONT, size=11.5, color="#0F172A"),
            insidetextfont=dict(family=FONT, size=11.5, color="#FFFFFF"),
            hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>",
        )
    )
    title = "أفضل المنتجات بالإيراد" if lang == "ar" else "Top products by revenue"
    fig = _style(fig, title, lang)
    fig.update_layout(margin=dict(l=150, r=34, t=60, b=40))
    fig.update_xaxes(tickformat=",.0f", showgrid=True, gridcolor="#F1F5F9",
                     range=[0, float(data["revenue"].max()) * 1.16])
    fig.update_yaxes(showgrid=False, tickfont=dict(size=12))
    return fig


def distribution_figure(frame: pd.DataFrame, column: str, lang: str = "ar") -> go.Figure | None:
    series = pd.to_numeric(frame[column], errors="coerce").dropna()
    if series.empty:
        return None
    series = series[(series > series.quantile(0.001)) & (series < series.quantile(0.999))]
    if series.empty:
        return None
    fig = go.Figure(
        go.Histogram(
            x=series,
            nbinsx=40,
            marker=dict(color=COOL, line=dict(width=0.5, color="white")),
            opacity=0.85,
            hovertemplate="%{x:,.0f}<br>%{y} " + ("صف" if lang == "ar" else "rows") + "<extra></extra>",
        )
    )
    title = (
        f"توزيع «{column}» — أكتر قيمة متكررة"
        if lang == "ar"
        else f"Distribution of \"{column}\""
    )
    fig = _style(fig, title, lang)
    fig.update_layout(bargap=0.05)
    fig.update_xaxes(tickformat=",.0f")
    return fig


def pareto_figure(kpis: Kpis, lang: str = "ar", top: int = 8) -> go.Figure | None:
    if kpis.top_products is None or kpis.top_products.empty or len(kpis.top_products) < 3:
        return None
    data = kpis.top_products.head(top).copy()
    total = data["revenue"].sum()
    if not total:
        return None
    data["cum"] = data["revenue"].cumsum() / total * 100
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=data["name"].astype(str),
            y=data["revenue"],
            marker=dict(color=PRIMARY, opacity=0.85),
            name="الإيراد" if lang == "ar" else "Revenue",
            hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=data["name"].astype(str),
            y=data["cum"],
            mode="lines+markers",
            yaxis="y2",
            line=dict(color=WARN, width=2.5),
            marker=dict(size=6, color=WARN),
            name="تراكمي %" if lang == "ar" else "Cumulative %",
            hovertemplate="%{y:.1f}%<extra></extra>",
        )
    )
    title = "تحليل باريتو: مين بيعمل الإيراد فعلاً" if lang == "ar" else "Pareto: where the revenue comes from"
    fig = _style(fig, title, lang)
    fig.update_layout(
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(size=12)),
        yaxis2=dict(overlaying="y", side="right", range=[0, 105], ticksuffix="%", showgrid=False),
        margin=dict(l=60, r=60, t=80, b=90),
    )
    fig.update_xaxes(tickangle=-25, tickfont=dict(size=11))
    fig.update_yaxes(tickformat=",.0f")
    return fig


def correlation_figure(frame: pd.DataFrame, lang: str = "ar", max_cols: int = 8) -> go.Figure | None:
    numeric = frame.select_dtypes(include=[np.number])
    numeric = numeric.loc[:, numeric.notna().sum() > len(frame) * 0.5]
    numeric = numeric.dropna(axis=1, how="all")
    if numeric.shape[1] < 2:
        return None
    # Drop columns that are constant, they only add empty rows to the matrix.
    numeric = numeric.loc[:, numeric.std(numeric_only=True) > 0]
    if numeric.shape[1] < 2:
        return None
    if numeric.shape[1] > max_cols:
        numeric = numeric.iloc[:, :max_cols]
    corr = numeric.corr(numeric_only=True).round(2)
    fig = go.Figure(
        go.Heatmap(
            z=corr.values,
            x=[str(c) for c in corr.columns],
            y=[str(c) for c in corr.index],
            colorscale=[[0, "#DC2626"], [0.5, "#F8FAFC"], [1, "#0F766E"]],
            zmin=-1,
            zmax=1,
            text=corr.values,
            texttemplate="%{text}",
            textfont=dict(size=11, family=FONT),
            hovertemplate="%{y} × %{x}<br>%{z}<extra></extra>",
            colorbar=dict(thickness=12, len=0.8),
        )
    )
    title = "العلاقة بين الأرقام (ارتباط)" if lang == "ar" else "Correlation between numeric columns"
    fig = _style(fig, title, lang)
    fig.update_layout(height=380, margin=dict(l=110, r=40, t=60, b=90))
    fig.update_xaxes(tickangle=-30, tickfont=dict(size=11))
    return fig


def regions_figure(kpis: Kpis, lang: str = "ar", top: int = 8) -> go.Figure | None:
    if kpis.regions is None or kpis.regions.empty or len(kpis.regions) < 2:
        return None
    data = kpis.regions.head(top)
    fig = go.Figure(
        go.Bar(
            x=data["name"].astype(str),
            y=data["revenue"],
            marker=dict(color=COOL, opacity=0.9),
            hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>",
        )
    )
    title = "الإيراد حسب المحافظة" if lang == "ar" else "Revenue by region"
    fig = _style(fig, title, lang)
    fig.update_layout(margin=dict(l=60, r=30, t=60, b=80))
    fig.update_yaxes(tickformat=",.0f")
    fig.update_xaxes(tickangle=-20, tickfont=dict(size=11))
    return fig


def customers_figure(kpis: Kpis, lang: str = "ar") -> go.Figure | None:
    if kpis.top_customers is None or kpis.top_customers.empty:
        return None
    data = kpis.top_customers.iloc[::-1]
    fig = go.Figure(
        go.Bar(
            x=data["revenue"],
            y=data["name"].astype(str),
            orientation="h",
            marker=dict(color=WARN, opacity=0.9),
            text=[human_number(v, lang) for v in data["revenue"]],
            textposition="auto",
            cliponaxis=False,
            textfont=dict(family=FONT, size=12),
            hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>",
        )
    )
    title = "أكبر العملاء" if lang == "ar" else "Top customers"
    fig = _style(fig, title, lang)
    fig.update_layout(margin=dict(l=150, r=90, t=60, b=40))
    fig.update_xaxes(tickformat=",.0f", showgrid=True, gridcolor="#F1F5F9")
    return fig


def _arabic_month_ticks(figure: go.Figure, dates: pd.Series, lang: str, count: int = 6) -> None:
    if lang != "ar" or len(dates) == 0:
        return
    months = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
              "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
    positions = np.linspace(0, len(dates) - 1, min(count, len(dates))).astype(int)
    values, labels = [], []
    for position in positions:
        stamp = pd.Timestamp(dates.iloc[position])
        values.append(dates.iloc[position])
        labels.append(f"{stamp.day} {months[stamp.month - 1]}")
    figure.update_xaxes(tickmode="array", tickvals=values, ticktext=labels)


def forecast_figure(forecast, days: int, lang: str = "ar") -> go.Figure | None:
    """History, the projection, and the error band around it.

    The band is the same point forecast scaled by the horizon's low and high, so
    the line sits in the middle of it, every series shares one scale, and the
    day-of-week shape is identical on both edges.
    """
    horizon = forecast.horizons.get(days)
    if horizon is None or forecast.history is None or forecast.history.empty:
        return None
    history = forecast.history.tail(120)
    point = horizon.daily["forecast"]
    total = float(horizon.total) or 1.0
    low_band = point * (float(horizon.low) / total)
    high_band = point * (float(horizon.high) / total)

    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=history["date"],
            y=history["value"],
            mode="lines",
            name="الإيراد الفعلي" if lang == "ar" else "Actual",
            line=dict(color="#94A3B8", width=1.6),
        )
    )
    figure.add_trace(
        go.Scatter(
            x=horizon.daily["date"],
            y=high_band,
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=horizon.daily["date"],
            y=low_band,
            mode="lines",
            line=dict(width=0),
            fill="tonexty",
            fillcolor="rgba(20,184,166,0.20)",
            name="المدى المتوقع" if lang == "ar" else "Expected range",
            hoverinfo="skip",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=horizon.daily["date"],
            y=point,
            mode="lines",
            name="التوقع" if lang == "ar" else "Forecast",
            line=dict(color=PRIMARY, width=2.6, dash="dot"),
        )
    )
    title = f"توقع {days} يوم" if lang == "ar" else f"{days}-day projection"
    figure = _style(figure, title, lang)
    figure.update_layout(showlegend=True, legend=dict(orientation="h", y=1.12, x=0))
    combined = pd.concat([history["date"], horizon.daily["date"]], ignore_index=True)
    _arabic_month_ticks(figure, combined, lang)
    return figure


def scenario_figure(scenario, lang: str = "ar") -> go.Figure | None:
    """Before and after, revenue and profit, for one scenario."""
    labels = (
        ["الإيراد", "الربح"] if lang == "ar" else ["Revenue", "Profit"]
    )
    before = [scenario.before.get("revenue", 0), scenario.before.get("profit", 0)]
    after = [scenario.after.get("revenue", 0), scenario.after.get("profit", 0)]
    figure = go.Figure()
    figure.add_trace(
        go.Bar(
            x=labels,
            y=before,
            name="دلوقتي" if lang == "ar" else "Now",
            marker_color="#CBD5E1",
            text=[human_money(value, lang) for value in before],
            textposition="outside",
        )
    )
    figure.add_trace(
        go.Bar(
            x=labels,
            y=after,
            name="بعد السيناريو" if lang == "ar" else "After",
            marker_color=PRIMARY,
            text=[human_money(value, lang) for value in after],
            textposition="outside",
        )
    )
    figure = _style(figure, scenario.title, lang)
    figure.update_layout(barmode="group", showlegend=True, legend=dict(orientation="h", y=1.12, x=0), height=320)
    return figure
