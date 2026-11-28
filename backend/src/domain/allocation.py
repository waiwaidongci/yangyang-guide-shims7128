"""把整车整包垫片在多个工地间分配。

两种模型（Huber 与 OLS）各视为一种整车情形：先让较坏情形的总缺片最少，
再保住最多的未提货旧单，最后让占用的包数最少（余包留车）。
已提货的包数算在原工地，从该工地的需求中扣除。
"""

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

SOLVER_OPTIONS = {"mip_rel_gap": 0.0, "time_limit": 30.0}
MAX_TRUCK_PACKS = 100_000


def _check_inputs(sites: list[dict], old_orders: list[dict], truck_packs: int, pack_size: int) -> None:
    if type(truck_packs) is not int or not 1 <= truck_packs <= MAX_TRUCK_PACKS:
        raise ValueError(f"整车包数必须是 1 到 {MAX_TRUCK_PACKS} 之间的整数。")
    if type(pack_size) is not int or pack_size < 1:
        raise ValueError("供应商整包片数必须是正整数。")
    seen = set()
    for site in sites:
        if site["site_id"] in seen:
            raise ValueError(f"工地 {site['site_id']} 的需求重复。")
        seen.add(site["site_id"])
        for key in ("huber_required_pieces", "ols_required_pieces", "picked_packs"):
            if type(site[key]) is not int or site[key] < 0:
                raise ValueError(f"工地 {site['site_id']} 的 {key} 必须是非负整数。")
    order_ids = set()
    for order in old_orders:
        if order["id"] in order_ids:
            raise ValueError(f"旧单 {order['id']} 重复。")
        order_ids.add(order["id"])
        if order["site_id"] not in seen:
            raise ValueError(f"旧单 {order['id']} 的工地 {order['site_id']} 不在本次分配范围。")
        if type(order["remaining_packs"]) is not int or order["remaining_packs"] < 1:
            raise ValueError(f"旧单 {order['id']} 的未提包数必须是正整数。")


def _solve(c, integrality, lb, ub, constraints):
    result = milp(c, integrality=integrality, bounds=Bounds(lb, ub), constraints=constraints,
                  options=SOLVER_OPTIONS)
    if result.status != 0:
        raise ValueError("整车分配求解失败，请核对需求与整车包数。")
    return result


def _min_worse_shortage(remaining: np.ndarray, truck_packs: int, pack_size: int) -> int:
    """第一种情形目标：较坏情形的总缺片（两种模型总缺片的较大者）最小。"""
    count = len(remaining)
    width = 3 * count + 1  # x | shortage_huber | shortage_ols | worse
    objective = np.zeros(width)
    objective[-1] = 1.0
    integrality = np.zeros(width)
    integrality[:count] = 1
    lower = np.zeros(width)
    upper = np.full(width, np.inf)
    upper[:count] = truck_packs
    rows = lil_matrix((2 * count + 3, width))
    for index in range(count):
        rows[index, index] = pack_size
        rows[index, count + index] = 1.0
        rows[count + index, index] = pack_size
        rows[count + index, 2 * count + index] = 1.0
    rows[2 * count, count:2 * count] = 1.0
    rows[2 * count, 3 * count] = -1.0
    rows[2 * count + 1, 2 * count:3 * count] = 1.0
    rows[2 * count + 1, 3 * count] = -1.0
    rows[2 * count + 2, :count] = 1.0
    constraints = LinearConstraint(
        rows.tocsr(),
        lb=np.concatenate([remaining[:, 0], remaining[:, 1], [-np.inf, -np.inf, -np.inf]]),
        ub=np.concatenate([np.full(2 * count, np.inf), [0.0, 0.0, float(truck_packs)]]),
    )
    result = _solve(objective, integrality, lower, upper, constraints)
    return int(round(result.fun))


def _best_preserved(remaining: np.ndarray, truck_packs: int, pack_size: int,
                    worse_shortage: int, grouped: list[list[tuple[int, int]]]) -> np.ndarray:
    """第二种情形目标：缺片不劣于最优的前提下，保住的未提货旧单最多，再令占用包数最少。"""
    count = len(remaining)
    chain = []  # 每个工地按未提包数升序的旧单累计包数，保住前序单才能保住后序单
    for site_index, orders in enumerate(grouped):
        cumulative = 0
        for _, packs in orders:
            cumulative += packs
            chain.append((site_index, cumulative))
    links = len(chain)
    width = 3 * count + links  # x | shortage_huber | shortage_ols | preserved flags
    objective = np.zeros(width)
    objective[:count] = 1.0
    objective[3 * count:] = -(truck_packs + 1.0)  # 一单的分量超过任何省包收益
    integrality = np.zeros(width)
    integrality[:count] = 1
    integrality[3 * count:] = 1
    lower = np.zeros(width)
    upper = np.full(width, np.inf)
    upper[:count] = truck_packs
    upper[3 * count:] = 1.0
    rows = lil_matrix((2 * count + 3 + links, width))
    for index in range(count):
        rows[index, index] = pack_size
        rows[index, count + index] = 1.0
        rows[count + index, index] = pack_size
        rows[count + index, 2 * count + index] = 1.0
    rows[2 * count, count:2 * count] = 1.0
    rows[2 * count + 1, 2 * count:3 * count] = 1.0
    rows[2 * count + 2, :count] = 1.0
    for offset, (site_index, cumulative) in enumerate(chain):
        rows[2 * count + 3 + offset, site_index] = -1.0
        rows[2 * count + 3 + offset, 3 * count + offset] = cumulative
    constraints = LinearConstraint(
        rows.tocsr(),
        lb=np.concatenate([remaining[:, 0], remaining[:, 1], np.full(3 + links, -np.inf)]),
        ub=np.concatenate([np.full(2 * count, np.inf),
                           [float(worse_shortage), float(worse_shortage), float(truck_packs)],
                           np.zeros(links)]),
    )
    result = _solve(objective, integrality, lower, upper, constraints)
    return np.rint(result.x[:count]).astype(int)


def allocate_truck(sites: list[dict], old_orders: list[dict], truck_packs: int, pack_size: int) -> dict:
    """返回每个工地分到的整包数、保住的旧单和结算指标。"""
    _check_inputs(sites, old_orders, truck_packs, pack_size)
    ordered_sites = sorted(sites, key=lambda site: site["site_id"])
    if not ordered_sites:
        return {"allocation": {}, "preserved_order_ids": [],
                "summary": {"truck_packs": truck_packs, "pack_size": pack_size, "allocated_packs": 0,
                            "leftover_packs": truck_packs, "huber_shortage_pieces": 0,
                            "ols_shortage_pieces": 0, "worse_shortage_pieces": 0, "preserved_order_count": 0}}
    remaining = np.array([
        [max(0, site["huber_required_pieces"] - site["picked_packs"] * pack_size),
         max(0, site["ols_required_pieces"] - site["picked_packs"] * pack_size)]
        for site in ordered_sites
    ])
    grouped = []
    for site in ordered_sites:
        orders = [order for order in old_orders if order["site_id"] == site["site_id"]]
        grouped.append(sorted(((order["id"], order["remaining_packs"]) for order in orders),
                              key=lambda item: (item[1], item[0])))
    worse_shortage = _min_worse_shortage(remaining, truck_packs, pack_size)
    packs = _best_preserved(remaining, truck_packs, pack_size, worse_shortage, grouped)

    # 用纯 Python 按最终整数解重算全部指标，保证账面与求解器精度无关。
    allocation = {site["site_id"]: int(count) for site, count in zip(ordered_sites, packs, strict=True) if count > 0}
    shortage = np.maximum(0, remaining - packs[:, None] * pack_size).sum(axis=0)
    preserved = []
    for site, orders in zip(ordered_sites, grouped, strict=True):
        budget = allocation.get(site["site_id"], 0)
        cumulative = 0
        for order_id, packs_needed in orders:
            if cumulative + packs_needed <= budget:
                cumulative += packs_needed
                preserved.append(order_id)
    used = int(packs.sum())
    return {
        "allocation": allocation,
        "preserved_order_ids": preserved,
        "summary": {
            "truck_packs": truck_packs,
            "pack_size": pack_size,
            "allocated_packs": used,
            "leftover_packs": truck_packs - used,
            "huber_shortage_pieces": int(shortage[0]),
            "ols_shortage_pieces": int(shortage[1]),
            "worse_shortage_pieces": int(max(shortage)),
            "preserved_order_count": len(preserved),
        },
    }
