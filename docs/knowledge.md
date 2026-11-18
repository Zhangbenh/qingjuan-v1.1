# 标准知识点：实体、契约与运行边界

本期固定“册书→单元→课时→具体知识点”四层。题库只选择第四层编号，服务器沿上级关系生成四类独立标签。跨课、跨单元的题目可选择多个点；名称没有空白，界面不拼接目录路径。

完整链路是：维护教师建立目录→录题教师选具体点→后端核对学科、层级和启用状态→事务保存题目与关联→返回按编号区分的四类标签→组卷时保存冻结副本。目录名称不承担编号的职责。

## 两个实体

### `knowledge_nodes`

| 字段 | 作用与约束 |
| --- | --- |
| `id` | UUID，稳定编号；审定目录按固定源编号生成UUIDv5 |
| `node_type` | `book/unit/lesson/point`，建立后不可变 |
| `parent_id` | 册书为空，其余必须是相邻的上一级；建立后不可变 |
| `parent_type` | 数据库自动生成，配合组合外键保证层级；有限四层排除循环 |
| `name` | 1—50字符，无空白、无目录路径；非根同父唯一，停用仍占名称 |
| `sort_order`、`status` | 正整数显示顺序；`active/inactive`；上级停用使后代不可新增选择 |
| `subject/publisher/edition/grade_level/volume` | 仅册书填写，全部必填；身份组合唯一且建立后不可直接修改 |
| `content_scope/description/boundary/source_refs` | 仅具体点填写；范围为教材、教材拓展或项目补充；考查说明必填，边界可空，来源最多20项 |
| `created_by/updated_by` | 实际维护教师，由后端取登录身份 |
| `created_at/updated_at` | 创建时间和编辑令牌，服务器维护 |

册书年级1—12，册别为上册、下册或全一册。`description`为1—2000字符，`boundary`最多2000字符。每项来源只含`title/url/location`：标题1—200，HTTP(S)地址1—2000，位置0—200字符。

目录只停用，不删除。普通文字纠错保留编号；改变含义、迁移上级或更换版本应新建节点，再明确调整题目。停用上级不批量改写子级状态。排序不代表难度、主次或权重。

### `question_knowledge_links`

| 字段 | 作用与约束 |
| --- | --- |
| `question_id`、`point_id` | 联合主键，一题一具体点只出现一次 |
| `point_type` | 自动固定为`point`，组合外键拒绝前三层 |
| `created_by/created_at` | 建立关联的教师及时间 |

题目最终必须有1—20个同学科具体点，包括归档题。数据库在事务结束时检查最终集合，因此允许事务内先删后增；真正删除题目时关联随题删除。关联增删自动推进题目编辑令牌，空操作或仅调整请求排列不推进。

`questions.knowledge_tags`保留为旧迁移备份，正式归属由关联表确定。历史字段不再承担编辑、过滤或统计依据。

## 读写契约

题库创建和完整更新只提交`content.knowledgePointIds`，必填、1—20项、UUID、不可重复。客户端不能回写`knowledgeGroups`或`knowledgeTags`，不能提交未知名称要求服务器自动建目录。

返回含三种用途不同的字段：

| 返回字段 | 用途 |
| --- | --- |
| `knowledgePointIds` | 具体点编号，编辑时选择的集合 |
| `knowledgeGroups` | `books/units/lessons/points`四组节点，保留编号、上级、名称和元数据；同名异归属不合并 |
| `knowledgeTags` | 兼容旧显示的独立名称数组，文字去重，不再限制四层合计20项；仅用于显示 |

四类标签各自多值；不依据数组位置配对，也不生成课时与知识点的笛卡尔积。新界面按节点编号展示，两个同名点仍显示两个标签，通过提示辨别归属。名称无空格、制表符、换行等空白。

题库列表使用`knowledgeNodeIds`（逗号分隔UUID）及`knowledgeMatch=any|all`。任一层节点都按后代具体点匹配，按题目去重；同名目录不互相混入。旧`knowledgeTag`地址要求重新选择，不按名字猜编号。

## 目录接口与权限

所有路径带`/api/v1`前缀。

| 方法与路径 | 输入和结果 |
| --- | --- |
| `GET /teacher/knowledge-nodes` | `parentId/nodeType/bookId/keyword/status`可选；默认含启停节点，返回`{items:[],permissions:{canManage}}` |
| `GET /teacher/knowledge-nodes/{nodeId}` | 返回单个节点及`effectiveActive/selectable` |
| `POST /teacher/knowledge-nodes` | 新建节点；身份、上级和类型在此确定 |
| `PATCH /teacher/knowledge-nodes/{nodeId}` | 完整提交可变字段及原样`expectedUpdatedAt` |
| `GET /teacher/knowledge-nodes/{nodeId}/usage` | 同一读取快照统计覆盖点数、可选点数、本人题目汇总；维护者额外查看全库汇总 |

教师均可读。写入还要求`QINGJUAN_KNOWLEDGE_MAINTAINER_IDS`独立白名单，初始仅现有37题创建教师；不沿用“任意教师均可修改目录”的推断。真实入口`/live/teacher/knowledge`提供独立知识点管理页，沿用教师空间外框。写接口沿用会话、同源、CSRF和编辑令牌检查。

保存题目时先锁题目并检查令牌，再按稳定顺序对所选点及全部祖先加共享锁，防止“检查启用后，提交前被停用”。原有关联未改变可保留停用点，差异更新不删除重插；移除后重新选择须整条链启用。更换学科时复核最终全部关联。

`INVALID_KNOWLEDGE_SELECTION`表示选择、学科或启用链不合法；`KNOWLEDGE_NODE_CONFLICT`表示同父名称或册书身份重复。未知对象、无权限和并发覆盖沿用现有公共错误。

## 管理页面与关联题目

教师侧栏在“我的题库”之后提供“知识点管理”，路由为`/live/teacher/knowledge`。保留现有LiveShell、PageHeading、表单、表格、抽屉和未保存确认风格。左侧四层目录支持名称或归属路径搜索，匹配时保留祖先；默认显示全部状态，另可筛选正常可用、暂不可用。当前节点、目录筛选、右侧页签及关联题目分页可从网址恢复。

右侧以“基本信息／我的关联题目”组织。新增、编辑在抽屉中进行，类型和上级随创建位置确定；既有上级、层级及册书身份只读。所有层可维护名称和显示顺序，具体点另提供范围、考查说明、内容边界、最多20条来源及编号复制。名称无空白，同父重名包括停用记录均拒绝。

启停单独确认，不在编辑中即时切换。提交须从同一服务端详情提取全部可变字段并携带该详情的编辑令牌，再改变status；不能只发送status，也不能把完整只读节点直接回传。停用上级会使其下点不可新增选择，但不改写子节点自身状态；恢复上级不恢复单独停用的孩子。

关联题目复用本人题库接口，默认`status=all`、每页20条，按当前节点及其后代点查询并按题目去重。可预览；允许编辑的题目跳到原题目编辑页，返回固定知识点管理路径并恢复目录、筛选与分页上下文。普通教师仍可维护本人题目，目录只读权限不限制其既有题目权限。

使用统计返回`nodeId/nodeUpdatedAt/asOf/coveredPointCount/selectablePointCount/myQuestions/catalogQuestions`。两个题量对象均为`active/archived/total`；普通教师`catalogQuestions=null`，维护者才获得全库汇总，任何情况都不返回他人题号或题面。覆盖点数包含停用点，当前可选点数要求整条祖先链启用。题量只统计题库关联，不统计卷内历史副本。

统计在一次读取快照中产生，asOf仅表示查看时点；目录维护令牌不随题目关联变化推进。停用确认不承诺预览数量完全不变，后台仍通过既有锁定和编辑令牌保护实际操作。

抽屉关闭、切换目录或页签、离开模块和退出均采用现有三选未保存确认。保存失败保留输入；旧令牌冲突要求读取最新版本；结果未知先核对，不自动重复新增或状态写入。切换节点或账号后丢弃迟到响应。

## 卷内副本与导入

新卷内项保存完整`knowledge_snapshot`：版本、具体点编号、四类节点及上级、名称、册书身份、范围和捕获时间。读取只使用该项冻结内容。题库和目录后续修改不改历史试卷。

现有卷内项的编号集合未改变时保留原快照，改变选择才生成整项新快照。复制试卷沿用服务器读取的原快照。旧无编号快照保持可读，可用空`knowledgePointIds`保留自身旧快照；不从当前来源题补造历史编号。新项必须1—20点。来源继承仅限服务器核验的该题数据，不接受客户端伪造来源以借用停用点。卷内保存绝不回写题库关联。

新导入使用 V3 ZIP。上传时选择册书，系统保存题库草稿和知识点建议，教师核对后保存所选具体点。已登记 V1 原包可继续核对回执。V2 停止接收。

标准包与转换工具见[导入说明](question-import.md)。学生题面白名单不增加知识点、参考答案或评分字段。

## 迁移、验收和回退

新增迁移为[005](../database/migrations/005_knowledge.sql)，不改001—004。审定种子为[229节点及37题映射](../database/seeds/jk2026-science-5a.json)，保留调研源编号。UUID规则为`uuid5(NAMESPACE_URL,"qingjuan:knowledge:v1:"+sourceCode)`。

迁移工具默认只读，必须提供私人备份中的逐表基线；先核对题目编号、原标签、内容、创建教师、编辑令牌及全部其他业务表，再允许显式提交。目录和50次关联在同一事务写入；再次执行只核验，不新增、不覆盖。

```bash
backend/.venv/bin/python tools/knowledge/migrate_catalog.py --baseline PRIVATE_BACKUP/before-public-data.json
backend/.venv/bin/python tools/knowledge/migrate_catalog.py --baseline PRIVATE_BACKUP/before-public-data.json --apply
```

正式切换前更新数据库、41个图片文件和工作文件备份，暂停业务写入；在隔离库先完成恢复、005升级、回填、重复执行及旧快照核对。验收要求37题、229节点、50关联，题面、答案、分值及图片不变，原卷、任务、学生名单及回执不变，真实浏览器逐个标签无空白。

失败时保持新服务关闭，恢复本次备份数据库及图片，撤销恢复出的旧会话，再恢复本次涉及的工作文件；不重置仓库，不覆盖用户原有未提交改动。数据库恢复与图片恢复均须核对校验值。
