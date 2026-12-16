// background.js — Service Worker 异步获取 Session 数据 + 文件下载
// 符合 Manifest V3 最佳实践，避免全局状态丢失
// 本地增强：安装/更新时自动导出 auth.json（无任何外传）
// 云端桥接增强（分支 feat/codex-cloud-bridge）：
//   - 下载使用 conflictAction: "overwrite" 直接覆盖 Downloads\auth.json
//   - chrome.alarms 每 5 分钟检查一次，access_token 变化时自动重新导出
//   - 启动时也检查一次，导出状态记录在 chrome.storage.local

const ALARM_NAME = 'codex-auth-helper-auto-refresh';
const ALARM_PERIOD_MINUTES = 5;

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.action === 'fetch_session') {
    fetchChatGPTSession()
      .then(sessionData => {
        sendResponse({ success: true, data: sessionData });
      })
      .catch(error => {
        console.error('获取 ChatGPT Session 失败:', error);
        sendResponse({ success: false, error: error.message });
      });
    return true;
  }

  if (message.action === 'download_auth_json') {
    downloadAuthJson(message.jsonContent)
      .then(downloadId => {
        chrome.storage.local.set({ lastExport: { exportedAt: Date.now(), reason: 'manual', downloadId } });
        sendResponse({ success: true, downloadId: downloadId });
      })
      .catch(error => {
        console.error('下载异常:', error.message);
        sendResponse({ success: false, error: error.message });
      });
    return true;
  }

  if (message.action === 'get_status') {
    chrome.storage.local.get(['lastExport']).then((v) => {
      sendResponse({ success: true, lastExport: v.lastExport || null });
    });
    return true;
  }
});

async function fetchChatGPTSession() {
  const response = await fetch('https://chatgpt.com/api/auth/session', {
    method: 'GET',
    credentials: 'include',
    cache: 'no-store',
    headers: {
      'Cache-Control': 'no-cache',
      'Pragma': 'no-cache'
    }
  });

  if (response.status === 401 || response.status === 403) {
    throw new Error('UNAUTHORIZED');
  }

  if (!response.ok) {
    throw new Error(`HTTP 异常，状态码: ${response.status}`);
  }

  const data = await response.json();

  if (!data || !data.accessToken) {
    throw new Error('UNAUTHORIZED');
  }

  return data;
}

function downloadAuthJson(jsonContent) {
  const dataUrl = 'data:application/json;charset=utf-8,' + encodeURIComponent(jsonContent);
  return new Promise((resolve, reject) => {
    chrome.downloads.download({
      url: dataUrl,
      filename: 'auth.json',
      conflictAction: 'overwrite',
      saveAs: false
    }, (downloadId) => {
      if (chrome.runtime.lastError) {
        reject(new Error(chrome.runtime.lastError.message));
      } else if (downloadId === undefined) {
        reject(new Error('下载未启动'));
      } else {
        resolve(downloadId);
      }
    });
  });
}

// ---------- 自动导出（本地增强，与 popup.js 的生成逻辑一致） ----------

function base64UrlEncode(obj) {
  const str = JSON.stringify(obj);
  const base64 = btoa(unescape(encodeURIComponent(str)));
  return base64.replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_');
}

function generateCodexAuthJson(session) {
  const accountId = session.account?.id || '';
  const email = session.user?.email || '';
  const planType = session.account?.planType || 'free';
  const iat = Math.floor(Date.now() / 1000);
  const exp = session.expires ? Math.floor(new Date(session.expires).getTime() / 1000) : iat + (30 * 24 * 3600);

  const jwtHeader = { alg: 'none', typ: 'JWT', cpa_synthetic: true };
  const jwtPayload = {
    iat, exp,
    "https://api.openai.com/auth": {
      chatgpt_account_id: accountId,
      chatgpt_plan_type: planType,
      chatgpt_user_id: session.user?.id || '',
      user_id: session.user?.id || ''
    },
    email
  };

  const syntheticIdToken = `${base64UrlEncode(jwtHeader)}.${base64UrlEncode(jwtPayload)}.synthetic`;

  return JSON.stringify({
    auth_mode: "chatgpt",
    OPENAI_API_KEY: null,
    tokens: {
      id_token: syntheticIdToken,
      access_token: session.accessToken,
      refresh_token: session.sessionToken || "placeholder",
      account_id: accountId
    },
    last_refresh: new Date().toISOString()
  }, null, 2);
}

async function exportAuth(reason) {
  const session = await fetchChatGPTSession();
  const json = generateCodexAuthJson(session);
  const downloadId = await downloadAuthJson(json);
  const info = {
    email: session.user?.email || '',
    planType: session.account?.planType || 'free',
    expires: session.expires || null,
    exportedAt: Date.now(),
    reason,
    downloadId,
    lastAccessToken: session.accessToken
  };
  await chrome.storage.local.set({ lastExport: info });
  console.log('[Codex 认证助手] auth.json 已导出:', info.email, info.planType, reason);
  return info;
}

async function autoExport(reason) {
  const session = await fetchChatGPTSession();
  const { lastExport } = await chrome.storage.local.get(['lastExport']);
  const changed = !lastExport || lastExport.lastAccessToken !== session.accessToken;
  if (!changed) return null;
  return exportAuth(reason);
}

function ensureAlarm() {
  chrome.alarms.get(ALARM_NAME).then((existing) => {
    if (!existing) {
      chrome.alarms.create(ALARM_NAME, { periodInMinutes: ALARM_PERIOD_MINUTES });
    }
  });
}

chrome.runtime.onInstalled.addListener(() => {
  ensureAlarm();
  autoExport('installed').catch((e) => console.warn('自动导出跳过（未登录 chatgpt.com）:', e.message));
});

chrome.runtime.onStartup.addListener(() => {
  ensureAlarm();
  autoExport('startup').catch((e) => console.warn('启动自动导出跳过:', e.message));
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name !== ALARM_NAME) return;
  autoExport('alarm').catch((e) => console.warn('定时自动导出跳过:', e.message));
});
