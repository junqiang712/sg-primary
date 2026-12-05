"""轻量几何工具（只用 numpy，不依赖 shapely/geopandas）。

新加坡范围很小，用以 (1.35N, 103.82E) 为中心的等距平面投影把经纬度换算成米，
在 2km 尺度上误差远小于 1 米，足够用于"1km / 2km"判断。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

LAT0, LON0 = 1.35, 103.82
M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians(LAT0))


def to_xy(lon, lat):
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    return (lon - LON0) * M_PER_DEG_LON, (lat - LAT0) * M_PER_DEG_LAT


def to_lonlat(x, y):
    return np.asarray(x) / M_PER_DEG_LON + LON0, np.asarray(y) / M_PER_DEG_LAT + LAT0


def rings_of(geom: dict) -> list[list[np.ndarray]]:
    """返回 [polygon][ring] → (n,2) 经纬度数组；第 0 个 ring 是外轮廓。"""
    if geom["type"] == "Polygon":
        polys = [geom["coordinates"]]
    elif geom["type"] == "MultiPolygon":
        polys = geom["coordinates"]
    else:
        raise ValueError(geom["type"])
    return [[np.asarray(r, dtype=float)[:, :2] for r in poly] for poly in polys]


def centroid(geom: dict) -> tuple[float, float]:
    """面积加权质心（经纬度）。"""
    tot_a, cx, cy = 0.0, 0.0, 0.0
    for poly in rings_of(geom):
        r = poly[0]
        x, y = to_xy(r[:, 0], r[:, 1])
        a = x[:-1] * y[1:] - x[1:] * y[:-1]
        A = a.sum() / 2
        if abs(A) < 1e-9:
            continue
        cx += ((x[:-1] + x[1:]) * a).sum() / 6
        cy += ((y[:-1] + y[1:]) * a).sum() / 6
        tot_a += A
    if tot_a == 0:
        r = rings_of(geom)[0][0]
        return float(r[:, 0].mean()), float(r[:, 1].mean())
    lon, lat = to_lonlat(cx / tot_a, cy / tot_a)
    return float(lon), float(lat)


def points_in_polygon(px, py, geom: dict) -> np.ndarray:
    """射线法；px/py 为米制坐标数组。支持洞和多多边形。"""
    px = np.asarray(px)
    py = np.asarray(py)
    inside = np.zeros(px.shape, dtype=bool)
    for poly in rings_of(geom):
        in_poly = np.zeros(px.shape, dtype=bool)
        for k, ring in enumerate(poly):
            x, y = to_xy(ring[:, 0], ring[:, 1])
            x1, y1, x2, y2 = x[:-1], y[:-1], x[1:], y[1:]
            c = np.zeros(px.shape, dtype=bool)
            for a, b, c2, d in zip(x1, y1, x2, y2):
                cond = ((b > py) != (d > py)) & (px < (c2 - a) * (py - b) / ((d - b) + 1e-12) + a)
                c ^= cond
            in_poly = in_poly & ~c if k > 0 else c  # 洞
        inside |= in_poly
    return inside


def dist_to_polygon(px, py, geom: dict) -> np.ndarray:
    """点到多边形的距离（米）；在多边形内部为 0。"""
    px = np.asarray(px, dtype=float)
    py = np.asarray(py, dtype=float)
    best = np.full(px.shape, np.inf)
    for poly in rings_of(geom):
        for ring in poly:
            x, y = to_xy(ring[:, 0], ring[:, 1])
            ax, ay, bx, by = x[:-1], y[:-1], x[1:], y[1:]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy + 1e-12
            # 广播：点 × 线段
            t = ((px[:, None] - ax) * dx + (py[:, None] - ay) * dy) / L2
            t = np.clip(t, 0, 1)
            qx, qy = ax + t * dx, ay + t * dy
            d = np.sqrt((px[:, None] - qx) ** 2 + (py[:, None] - qy) ** 2).min(axis=1)
            best = np.minimum(best, d)
    best[points_in_polygon(px, py, geom)] = 0.0
    return best


def load_features(path: Path) -> list[dict]:
    return json.loads(Path(path).read_text())["features"]


def assign_polygons(lon, lat, features: list[dict], key) -> list:
    """给每个点分配所在多边形的属性（key(props)）；先用外包框粗筛。"""
    px, py = to_xy(lon, lat)
    out = [None] * len(px)
    todo = np.ones(len(px), dtype=bool)
    for f in features:
        rs = rings_of(f["geometry"])
        allpts = np.vstack([r[0] for r in rs])
        bx, by = to_xy(allpts[:, 0], allpts[:, 1])
        cand = todo & (px >= bx.min()) & (px <= bx.max()) & (py >= by.min()) & (py <= by.max())
        idx = np.where(cand)[0]
        if len(idx) == 0:
            continue
        hit = points_in_polygon(px[idx], py[idx], f["geometry"])
        for i in idx[hit]:
            out[i] = key(f["properties"])
            todo[i] = False
    return out
