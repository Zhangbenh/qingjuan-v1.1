import { describe, expect, it } from "vitest";
import { newNodeDraft } from "../src/live/knowledge/management-model";
import { newQuestion } from "../src/live/questions/model";
import { DEFAULT_SUBJECT, subjectOptions, subjectWriteError, subjects } from "../src/live/subjects";

describe("subject dropdown helpers", () => {
  it("defaults new records to 科学 and keeps an unknown stored value visible", () => {
    expect(DEFAULT_SUBJECT).toBe("科学");
    expect(newQuestion().content.subject).toBe("科学");
    expect(newNodeDraft().subject).toBe("科学");
    expect(newNodeDraft("point", "00000000-0000-4000-8000-000000000001").subject).toBe("");
    expect(subjectOptions(["语文", "科学"], "历史", "entry")).toEqual([
      { value: "历史", label: "历史", disabled: true },
      { value: "语文", label: "语文", disabled: false },
      { value: "科学", label: "科学", disabled: false },
    ]);
    expect(subjectOptions(["科学"], "历史", "filter")[0]).toEqual({ value: "历史", label: "历史", disabled: false });
    expect(subjectOptions(["科学"], "科学", "entry")).toEqual([{ value: "科学", label: "科学", disabled: false }]);
    expect(subjectWriteError("")).toBe("请选择学科。");
    expect(subjectWriteError("历史", [])).toBe("");
    expect(subjectWriteError("历史", ["科学"])).toBe("学科须从规定列表中选择。");
    expect(subjectWriteError(" 科学 ", ["科学"])).toBe("");
    expect(subjects.value).toEqual([]);
  });
});
