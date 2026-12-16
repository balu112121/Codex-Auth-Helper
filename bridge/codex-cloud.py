#!/usr/bin/env python3
# codex-cloud.py — 用 ChatGPT 网页会话 token 连接 Codex 云端 app-server，跳过手机号 OAuth
#
# 原理：
#   1. Chrome 扩展「Codex 认证助手」把 chatgpt.com/api/auth/session 的网页 access_token
#      导出到 %USERPROFILE%\Downloads\auth.json（auth_mode=chatgpt）。
#   2. 该 token 不被本地 /backend-api/codex/responses 接受（401），但被 Codex 网页端使用的
#      云端 app-server（wss://codex-cloud-backend.chatgpt.com/）接受。
#   3. 本脚本启动一个本地 WebSocket 代理：补齐云端缺失的 account/read、config/read、
#      configRequirements/read、hooks/list、skills/list、plugin/installed，归一化 serviceTier，
#      其余 JSON-RPC 请求原样转发到云端。
#   4. 以 `codex --remote ws://127.0.0.1:<port>/ --remote-auth-token-env CODEX_WEB_TOKEN`
#      启动 TUI，模型默认 gpt-6-luna（可传 -m 覆盖）。
#
# 注意：agent 运行在云端 Linux 沙箱（/tmp/codex-cloud-agent-*/workspace），不是本地目录。

import os
import sys
import json
import base64
import time
import socket
import threading
import subprocess
import shutil
from pathlib import Path
from urllib.parse import urlparse

CLOUD_WS = "wss://codex-cloud-backend.chatgpt.com/"
DEFAULT_MODEL = "gpt-6-luna"
HERE = Path(__file__).resolve().parent


def find_auth():
    cands = []
    if os.environ.get("CODEX_AUTH_JSON"):
        cands.append(os.environ["CODEX_AUTH_JSON"])
    home = Path(os.environ.get("USERPROFILE") or str(Path.home()))
    cands += [str(home / "Downloads" / "auth.json"), str(home / ".codex" / "auth.json")]
    for c in cands:
        p = Path(c)
        if not p.is_file():
            continue
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if j.get("auth_mode") == "chatgpt" and (j.get("tokens") or {}).get("access_token"):
            return p, j
    return None, None


def jwt_payload(tok):
    try:
        seg = tok.split(".")[1]
        seg += "=" * (-len(seg) % 4)
        return json.loads(base64.urlsafe_b64decode(seg))
    except Exception:
        return {}


def detect_proxy():
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        v = os.environ.get(k)
        if not v:
            continue
        v = v.strip()
        if "://" not in v:
            v = "http://" + v
        try:
            u = urlparse(v)
            if u.hostname:
                return u.hostname, u.port or (443 if u.scheme == "https" else 80)
        except Exception:
            pass
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        try:
            enable = winreg.QueryValueEx(key, "ProxyEnable")[0]
        except Exception:
            enable = 0
        if enable:
            srv = winreg.QueryValueEx(key, "ProxyServer")[0]
            if "=" in srv:
                parts = dict(x.split("=", 1) for x in srv.split(";") if "=" in x)
                srv = parts.get("https") or parts.get("http") or next(iter(parts.values()))
            if "://" in srv:
                u = urlparse(srv)
                if u.hostname:
                    return u.hostname, u.port
            host, _, port = srv.rpartition(":")
            if host and port.isdigit():
                return host, int(port)
            if srv:
                return srv, 80
    except Exception:
        pass
    if sys.platform == "darwin":
        try:
            out = subprocess.check_output(["scutil", "--proxy"], stderr=subprocess.DEVNULL).decode("utf-8", "ignore")
            if "HTTPSEnable : 1" in out or "HTTPEnable : 1" in out:
                host = None
                port = None
                for line in out.splitlines():
                    parts = line.strip().split(":", 1)
                    if len(parts) != 2:
                        continue
                    k, v = parts[0].strip(), parts[1].strip()
                    if k == "HTTPSProxy":
                        host = v
                    elif k == "HTTPSPort":
                        port = v
                    elif k == "HTTPProxy" and not host:
                        host = v
                    elif k == "HTTPPort" and not port:
                        port = v
                if host and port and port.isdigit():
                    return host, int(port)
        except Exception:
            pass
    return None


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def build_handler(token, proxy, logf, cli_version):
    import websocket
    from websockets.sync.server import serve  # noqa: F401  (ensure dependency present)

    a = jwt_payload(token)
    auth = a.get("https://api.openai.com/auth") or {}
    account = {
        "account": {
            "type": "chatgpt",
            "email": a.get("email"),
            "planType": auth.get("chatgpt_plan_type", "free"),
            "workspaceName": None,
        },
        "requiresOpenaiAuth": True,
        "userId": auth.get("chatgpt_user_id"),
    }
    local_replies = {
        "account/read": account,
        "config/read": {"config": {}, "origins": {}},
        "configRequirements/read": {"requirements": None},
        "hooks/list": {"data": []},
        "skills/list": {"data": []},
        "plugin/installed": {"marketplaces": [], "marketplaceLoadErrors": []},
        "thread/loaded/list": {"data": [], "nextCursor": None},
        "thread/backgroundTerminals/list": {"data": [], "nextCursor": None},
        "modelProvider/list": {
            "canChangeDefault": False,
            "data": [{"canEdit": False, "id": "openai", "name": "OpenAI", "settings": {"type": "openai"}, "baseUrl": None}],
            "defaultProviderId": "openai",
        },
        "account/bedrock/checkGovCloudRequirements": {"isGovCloud": False, "shouldWarn": False},
    }

    def log(s):
        try:
            logf.write(time.strftime("%H:%M:%S ") + s + "\n")
            logf.flush()
        except Exception:
            pass

    def handler(cws):
        log("client connected -> dialing upstream")
        kw = dict(timeout=20, header=["Authorization: Bearer " + token])
        if proxy:
            kw.update(http_proxy_host=proxy[0], http_proxy_port=proxy[1], http_proxy_type="http")
        try:
            uws = websocket.create_connection(CLOUD_WS, **kw)
        except Exception as e:
            log("upstream error: %r" % (e,))
            try:
                cws.close()
            except Exception:
                pass
            return
        try:
            uws.settimeout(3600)
        except Exception:
            pass
        log("client connected -> upstream ok")
        pending = {}
        plock = threading.Lock()

        def up_to_down():
            try:
                while True:
                    m = uws.recv()
                    if isinstance(m, bytes):
                        m = m.decode("utf-8", "replace")
                    drop = False
                    try:
                        ju = json.loads(m)
                        if isinstance(ju, dict):
                            if "id" in ju:
                                with plock:
                                    pm = pending.pop(ju.get("id"), None)
                                if pm:
                                    if "error" in ju:
                                        log("U->C resp %s error: %s" % (pm, json.dumps(ju["error"])[:300]))
                                    else:
                                        if pm == "initialize" and isinstance(ju.get("result"), dict):
                                            ju["result"]["userAgent"] = "app-server-backend/" + cli_version
                                            m = json.dumps(ju)
                                        log("U->C resp %s ok" % pm)
                                elif "error" in ju:
                                    log("U->C error id=%s: %s" % (ju.get("id"), json.dumps(ju["error"])[:300]))
                            elif ju.get("method") == "warning" and "id" not in ju:
                                params = ju.get("params") or {}
                                msg = params.get("message") if isinstance(params, dict) else ""
                                if isinstance(msg, str) and ("Under-development features" in msg or "suppress_unstable_features_warning" in msg):
                                    drop = True
                                    log("U->C warning filtered (unstable features)")
                                else:
                                    log("U->C warning: " + json.dumps(params)[:400])
                            elif ju.get("method") in ("turn/completed", "error", "configWarning", "guardianWarning"):
                                extra = ""
                                if ju.get("method") != "turn/completed":
                                    extra = ": " + json.dumps(ju.get("params"))[:400]
                                log("U->C " + str(ju.get("method")) + extra)
                    except Exception:
                        pass
                    if not drop:
                        cws.send(m)
            except Exception as e:
                log("upstream recv ended: %r" % (e,))
                try:
                    cws.close()
                except Exception:
                    pass

        def down_to_up():
            try:
                while True:
                    m = cws.recv()
                    if isinstance(m, bytes):
                        m = m.decode("utf-8", "replace")
                    try:
                        j = json.loads(m)
                    except Exception:
                        j = None
                    if isinstance(j, dict) and "id" in j and j.get("method") in local_replies:
                        cws.send(json.dumps({"jsonrpc": "2.0", "id": j["id"], "result": local_replies[j["method"]]}))
                        continue
                    if isinstance(j, dict) and "method" in j:
                        if j.get("method") in ("thread/start", "turn/start"):
                            log("C->U " + str(j.get("method")))
                        with plock:
                            if "id" in j:
                                pending[j.get("id")] = j.get("method")
                        if isinstance(j.get("params"), dict):
                            pr = j["params"]
                            changed = False
                            if j["method"] in ("thread/start", "thread/resume", "turn/start", "turn/steer"):
                                if "serviceTier" in pr and pr.get("serviceTier") not in ("fast", "flex", "ultrafast"):
                                    pr.pop("serviceTier", None)
                                    changed = True
                            if j["method"] == "thread/list":
                                if pr.get("sortKey") == "section_position":
                                    pr["sortKey"] = "recency_at"
                                    changed = True
                                if "sectionId" in pr:
                                    pr.pop("sectionId", None)
                                    changed = True
                                if "ancestorThreadId" in pr:
                                    pr.pop("ancestorThreadId", None)
                                    changed = True
                                if "ancestor_thread_id" in pr:
                                    pr.pop("ancestor_thread_id", None)
                                    changed = True
                                if changed:
                                    log("C->U thread/list normalized id=%s" % j.get("id"))
                            if changed:
                                m = json.dumps(j)
                    uws.send(m)
            except Exception as e:
                log("client recv ended: %r" % (e,))
                try:
                    uws.close()
                except Exception:
                    pass

        threading.Thread(target=up_to_down, daemon=True).start()
        down_to_up()

    return handler


def main():
    auth_path, auth = find_auth()
    if not auth:
        print("[codex-cloud] 未找到网页会话 auth.json。")
        print("              请先在 Chrome 打开 chatgpt.com 并登录，点击扩展「Codex 认证助手」→「生成并保存 auth.json」，")
        print("              或设置环境变量 CODEX_AUTH_JSON 指向导出的 auth.json。")
        return 1

    tokens = auth.get("tokens") or {}
    token = tokens.get("access_token") or ""
    payload = jwt_payload(token)
    exp = payload.get("exp")
    if exp and exp < time.time():
        print("[codex-cloud] 网页会话 token 已过期（%s）。" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)))
        print("              请重新点击 Chrome 扩展「Codex 认证助手」→「生成并保存 auth.json」，然后重试。")
        return 1

    proxy = detect_proxy()
    port = free_port()
    log_path = HERE / "cloud-proxy.log"
    logf = open(log_path, "a", encoding="utf-8")

    if os.name == "nt":
        codex = shutil.which("codex") or os.path.expandvars(r"%APPDATA%\npm\codex.cmd")
    else:
        codex = shutil.which("codex") or shutil.which("codex.js") or "codex"
    cli_version = "0.0.0"
    try:
        pkg = Path(codex).resolve().parent / "node_modules" / "@openai" / "codex" / "package.json"
        if pkg.is_file():
            cli_version = json.loads(pkg.read_text(encoding="utf-8")).get("version") or cli_version
    except Exception:
        pass

    from websockets.sync.server import serve

    handler = build_handler(token, proxy, logf, cli_version)
    server = serve(handler, "127.0.0.1", port)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    args = sys.argv[1:]
    if not any(a in ("-m", "--model") or a.startswith("--model=") for a in args):
        args = ["-m", os.environ.get("CODEX_CLOUD_MODEL", DEFAULT_MODEL)] + args

    home = HERE / "cloud-home"
    home.mkdir(exist_ok=True)

    env = os.environ.copy()
    env["CODEX_WEB_TOKEN"] = token
    env["CODEX_HOME"] = str(home)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    if proxy:
        env.setdefault("HTTPS_PROXY", "http://%s:%s" % proxy)
        env.setdefault("HTTP_PROXY", "http://%s:%s" % proxy)

    cmd = [codex, *args, "--remote", "ws://127.0.0.1:%d/" % port, "--remote-auth-token-env", "CODEX_WEB_TOKEN"]
    logf.write("start: %s\n" % " ".join(cmd))
    logf.flush()

    rc = 1
    try:
        if os.name == "nt":
            comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
            rc = subprocess.call([comspec, "/c", *cmd], env=env)
        else:
            rc = subprocess.call(cmd, env=env)
    except KeyboardInterrupt:
        rc = 130
    finally:
        try:
            server.shutdown()
        except Exception:
            pass
        logf.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
