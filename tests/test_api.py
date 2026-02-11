import pytest
from httpx import AsyncClient
from backend import main

@pytest.mark.asyncio
async def test_register_and_upload():
    async with AsyncClient(app=main.app, base_url='http://test') as ac:
        r = await ac.post('/auth/register', json={'username':'u1','password':'p1'})
        assert r.status_code == 200
        token = r.json().get('access_token')
        assert token
        # upload without auth fails
        r2 = await ac.post('/rag/upload_text', data={'title':'t','text':'hello world'})
        assert r2.status_code == 401
