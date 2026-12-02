/**
 * Abonnement WebSocket au flux d'une mission, avec reconnexion automatique.
 * onStatus("open") est rappelé à chaque (re)connexion : le client en profite pour se resynchroniser par l'API.
 */
export function connectMission(id, { onMessage, onStatus, WebSocketImpl = globalThis.WebSocket } = {}) {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const url = `${scheme}://${location.host}/ws/missions/${id}/`;
  let ws = null;
  let closed = false;
  let retry = 0;
  let timer = null;

  function open() {
    ws = new WebSocketImpl(url);
    ws.onopen = () => {
      retry = 0;
      onStatus?.("open");
    };
    ws.onmessage = (e) => {
      let msg;
      try {
        msg = JSON.parse(e.data);
      } catch {
        return;
      }
      onMessage?.(msg);
    };
    ws.onclose = () => {
      if (closed) return;
      onStatus?.("closed");
      timer = setTimeout(open, Math.min(1000 * 2 ** retry++, 15000));
    };
  }

  open();
  return {
    url,
    close() {
      closed = true;
      clearTimeout(timer);
      ws?.close();
    },
  };
}

/** Applique un événement reçu à l'objet mission (réactif). Renvoie true si un rechargement complet est demandé. */
export function applyEvent(mission, msg) {
  if (!mission || !msg) return false;
  if (msg.mission && msg.mission.id === mission.id) Object.assign(mission, msg.mission);
  if (msg.event === "subtask" && msg.subtask) {
    const list = mission.subtasks || (mission.subtasks = []);
    const i = list.findIndex((s) => s.id === msg.subtask.id);
    if (i >= 0) list[i] = { ...list[i], ...msg.subtask };
    else list.push(msg.subtask);
  }
  return Boolean(msg.reload);
}
