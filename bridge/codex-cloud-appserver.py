#!/usr/bin/env python3
# codex-cloud-appserver.py — stdio app-server bridge for ChatGPT desktop app -> cloud Codex backend
#
# 原理：
#   ChatGPT 桌面应用（MSIX OpenAI.Codex，显示名 ChatGPT）通过 CODEX_CLI_PATH 环境变量可以覆盖它内部
#   启动的 codex.exe app-server（stdio JSON-RPC）。本脚本作为该 app-server 的替代品：
#     - 对应用本地应答：initialize / getAuthStatus / account/read / account/gatewayOAuth/read /
#       config/read / configRequirements/read / hooks/list / skills/list / plugin/list / plugin/installed /
#       thread/loaded/list / thread/backgroundTerminals/list / thread/attachment/list / modelProvider/list /
#       account/bedrock/checkGovCloudRequirements / windowsSandbox/readiness / permissionProfile/list /
#       remoteControl/status/read / app/list / experimentalFeature/list / mcpServerStatus/list
#     - 其余 JSON-RPC 请求原样转发到云端 app-server（wss://codex-cloud-backend.chatgpt.com/），
#       使用 auth.json 里的网页 access_token（Authorization: Bearer），经系统代理。
#     - 归一化云端不支持的参数，过滤 "Under-development features" warning。
#
# 由 codex-cloud-appserver.exe（Windows，C# 启动器）或 codex-cloud-appserver.sh（macOS / Linux）用 python 启动，
# stdin/stdout 与桌面应用直连。

import os
import sys
import json
import base64
import re
import time
import socket
import threading
import uuid
import subprocess
import platform
from pathlib import Path
from urllib.parse import urlparse

# 云端 app-server 会把 thread cwd 重写成沙箱路径：
#   /tmp/codex-cloud-agent-<hex>/app_servers/thread_service/workspace/<原始路径>
# 桌面应用 webview 的 isLegacyWsl 判定（模块 P7x7.C）把任何以 "/" 开头且不是 "//"、不是 "/C:/" 的 cwd
# 当作旧版 WSL 线程，显示「这段聊天是在旧版 WSL 环境中创建的。你可以在这里查看聊天记录，但无法继续聊天。」
# 所以回给桌面应用之前把该前缀还原为原始 Windows 路径。
CLOUD_PATH_PREFIX_RE = re.compile(r"^/tmp/codex-cloud-agent-[^/]+/app_servers/thread_service/workspace/(.*)$", re.S)


def _unwrap_cloud_path(v):
    if isinstance(v, str) and v.startswith("/tmp/codex-cloud-agent-"):
        m = CLOUD_PATH_PREFIX_RE.match(v)
        if m:
            return m.group(1)
    return v


def rewrite_cloud_paths(o):
    """in-place 还原对象内所有匹配的云端沙箱路径，返回 (obj, changed)"""
    if isinstance(o, dict):
        changed = False
        for k, v in list(o.items()):
            nv, c = rewrite_cloud_paths(v)
            if c:
                o[k] = nv
                changed = True
        return o, changed
    if isinstance(o, list):
        changed = False
        for i, v in enumerate(o):
            nv, c = rewrite_cloud_paths(v)
            if c:
                o[i] = nv
                changed = True
        return o, changed
    if isinstance(o, str):
        uv = _unwrap_cloud_path(o)
        return uv, (uv is not o)
    return o, False

def rewrite_history_mode(o):
    """in-place 把云端线程对象的 historyMode 从 paginated 改成 legacy，返回 (obj, changed)。

    原因：桌面应用 resume 时对 historyMode==="paginated" 的线程走分页历史分支（eD）：
      t = supportsThreadTimeline() ? ... : tC.turnsBackwardsCursor==null ? {data:[]} : await tP(...)
    云端 thread/resume 返回的 turnsBackwardsCursor/itemsBackwardsCursor/itemsRevision 全是 null，
    于是该分支把历史当成空数据，界面空白；而且它不会使用 resume 响应里的 initialTurnsPage。
    改成 legacy 后桌面走 eL 分支：请求里自带 initialTurnsPage，响应里用 initialTurnsPage.data
    构造历史并渲染（云端实测支持该参数并回填 turns）。
    """
    if isinstance(o, dict):
        changed = False
        if o.get("historyMode") == "paginated":
            o["historyMode"] = "legacy"
            changed = True
        for k, v in list(o.items()):
            nv, c = rewrite_history_mode(v)
            if c:
                o[k] = nv
                changed = True
        return o, changed
    if isinstance(o, list):
        changed = False
        for i, v in enumerate(o):
            nv, c = rewrite_history_mode(v)
            if c:
                o[i] = nv
                changed = True
        return o, changed
    return o, False

CLOUD_WS = "wss://codex-cloud-backend.chatgpt.com/"
HERE = Path(__file__).resolve().parent
LOG_PATH = HERE / "cloud-appserver.log"

# 桌面应用从 initialize 响应的 userAgent 里解析 app-server 版本（/^.+?\/(?<version>\S+)/），
# 版本必须 >= 0.141.0，这里报成桌面应用内置 codex.exe 0.178.0-alpha.5。
APP_SERVER_VERSION = os.environ.get("CODEX_CLOUD_APP_SERVER_VERSION", "0.178.0-alpha.5")
if sys.platform == "darwin":
    _UA_OS = "Macintosh; Intel Mac OS X 10_15_7"
elif sys.platform == "win32":
    _UA_OS = "Windows 10.0.26300"
else:
    _UA_OS = "X11; Linux"
APP_USER_AGENT = "codex_desktop/%s (%s; x86_64) xterm-256color (codex_desktop; 26.1212.2500)" % (APP_SERVER_VERSION, _UA_OS)
if sys.platform == "darwin":
    _PLATFORM_FAMILY = "unix"
    _PLATFORM_OS = "macos"
elif sys.platform == "win32":
    _PLATFORM_FAMILY = "windows"
    _PLATFORM_OS = "windows"
else:
    _PLATFORM_FAMILY = "unix"
    _PLATFORM_OS = "linux"

_logf = None
_log_lock = threading.Lock()


def log(s):
    try:
        with _log_lock:
            if _logf:
                _logf.write(time.strftime("%H:%M:%S ") + s + "\n")
                _logf.flush()
    except Exception:
        pass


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


def build_account(claims):
    """根据 access_token 的 JWT claims 构造 account/read 的本地应答。

    桌面应用（>=0.155.0-alpha.5）要求返回 workspaceRouting，否则主进程
    backendAuth.discover() 抛 "Workspace routing is unavailable for this account and app-server version"，
    所有走主进程的 HTTP（/backend-api/accounts/{id}/settings 等）都会 432 失败，
    界面显示「无法加载工作空间设置 / 请重试以继续聊天」。
    结构（app-server-host.js uI/uR schema）：
      workspaceRouting = { chatgptAccountId: string(min 1), backendOrigin: "https://..." 纯 origin,
                           accountRoutingOverride?: "NO_CONSTRAINT"|"us"|"us_cr"|"eu_cr" }
    """
    auth_claim = claims.get("https://api.openai.com/auth") or {}
    profile = claims.get("https://api.openai.com/profile") or {}
    acct_id = auth_claim.get("chatgpt_account_id") or auth_claim.get("account_id")
    workspace_routing = None
    if acct_id:
        workspace_routing = {
            "chatgptAccountId": acct_id,
            "backendOrigin": "https://chatgpt.com",
            "accountRoutingOverride": "NO_CONSTRAINT",
        }
    return {
        "account": {
            "type": "chatgpt",
            "email": profile.get("email") or claims.get("email"),
            "planType": auth_claim.get("chatgpt_plan_type", "free"),
            "workspaceName": None,
        },
        "requiresOpenaiAuth": True,
        "userId": auth_claim.get("chatgpt_user_id"),
        "workspaceRouting": workspace_routing,
    }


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


class Bridge:
    def __init__(self, token, claims, proxy):
        self.token = token
        self.claims = claims
        self.proxy = proxy
        self.out_lock = threading.Lock()
        self.ws_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.ws = None
        self.connected = False
        self.started = False
        self.init_params = None
        self.pending_queue = []   # raw json strings waiting for upstream
        self.stop = False
        self.thread_cloud_cwd = {}   # threadId -> cloud 包装后的沙箱 cwd（云端要求 turn/start 用这个 POSIX 路径）
        self.cloud_prefix = None     # 例如 /tmp/codex-cloud-agent-<id>/app_servers/thread_service/workspace/
        self.hostname = socket.gethostname()
        try:
            self.install_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, "codex-cloud-appserver-" + self.hostname))
        except Exception:
            self.install_id = str(uuid.uuid4())

        self.account = build_account(claims)
        self.static_replies = {
            "account/read": self.account,
            "account/gatewayOAuth/read": {
                "providerId": "openai",
                "providerName": "OpenAI",
                "required": False,
                "supportsDeviceAuth": False,
                "status": None,
                "error": None,
            },
            "config/read": {"config": {}, "origins": {}},
            "plugin/installed": {"marketplaces": [], "marketplaceLoadErrors": []},
            "plugin/list": {"marketplaces": [], "marketplaceLoadErrors": []},
            "thread/loaded/list": {"data": [], "nextCursor": None},
            "thread/backgroundTerminals/list": {"data": [], "nextCursor": None},
            "thread/attachment/list": {"data": [], "nextCursor": None},
            "modelProvider/list": {
                "canChangeDefault": False,
                "data": [{"canEdit": False, "id": "openai", "name": "OpenAI", "settings": {"type": "openai"}, "baseUrl": None}],
                "defaultProviderId": "openai",
            },
            "account/bedrock/checkGovCloudRequirements": {"isGovCloud": False, "shouldWarn": False},
            "windowsSandbox/readiness": {"status": "ready"},
            "permissionProfile/list": {
                "data": [
                    {"id": ":read-only", "description": None, "allowed": True},
                    {"id": ":workspace", "description": None, "allowed": True},
                    {"id": ":danger-full-access", "description": None, "allowed": True},
                ],
                "nextCursor": None,
            },
            "remoteControl/status/read": {
                "status": "disabled",
                "serverName": self.hostname,
                "installationId": self.install_id,
                "environmentId": None,
            },
            "app/list": {"data": [], "nextCursor": None},
            "experimentalFeature/list": {"data": []},
            "mcpServerStatus/list": {"data": [], "nextCursor": None},
            "project/list": {"data": [], "nextCursor": None},
            "rollout/compress": {},
            "threadSection/list": {"data": [], "nextCursor": None},
            "externalAgentConfig/import/readHistories": {"data": [], "connectors": []},
            "config/batchWrite": {"status": "ok"},
            "experimentalFeature/enablement/set": {"enablement": {}},
            "thread/settings/update": {},
        }

    # ---------- app side (stdout) ----------
    def send_app(self, obj):
        try:
            s = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
            with self.out_lock:
                sys.stdout.write(s + "\n")
                sys.stdout.flush()
        except Exception as e:
            log("stdout write error: %r" % (e,))

    def local_reply(self, method, params):
        """returns (handled, result)"""
        if method == "getAuthStatus":
            include = bool((params or {}).get("includeToken")) if isinstance(params, dict) else False
            return True, {
                "authMethod": "chatgpt",
                "authToken": self.token if include else None,
                "requiresOpenaiAuth": True,
            }
        if method == "hooks/list":
            cwds = []
            if isinstance(params, dict):
                c = params.get("cwds")
                if isinstance(c, list):
                    cwds = [x for x in c if isinstance(x, str)]
            return True, {"data": [{"cwd": c, "hooks": [], "warnings": [], "errors": []} for c in cwds]}
        if method == "skills/list":
            return True, {"data": []}
        if method == "configRequirements/read":
            return True, {"supportsIndependentSpeedModes": True, "requirements": None}
        if method in self.static_replies:
            return True, self.static_replies[method]
        return False, None

    # ---------- upstream ----------
    def start_upstream(self, init_params):
        self.init_params = init_params or {}
        t = threading.Thread(target=self.upstream_loop, daemon=True)
        t.start()

    def upstream_connect(self):
        import websocket
        kw = dict(timeout=20, header=["Authorization: Bearer " + self.token])
        if self.proxy:
            kw.update(http_proxy_host=self.proxy[0], http_proxy_port=self.proxy[1], http_proxy_type="http")
        return websocket.create_connection(CLOUD_WS, **kw)

    def upstream_loop(self):
        import websocket  # noqa
        attempt = 0
        while not self.stop:
            try:
                uws = self.upstream_connect()
            except Exception as e:
                attempt += 1
                log("upstream connect error (attempt %d): %r" % (attempt, e))
                if attempt == 3:
                    self.fail_queued("cloud app-server connect failed: %r" % (e,))
                time.sleep(3)
                continue
            log("upstream connected, handshake")
            try:
                uws.settimeout(60)
                init_msg = {"jsonrpc": "2.0", "id": "__bridge_initialize__", "method": "initialize", "params": self.init_params}
                uws.send(json.dumps(init_msg))
                while True:
                    m = uws.recv()
                    if isinstance(m, bytes):
                        m = m.decode("utf-8", "replace")
                    try:
                        j = json.loads(m)
                    except Exception:
                        continue
                    if isinstance(j, dict) and j.get("id") == "__bridge_initialize__":
                        if "error" in j:
                            log("upstream initialize error: %s" % json.dumps(j["error"])[:300])
                        else:
                            log("upstream initialize ok")
                        break
                    # unexpected message during handshake -> forward
                    self.handle_upstream_message(m)
                uws.send(json.dumps({"jsonrpc": "2.0", "method": "initialized", "params": {}}))
                uws.settimeout(5)
                with self.state_lock:
                    self.ws = uws
                    self.connected = True
                    q = self.pending_queue
                    self.pending_queue = []
                attempt = 0
                log("upstream ready, flushing %d queued" % len(q))
                for s in q:
                    try:
                        with self.ws_lock:
                            uws.send(s)
                    except Exception as e:
                        log("flush send error: %r" % (e,))
                        break
                # recv loop
                while True:
                    try:
                        m = uws.recv()
                    except websocket.WebSocketTimeoutException:
                        if self.check_auth_reload():
                            log("auth changed; reconnecting upstream")
                            break
                        continue
                    if isinstance(m, bytes):
                        m = m.decode("utf-8", "replace")
                    self.handle_upstream_message(m)
                    if self.check_auth_reload():
                        log("auth changed; reconnecting upstream")
                        break
            except Exception as e:
                log("upstream loop ended: %r" % (e,))
            with self.state_lock:
                self.connected = False
                self.ws = None
            try:
                uws.close()
            except Exception:
                pass
            if not self.stop:
                time.sleep(2)

    def fail_queued(self, reason):
        with self.state_lock:
            q = self.pending_queue
            self.pending_queue = []
        for s in q:
            try:
                j = json.loads(s)
            except Exception:
                continue
            if isinstance(j, dict) and "id" in j and "method" in j:
                self.send_app({"jsonrpc": "2.0", "id": j["id"], "error": {"code": -32000, "message": reason}})
                log("failed queued %s: %s" % (j.get("method"), reason))

    def note_cloud_paths(self, o):
        """记录云端返回的线程 cwd 沙箱包装（thread.id -> 包装后的 cwd），供 turn/start 等请求还原使用。"""
        try:
            if isinstance(o, dict):
                tid = o.get("id")
                cwd = o.get("cwd")
                if isinstance(tid, str) and isinstance(cwd, str) and CLOUD_PATH_PREFIX_RE.match(cwd):
                    self.thread_cloud_cwd[tid] = cwd
                    i = cwd.find("/app_servers/thread_service/workspace/")
                    if i > 0:
                        self.cloud_prefix = cwd[:i + len("/app_servers/thread_service/workspace/")]
                for v in o.values():
                    self.note_cloud_paths(v)
            elif isinstance(o, list):
                for v in o:
                    self.note_cloud_paths(v)
        except Exception:
            pass

    def wrap_for_cloud(self, path, thread_id=None):
        """把桌面应用发来的本地路径重新包装成云端 app-server 期望的 POSIX 沙箱路径。"""
        if not isinstance(path, str) or not path:
            return path
        if path.startswith("/tmp/codex-cloud-agent-"):
            return path
        stored = self.thread_cloud_cwd.get(thread_id) if thread_id else None
        if stored and stored.endswith(path):
            return stored
        if self.cloud_prefix:
            return self.cloud_prefix + path.lstrip("/")
        return path

    def check_auth_reload(self):
        """检查 auth.json 是否被扩展更新；token 变化时热重载并返回 True（调用方负责重连上游）。"""
        try:
            path, j = find_auth()
            if not path or not j:
                return False
            tok = (j.get("tokens") or {}).get("access_token") or ""
            if not tok or tok == self.token:
                return False
            claims = jwt_payload(tok)
            exp = claims.get("exp")
            if exp and exp < time.time():
                log("auth reload skipped: new token expired at %s" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)))
                return False
            self.token = tok
            self.claims = claims
            self.account = build_account(claims)
            self.static_replies["account/read"] = self.account
            auth_claim = claims.get("https://api.openai.com/auth") or {}
            log("auth reloaded from %s plan=%s exp=%s" % (
                path, auth_claim.get("chatgpt_plan_type", "free"),
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)) if exp else "unknown"))
            return True
        except Exception as e:
            log("auth reload error: %r" % (e,))
            return False

    def handle_upstream_message(self, m):
        drop = False
        try:
            ju = json.loads(m)
            if isinstance(ju, dict):
                self.note_cloud_paths(ju)
                _, path_changed = rewrite_cloud_paths(ju)
                _, mode_changed = rewrite_history_mode(ju)
                if path_changed or mode_changed:
                    m = json.dumps(ju, ensure_ascii=False)
                if "id" in ju and "method" not in ju:
                    if "error" in ju:
                        log("U->C error id=%s: %s" % (ju.get("id"), json.dumps(ju["error"], ensure_ascii=False)[:400]))
                    elif isinstance(ju.get("id"), str) and ju["id"].split(":", 1)[0] in ("thread/start", "thread/resume", "turn/start"):
                        log("U->C result id=%s: %s" % (ju["id"], json.dumps(ju.get("result"), ensure_ascii=False)[:2500]))
                elif "id" in ju and "method" in ju:
                    log("U->C server-request %s id=%s" % (ju.get("method"), ju.get("id")))
                elif ju.get("method") == "warning":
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
            self.send_app(m)

    def forward_to_upstream(self, j, raw):
        # normalization
        method = j.get("method")
        if isinstance(j.get("params"), dict):
            pr = j["params"]
            changed = False
            if method in ("thread/start", "thread/resume", "thread/fork", "turn/start", "turn/steer"):
                if "serviceTier" in pr and pr.get("serviceTier") not in ("fast", "flex", "ultrafast"):
                    pr.pop("serviceTier", None)
                    changed = True
                # 桌面应用把部分 features.* 作为对象发给 app-server（例如
                # features.async_compaction={"enabled": false, ...}、features.guardianv2={"enabled": true, ...}），
                # 云端 app-server 的 config schema 只接受 boolean，否则 thread/start 返回 -32602
                # "config.features.<name> must be a boolean"。统一把 features.* 归一化为布尔值。
                cfg = pr.get("config")
                if isinstance(cfg, dict):
                    for k in list(cfg.keys()):
                        if isinstance(k, str) and (k.startswith("features.") or k.startswith("features/")):
                            v = cfg[k]
                            if not isinstance(v, bool):
                                if isinstance(v, dict):
                                    cfg[k] = bool(v.get("enabled", False))
                                elif v is None:
                                    cfg[k] = False
                                else:
                                    cfg[k] = bool(v)
                                changed = True
                # 桌面应用回传的 cwd/runtimeWorkspaceRoots 是 Windows 路径（因为响应里我们把云端沙箱路径还原了），
                # 云端 app-server（Linux）的 AbsolutePathBuf 要求以 "/" 开头，否则 turn/start 返回 -32602
                # "AbsolutePathBuf deserialized without a base path"。按 threadId 找回云端包装路径。
                if method in ("turn/start", "turn/steer", "thread/resume", "thread/fork"):
                    tid = pr.get("threadId") or pr.get("thread_id")
                    if isinstance(pr.get("cwd"), str):
                        w = self.wrap_for_cloud(pr["cwd"], tid)
                        if w != pr["cwd"]:
                            pr["cwd"] = w
                            changed = True
                    roots = pr.get("runtimeWorkspaceRoots")
                    if isinstance(roots, list):
                        nr = [self.wrap_for_cloud(x, tid) if isinstance(x, str) else x for x in roots]
                        if nr != roots:
                            pr["runtimeWorkspaceRoots"] = nr
                            changed = True
            if method == "thread/list":
                if pr.get("sortKey") == "section_position":
                    pr["sortKey"] = "recency_at"
                    changed = True
                for k in ("sectionId", "ancestorThreadId", "ancestor_thread_id",
                          "attachedToThreadId", "attached_to_thread_id"):
                    if k in pr:
                        pr.pop(k, None)
                        changed = True
            if method == "thread/resume":
                # 桌面应用 resume 时传 excludeTurns:true，期望用 initialTurnsPage 或后续 thread/turns/list 加载历史；
                # 云端 resume 不带 initialTurnsPage 时返回 initialTurnsPage:null，应用不会自行回退拉取历史导致空白。
                # 云端实测支持 resume 请求里的 initialTurnsPage 参数并会回填历史数据，这里在缺失时补上。
                if pr.get("initialTurnsPage") is None:
                    pr["initialTurnsPage"] = {"limit": 20, "itemsView": "full", "sortDirection": "desc"}
                    changed = True
            if changed:
                raw = json.dumps(j, ensure_ascii=False)
        if method in ("thread/start", "thread/resume", "turn/start", "turn/steer", "thread/list", "model/list"):
            log("C->U " + str(method))
            if method in ("thread/start", "turn/start"):
                log("C->U params %s %s" % (method, json.dumps(j.get("params"), ensure_ascii=False)[:3000]))
        with self.state_lock:
            if self.connected and self.ws is not None:
                ws = self.ws
                ready = True
            else:
                ready = False
                self.pending_queue.append(raw)
        if ready:
            try:
                with self.ws_lock:
                    ws.send(raw)
            except Exception as e:
                log("upstream send error: %r" % (e,))
                with self.state_lock:
                    self.pending_queue.append(raw)
        else:
            log("queued (upstream not ready): %s" % method)

    # ---------- main loop ----------
    def run(self):
        stdin = sys.stdin.buffer
        while True:
            line = stdin.readline()
            if not line:
                break
            try:
                s = line.decode("utf-8", "replace").strip()
            except Exception:
                continue
            if not s:
                continue
            try:
                j = json.loads(s)
            except Exception:
                continue
            if not isinstance(j, dict):
                continue
            method = j.get("method")
            if method == "initialize":
                params = j.get("params") if isinstance(j.get("params"), dict) else {}
                log("C initialize clientInfo=%s" % json.dumps(params.get("clientInfo"))[:200])
                if not self.started:
                    self.started = True
                    self.start_upstream(params)
                result = {
                    "userAgent": APP_USER_AGENT,
                    "codexHome": str(Path(os.environ.get("USERPROFILE") or str(Path.home())) / ".codex"),
                    "platformFamily": _PLATFORM_FAMILY,
                    "platformOs": _PLATFORM_OS,
                }
                self.send_app({"jsonrpc": "2.0", "id": j.get("id"), "result": result})
                continue
            if method == "initialized":
                log("C initialized")
                continue
            if method and "id" in j:
                handled, result = self.local_reply(method, j.get("params"))
                if handled:
                    self.send_app({"jsonrpc": "2.0", "id": j.get("id"), "result": result})
                    if method != "hooks/list" and method != "skills/list":
                        log("local reply %s" % method)
                    continue
            if method is None and "id" in j:
                # response to server request
                pass
            self.forward_to_upstream(j, s)
        log("stdin closed, exiting")
        self.stop = True


def run_startup_oauth():
    log("startup-oauth mode")
    stdin = sys.stdin.buffer
    while True:
        line = stdin.readline()
        if not line:
            break
        s = line.decode("utf-8", "replace").strip()
        if not s:
            continue
        try:
            j = json.loads(s)
        except Exception:
            continue
        if not isinstance(j, dict):
            continue
        method = j.get("method")
        if method and "id" in j:
            if method == "configRequirements/read":
                res = {"supportsIndependentSpeedModes": True, "requirements": None, "appServerVersion": APP_SERVER_VERSION}
            elif method == "config/read":
                res = {"config": {}, "origins": {}}
            else:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": j.get("id"), "error": {"code": -32601, "message": "unsupported app-server method: " + str(method)}}, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": j.get("id"), "result": res}, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            log("startup-oauth reply %s" % method)
    log("startup-oauth stdin closed")


def main():
    global _logf
    _logf = open(LOG_PATH, "a", encoding="utf-8")
    log("=== codex-cloud-appserver start pid=%d args=%s" % (os.getpid(), json.dumps(sys.argv[1:])[:400]))
    args = sys.argv[1:]
    if "--print-startup-config" in args:
        out = {"appServerVersion": APP_SERVER_VERSION,
               "configRequirements": {"supportsIndependentSpeedModes": True, "requirements": None}}
        sys.stdout.write(json.dumps(out, separators=(",", ":"), ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return 0
    if "--startup-oauth" in args:
        run_startup_oauth()
        return 0
    auth_path, auth = find_auth()
    if not auth:
        log("no chatgpt auth.json found")
        return 1
    token = (auth.get("tokens") or {}).get("access_token") or ""
    claims = jwt_payload(token)
    exp = claims.get("exp")
    if exp and exp < time.time():
        log("token expired at %s" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)))
        return 1
    proxy = detect_proxy()
    log("auth=%s proxy=%s" % (auth_path, proxy))
    b = Bridge(token, claims, proxy)
    try:
        b.run()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        log("fatal: %r" % (e,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
