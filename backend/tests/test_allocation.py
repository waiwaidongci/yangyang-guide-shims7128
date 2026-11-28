"""整车分配的领域规则：较坏情形总缺片最少，再保住最多未提货旧单，最后占用包数最少。"""

import itertools
import random

from src.domain.allocation import allocate_truck


def brute_force(sites, old_orders, truck_packs, pack_size):
    best = None
    count = len(sites)
    for packs in itertools.product(range(truck_packs + 1), repeat=count):
        if sum(packs) > truck_packs:
            continue
        shortage = [0, 0]
        for index, site in enumerate(sites):
            for model, key in enumerate(('huber_required_pieces', 'ols_required_pieces')):
                remaining = max(0, site[key] - site['picked_packs'] * pack_size)
                shortage[model] += max(0, remaining - packs[index] * pack_size)
        preserved = 0
        for index, site in enumerate(sites):
            cumulative = 0
            orders = sorted((order for order in old_orders if order['site_id'] == site['site_id']),
                            key=lambda order: (order['remaining_packs'], order['id']))
            for order in orders:
                if cumulative + order['remaining_packs'] <= packs[index]:
                    cumulative += order['remaining_packs']
                    preserved += 1
        key = (max(shortage), -preserved, sum(packs))
        if best is None or key < best:
            best = key
    return best


def test_matches_brute_force_on_small_cases():
    rng = random.Random(20261128)
    for _ in range(120):
        count = rng.randint(1, 4)
        truck_packs = rng.randint(1, 7)
        pack_size = rng.randint(1, 4)
        sites = [{'site_id': f'S{index}',
                  'huber_required_pieces': rng.randint(0, 15),
                  'ols_required_pieces': rng.randint(0, 15),
                  'picked_packs': rng.randint(0, 2)} for index in range(count)]
        old_orders = []
        for site in sites:
            for _ in range(rng.randint(0, 3)):
                old_orders.append({'id': len(old_orders) + 1, 'site_id': site['site_id'],
                                   'remaining_packs': rng.randint(1, 4)})
        result = allocate_truck(sites, old_orders, truck_packs, pack_size)
        worse, neg_preserved, used = brute_force(sites, old_orders, truck_packs, pack_size)
        summary = result['summary']
        assert summary['worse_shortage_pieces'] == worse
        assert summary['preserved_order_count'] == -neg_preserved
        assert summary['allocated_packs'] == used
        assert summary['preserved_order_count'] == len(result['preserved_order_ids'])
        assert summary['leftover_packs'] == truck_packs - summary['allocated_packs']


def test_worse_scenario_is_minimized_not_the_sum():
    # 贪心逐包压当前最大缺片会在第二包压错工地，最优应把缺片压到 (5, 5)。
    sites = [{'site_id': 'A', 'huber_required_pieces': 15, 'ols_required_pieces': 15, 'picked_packs': 0},
             {'site_id': 'B', 'huber_required_pieces': 10, 'ols_required_pieces': 0, 'picked_packs': 0},
             {'site_id': 'C', 'huber_required_pieces': 0, 'ols_required_pieces': 10, 'picked_packs': 0}]
    result = allocate_truck(sites, [], 3, 10)
    assert result['summary']['worse_shortage_pieces'] == 5
    assert result['allocation'] == {'A': 1, 'B': 1, 'C': 1}


def test_picked_packs_count_toward_original_site():
    sites = [{'site_id': 'A', 'huber_required_pieces': 20, 'ols_required_pieces': 20, 'picked_packs': 2}]
    result = allocate_truck(sites, [], 5, 10)
    assert result['summary']['worse_shortage_pieces'] == 0
    assert result['allocation'] == {}


def test_old_orders_preserved_smallest_first():
    sites = [{'site_id': 'A', 'huber_required_pieces': 0, 'ols_required_pieces': 0, 'picked_packs': 0}]
    old_orders = [{'id': 1, 'site_id': 'A', 'remaining_packs': 5},
                  {'id': 2, 'site_id': 'A', 'remaining_packs': 2},
                  {'id': 3, 'site_id': 'A', 'remaining_packs': 3}]
    result = allocate_truck(sites, old_orders, 5, 10)
    assert result['preserved_order_ids'] == [2, 3]
    assert result['summary']['preserved_order_count'] == 2


def test_leftover_packs_stay_on_truck():
    sites = [{'site_id': 'A', 'huber_required_pieces': 10, 'ols_required_pieces': 8, 'picked_packs': 0}]
    result = allocate_truck(sites, [], 10, 25)
    assert result['allocation'] == {'A': 1}
    assert result['summary']['leftover_packs'] == 9
