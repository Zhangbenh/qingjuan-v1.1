"""Render design references from OpenAPI. No HTTP server or database access."""
import json,re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
spec=json.loads((ROOT/'docs/openapi.json').read_text())
schemas=spec['components']['schemas']
archived_ids={operation['operationId'] for methods in spec['paths'].values() for operation in methods.values() if operation.get('x-runtime-status')=='archived'}
operation_count=sum(len(methods) for methods in spec['paths'].values())
available_count=operation_count-len(archived_ids)

def deref(value):
    if '$ref' not in value:return value
    current=spec
    for key in value['$ref'].removeprefix('#/').split('/'):
        current=current[key.replace('~1',
'/').replace('~0',
'~')]
    return current

def cell(value):
    return str(value).replace('|',
'\\|').replace('\n',
' ')

def encoded(value):return json.dumps(value,
ensure_ascii=False,
separators=(',',
':'))

def typ(value):
    if '$ref' in value:
        name=value['$ref'].split('/')[-1]
        return '['+name+'](api-models.md#'+name.lower()+')'
    if 'oneOf' in value or 'anyOf' in value:
        key='oneOf' if 'oneOf' in value else 'anyOf'
        return ' 或 '.join(typ(v) for v in value[key])
    if 'allOf' in value:
        return ' 且 '.join(typ(v) for v in value['allOf'])
    kind=value.get('type',
'结构约束')
    if isinstance(kind,
list):kind=' / '.join(kind)
    if kind=='array':return '数组＜'+typ(value.get('items',
{}))+'＞'
    if kind=='object' and isinstance(value.get('additionalProperties'),
dict):return '映射＜'+typ(value['additionalProperties'])+'＞'
    return kind

def constraints(value):
    parts=[]
    for key,title in [('const',
'固定'),
('enum',
'取值'),
('default',
'默认'),
('minimum',
'最小'),
('exclusiveMinimum',
'大于'),
('maximum',
'最大'),
('multipleOf',
'步长'),
('minLength',
'最短'),
('maxLength',
'最长'),
('minItems',
'最少项'),
('maxItems',
'最多项'),
('minProperties',
'最少字段'),
('format',
'格式'),
('pattern',
'格式规则')]:
        if key in value:parts.append(title+' `'+encoded(value[key])+'`')
    if value.get('uniqueItems'):parts.append('项目不可重复')
    if value.get('writeOnly'):parts.append('仅请求，不返回')
    if value.get('readOnly'):parts.append('仅返回')
    return '；'.join(parts)

def rows(properties,
required):
    result=['| 字段 | 类型 | 必填 | 约束与含义 |',
'| --- | --- | --- | --- |']
    for name,value in properties.items():
        detail='；'.join(p for p in [constraints(value),
value.get('description',
'')] if p)
        result.append('| `'+name+'` | '+cell(typ(value))+' | '+('是' if name in required else '否')+' | '+cell(detail or '见引用模型及业务规则')+' |')
    return result

def inline_objects(value, path=''):
    """Expose inline nested fields that have no named schema to link to."""
    if '$ref' in value:
        return
    if path and value.get('properties'):
        yield path, value
    for name, field in value.get('properties', {}).items():
        child_path = path + '.' + name if path else name
        yield from inline_objects(field, child_path)
    if isinstance(value.get('items'), dict):
        yield from inline_objects(value['items'], path + '[]')
    for keyword in ('oneOf', 'anyOf'):
        for branch in value.get(keyword, []):
            yield from inline_objects(branch, path)

def inline_tables(value):
    result = []
    for path, nested in inline_objects(value):
        result += ['内嵌字段 `' + path + '`（该对象存在时）：', '']
        result += rows(nested['properties'], nested.get('required', [])) + ['']
    return result

model_lines=['# API 字段模型 V1',
'',
f'日期：2026-11-17。由 [OpenAPI](openapi.json) 的字段定义整理；接口使用位置见 [接口参考](api-reference.md)。保留{operation_count}个操作编号，当前{available_count}项可用，图片识题A62—A66共{len(archived_ids)}项已归档。历史识题模型只供追溯，见[归档说明](question-recognition-archive.md)。',
'',
'固定对象均拒绝未知字段。必填与可空分别判断：字段可以“必填且可空”。数组和嵌套对象沿引用展开；额外跨字段、权限与状态规则仍须后端执行。',
'',
'JSON 数据使用 camelCase；数据库字段映射见 [数据库契约](database-contract.md)。版本属于整条逐题记录，师生共用；字段关系见 [API 契约 3.4 节](api-contract.md#34-逐题保存评分草稿和确认评分共用版本规则)。',
'']
for name,value in schemas.items():
    model_lines+=['## '+name,
'']
    if value.get('description'):model_lines+=[value['description'],
'']
    if value.get('type')=='object' and 'properties' in value:
        model_lines+=rows(value['properties'],
value.get('required',
[]))+['']
        if value.get('additionalProperties') is False:model_lines+=['未知字段：拒绝。',
'']
    else:
        model_lines+=['类型：'+typ(value)+('。'+constraints(value) if constraints(value) else '')+'。',
'']
    if value.get('oneOf') or value.get('anyOf'):
        if value.get('discriminator'):model_lines+=['分支依据：`'+value['discriminator']['propertyName']+'`。',
'']
    if value.get('allOf'):
        model_lines+=['条件约束：',
'',
 '```json',
json.dumps(value['allOf'],
ensure_ascii=False,
indent=2),
'```',
'']
    if value.get('x-validation-rules'):
        model_lines+=['额外业务校验：',
'']+['- '+text for text in value['x-validation-rules']]+['']
    model_lines += inline_tables(value)
(ROOT/'docs/api-models.md').write_text('\n'.join(model_lines)+'\n')

common_errors={'INVALID_JSON',
'UNSUPPORTED_MEDIA_TYPE',
'PAYLOAD_TOO_LARGE',
'SESSION_REQUIRED',
'SESSION_EXPIRED',
'SESSION_REVOKED',
'ACCOUNT_DISABLED',
'CSRF_INVALID',
'ORIGIN_NOT_ALLOWED',
'INTERNAL_ERROR',
'DEPENDENCY_UNAVAILABLE',
'RATE_LIMITED'}
reference=['# 青卷 API 请求与返回字段参考 V1',
'',
f'日期：2026-11-17。保留**{operation_count}个操作编号**，其中**{available_count}项当前可用**，**图片识题A62—A66共{len(archived_ids)}项已归档**；另有班级与年级2个学情接口预留。归档接口当前只返回统一不可用错误，原请求模型用于追溯，见[归档说明](question-recognition-archive.md)。',
'',
'- [接口清单与业务规则](api-contract.md)',
'- [全部字段模型](api-models.md)',
'- [错误码与恢复方式](api-errors.md)',
'- [登录与会话规则](auth-session.md)',
'- [可校验 OpenAPI 3.1 契约](openapi.json)',
'',
'## 统一约定',
'',
'| 项目 | 规则 |',
'| --- | --- |',
'| 地址 | 下方路径均省略 `/api/v1` |',
'| 请求体 | 除图片 multipart 外使用 application/json；无body的动作不需空JSON |',
'| 成功响应 | 直接返回资源或列表对象，不包一层data；读取/更新通常200，新建通常201 |',
'| 列表 | `items/page/pageSize/total`；page默认1、pageSize默认20、最大100 |',
'| 阅卷队列 | 使用游标及pageSize，按学生或按答案分页，不使用混合单位 |',
'| 未知字段 | 请求体、查询参数的未知字段均拒绝，返回422；空值与省略不同 |',
'| 时间 | UTC RFC3339、Z结尾；updatedAt令牌完整保留，后端保证其严格变化 |',
'| JSON大小 | 首版JSON请求上限2 MiB；multipart总上限6 MiB，单张图片不超过5 MiB |',
'| 保存 | 先校验原始十进制精度与范围；事务提交成功后才返回成功 |',
'| 来源与CSRF | 所有写请求检查Origin/Referer及CSRF，具体规则见会话文档 |',
'| 当前身份 | 由Cookie会话确定；不接受客户端指定操作人、角色、正式评分来源 |',
'| 读取边界 | 无权访问的对象按404处理；可见对象但缺管理权限返回403 |',
'| 缓存 | JSON no-store；受保护图片private,no-store |',
'',
'`GET /me` 是匿名引导例外：未登录也可返回200和CSRF。其余业务接口仍须有效登录。HTTP错误body统一为 ErrorResponse，完整说明见错误码文档。',
'',
 '## 接口索引',
'',
'| 编号 | 方法 | 路径 | 用途 |',
'| --- | --- | --- | --- |']
operations=[]
for path, methods in spec['paths'].items():
    for method,operation in methods.items():
        operations.append((operation['operationId'],
path,
method,
operation))
operations.sort()
for code,path,method,operation in operations:
    reference.append('| ['+code+'](#'+code.lower()+') | '+method.upper()+' | `'+path+'` | '+cell(operation['summary'])+' |')
reference+=['']
for code,path,method,operation in operations:
    reference+=['## '+code,
'',
 '**'+operation['summary']+'**　`'+method.upper()+' /api/v1'+path+'`',
'',
operation.get('description',
''),
'']
    mode=operation.get('x-session-mode',
'authenticated')
    reference+=['会话：'+{'anonymous':'无需已登录，但需先由GET /me建立匿名会话与CSRF。',
'optional':'允许无有效会话的幂等退出；有效会话仍验证CSRF。',
'bootstrap':'允许匿名；读取当前身份并引导CSRF。',
'authenticated':'须有效登录，并按对象范围检查权限。'}[mode],
'']
    params=[deref(item) for item in operation.get('parameters',
[])]
    ordinary=[item for item in params if item['in']!='header']
    if ordinary:
        reference+=['参数：',
'',
'| 名称 | 位置 | 类型 | 必填 | 约束与含义 |',
'| --- | --- | --- | --- | --- |']
        for parameter in ordinary:
            value=parameter['schema']
            detail='；'.join(p for p in [constraints(value),
parameter.get('description',
''),
value.get('description',
'')] if p)
            reference+=['| `'+parameter['name']+'` | '+parameter['in']+' | '+cell(typ(value))+' | '+('是' if parameter.get('required') else '否')+' | '+cell(detail or '见引用类型')+' |']
        reference+=['']
    else:reference+=['路径及查询参数：无。',
'']
    headers=[p for p in params if p['in']=='header']
    if headers:
        reference+=['请求头：'+ '；'.join('`'+p['name']+'`'+(' 必填' if p.get('required') else ' 按会话规则') for p in headers)+'。',
'']
    request=operation.get('requestBody')
    if request:
        for content_type,content in request['content'].items():
            reference+=['请求体（'+content_type+'）：'+typ(content['schema'])+'。',
'']
            expanded=deref(content['schema'])
            if expanded.get('properties'):reference+=rows(expanded['properties'],
expanded.get('required',
[]))+['']
            reference += inline_tables(expanded)
    else:reference+=['请求体：无。',
'']
    if operation.get('x-runtime-status')=='archived':
        reference+=['历史请求已归档，当前无成功返回。', '']
    else:
        reference+=['成功返回：', '', '| HTTP | 模型或内容 | 说明 |', '| --- | --- | --- |']
    for status,result in operation['responses'].items():
        if not status.startswith('2'):continue
        if '$ref' in result:result=deref(result)
        returned=[]
        for media,value in result.get('content',
{}).items():
            returned.append(typ(value['schema']) if media=='application/json' else '`'+media+'` 文件内容')
        reference+=['| '+status+' | '+cell('；'.join(returned) or '无body')+' | '+cell(result.get('description',
''))+' |']
    reference+=['']
    business=[c for c in operation.get('x-error-codes',
[]) if c not in common_errors]
    if business:reference+=['本接口业务错误：'+ '、'.join('`'+c+'`' for c in business)+'。',
'']
    statuses=sorted([key for key in operation['responses'] if not key.startswith('2')],
key=int)
    reference+=['声明的错误HTTP状态：'+ '、'.join(statuses)+'；相应通用会话、来源、字段及服务错误见 [错误码](api-errors.md)。',
'']
reference+=['## 后续预留接口',
'',
'以下仅保留方向，不生成空响应接口，也不计入已实现业务验收。',
'',
 '| 编号 | 路径 | 已知必填筛选 | 状态 |',
'| --- | --- | --- | --- |']
for item in spec['x-reserved-endpoints']:
    reference+=['| '+item['operationId']+' | `'+item['path']+'` | '+', '.join('`'+v+'`' for v in item['requiredFilters'])+' | 指标及返回模型另行确定 |']
reference+=['',
'## 第一阶段校验范围',
'',
'静态检查覆盖OpenAPI结构、模型引用、操作计数、参数位置、正反例及学生字段白名单。第一阶段历史记录见[校验记录](api-stage1-checks.md)；首轮收尾结果见[收尾验收](first-round-cleanup-acceptance.md)。权限、事务、会话和浏览器的运行验证见[后端验收](../backend/ACCEPTANCE.md)。',
'']
(ROOT/'docs/api-reference.md').write_text('\n'.join(reference)+'\n')

errors=['# 青卷 API 错误码 V1',
'',
f'日期：2026-11-17。错误定义来自 [OpenAPI](openapi.json)；逐接口允许的错误见 [接口参考](api-reference.md)。当前{available_count}项业务可用，识题A62—A66已归档并返回 `RECOGNITION_ARCHIVED`。旧识题错误码保留用于历史记录，见[归档说明](question-recognition-archive.md)。',
'',
'## 统一错误格式',
'',
'```json',
'{',
'  "error": {',
'    "code": "VERSION_CONFLICT",',
'    "message": "答案记录已发生变化",',
'    "currentVersion": 4',
'  },',
'  "traceId": "00000000-0000-4000-8000-000000000999"',
'}',
'```',
'',
'| 字段 | 必填 | 说明 |',
'| --- | --- | --- |',
'| `error.code` | 是 | 稳定业务码，前端据此处理，不根据中文message猜测 |',
'| `error.message` | 是 | 中文提示，不包含SQL、堆栈、Cookie、密码或其他学生数据 |',
'| `error.fieldErrors[]` | 否 | 输入错误的field/code/message；只给字段位置，不回显密码或敏感原值 |',
'| `error.currentVersion` | 否 | 已授权当前作答记录的最新版本；只用于冲突恢复 |',
'| `error.currentUpdatedAt` | 否 | 已授权资源的服务器更新时间令牌 |',
'| `error.retryAfterSeconds` | 否 | 限流等待秒数，与Retry-After头一致 |',
'| `traceId` | 是 | 服务器追踪编号，与X-Trace-Id头一致；不是发布业务requestId |',
'',
'HTTP错误不伪装为200成功。403表示角色或可见对象上的操作不被允许；对象不存在和无权读取统一404。查询／请求体未知字段属于422。格式错和业务状态错分别处理。',
'',
 '## 错误码表',
'',
'| HTTP | code | 默认提示 | 前端处理 |',
'| --- | --- | --- | --- |']
for code,value in spec['x-error-catalog'].items():
    errors+=['| '+str(value['httpStatus'])+' | `'+code+'` | '+cell(value['message'])+' | '+cell(value['clientAction'])+' |']
errors+=['',
'## 提交与退出的例外',
'',
'- 已提交的合法重试返回原回执，不因任务随后关闭或旧版本而改报错误。',
'- 相同发布编号及相同规范化参数返回既有任务；真正的新发布才使用新编号。',
'- 已退出或无有效会话的同源退出返回200；其他业务接口仍需有效登录。',
'- GET /me可返回匿名200，只表示身份引导成功，不表示业务授权。',
'',
'## 出错时保存状态',
'',
'版本或状态冲突保留当前输入，不跳下一份。网络超时或503时，写入结果可能未知，应先读回核对。仅确认CSRF在业务执行前被拒绝时，才可刷新令牌后重新发起；仍应重新核对身份与版本。',
'',
 '服务端未知异常统一500，依赖不可用503。不能把数据库已有约束测试通过等同于API错误处理已实现。',
'']
(ROOT/'docs/api-errors.md').write_text('\n'.join(errors)+'\n')
print('rendered api-reference.md, api-models.md, api-errors.md; models='+str(len(schemas)))
