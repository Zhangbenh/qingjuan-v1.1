import { afterEach, describe, expect, it } from 'vitest';
import { effectScope, nextTick, ref, type EffectScope } from 'vue';
import { useGradingSidebar } from '../src/live/layout/grading-sidebar';
const scopes: EffectScope[] = [];
function setup(grading = false) {
  const scope = effectScope(); scopes.push(scope);
  const active = ref(grading), owner = ref<string | null>('teacher-a');
  const sidebar = scope.run(() => useGradingSidebar(active, owner))!;
  return { active, owner, ...sidebar };
}
afterEach(() => { for (const scope of scopes.splice(0)) scope.stop(); });
describe('阅卷侧栏临时折叠', () => {
  it('直接进入阅卷默认折叠，当前阅卷期间允许反复展开', async () => {
    const s = setup(true); expect(s.collapsed.value).toBe(true);
    s.toggle(); await nextTick(); expect(s.collapsed.value).toBe(false);
    s.toggle(); expect(s.collapsed.value).toBe(true);
  });
  it('离开阅卷恢复此前展开偏好，阅卷中自行展开不改变原偏好', async () => {
    const s = setup(); expect(s.collapsed.value).toBe(false);
    s.active.value = true; await nextTick(); expect(s.collapsed.value).toBe(true);
    s.active.value = false; await nextTick(); expect(s.collapsed.value).toBe(false);
    s.toggle(); expect(s.collapsed.value).toBe(true);
    s.active.value = true; await nextTick(); s.toggle(); expect(s.collapsed.value).toBe(false);
    s.active.value = false; await nextTick(); expect(s.collapsed.value).toBe(true);
  });
  it('换身份清理前一人的导航偏好，新人进入阅卷仍自动折叠', async () => {
    const s = setup(); s.toggle(); s.owner.value = 'teacher-b'; await nextTick(); expect(s.collapsed.value).toBe(false);
    s.active.value = true; await nextTick(); s.toggle(); expect(s.collapsed.value).toBe(false);
    s.owner.value = 'teacher-c'; await nextTick(); expect(s.collapsed.value).toBe(true);
    s.active.value = false; await nextTick(); expect(s.collapsed.value).toBe(false);
  });
});
