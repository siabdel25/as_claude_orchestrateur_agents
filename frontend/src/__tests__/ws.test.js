import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyEvent, connectMission } from "../ws";

class FakeWS {
  static instances = [];
  constructor(url) {
    this.url = url;
    FakeWS.instances.push(this);
  }
  close() {
    this.closed = true;
  }
}

describe("applyEvent", () => {
  it("met à jour une sous-tâche existante et la mission", () => {
    const mission = { id: 3, status: "running", subtasks: [{ id: 1, status: "queued", instruction: "x" }] };
    const reload = applyEvent(mission, {
      event: "subtask",
      subtask: { id: 1, status: "to_review", result: "ok" },
      mission: { id: 3, status: "running", spent_usd: "0.01" },
    });
    expect(reload).toBe(false);
    expect(mission.subtasks[0]).toEqual({ id: 1, status: "to_review", instruction: "x", result: "ok" });
    expect(mission.spent_usd).toBe("0.01");
  });

  it("ajoute une sous-tâche inconnue", () => {
    const mission = { id: 3, subtasks: [] };
    applyEvent(mission, { event: "subtask", subtask: { id: 9, status: "pending" } });
    expect(mission.subtasks).toHaveLength(1);
  });

  it("ignore le résumé d'une autre mission et signale un rechargement", () => {
    const mission = { id: 3, status: "planning", subtasks: [] };
    expect(applyEvent(mission, { event: "mission", mission: { id: 4, status: "done" }, reload: true })).toBe(true);
    expect(mission.status).toBe("planning");
  });
});

describe("connectMission", () => {
  beforeEach(() => {
    FakeWS.instances = [];
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("se reconnecte avec un délai croissant puis s'arrête à la fermeture", () => {
    const statuses = [];
    const messages = [];
    const sock = connectMission(7, {
      WebSocketImpl: FakeWS,
      onStatus: (s) => statuses.push(s),
      onMessage: (m) => messages.push(m),
    });
    expect(sock.url).toMatch(/^ws:\/\/.+\/ws\/missions\/7\/$/);
    const first = FakeWS.instances[0];
    first.onopen();
    first.onmessage({ data: '{"event":"mission"}' });
    first.onmessage({ data: "pas du json" });
    expect(messages).toEqual([{ event: "mission" }]);

    first.onclose();
    expect(FakeWS.instances).toHaveLength(1);
    vi.advanceTimersByTime(1000);
    expect(FakeWS.instances).toHaveLength(2);

    sock.close();
    FakeWS.instances[1].onclose();
    vi.advanceTimersByTime(60000);
    expect(FakeWS.instances).toHaveLength(2);
    expect(statuses).toEqual(["open", "closed"]);
  });
});
