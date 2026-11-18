import 'fake-indexeddb/auto';
import { describe,it,expect } from 'vitest';
import { IndexedDrafts,StaleDraftError } from '../src/platform/drafts';
import { clientNamespace } from '../src/config';
import { recovery,owner,id } from './fixtures';
const store=()=>new IndexedDrafts(`test-${crypto.randomUUID()}`);
describe('跨重启持久存储和清理',()=>{
 it('同域不同API前缀的草稿及清理epoch互不影响',async()=>{const prefix=crypto.randomUUID(),a=new IndexedDrafts(prefix+clientNamespace('/qingjuan/api/v1')),b=new IndexedDrafts(prefix+clientNamespace('/acceptance/api/v1'));await a.write(recovery(),0);await b.clearOwner(owner);expect(await a.list(owner)).toHaveLength(1);expect(await a.epoch(owner)).toBe(0);expect(await b.epoch(owner)).toBe(1);expect(await b.list(owner)).toHaveLength(0);await a.close();await b.close();});
 it('重新打开数据库仍可恢复，按本人、任务、分配隔离',async()=>{const name=`test-${crypto.randomUUID()}`,first=new IndexedDrafts(name);await first.write(recovery(),await first.epoch(owner));await first.close();const next=new IndexedDrafts(name);expect((await next.read(owner,id(1),id(2)))?.entries[id(7)]?.value).toBe('离线草稿');expect(await next.read('another',id(1),id(2))).toBeNull();expect(await next.read(owner,id(1),id(99))).toBeNull();await next.close();});
 it('写入使用调用时快照且顺序确定',async()=>{const s=store(),r=recovery(),epoch=await s.epoch(owner),first=s.write(r,epoch);r.entries[id(7)]!.value='第二版';const second=s.write(r,epoch);await Promise.all([first,second]);expect((await s.list(owner))[0]!.entries[id(7)]!.value).toBe('第二版');await s.close();});
 it('退出提升epoch，迟到旧写不能复活',async()=>{const s=store(),epoch=await s.epoch(owner);await s.write(recovery(),epoch);await s.clearOwner(owner);await expect(s.write(recovery(),epoch)).rejects.toBeInstanceOf(StaleDraftError);expect(await s.list(owner)).toEqual([]);expect(await s.epoch(owner)).toBe(epoch+1);await s.close();});
 it('跨数据库连接也检查epoch',async()=>{const name=`test-${crypto.randomUUID()}`,a=new IndexedDrafts(name),b=new IndexedDrafts(name),epoch=await a.epoch(owner);await b.clearOwner(owner);await expect(a.write(recovery(),epoch)).rejects.toThrow('已清理');await a.close();await b.close();});
 it('只清指定本人，不删除其他学生记录',async()=>{const s=store(),a=recovery(),b={...recovery(),owner:'student-b'};await s.write(a,0);await s.write(b,0);await s.clearOwner(owner);expect(await s.list(owner)).toHaveLength(0);expect(await s.list('student-b')).toHaveLength(1);await s.close();});
});
