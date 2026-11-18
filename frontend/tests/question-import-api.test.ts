import { beforeEach, describe, expect, it, vi } from "vitest";
const request = vi.hoisted(() => vi.fn());
vi.mock("../src/live/session", () => ({ useLiveSession: () => ({ authorizedRequest: request }) }));
import { useQuestionApi } from "../src/live/questions/api";
const id = "00000000-0000-4000-8000-000000000001";
beforeEach(() => request.mockReset());
describe("既有题目请求适配", () => {
  it("归档识题上下文后，既有草稿资料仍可正常读取", async () => {
    const row = { id, status: "draft", content: { subject: "科学", stem: [{ type: "text", text: "保留题目" }] }, recognition: { quality: { status: "blocked" }, originalResult: "历史识图信息" } };
    request.mockResolvedValue(row);
    const parsed = await useQuestionApi().get(id);
    expect(parsed).not.toHaveProperty("recognition");
    expect(parsed.content).toEqual(row.content);
    expect(row.recognition.originalResult).toBe("历史识图信息");
    expect(request).toHaveBeenCalledWith(`/teacher/questions/${id}`, { signal: undefined });
  });
});
