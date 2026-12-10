#!/usr/bin/env python3
"""Inside-container, offline account and API-key contract check. Synthetic fixtures only.

Run the existing image with --network none --memory 4g --cpus 2,
--pids-limit 512, an owned empty bind/volume at /auth-fixture, this file
mounted read-only, and --entrypoint python. No ports or production mounts.
The shared key is generated in memory, passed only to this container's child
gateway, and never included in the receipt. Provider hosts are loopback port 1.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = Path('/auth-fixture')
WORKSPACES = ('default', 'research')
RECEIPT = {'passed': False, 'network_required': False,
           'production_mounts_required': False, 'checks': []}


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    RECEIPT['checks'].append(label)
    print('PASS ' + label, flush=True)


def request(path, headers=None, timeout=260, data=None):
    req = urllib.request.Request('http://127.0.0.1:9621' + path,
                                 headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def body(result):
    return json.loads(result[2])


def hashes(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob('*')) if path.is_file()}


def main():
    started = time.monotonic()
    process = None
    log = None
    owned_empty_fixture = False
    try:
        if not ROOT.is_dir() or any(ROOT.iterdir()):
            raise RuntimeError('/auth-fixture must be an owned EMPTY directory')
        owned_empty_fixture = True
        key = secrets.token_urlsafe(48)
        password = secrets.token_urlsafe(32)
        env = os.environ.copy()
        # Eliminate inherited connection settings before defining the entirely
        # synthetic file-storage process. No real provider/DB value is consumed.
        for name in list(env):
            if any(part in name for part in ('POSTGRES', 'NEO4J', 'MILVUS', 'QDRANT',
                                             'REDIS', 'MONGO', 'LLM_', 'EMBEDDING_',
                                             'LIGHTRAG_', 'AUTH_')) or name == 'TOKEN_SECRET':
                env.pop(name)
        env.update({
            'WORKING_DIR': str(ROOT / 'storage'), 'INPUT_DIR': str(ROOT / 'inputs'),
            'LIGHTRAG_MULTIWORKSPACE_RUNTIME': str(ROOT / 'runtime'),
            'LIGHTRAG_MULTIWORKSPACE_STATIC': '/opt/lightrag-multiworkspace/webui',
            'LIGHTRAG_DEFAULT_WORKSPACE': 'default',
            'LIGHTRAG_MAX_ACTIVE_WORKSPACES': '2',
            'LIGHTRAG_WORKSPACE_STARTUP_TIMEOUT': '240',
            'LIGHTRAG_STORAGE_BACKEND': 'file', 'WORKSPACE': '',
            'LIGHTRAG_KV_STORAGE': 'JsonKVStorage',
            'LIGHTRAG_DOC_STATUS_STORAGE': 'JsonDocStatusStorage',
            'LIGHTRAG_VECTOR_STORAGE': 'NanoVectorDBStorage',
            'LIGHTRAG_GRAPH_STORAGE': 'NetworkXStorage',
            'LLM_BINDING': 'openai', 'LLM_BINDING_HOST': 'http://127.0.0.1:1/v1',
            'LLM_BINDING_API_KEY': 'synthetic-offline', 'LLM_MODEL': 'synthetic-offline',
            'EMBEDDING_BINDING': 'openai', 'EMBEDDING_BINDING_HOST': 'http://127.0.0.1:1/v1',
            'EMBEDDING_BINDING_API_KEY': 'synthetic-offline',
            'EMBEDDING_MODEL': 'synthetic-offline', 'EMBEDDING_DIM': '12',
            'EMBEDDING_TOKEN_LIMIT': '8192', 'MAX_ASYNC_LLM': '4',
            'EMBEDDING_FUNC_MAX_ASYNC': '4', 'MAX_ASYNC_RERANK': '4',
            'MAX_PARALLEL_INSERT': '2', 'RERANK_BINDING': 'null',
            'LIGHTRAG_API_KEY': key, 'WHITELIST_PATHS': '/health',
            'AUTH_ACCOUNTS': 'operator:' + password, 'TOKEN_SECRET': secrets.token_urlsafe(48),
            'PYTHONPATH': '/opt/lightrag-multiworkspace:/app',
        })
        for workspace in WORKSPACES:
            initialized = subprocess.run(
                [sys.executable, '/opt/lightrag-multiworkspace/scripts/init_workspace.py', workspace],
                env=env, capture_output=True, text=True, timeout=30, check=False)
            check('isolated fixture initialized: ' + workspace, initialized.returncode == 0)
            directory = ROOT / 'storage' / workspace
            for name in ('kv_store_doc_status.json', 'kv_store_full_docs.json',
                         'kv_store_text_chunks.json', 'kv_store_llm_response_cache.json'):
                (directory / name).write_text('{}\n')
            for name in ('vdb_entities.json', 'vdb_relationships.json', 'vdb_chunks.json'):
                (directory / name).write_text(json.dumps({'embedding_dim': 12, 'data': [], 'matrix': ''}) + '\n')
        before = hashes(ROOT / 'storage')
        log = (ROOT / 'gateway.log').open('wb')
        process = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'gateway:app', '--host', '127.0.0.1',
             '--port', '9621', '--workers', '1'], env=env, stdout=log,
            stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 45
        while True:
            if process.poll() is not None:
                raise RuntimeError('isolated gateway exited during startup')
            try:
                if request('/livez', timeout=2)[0] == 200:
                    break
            except (OSError, urllib.error.URLError):
                pass
            if time.monotonic() > deadline:
                raise RuntimeError('isolated gateway readiness exceeded 45 seconds')
            time.sleep(.5)
        good = {'X-API-Key': key}
        bad = {'X-API-Key': 'synthetic-incorrect-key'}
        inventory = body(request('/workspaces'))
        check('public discovery lists exactly two synthetic fixtures',
              sorted(row['id'] for row in inventory['workspaces']) == list(WORKSPACES))
        check('discovery does not wake workers', all(not row['loaded'] for row in inventory['workspaces']))
        for path in ('/livez', '/readyz', '/workspaces/default/webui/', '/workspaces/default/workspace/'):
            check('public shell/liveness: ' + path, request(path)[0] == 200)
        for path in ('/maintenance', '/workspaces/default/status'):
            check('management missing key denied: ' + path, request(path)[0] == 401)
            check('management wrong key denied: ' + path, request(path, bad)[0] == 401)
            check('management correct key accepted: ' + path, request(path, good)[0] == 200)
        # Sign in once, exactly as the native form does. Switching workspace
        # must preserve the account session without sending the service key.
        login_form = urllib.parse.urlencode({'username': 'operator', 'password': password}).encode()
        login = request('/workspaces/default/login', data=login_form)
        check('native form login returns an account JWT', login[0] == 200 and
              body(login).get('auth_mode') == 'enabled' and bool(body(login).get('access_token')))
        session = {'Authorization': 'Bearer ' + body(login)['access_token']}
        for workspace in WORKSPACES:
            prefix = '/workspaces/' + workspace
            public_health = request(prefix + '/health')
            check('public limited health: ' + workspace,
                  public_health[0] == 200 and body(public_health).get('status') == 'healthy'
                  and 'configuration' not in body(public_health))
            auth_status = request(prefix + '/auth-status')
            discovery = body(auth_status)
            check('both credentials configured, public discovery returns no token: ' + workspace,
                  auth_status[0] == 200 and discovery.get('auth_configured') is True
                  and discovery.get('api_key_configured') is True and 'access_token' not in discovery)
            for route in ('/auth/verify', '/documents/status_counts', '/graph/label/list',
                          '/api/tags', '/api/version'):
                path = prefix + route
                check('missing credential denied: ' + path, request(path)[0] in (401, 403))
                check('incorrect key denied: ' + path, request(path, bad)[0] in (401, 403))
                for label, credential in (('API key', good), ('account session', session)):
                    accepted = request(path, credential)
                    check(label + ' accepted: ' + path,
                          accepted[0] == 200 and accepted[1].get('x-lightrag-workspace',
                              accepted[1].get('X-LightRAG-Workspace')) == workspace)
            management = request(prefix + '/status', session)
            check('account can use selected workspace management: ' + workspace,
                  management[0] == 200 and body(management).get('id') == workspace)
            selected = request('/auth/verify', {**good, 'LIGHTRAG-WORKSPACE': workspace})
            check('header workspace selection forwards key: ' + workspace,
                  selected[0] == 200 and selected[1].get('x-lightrag-workspace',
                      selected[1].get('X-LightRAG-Workspace')) == workspace)
            docs = request(prefix + '/docs')
            check('scoped Swagger stays available: ' + workspace,
                  docs[0] == 200 and (prefix + '/openapi.json').encode() in docs[2])
            schema = body(request(prefix + '/openapi.json'))
            schemes = schema.get('components', {}).get('securitySchemes', {})
            check('Swagger advertises X-API-Key: ' + workspace,
                  any(s.get('type') == 'apiKey' and s.get('name') == 'X-API-Key'
                      for s in schemes.values()))
        check('maintenance owner token does not bypass key',
              request('/maintenance', {'X-Maintenance-Token': 'synthetic-owner-only'})[0] == 401)
        after = hashes(ROOT / 'storage')
        check('all original synthetic corpus file bytes preserved',
              all(after.get(path) == digest for path, digest in before.items()))
        check('Docker liveness contract remains unauthenticated', request('/livez')[0] == 200)
        RECEIPT['passed'] = True
    except Exception as error:
        # Descriptions and exception classes only; no response dumps or env.
        RECEIPT['error'] = type(error).__name__ + ': ' + str(error)
    finally:
        if process is not None and process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=10)
                RECEIPT['passed'] = False
                RECEIPT['shutdown_error'] = 'isolated gateway exceeded graceful shutdown'
        if log is not None:
            log.close()
        if process is not None:
            # Uvicorn re-raises the captured SIGTERM after its lifespan shutdown.
            # Require the completion marker as well as the expected exit code.
            RECEIPT['gateway_exit_code'] = process.returncode
            shutdown_complete = b'Application shutdown complete.' in (ROOT / 'gateway.log').read_bytes()
            if process.returncode not in (0, -signal.SIGTERM) or not shutdown_complete:
                RECEIPT['passed'] = False
                RECEIPT['shutdown_error'] = 'isolated gateway did not shut down gracefully'
        RECEIPT['seconds'] = round(time.monotonic() - started, 2)
        RECEIPT['gateway_stopped'] = process is None or process.poll() is not None
        if owned_empty_fixture:
            (ROOT / 'receipt.json').write_text(json.dumps(RECEIPT, indent=2) + '\n')
            (ROOT / 'receipt.json').chmod(0o600)
        print(json.dumps(RECEIPT, indent=2), flush=True)
    return 0 if RECEIPT['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
