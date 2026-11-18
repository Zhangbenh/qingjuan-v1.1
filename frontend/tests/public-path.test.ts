import { afterEach, describe, expect, it, vi } from "vitest";
import { publicPath } from "../src/app/public-path";
import { liveRequest } from "../src/live/http";

afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe("部署基址与真实请求", () => {
  it.each(["/", "/qingjuan/"])("%s 下的API与模板下载共用构建基址", (base) => {
    vi.stubEnv("BASE_URL", base);
    expect(publicPath("api/v1/me")).toBe(`${base}api/v1/me`);
    expect(publicPath("/templates/question-import-v3.zip")).toBe(`${base}templates/question-import-v3.zip`);
  });

  it("子路径登录写入保留Cookie、CSRF与原始请求体，只请求一次", async () => {
    vi.stubEnv("BASE_URL", "/qingjuan/");
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ authenticated: true }), { headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await liveRequest("/auth/login", { method: "POST", body: { loginName: "test-user", password: " password " }, csrfToken: "csrf-test" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, request] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/qingjuan/api/v1/auth/login");
    expect(request.credentials).toBe("same-origin");
    expect(request.headers.get("X-CSRF-Token")).toBe("csrf-test");
    expect(JSON.parse(request.body)).toEqual({ loginName: "test-user", password: " password " });
  });

  it("子路径配图读取与原图上传走同一API前缀，上传边界仍由浏览器生成", async () => {
    vi.stubEnv("BASE_URL", "/qingjuan/");
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(new Blob(["test-image"], { type: "image/png" }), { headers: { "Content-Type": "image/png" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "test-job" }), { headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    const image = await liveRequest<Blob>("/media/test-image/content", { responseType: "blob" });
    expect(image.size).toBeGreaterThan(0);
    const body = new FormData();
    body.append("files", new Blob(["test-image"], { type: "image/png" }), "test.png");
    await liveRequest("/teacher/question-recognitions", { method: "POST", body, csrfToken: "csrf-test" });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/qingjuan/api/v1/media/test-image/content", "/qingjuan/api/v1/teacher/question-recognitions"]);
    const request = fetchMock.mock.calls[1]![1];
    expect(request.body).toBe(body);
    expect(request.headers.has("Content-Type")).toBe(false);
  });
});
