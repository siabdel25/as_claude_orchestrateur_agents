import { describe, expect, it } from "vitest";
import { groupByColumn, usd } from "../format";

describe("groupByColumn", () => {
  it("range les sous-tâches dans les colonnes du kanban", () => {
    const cols = groupByColumn([
      { id: 1, status: "pending" },
      { id: 2, status: "queued" },
      { id: 3, status: "running" },
      { id: 4, status: "to_review" },
      { id: 5, status: "done" },
      { id: 6, status: "failed" },
      { id: 7, status: "budget_blocked" },
    ]);
    expect(cols.todo.map((s) => s.id)).toEqual([1, 2]);
    expect(cols.running.map((s) => s.id)).toEqual([3]);
    expect(cols.review.map((s) => s.id)).toEqual([4]);
    expect(cols.done.map((s) => s.id)).toEqual([5]);
    expect(cols.problems.map((s) => s.id)).toEqual([6, 7]);
  });
});

describe("usd", () => {
  it("affiche les petits montants avec plus de décimales", () => {
    expect(usd("0")).toBe("0.00 $");
    expect(usd("0.0042")).toBe("0.0042 $");
    expect(usd("1.5")).toBe("1.50 $");
  });
});
