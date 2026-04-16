(function() {
  const messagesEl = document.getElementById('messages');
  const inputEl = document.getElementById('message-input');
  const sendBtn = document.getElementById('send-btn');
  const clearBtn = document.getElementById('clear-btn');
  const configBtn = document.getElementById('config-btn');
  const logoutBtn = document.getElementById('logout-btn');
  const overlay = document.getElementById('overlay');
  const configPanel = document.getElementById('config-panel');
  const closeConfigBtn = document.getElementById('close-config');
  const saveConfigBtn = document.getElementById('save-config');

  let oldestMessageId = null;
  let hasMore = false;

  function appendMessage(role, text, html = false) {
    const div = document.createElement('div');
    div.className = 'msg ' + role;
    if (html) {
      // 仅对可信内容使用 html，如 DOMPurify 过滤后；此处简单处理全部 textContent
      div.textContent = text;
    } else {
      div.textContent = text;
    }
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function loadMessages(before = null) {
    let url = '/chat/messages?limit=50';
    if (before) url += '&before=' + encodeURIComponent(before);
    const res = await fetch(url);
    if (!res.ok) return;
    const data = await res.json();
    const msgs = data.messages;
    hasMore = data.has_more;
    if (msgs.length) {
      oldestMessageId = msgs[0].id;
      const scrollBottom = messagesEl.scrollHeight - messagesEl.scrollTop;
      const frag = document.createDocumentFragment();
      msgs.forEach(m => {
        const div = document.createElement('div');
        div.className = 'msg ' + m.role;
        div.textContent = m.content || '';
        frag.appendChild(div);
      });
      messagesEl.prepend(frag);
      if (!before) {
        messagesEl.scrollTop = messagesEl.scrollHeight;
      } else {
        messagesEl.scrollTop = messagesEl.scrollHeight - scrollBottom;
      }
    }
  }

  loadMessages();

  messagesEl.addEventListener('scroll', () => {
    if (messagesEl.scrollTop === 0 && hasMore && oldestMessageId) {
      loadMessages(oldestMessageId);
    }
  });

  sendBtn.addEventListener('click', async () => {
    const text = inputEl.value.trim();
    if (!text) return;
    appendMessage('user', text);
    inputEl.value = '';

    const res = await fetch('/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text }),
    });
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let assistantText = '';
    let assistantDiv = null;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunk = decoder.decode(value, { stream: true });
      const lines = chunk.split('\n');
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const dataStr = line.slice(6).trim();
        if (!dataStr) continue;
        try {
          const data = JSON.parse(dataStr);
          if (data.type === 'text') {
            if (!assistantDiv) {
              assistantDiv = document.createElement('div');
              assistantDiv.className = 'msg assistant';
              messagesEl.appendChild(assistantDiv);
            }
            assistantText += data.delta;
            assistantDiv.textContent = assistantText;
            messagesEl.scrollTop = messagesEl.scrollHeight;
          } else if (data.type === 'tool_call') {
            appendMessage('tool', data.description || '正在调用工具...');
          } else if (data.type === 'error') {
            appendMessage('tool', '错误: ' + data.message);
          } else if (data.type === 'done') {
            assistantDiv = null;
            assistantText = '';
          }
        } catch (e) {
          // ignore malformed lines
        }
      }
    }
  });

  inputEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendBtn.click();
    }
  });

  clearBtn.addEventListener('click', async () => {
    await fetch('/chat/clear', { method: 'POST' });
    messagesEl.textContent = '';
  });

  logoutBtn.addEventListener('click', async () => {
    await fetch('/auth/logout', { method: 'POST' });
    window.location.href = '/';
  });

  function openConfig() {
    overlay.style.display = 'block';
    configPanel.style.display = 'block';
    fetch('/config').then(r => r.json()).then(cfg => {
      document.getElementById('cfg-email').value = cfg.target_email || '';
      const parts = (cfg.cron_expression || '0 9 * * *').split(' ');
      document.getElementById('cfg-cron').value = (parts[1] || '09') + ':' + (parts[0] || '00') + ':00';
      document.getElementById('cfg-timezone').value = cfg.timezone || 'Asia/Shanghai';
      document.getElementById('cfg-enabled').value = String(cfg.enabled);
      document.getElementById('cfg-topic').value = cfg.topic || '未设置';
    });
  }

  function closeConfig() {
    overlay.style.display = 'none';
    configPanel.style.display = 'none';
  }

  configBtn.addEventListener('click', openConfig);
  closeConfigBtn.addEventListener('click', closeConfig);
  overlay.addEventListener('click', closeConfig);

  saveConfigBtn.addEventListener('click', async () => {
    const cronInput = document.getElementById('cfg-cron').value.trim();
    const [h, m, s] = cronInput.split(':');
    const cron = `${m} ${h} * * *`;
    const body = {
      target_email: document.getElementById('cfg-email').value.trim(),
      cron_expression: cron,
      timezone: document.getElementById('cfg-timezone').value.trim(),
      enabled: document.getElementById('cfg-enabled').value === 'true',
    };
    const res = await fetch('/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (res.ok) {
      alert('保存成功');
      closeConfig();
    } else {
      alert('保存失败');
    }
  });
})();
