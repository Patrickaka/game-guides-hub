// ==UserScript==
// @name         Gemini URL Prompt Auto-Submit
// @namespace    https://github.com/Patrickaka/game-guides-hub
// @version      1.0.0
// @description  解析 gemini.google.com 的 ?prompt= / ?q= 参数，自动填入输入框并发送（支持 &autosubmit=false 仅填入不发送）。
// @match        https://gemini.google.com/*
// @run-at       document-start
// @grant        none
// ==/UserScript==

(function () {
  'use strict';

  const PENDING_KEY = '__ggh_gemini_pending_prompt__';
  const PENDING_TTL_MS = 30 * 1000;
  const MAX_WAIT_EDITOR_MS = 25 * 1000;
  const MAX_WAIT_SEND_MS = 3500;

  const EDITOR_SELECTORS = [
    'rich-textarea div.ql-editor[contenteditable="true"]',
    'rich-textarea div[contenteditable="true"]',
    'div[role="textbox"][contenteditable="true"]',
    'textarea[aria-label]',
  ];

  const SEND_SELECTORS = [
    'button.send-button',
    'gem-icon-button.send-button button',
    'button[data-test-id="send-button"]',
    'button[data-testid="send-button"]',
    'button[aria-label*="Send" i]',
    'button[aria-label*="发送"]',
    'button[aria-label*="傳送"]',
    'button[aria-label*="送信"]',
  ];

  const FORBIDDEN_BTN_RE = /(stop|停止|microphone|mic|语音|語音|麦克风|麥克風|attach|upload|上传|上傳|new chat|新对话|新對話)/i;

  function parsePromptFromLocation() {
    const searchParams = new URLSearchParams(window.location.search);
    let raw = searchParams.get('prompt') || searchParams.get('q') || '';
    let autosubmitRaw = searchParams.get('autosubmit');
    let source = 'search';

    if (!raw && window.location.hash && window.location.hash.length > 1) {
      const hashText = window.location.hash.slice(1);
      if (hashText.includes('prompt=') || hashText.includes('q=')) {
        const hashParams = new URLSearchParams(hashText);
        raw = hashParams.get('prompt') || hashParams.get('q') || '';
        if (autosubmitRaw === null) autosubmitRaw = hashParams.get('autosubmit');
        source = 'hash';
      }
    }

    const text = raw.trim();
    if (!text) return null;

    const autoSubmit = !(autosubmitRaw === 'false' || autosubmitRaw === '0');
    return { text, autoSubmit, source, createdAt: Date.now() };
  }

  function savePending(task) {
    try {
      sessionStorage.setItem(PENDING_KEY, JSON.stringify(task));
    } catch (_) {}
  }

  function loadPending() {
    try {
      const raw = sessionStorage.getItem(PENDING_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed.text !== 'string' || !parsed.text.trim()) {
        clearPending();
        return null;
      }
      if (Date.now() - (Number(parsed.createdAt) || 0) > PENDING_TTL_MS) {
        clearPending();
        return null;
      }
      return parsed;
    } catch (_) {
      return null;
    }
  }

  function clearPending() {
    try {
      sessionStorage.removeItem(PENDING_KEY);
    } catch (_) {}
  }

  function stripPromptFromUrl() {
    try {
      const url = new URL(window.location.href);
      let changed = false;
      for (const k of ['prompt', 'q', 'autosubmit']) {
        if (url.searchParams.has(k)) {
          url.searchParams.delete(k);
          changed = true;
        }
      }
      if (url.hash && (url.hash.includes('prompt=') || url.hash.includes('q='))) {
        const hp = new URLSearchParams(url.hash.slice(1));
        for (const k of ['prompt', 'q', 'autosubmit']) {
          if (hp.has(k)) {
            hp.delete(k);
            changed = true;
          }
        }
        const rest = hp.toString();
        url.hash = rest ? `#${rest}` : '';
      }
      if (changed) {
        window.history.replaceState(window.history.state, '', url.toString());
      }
    } catch (_) {}
  }

  function isVisible(el) {
    if (!el || typeof el.getClientRects !== 'function') return false;
    return el.getClientRects().length > 0;
  }

  function findEditor() {
    for (const sel of EDITOR_SELECTORS) {
      const nodes = document.querySelectorAll(sel);
      for (const node of nodes) {
        if (isVisible(node)) return node;
      }
    }
    return null;
  }

  function getEditorText(el) {
    if (!el) return '';
    if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') {
      return (el.value || '').trim();
    }
    return (el.innerText || el.textContent || '').trim();
  }

  function showToast(message) {
    if (!document.body) return;
    let toast = document.getElementById('ggh-gemini-url-toast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'ggh-gemini-url-toast';
      Object.assign(toast.style, {
        position: 'fixed',
        right: '20px',
        bottom: '20px',
        zIndex: '2147483647',
        padding: '10px 14px',
        borderRadius: '10px',
        background: 'rgba(28, 30, 34, 0.92)',
        color: '#f5f2ea',
        fontSize: '13px',
        fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif',
        boxShadow: '0 8px 24px rgba(0, 0, 0, 0.28)',
        pointerEvents: 'none',
        transition: 'opacity 0.2s ease',
        opacity: '0',
      });
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.style.opacity = '1';
    clearTimeout(toast._hideTimer);
    toast._hideTimer = setTimeout(() => {
      if (toast) toast.style.opacity = '0';
    }, 2800);
  }

  function injectPrompt(el, text) {
    el.focus();

    if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') {
      const setter = Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(el),
        'value'
      )?.set;
      if (setter) setter.call(el, text);
      else el.value = text;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      return getEditorText(el).includes(text.slice(0, Math.min(10, text.length)));
    }

    const snippet = text.slice(0, Math.min(12, text.length));

    // Method 1: execCommand('insertText') works best with Gemini's Quill-based rich-textarea
    try {
      const sel = window.getSelection();
      if (sel) {
        const range = document.createRange();
        range.selectNodeContents(el);
        sel.removeAllRanges();
        sel.addRange(range);
      }
      document.execCommand('delete', false, null);
      document.execCommand('insertText', false, text);
    } catch (_) {}

    if (getEditorText(el).includes(snippet)) {
      el.classList.remove('ql-blank');
      el.dispatchEvent(
        new InputEvent('input', { bubbles: true, cancelable: true, inputType: 'insertText', data: text })
      );
      return true;
    }

    // Method 2: Synthetic paste event fallback
    try {
      const dt = new DataTransfer();
      dt.setData('text/plain', text);
      el.dispatchEvent(
        new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: dt })
      );
    } catch (_) {}

    if (getEditorText(el).includes(snippet)) {
      el.classList.remove('ql-blank');
      el.dispatchEvent(
        new InputEvent('input', { bubbles: true, cancelable: true, inputType: 'insertText', data: text })
      );
      return true;
    }

    // Method 3: Direct DOM write + input events fallback
    el.textContent = text;
    el.classList.remove('ql-blank');
    el.dispatchEvent(
      new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType: 'insertText', data: text })
    );
    el.dispatchEvent(
      new InputEvent('input', { bubbles: true, cancelable: true, inputType: 'insertText', data: text })
    );
    el.dispatchEvent(new Event('change', { bubbles: true }));
    return getEditorText(el).includes(snippet);
  }

  function isUsableSendButton(btn) {
    if (!btn || !isVisible(btn)) return false;
    if (btn.disabled || btn.getAttribute('aria-disabled') === 'true') return false;
    const label = `${btn.getAttribute('aria-label') || ''} ${btn.title || ''} ${btn.getAttribute('data-test-id') || ''}`;
    if (FORBIDDEN_BTN_RE.test(label) && !/send|发送|傳送|送信/i.test(label)) {
      return false;
    }
    return true;
  }

  function findSendButton() {
    for (const sel of SEND_SELECTORS) {
      const nodes = document.querySelectorAll(sel);
      for (const btn of nodes) {
        if (isUsableSendButton(btn)) return btn;
      }
    }
    const icons = document.querySelectorAll(
      'mat-icon[fonticon="send"], mat-icon[data-mat-icon-name="send"]'
    );
    for (const icon of icons) {
      const btn = icon.closest('button');
      if (isUsableSendButton(btn)) return btn;
    }
    return null;
  }

  function dispatchEnter(el) {
    el.focus();
    const opts = {
      key: 'Enter',
      code: 'Enter',
      keyCode: 13,
      which: 13,
      bubbles: true,
      cancelable: true,
    };
    el.dispatchEvent(new KeyboardEvent('keydown', opts));
    el.dispatchEvent(new KeyboardEvent('keypress', opts));
    el.dispatchEvent(new KeyboardEvent('keyup', opts));
  }

  function triggerSend(editor, originalText) {
    const started = Date.now();
    const snippet = originalText.slice(0, Math.min(12, originalText.length));
    let clicks = 0;

    const timer = setInterval(() => {
      // Stop if the prompt already disappeared (sent successfully)
      if (!getEditorText(editor).includes(snippet)) {
        clearInterval(timer);
        showToast('已自动填入提问并发送');
        return;
      }

      const btn = findSendButton();
      if (btn && clicks < 2) {
        clicks += 1;
        btn.click();
        return;
      }

      if (Date.now() - started >= MAX_WAIT_SEND_MS) {
        clearInterval(timer);
        if (getEditorText(editor).includes(snippet)) {
          dispatchEnter(editor);
          setTimeout(() => {
            if (!getEditorText(editor).includes(snippet)) {
              showToast('已自动填入提问并发送');
            } else {
              showToast('已填入提问，请手动按 Enter 发送');
            }
          }, 450);
        }
      }
    }, 200);
  }

  let running = false;

  function processPendingTask() {
    if (running) return;
    const fromUrl = parsePromptFromLocation();
    if (fromUrl) {
      savePending(fromUrl);
    }
    const task = fromUrl || loadPending();
    if (!task) return;

    running = true;
    const started = Date.now();
    let observer = null;
    let pollTimer = null;
    let finished = false;

    const cleanup = () => {
      finished = true;
      running = false;
      if (observer) {
        observer.disconnect();
        observer = null;
      }
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const tryRun = () => {
      if (finished) return;
      const editor = findEditor();
      if (!editor) {
        if (Date.now() - started > MAX_WAIT_EDITOR_MS) {
          cleanup();
          clearPending();
          showToast('未检测到 Gemini 输入框，请手动粘贴提问');
        }
        return;
      }

      const ok = injectPrompt(editor, task.text);
      if (!ok) {
        if (Date.now() - started > MAX_WAIT_EDITOR_MS) {
          cleanup();
          clearPending();
          showToast('未能自动填入提问，请直接粘贴');
        }
        return;
      }

      cleanup();
      clearPending();
      stripPromptFromUrl();

      if (task.autoSubmit) {
        setTimeout(() => triggerSend(editor, task.text), 220);
      } else {
        showToast('已自动填入提问');
      }
    };

    const startWatching = () => {
      if (document.documentElement) {
        observer = new MutationObserver(tryRun);
        observer.observe(document.documentElement, { childList: true, subtree: true });
      }
      pollTimer = setInterval(tryRun, 250);
      tryRun();
    };

    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', startWatching, { once: true });
    } else {
      startWatching();
    }
  }

  // Capture query immediately at document-start in case Gemini redirects /app -> /u/0/app
  const initial = parsePromptFromLocation();
  if (initial) {
    savePending(initial);
  }

  processPendingTask();
  window.addEventListener('popstate', processPendingTask);
  window.addEventListener('hashchange', processPendingTask);
})();
