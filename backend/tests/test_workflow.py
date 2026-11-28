"""整车分配、签核提货、更正重训与并发结算的端到端流程。"""

from conftest import drain_queue


def run_to_completed(client, tokens, dataset_id, label):
    response = client.post('/api/runs', json={'dataset_id': dataset_id, 'label': label, 'settings': {}},
                           headers=tokens['analyst'])
    assert response.status_code == 202, response.text
    run_id = response.json()['id']
    drain_queue()
    detail = client.get(f'/api/runs/{run_id}', headers=tokens['analyst']).json()
    assert detail['status'] == 'completed', detail.get('error')
    return run_id, detail


def approve(client, tokens, run_id):
    response = client.post(f'/api/runs/{run_id}/review',
                           json={'decision': 'approved', 'note': '已核对输入、计算和业务建议'},
                           headers=tokens['admin'])
    assert response.status_code == 201, response.text


def test_full_allocation_pickup_correction_flow(client, tokens):
    run_id, detail = run_to_completed(client, tokens, 1, '交班试算')
    items = {item['site_id']: item for item in detail['result']['items']}
    pack_size = detail['result']['details']['options']['pack_size']
    truck_packs = sum(max(item['huber_order_packs'], item['ols_order_packs']) for item in items.values())

    # 分析结果获批前不能生成整车方案。
    draft = client.post('/api/plans', json={'run_id': run_id, 'truck_packs': truck_packs},
                        headers=tokens['analyst'])
    assert draft.status_code == 409
    approve(client, tokens, run_id)

    # 生成整车方案：较坏情形零缺片，按工地整包分配。
    created = client.post('/api/plans', json={'run_id': run_id, 'truck_packs': truck_packs},
                          headers=tokens['analyst'])
    assert created.status_code == 201, created.text
    plan = created.json()
    assert plan['status'] == 'draft'
    assert plan['summary']['worse_shortage_pieces'] == 0
    assert plan['summary']['allocated_packs'] + plan['summary']['leftover_packs'] == truck_packs
    for site, item in items.items():
        expected = -(-max(item['huber_required_pieces'], item['ols_required_pieces']) // pack_size)
        assert plan['allocation'][site] == expected

    # 签核后才能凭单提货；签核需要负责人。
    forbidden = client.post(f"/api/plans/{plan['id']}/sign", headers=tokens['analyst'])
    assert forbidden.status_code == 403
    signed = client.post(f"/api/plans/{plan['id']}/sign", headers=tokens['admin'])
    assert signed.status_code == 200, signed.text
    assert signed.json()['status'] == 'signed'

    orders = client.get('/api/datasets/1/pickup-orders', headers=tokens['analyst']).json()
    assert len(orders) == len(items)
    by_site = {order['site_id']: order for order in orders}
    for site, order in by_site.items():
        assert order['packs'] == plan['allocation'][site]
        assert order['status'] == 'active'

    # 提货入账，重试不重复扣包。
    order = by_site['HY-CB']
    payload = {'packs': 2, 'effective_at': '2026-11-28T09:00:00Z', 'request_id': 'pick-1'}
    picked = client.post(f"/api/orders/{order['id']}/pickups", json=payload, headers=tokens['analyst'])
    assert picked.status_code == 201, picked.text
    assert picked.json()['order']['picked_packs'] == 2
    assert picked.json()['replay'] is False
    replay = client.post(f"/api/orders/{order['id']}/pickups", json=payload, headers=tokens['analyst'])
    assert replay.status_code == 201
    assert replay.json()['replay'] is True
    assert replay.json()['order']['picked_packs'] == 2
    too_many = client.post(f"/api/orders/{order['id']}/pickups",
                           json={'packs': 10_000, 'effective_at': '2026-11-28T09:05:00Z', 'request_id': 'pick-2'},
                           headers=tokens['analyst'])
    assert too_many.status_code == 422

    # 晚到的训练实耗更正：只能更训练分区，入账后重训，留出工地照旧。
    bad = client.post('/api/datasets/1/corrections',
                      json={'request_id': 'corr-0', 'effective_at': '2026-11-28T10:00:00Z',
                            'rows': [{'id': 'HY-WS-01-01', 'actual_shims': 50}]},
                      headers=tokens['analyst'])
    assert bad.status_code == 422
    correction = client.post('/api/datasets/1/corrections',
                             json={'request_id': 'corr-1', 'effective_at': '2026-11-28T10:00:00Z',
                                   'rows': [{'id': 'HY-FJ-01-01', 'actual_shims': 60}]},
                             headers=tokens['analyst'])
    assert correction.status_code == 201, correction.text
    corrected = correction.json()
    assert corrected['dataset_id'] != 1
    again = client.post('/api/datasets/1/corrections',
                        json={'request_id': 'corr-1', 'effective_at': '2026-11-28T10:00:00Z',
                              'rows': [{'id': 'HY-FJ-01-01', 'actual_shims': 60}]},
                        headers=tokens['analyst'])
    assert again.status_code == 201
    assert again.json()['replay'] is True
    assert again.json()['dataset_id'] == corrected['dataset_id']

    drain_queue()
    retrain = client.get(f"/api/runs/{corrected['run_id']}", headers=tokens['analyst']).json()
    assert retrain['status'] == 'completed', retrain.get('error')
    assert retrain['result']['details']['sites_by_split']['holdout'] == ['HY-WS', 'HY-XL']
    approve(client, tokens, corrected['run_id'])

    # 改配：新一车只来 1 包，旧单保不住即停领。
    plan2 = client.post('/api/plans', json={'run_id': corrected['run_id'], 'truck_packs': 1},
                        headers=tokens['analyst']).json()
    assert plan2['summary']['allocated_packs'] == 1
    signed2 = client.post(f"/api/plans/{plan2['id']}/sign", headers=tokens['admin'])
    assert signed2.status_code == 200, signed2.text
    summary2 = signed2.json()['summary']
    assert summary2['preserved_order_count'] == 0
    assert sorted(summary2['voided_order_ids']) == sorted(order['id'] for order in orders)
    assert len(summary2['issued_order_ids']) == 1

    # 提货与更正并发时按生效先后结算：生效在更正前的提货仍然有效，之后的停领。
    late = client.post(f"/api/orders/{order['id']}/pickups",
                       json={'packs': 1, 'effective_at': '2026-11-28T11:00:00Z', 'request_id': 'pick-3'},
                       headers=tokens['analyst'])
    assert late.status_code == 409
    early = client.post(f"/api/orders/{order['id']}/pickups",
                        json={'packs': 1, 'effective_at': '2026-11-28T09:30:00Z', 'request_id': 'pick-4'},
                        headers=tokens['analyst'])
    assert early.status_code == 201, early.text
    assert early.json()['order']['picked_packs'] == 3

    # 正式导出只含当前可提货的单：停领旧单不出现，新单在内；谱系内新台账看到同一批单。
    for dataset_id in (1, corrected['dataset_id']):
        exported = client.get(f'/api/datasets/{dataset_id}/pickup-orders/export', headers=tokens['viewer'])
        assert exported.status_code == 200
        body = exported.text
        assert str(summary2['issued_order_ids'][0]) in body
        for old in orders:
            assert f"\n{old['id']}," not in body

    # 已提完的单再提会被拒绝。
    new_order_id = summary2['issued_order_ids'][0]
    last = client.post(f'/api/orders/{new_order_id}/pickups',
                       json={'packs': 1, 'effective_at': '2026-11-28T12:00:00Z', 'request_id': 'pick-5'},
                       headers=tokens['analyst'])
    assert last.status_code == 201
    assert last.json()['order']['status'] == 'done'
    drained = client.post(f'/api/orders/{new_order_id}/pickups',
                          json={'packs': 1, 'effective_at': '2026-11-28T12:30:00Z', 'request_id': 'pick-6'},
                          headers=tokens['analyst'])
    assert drained.status_code == 409


def test_stale_draft_cannot_be_signed(client, tokens):
    run_id, _ = run_to_completed(client, tokens, 1, '复算')
    approve(client, tokens, run_id)
    first = client.post('/api/plans', json={'run_id': run_id, 'truck_packs': 3}, headers=tokens['analyst']).json()
    second = client.post('/api/plans', json={'run_id': run_id, 'truck_packs': 4}, headers=tokens['analyst']).json()
    assert client.post(f"/api/plans/{second['id']}/sign", headers=tokens['admin']).status_code == 200
    stale = client.post(f"/api/plans/{first['id']}/sign", headers=tokens['admin'])
    assert stale.status_code == 409


def test_viewer_rules(client, tokens):
    denied = client.post('/api/plans', json={'run_id': 1, 'truck_packs': 1}, headers=tokens['viewer'])
    assert denied.status_code == 403
    plans = client.get('/api/plans', headers=tokens['viewer'])
    assert plans.status_code == 403
    exported = client.get('/api/datasets/1/pickup-orders/export', headers=tokens['viewer'])
    assert exported.status_code == 200
