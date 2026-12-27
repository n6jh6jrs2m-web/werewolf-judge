/**
 * Zero-dependency REST & WebSocket client for Werewolf Judge.
 * Handles session persistence in localStorage, 20s ping/pong heartbeat,
 * exponential backoff reconnect, and immediate wake reconnect on mobile Safari.
 */

const SESSION_PREFIX = 'moonveil_session_';
const HEARTBEAT_MS = 15000;
const BASE_BACKOFF_MS = 800;
const MAX_BACKOFF_MS = 10000;

export function normalizeRoomCode(code) {
  return String(code || '')
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, '')
    .slice(0, 6);
}

export function getSessionKey(roomCode) {
  return `${SESSION_PREFIX}${normalizeRoomCode(roomCode)}`;
}

export function loadSession(roomCode) {
  try {
    const raw = localStorage.getItem(getSessionKey(roomCode));
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (!data || typeof data !== 'object') return null;
    return {
      roomCode: normalizeRoomCode(data.roomCode || roomCode),
      session_token: data.session_token || null,
      name: data.name || '',
      mode: data.mode === 'display' ? 'display' : 'player',
    };
  } catch {
    return null;
  }
}

export function saveSession(session) {
  if (!session || !session.roomCode) return;
  const code = normalizeRoomCode(session.roomCode);
  try {
    localStorage.setItem(
      getSessionKey(code),
      JSON.stringify({
        roomCode: code,
        session_token: session.session_token || null,
        name: session.name || '',
        mode: session.mode === 'display' ? 'display' : 'player',
      })
    );
  } catch {
    // Ignore storage quota or private browsing errors
  }
}

export function clearSession(roomCode) {
  try {
    localStorage.removeItem(getSessionKey(roomCode));
  } catch {
    // Ignore
  }
}

export class GameClient {
  constructor(callbacks = {}) {
    this._onMessage = callbacks.onMessage || (() => {});
    this._onStatus = callbacks.onStatus || (() => {});

    this._ws = null;
    this._status = 'disconnected'; // 'disconnected' | 'connecting' | 'connected'
    this._shouldReconnect = false;
    this._retryCount = 0;
    this._reconnectTimer = null;
    this._heartbeatTimer = null;
    this._activeJoin = null; // { roomCode, mode, name, seat, session_token, reclaim }
    this._pendingQueue = [];
    this._bound = false;

    this._handleWake = () => {
      if (!this._shouldReconnect || !this._activeJoin) return;
      if (document.visibilityState === 'hidden') return;
      if (this._ws && (this._ws.readyState === WebSocket.OPEN || this._ws.readyState === WebSocket.CONNECTING)) {
        // Probe existing socket immediately after iPhone screen unlock
        this.send('ping', { ts: Date.now() });
        return;
      }
      this._clearReconnectTimer();
      this._retryCount = 0;
      this._openSocket();
    };

    this._handleOnline = () => {
      if (!this._shouldReconnect || !this._activeJoin) return;
      if (this._ws && this._ws.readyState === WebSocket.OPEN) return;
      this._clearReconnectTimer();
      this._retryCount = 0;
      this._openSocket();
    };
  }

  get status() {
    return this._status;
  }

  _setStatus(next) {
    if (this._status === next) return;
    this._status = next;
    try {
      this._onStatus(next);
    } catch {
      // Never break transport on listener error
    }
  }

  _bindWindowEvents() {
    if (this._bound || typeof window === 'undefined') return;
    this._bound = true;
    document.addEventListener('visibilitychange', this._handleWake);
    window.addEventListener('online', this._handleOnline);
    window.addEventListener('pageshow', this._handleWake);
  }

  async fetchInfo() {
    const res = await fetch('/api/info', { cache: 'no-store' });
    if (!res.ok) {
      throw new Error(`无法获取服务器信息 (${res.status})`);
    }
    return res.json();
  }

  async createRoom(payload = {}) {
    const res = await fetch('/api/rooms', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.message || data.error || `创建房间失败 (${res.status})`);
    }
    return data;
  }

  async fetchRoomSummary(code) {
    const norm = normalizeRoomCode(code);
    const res = await fetch(`/api/rooms/${encodeURIComponent(norm)}`, { cache: 'no-store' });
    if (res.status === 404) {
      throw new Error('房间不存在或已关闭');
    }
    if (!res.ok) {
      throw new Error(`查询房间失败 (${res.status})`);
    }
    return res.json();
  }

  _wsUrl() {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${window.location.host}/ws`;
  }

  connectAndJoin(params) {
    this._bindWindowEvents();
    const roomCode = normalizeRoomCode(params.roomCode);
    const mode = params.mode === 'display' ? 'display' : 'player';
    const saved = mode === 'player' ? loadSession(roomCode) : null;
    const sessionToken = params.reclaim ? null : (params.session_token || (saved && saved.session_token) || null);

    this._activeJoin = {
      roomCode,
      mode,
      name: String(params.name || (saved && saved.name) || '').trim(),
      seat: params.seat ?? null,
      session_token: sessionToken,
      reclaim: Boolean(params.reclaim),
      preferReconnect: Boolean(sessionToken && !params.reclaim && params.preferReconnect !== false),
    };

    this._shouldReconnect = true;
    this._retryCount = 0;
    this._clearReconnectTimer();
    this._closeSocketOnly();
    this._openSocket();
  }

  updateSessionToken(roomCode, sessionToken, name = '', mode = 'player') {
    const norm = normalizeRoomCode(roomCode);
    if (!norm) return;
    if (this._activeJoin && this._activeJoin.roomCode === norm) {
      this._activeJoin.session_token = sessionToken || this._activeJoin.session_token;
      if (name) this._activeJoin.name = name;
      this._activeJoin.reclaim = false;
      this._activeJoin.preferReconnect = Boolean(this._activeJoin.session_token);
    }
    if (mode === 'player' && sessionToken) {
      saveSession({
        roomCode: norm,
        session_token: sessionToken,
        name: name || (this._activeJoin ? this._activeJoin.name : ''),
        mode: 'player',
      });
    }
  }

  disconnect() {
    this._shouldReconnect = false;
    this._activeJoin = null;
    this._pendingQueue = [];
    this._clearReconnectTimer();
    this._stopHeartbeat();
    this._closeSocketOnly();
    this._setStatus('disconnected');
  }

  _closeSocketOnly() {
    if (this._ws) {
      try {
        this._ws.onopen = null;
        this._ws.onmessage = null;
        this._ws.onerror = null;
        this._ws.onclose = null;
        this._ws.close();
      } catch {
        // Ignore
      }
      this._ws = null;
    }
  }

  _clearReconnectTimer() {
    if (this._reconnectTimer) {
      clearTimeout(this._reconnectTimer);
      this._reconnectTimer = null;
    }
  }

  _stopHeartbeat() {
    if (this._heartbeatTimer) {
      clearInterval(this._heartbeatTimer);
      this._heartbeatTimer = null;
    }
  }

  _startHeartbeat() {
    this._stopHeartbeat();
    this._heartbeatTimer = setInterval(() => {
      if (this._ws && this._ws.readyState === WebSocket.OPEN) {
        this._rawSend({ type: 'ping', ts: Date.now() });
      }
    }, HEARTBEAT_MS);
  }

  _openSocket() {
    if (!this._shouldReconnect || !this._activeJoin) return;
    this._setStatus('connecting');

    let ws;
    try {
      ws = new WebSocket(this._wsUrl());
    } catch {
      this._scheduleReconnect();
      return;
    }
    this._ws = ws;

    ws.onopen = () => {
      if (this._ws !== ws) return;
      this._retryCount = 0;
      this._setStatus('connected');
      this._startHeartbeat();
      this._sendHandshake();
      this._flushQueue();
    };

    ws.onmessage = (event) => {
      if (this._ws !== ws) return;
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }
      if (!msg || typeof msg !== 'object') return;
      // Automatically persist updated player session_token from state envelopes
      if (msg.type === 'state' && msg.view === 'player' && msg.data && msg.data.self && msg.data.self.session_token) {
        this.updateSessionToken(
          msg.data.room_code,
          msg.data.self.session_token,
          msg.data.self.name,
          'player'
        );
      }
      try {
        this._onMessage(msg);
      } catch {
        // Keep socket alive on UI render error
      }
    };

    ws.onerror = () => {
      // Actual reconnect happens on onclose
    };

    ws.onclose = () => {
      if (this._ws !== ws) return;
      this._ws = null;
      this._stopHeartbeat();
      if (this._shouldReconnect) {
        this._setStatus('connecting');
        this._scheduleReconnect();
      } else {
        this._setStatus('disconnected');
      }
    };
  }

  _sendHandshake() {
    const j = this._activeJoin;
    if (!j) return;
    if (j.mode === 'player' && j.preferReconnect && j.session_token && !j.reclaim) {
      this._rawSend({
        type: 'reconnect',
        room_code: j.roomCode,
        session_token: j.session_token,
      });
    } else {
      const payload = {
        type: 'join',
        room_code: j.roomCode,
        mode: j.mode,
      };
      if (j.mode === 'player') {
        payload.name = j.name || '玩家';
        if (j.seat !== null && j.seat !== undefined) payload.seat = j.seat;
        if (j.session_token && !j.reclaim) payload.session_token = j.session_token;
        if (j.reclaim) payload.reclaim = true;
      }
      this._rawSend(payload);
    }
  }

  _scheduleReconnect() {
    this._clearReconnectTimer();
    if (!this._shouldReconnect) return;
    const delay = Math.min(MAX_BACKOFF_MS, Math.round(BASE_BACKOFF_MS * Math.pow(1.6, this._retryCount)));
    this._retryCount++;
    this._reconnectTimer = setTimeout(() => {
      this._reconnectTimer = null;
      this._openSocket();
    }, delay);
  }

  _rawSend(envelope) {
    if (!this._ws || this._ws.readyState !== WebSocket.OPEN) return false;
    try {
      this._ws.send(JSON.stringify(envelope));
      return true;
    } catch {
      return false;
    }
  }

  _flushQueue() {
    while (this._pendingQueue.length > 0 && this._ws && this._ws.readyState === WebSocket.OPEN) {
      const item = this._pendingQueue.shift();
      this._rawSend(item);
    }
  }

  send(type, payload = {}) {
    const envelope = { type, ...(payload && typeof payload === 'object' ? payload : {}) };
    if (this._ws && this._ws.readyState === WebSocket.OPEN) {
      return this._rawSend(envelope);
    }
    if (this._shouldReconnect && type !== 'ping') {
      this._pendingQueue.push(envelope);
      return true;
    }
    return false;
  }
}
