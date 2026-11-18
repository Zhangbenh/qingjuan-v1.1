// 已归档功能的恢复测试，显式解除本地归档标记，不连接真实识题服务。
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { effectScope, nextTick, reactive, ref, type EffectScope } from 'vue';
import { LiveApiError } from '../src/live/http';
import type { RecognitionQuality } from '../src/live/recognitions/types';
const ctx=vi.hoisted(()=>({route:{} as any,session:{} as any,api:{} as any}));
vi.mock('vue-router',()=>({useRoute:()=>ctx.route,useRouter:()=>({replace:vi.fn(),push:vi.fn()}),onBeforeRouteUpdate:vi.fn()}));
vi.mock('element-plus',()=>({ElMessageBox:{confirm:vi.fn().mockResolvedValue(true)}}));
vi.mock('../src/live/session',()=>({useLiveSession:()=>ctx.session}));
vi.mock('../src/live/questions/api',()=>({useQuestionApi:()=>ctx.api}));
vi.mock('../src/live/knowledge/api',()=>({useKnowledgeApi:()=>({list:vi.fn()})}));
vi.mock('../src/live/roster/draft-guard',()=>({useDraftGuard:()=>({allow:vi.fn(),pending:ref(false),visible:ref(false),settle:vi.fn()})}));
import {useQuestionEditor} from '../src/live/questions/editor-flow';
const id=(n:number)=>`00000000-0000-4000-8000-${String(n).padStart(12,'0')}`,time='2026-11-16T00:00:00Z';
function quality():RecognitionQuality{return {version:1,revision:id(7),status:'pending',contentHash:'hash',reviewedContentHash:null,reviewedAt:null,issues:[{id:id(8),code:'SOURCE_REVIEW_REQUIRED',field:'content',location:'content',message:'需对照原图',severity:'blocking',requiresEdit:false,state:'open'}],regions:[],attempts:[]};}
function question(){return {id:id(1),status:'draft',defaultScore:5,content:{subject:'科学',questionType:'single',stem:[{type:'text',text:'观察实验'}],options:[{id:'A',content:[{type:'text',text:'结果甲'}]},{id:'B',content:[{type:'text',text:'结果乙'}]}],referenceAnswer:'A',blankCount:0,rubric:'',knowledgePointIds:[id(9)]},createdBy:id(1),createdAt:time,updatedAt:time,allowedActions:['read','edit','activate'],recognition:{jobId:id(2),fileId:id(3),itemKey:'image-1',fileName:'原图.png',suggestions:[],latestResult:null,quality:quality()}};}
let scope:EffectScope;
beforeEach(()=>{vi.spyOn(console,'warn').mockImplementation(()=>{});ctx.route=reactive({params:{questionId:id(1)},query:{status:'draft'},path:`/live/teacher/questions/${id(1)}/edit`});ctx.session=reactive({principalKey:'teacher:1',user:{id:id(1)},scopeEpoch:1,checking:false,busy:false,error:'',state:{authenticated:true}});ctx.api={get:vi.fn().mockResolvedValue(question()),update:vi.fn(),status:vi.fn()};scope=effectScope();});
afterEach(()=>{scope.stop();vi.restoreAllMocks();});
async function use(){const flow=scope.run(useQuestionEditor)!;await Promise.resolve();await nextTick();return flow;}
function mark(flow:ReturnType<typeof useQuestionEditor>){flow.updateQualityReview({...flow.qualityReview,confirmSource:true,note:'已对照原图核对文字、配图和答案'});}
describe('质量核对是受保护的题目工作区输入',()=>{
 it('未完成质量检查时不发送A10，明确核对后先保存再确认',async()=>{const f=await use();expect(f.canActivateQuality.value).toBe(false);await f.activate();expect(ctx.api.status).not.toHaveBeenCalled();mark(f);expect(f.dirty.value).toBe(true);expect(f.canActivateQuality.value).toBe(true);const saved=question();saved.recognition.quality={...quality(),status:'checked',issues:[],revision:id(11),reviewedContentHash:'hash'};saved.updatedAt='2026-11-16T00:00:01Z';ctx.api.update.mockResolvedValue(saved);ctx.api.status.mockResolvedValue({...saved,status:'active'});await f.activate();expect(ctx.api.update.mock.calls[0][1].qualityReview).toMatchObject({expectedRevision:id(7),confirmSource:true});expect(ctx.api.status).toHaveBeenCalledWith(id(1),'active',saved.updatedAt);});
 it('校验冲突保留正文及核对说明，不自动换质量令牌重试',async()=>{const f=await use();mark(f);f.draft.content.stem[0]={type:'text',text:'人工修改仍保留'};ctx.api.update.mockRejectedValue(new LiveApiError(409,'QUALITY_REVIEW_CONFLICT','质量版本冲突'));expect(await f.save(false,true)).toBe(false);expect(f.qualityReview.note).toContain('已对照');expect(f.qualityReview.expectedRevision).toBe(id(7));expect(f.draft.content.stem[0]).toEqual({type:'text',text:'人工修改仍保留'});expect(ctx.api.update).toHaveBeenCalledTimes(1);});
 it('同身份重读迟到质量记录时保留核对输入，并拒绝旧版本提交',async()=>{const f=await use();mark(f);const newer=question();newer.recognition.quality.revision=id(99);ctx.api.get.mockResolvedValue(newer);await f.load();expect(f.qualityReview.expectedRevision).toBe(id(7));expect(f.detail.value?.recognition?.quality?.revision).toBe(id(99));expect(await f.save(false,true)).toBe(false);expect(f.error.value).toContain('旧质量版本');expect(ctx.api.update).not.toHaveBeenCalled();});
 it('已保存但尚有其他阻断项时停在草稿，不提前激活',async()=>{const f=await use();mark(f);ctx.api.update.mockResolvedValue(question());await f.activate();expect(ctx.api.status).not.toHaveBeenCalled();expect(f.error.value).toContain('仍有待处理');});
 it('结果未知保留核对记录和正文，禁止自动重发写请求',async()=>{const f=await use();mark(f);ctx.api.update.mockRejectedValue(new LiveApiError(503,'DEPENDENCY_UNAVAILABLE','保存结果未知'));expect(await f.save(false,true)).toBe(false);expect(f.uncertain.value).toBe(true);expect(f.qualityReview.confirmSource).toBe(true);expect(await f.save(false,true)).toBe(false);expect(ctx.api.update).toHaveBeenCalledTimes(1);});
 it('普通手工草稿不被识题质量门槛误拦截',async()=>{const q:any=question();delete q.recognition;ctx.api.get.mockResolvedValue(q);const f=await use();expect(f.qualityBlocked.value).toBe(false);expect(f.canActivateQuality.value).toBe(true);});
});

vi.mock("../src/live/recognitions/archive", () => ({ RECOGNITION_ARCHIVED: false, assertRecognitionAvailable: () => {} }));
