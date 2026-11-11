import type { DemoState } from "../domain/types";
import { createSeed } from "./seed";

const DB_NAME = "qingjuan-demo-v1";
let connection: Promise<IDBDatabase> | undefined;
const storageError = () =>
  new Error("保存失败，请检查本机存储空间并重试。当前输入仍保留。");
export function openDatabase(): Promise<IDBDatabase> {
  if (!connection)
    connection = new Promise((resolve, reject) => {
      if (typeof indexedDB === "undefined") {
        reject(
          new Error("当前浏览器不支持本机演示存储，请使用新版桌面浏览器。"),
        );
        return;
      }
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => {
        const db = request.result;
        db.createObjectStore("state");
        db.createObjectStore("media");
      };
      request.onsuccess = () => {
        request.result.onversionchange = () => {
          request.result.close();
          connection = undefined;
        };
        resolve(request.result);
      };
      request.onerror = () => {
        connection = undefined;
        reject(new Error("无法打开本机演示存储，请检查浏览器存储权限。"));
      };
    });
  return connection;
}

export async function readState(): Promise<DemoState> {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("state", "readwrite");
    const store = tx.objectStore("state");
    const request = store.get("main");
    let state: DemoState;
    let failure: Error | undefined;
    request.onsuccess = () => {
      try {
        state = request.result as DemoState;
        if (!state) {
          state = createSeed();
          store.put(state, "main");
        } else if (state.schemaVersion !== 1) {
          failure = new Error("演示数据版本不兼容，请重置演示。");
          tx.abort();
        }
      } catch {
        failure = storageError();
        tx.abort();
      }
    };
    tx.oncomplete = () => resolve(structuredClone(state));
    tx.onerror = tx.onabort = () =>
      reject(
        failure ?? new Error("读取演示记录失败，数据未被修改。请刷新后重试。"),
      );
  });
}

export async function mutateState<T>(
  change: (state: DemoState) => T,
): Promise<T> {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("state", "readwrite");
    const store = tx.objectStore("state");
    let output: T;
    let failure: unknown;
    const request = store.get("main");
    request.onsuccess = () => {
      try {
        const state = (request.result as DemoState | undefined) ?? createSeed();
        output = change(state);
        store.put(state, "main");
      } catch (error) {
        failure = error instanceof DOMException ? storageError() : error;
        tx.abort();
      }
    };
    tx.oncomplete = () => resolve(structuredClone(output));
    tx.onerror = tx.onabort = () => reject(failure ?? storageError());
  });
}

export async function putMedia(id: string, blob: Blob): Promise<void> {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("media", "readwrite");
    tx.oncomplete = () => resolve();
    tx.onerror = tx.onabort = () =>
      reject(new Error("图片保存失败，请检查本机存储空间。"));
    try {
      tx.objectStore("media").put(blob, id);
    } catch {
      tx.abort();
    }
  });
}
export async function readMedia(id: string): Promise<Blob | undefined> {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("media", "readonly");
    const req = tx.objectStore("media").get(id);
    req.onsuccess = () => resolve(req.result as Blob | undefined);
    req.onerror = () => reject(new Error("图片读取失败，请重试。"));
  });
}
export async function resetDatabase(): Promise<void> {
  const db = await openDatabase();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(["state", "media"], "readwrite");
    tx.oncomplete = () => resolve();
    tx.onerror = tx.onabort = () =>
      reject(new Error("重置演示失败，原有记录仍然保留。"));
    try {
      tx.objectStore("state").put(createSeed(), "main");
      tx.objectStore("media").clear();
    } catch {
      tx.abort();
    }
  });
}

/** Close/reopen without deleting data; used for lifecycle verification. */
export async function closeDatabase(): Promise<void> {
  if (connection) {
    const db = await connection;
    db.close();
    connection = undefined;
  }
}
