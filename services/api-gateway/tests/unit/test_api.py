from app.main import S, upstream_for


def test_routing_table():
    assert upstream_for("/v1/auth/login") == S.IDENTITY_URL
    assert upstream_for("/v1/policies/pol_1/premium-schedule") == S.PAYMENT_URL
    assert upstream_for("/v1/policies/search") == S.POLICY_URL
    assert upstream_for("/v1/admin/risk-rulesets") == S.PREMIUM_URL
    assert upstream_for("/v1/admin/rag/stats") == S.RAG_URL
    assert upstream_for("/v1/unknown") is None


async def test_proxy_client_never_stores_cookies():
    import httpx
    from app.main import client

    client.cookies.extract_cookies(httpx.Response(200, headers={"set-cookie": "insurasafe_rt=secret; Path=/v1/auth"},
                                                  request=httpx.Request("POST", "http://identity-service:8001/v1/auth/login")))
    assert len(client.cookies.jar) == 0
