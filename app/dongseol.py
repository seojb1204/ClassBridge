"""Local server adapter. Disabled unless DS_ORIGIN is configured."""
import base64
import hashlib
import os
import re
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer


def enabled():
    return bool(os.getenv('DS_ORIGIN'))

def digest(raw):
    return hashlib.sha256((('ds:' if enabled() else '')+raw).encode()).hexdigest()

class Broker:
    def __init__(self, client, cookie):
        self.client, self.cookie = client, cookie

    def signer(self):
        key=os.environ['DS_CLIENT_KEY']
        if len(key)<32 or not re.fullmatch(r'https://[a-zA-Z0-9.-]+(:[0-9]+)?(/dongseol)?',os.environ['DS_ORIGIN']):
            raise ValueError('Invalid SSO settings')
        return URLSafeTimedSerializer(key,salt='ds-flow-'+self.client)

    async def call(self,action,**body):
        try:
            async with httpx.AsyncClient(timeout=3,trust_env=False) as client:
                r=await client.post('http://127.0.0.1:8191/'+self.client+'/'+action,json=body,
                    headers={'Authorization':'Bearer '+os.environ['DS_CLIENT_KEY']})
                if r.status_code==400:
                    raise HTTPException(400,'로그인을 다시 시작해 주세요.')
                r.raise_for_status()
                return r.json()
        except (httpx.HTTPError,ValueError) as exc:
            raise HTTPException(503,'동설 인증 서버에 연결할 수 없습니다.') from exc

    def start(self,request):
        state,verifier=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
        cc=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        passive=request.query_params.get('passive')=='1'
        survey=request.query_params.get('survey','')
        survey=survey if re.fullmatch('[1-9][0-9]{0,9}',survey) else ''
        flow=self.signer().dumps([state,verifier,passive,survey])
        query=urlencode(dict(client=self.client,state=state,code_challenge=cc,passive=int(passive),
                             remember=int(request.query_params.get('remember') in ('1','true'))))
        res=RedirectResponse(os.environ['DS_ORIGIN']+'/authorize?'+query,303)
        res.set_cookie('__Host-ds_flow',flow,secure=True,httponly=True,samesite='lax',max_age=600)
        return res

    async def finish(self,request):
        try:
            state,verifier,passive,survey=self.signer().loads(request.cookies.get('__Host-ds_flow',''),max_age=600)
        except BadSignature:
            raise HTTPException(400,'로그인 요청이 만료되었습니다.') from None
        if not secrets.compare_digest(request.query_params.get('state','').encode(),state.encode()):
            raise HTTPException(400,'로그인 요청을 확인하세요.')
        code=request.query_params.get('code')
        if not code:
            return None,passive,survey
        claims=await self.call('exchange',code=code,verifier=verifier)
        return claims,passive,survey

    def install(self,app):
        @app.middleware('http')
        async def check(request,call_next):
            if not enabled():
                return await call_next(request)
            path=request.url.path
            if path=='/auth/dongseol/status':
                return JSONResponse({'enabled':True},headers={'Cache-Control':'no-store'})
            # Never probe the broker with a writer or receipt holder's cookie.
            route = path.rstrip("/")
            if (route.startswith("/api/suggestions/board/") or route in {
                "/api/suggestions/anonymous", "/api/suggestions/receipt", "/api/suggestions/board"
            } or (route == "/api/suggestions" and request.method == "POST")
                    or (route == "/api/auth/config" and request.headers.get("X-Anonymous-Check") == "1")):
                return await call_next(request)
            raw=request.cookies.get(self.cookie)
            local=digest(raw) if raw else None
            try:
                if local and path not in (
                    '/auth/google', '/auth/google/login', '/auth/google/callback',
                    '/auth/dongseol/callback', '/api/health', '/healthz'
                ) and path.startswith(('/api/', '/auth/')):
                    if not (await self.call('check',local=local))['active']:
                        # Treat revoked sessions as anonymous, including public routes.
                        request.scope['headers']=[(k,v) for k,v in request.scope['headers'] if k!=b'cookie']
                        local=None
                # Check the existing SSO binding without opening a database connection.
                marker = hashlib.sha256(('window-v1:' + raw).encode()).hexdigest() if local else None
                if path == '/api/session-window' and request.method == 'GET':
                    return JSONResponse({'stamp': marker}, status_code=200 if marker else 401,
                                        headers={'Cache-Control': 'no-store'})
                response=await call_next(request)
                if path == '/api/me' and marker and response.status_code == 200:
                    response.headers['X-Window-Stamp'] = marker
                if path in ('/auth/google/callback','/auth/dongseol/callback'):
                    response.delete_cookie('__Host-ds_flow',secure=True,httponly=True)
                    response.headers['Cache-Control']='no-store'
                    response.headers['Referrer-Policy']='no-referrer'
                return response
            except HTTPException as exc:
                return JSONResponse({'detail':exc.detail},status_code=exc.status_code,headers={'Cache-Control':'no-store'})
