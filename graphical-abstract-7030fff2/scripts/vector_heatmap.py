"""Editable heatmap cells. Row indices count data records from 1, excluding headers."""
from collections import Counter
import math

def draw_heatmap(fig, ax, rows, columns, spec, x_col, y_col, group_col, bind_element, skipped_rows, tick_pt, base_pt):
    import matplotlib.pyplot as plt
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize
    from matplotlib.patches import Rectangle

    def clean(item):
        return "" if item is None or (isinstance(item, float) and math.isnan(item)) else str(item).strip()

    def labels(items, custom=None):
        actual = list(dict.fromkeys(clean(v) for v in items if clean(v)))
        if not custom:
            return actual
        requested = [clean(v) for v in custom]
        if Counter(requested) != Counter(actual):
            raise ValueError("Category order must contain every distinct label exactly once.")
        return requested

    wide = spec.get("row_col")
    metric = spec.get("value_col") or spec.get("z_col")
    legacy = not wide and not metric and group_col
    if wide:
        row_key = wide
        xs = list(spec.get("value_cols") or [c for c in columns if c != wide])
        if len(set(xs)) != len(xs):
            raise ValueError("Duplicate heatmap value columns.")
        required = [row_key, *xs]
    else:
        row_key, metric = (group_col, y_col) if legacy else (y_col, metric)
        required = [x_col, row_key, metric]
        if not all(required) or len(set(required)) != 3:
            raise ValueError("Heatmap needs x_col, y_col, value_col or x_col, group_col, y_col.")
        if group_col and not legacy and group_col != row_key:
            raise ValueError("Conflicting row dimensions. Use exactly one row key.")
    if any(k not in columns for k in required):
        raise ValueError(f"Heatmap fields {required} do not match source columns {columns}")
    if not wide:
        xs = labels((r.get(x_col) for r in rows), spec.get("category_order"))
    ys = labels((r.get(row_key) for r in rows), spec.get("row_order"))
    observed, coords, by_row = {}, set(), {}
    for rid, r in enumerate(rows, 1):
        y = clean(r.get(row_key))
        if wide and y in by_row:
            raise ValueError(f"Multiple wide rows named {y!r}. Resolve before plotting.")
        by_row[y] = rid
        for x in (xs if wide else [clean(r.get(x_col))]):
            if not x or not y:
                skipped_rows.append({"row_index":rid, "reason":"missing coordinate"})
                continue
            if (y,x) in coords:
                raise ValueError(f"Duplicate heatmap cell {(y,x)}. Aggregate explicitly with evidence.")
            coords.add((y,x))
            field = x if wide else metric
            try:
                value = float(r.get(field))
            except (ValueError, TypeError):
                value = math.nan
            if not math.isfinite(value):
                skipped_rows.append({"row_index":rid, "column":field, "reason":"missing or nonnumeric"})
                continue
            observed[y,x] = (value,rid)
    if not observed:
        raise ValueError("No finite heatmap values.")
    values = [v for v,_ in observed.values()]
    lo, hi = min(values), max(values)
    if hi == lo:
        margin = max(abs(lo)*.01, 1e-6)
        lo,hi = lo-margin,hi+margin
    norm = Normalize(lo,hi)
    cmap = plt.get_cmap(spec.get("cmap") or ("RdBu_r" if min(values)<0<max(values) else "viridis"))
    missing = []
    for i,y in enumerate(ys):
        for j,x in enumerate(xs):
            if (y,x) not in observed:
                missing.append({"row":y, "column":x})
                ax.add_patch(Rectangle((j-.5,i-.5),1,1,facecolor="#F1F5F9",edgecolor="white"))
                ax.text(j,i,"NA",color="#475569",ha="center",va="center",fontsize=tick_pt)
                continue
            v, rid = observed[y,x]
            color = cmap(norm(v))
            cell = Rectangle((j-.5,i-.5),1,1,facecolor=color,edgecolor="white",linewidth=.8)
            cell.set_gid(bind_element(f"cell-r{rid}-c{j+1}", rid, dict(row_label=y,col_label=x,
                value=v,value_col=x if wide else metric,row_col=row_key)))
            ax.add_patch(cell)
            lum = sum(w*k for w,k in zip((.299,.587,.114),color))
            ax.text(j,i,format(v,".8g"),ha="center",va="center",fontsize=max(6.2,tick_pt-.5),
                    color="white" if lum<.5 else "#0F172A",fontweight="bold")
    ax.set_xlim(-.5,len(xs)-.5)
    ax.set_ylim(len(ys)-.5,-.5)
    cb = fig.colorbar(ScalarMappable(norm=norm,cmap=cmap),ax=ax,pad=.02)
    if cb.solids is not None:
        cb.solids.set_rasterized(False)
    cb.ax.set_gid("colorbar-axis")
    value_title = spec.get("cbar_label") or spec.get("value_label") or (spec.get("y_label") if legacy else None) or metric or "Value"
    cb.set_label(value_title,fontsize=tick_pt,fontweight="bold")
    ax.set_xticks(range(len(xs)))
    ax.set_xticklabels(xs,fontsize=tick_pt,rotation=24 if len(xs)>5 else 0)
    ax.set_yticks(range(len(ys)))
    ax.set_yticklabels(ys,fontsize=tick_pt)
    ax.set_xlabel(spec.get("x_label") or ("" if wide else x_col),fontsize=base_pt,fontweight="bold")
    ax.set_ylabel(spec.get("row_label") or (spec.get("y_label") if not legacy else None) or row_key,
                  fontsize=base_pt,fontweight="bold")
    return dict(rows=ys,columns=xs,missing_cells=missing,value_col=metric,
                scale=dict(min=lo,max=hi,cmap=cmap.name,title=value_title))

def check_legend(ax, expected):
    legend = ax.get_legend()
    if legend is None:
        return None if len(expected)<2 else False
    names = [text.get_text() for text in legend.get_texts()]
    return bool(expected) and Counter(names)==Counter(expected) and len(names)==len(set(names))
