# 五年级试卷导入预览工具

本目录包含指定五年级A3图文对齐版的离线整理和后续本机维护工具。题干、选项、表格和图片以原Word为准，旧JSON只补充出处、标签和解析。

日常在题库“批量导入”使用版本3 ZIP。可将审定目录中的题面、答案与引用图片制成新的版本3包，上传后由所选册书范围内的AI生成知识点建议。完整格式见[ZIP知识点匹配](../../docs/question-import-matching.md)。

```sh
uv run --project backend python tools/exam_import/build_upload_package.py --source REVIEWED_DIRECTORY --package-id NEW_UUID --output NEW_PACKAGE.zip
```

`--legacy-receipt-only`用于复现已成功导入的版本1原包。`register_legacy_import.py`默认只读核验，`--apply`只登记旧37题成功回执。具体命令见[历史回执说明](../../docs/question-import.md)。

## 当前使用：独立题预览版

当前导入候选为`import-packages/grade5-science-a3-independent-v2/`，保留原第1—24、27—39题，共37题、每题2分、合计74分。原第25—26、41—45、46—50题按原共用情境题组整体排除，第40题因引用第39题实验记录排除。第39题材料完整，继续保留；同知识点不等于题目依赖。

第34题“老师再用”改为“老师用”，第38题去掉开头“接着，”，仅去语言衔接，其他题面、选项、答案、分值和图片不变。原题号和importKey保留，不补新题、不重新折算100分。筛选与改动记录见新包manifest.selection；原50题包保留用于复核和以后恢复。

在项目根目录从完整包生成独立版：

```sh
python3 tools/exam_import/select_independent.py
```

重建已有独立版需显式`--overwrite`，只接受可核对来源的同类生成包，不能覆盖原50题包或原资料。重建会重写生成的README/REVIEW，并清除旧的两份验证报告，人工批注请先备份，随后重新验收。首次运行先按下一节生成原50题包。

校验完整包来源及本次筛选、题目内容、资源、A08字段：

```sh
uv run --project backend python tools/exam_import/verify_package.py import-packages/grade5-science-a3-independent-v2 --source-root '/Users/zhangbenchley/Desktop/工作文档/期末出卷' --report import-packages/grade5-science-a3-independent-v2/verification.json
```

筛选溯源校验需要同级保留`grade5-science-a3-v1`；独立版HTML预览本身只使用包内资源，可以单独解压查看。

启动当前预览：

```sh
python3 -m http.server 8766 --bind 127.0.0.1 --directory import-packages/grade5-science-a3-independent-v2
```

另开终端执行浏览器检查：

```sh
node tools/exam_import/verify_preview.mjs http://127.0.0.1:8766/preview.html artifacts/exam-import-independent-review
```

检查按实际导入JSON核对37张卡片、原题号导航、图像、答案开关和三个桌面尺寸，无写请求。逐题截图保存在忽略的`artifacts/`中；不会操作已打开的真实题库页面。

## 导入真实本机题库

`import_local.py`是显式的本机维护命令，读取应用账号配置，复用现有题目校验、图片校验、私有存储和引用权限规则。它不新增HTTP接口、表、账号或登录会话，也不创建试卷。目标教师必须正常启用且明确指定。

先进行只读核对，以下账号是当前本机已有教师，其他环境应使用自己的教师登录名：

```sh
uv run --project backend python tools/exam_import/import_local.py --teacher-login teacher --report .local-imports/grade5-independent-teacher-plan.json
```

用户确认导入内容后，加`--apply`实际写入：

```sh
uv run --project backend python tools/exam_import/import_local.py --teacher-login teacher --apply --report .local-imports/grade5-independent-teacher-import.json
```

默认只接受已校验的37题独立版；可加`--source-root`重新对照原Word资料。只导入40个实际使用的图片，包内两张仅供溯源的组合图不上传。元数据和37题在同一数据库事务保存，已有题目不修改。

同一教师、同一包使用固定编号，重复运行先持批次锁核对：完整一致则返回`already_imported`且新增数为0；部分编号或内容冲突则停止，不能据此覆盖教师后续修改。文件只创建、不覆盖，已有同编号路径必须逐字节一致才能复用。提交结果未知时保留图片和计划，不自动重发；先去掉`--apply`核对已存在结果。

导入前备份数据库及私有图片目录。映射记录保存在忽略的`.local-imports/`下，文件权限600，包含原题号、importKey、正式题目及媒体编号和来源摘要，不包含密码、Cookie或数据库连接串。预览包继续保留为导入前核对快照；正式内容从真实题库查看。

隔离测试命令（创建并清理随机临时数据库，不往主库写测试题）：

```sh
uv run --project backend pytest tools/exam_import/test_import_local.py -q
```

本次实际导入结果、备份位置及执行过的校验见[导入验收记录](IMPORT-ACCEPTANCE.md)。

## 原始完整50题版

在项目根目录执行：

```sh
python3 tools/exam_import/build.py
```

需要现有frontend/node_modules中的Playwright及其Chromium，用于将21个原始数据表格和第1题的四个原SVG图形渲染为PNG；Python部分只使用标准库。可以使用`--source-root`指定原资料文件夹、`--output`指定输出目录；原资料不改写。对同一个生成包明确重建时使用`--overwrite`，该选项只接受已有完整预览包，拒绝覆盖任意非空目录或源输入文件的上级目录。`--skip-table-render`跳过表格PNG，只供检查表格HTML，输出不是完整可交付包。

输出包括questions.json、manifest.json、assets、tables、option-drawings、preview.html及使用说明。image.assetPath是导入包字段；未来导入器须先A11上传，再转换为A08认可的mediaId。本阶段不提供正式入库命令。

第1题从既有四项镜片SVG中分离对应图形，保留path和transform，不添加镜片名称；第5题使用相同的四张原独立照片。两张Word组合图仅保留溯源，其余图片用于题目；图示选项的图片与文字处于同一选项内。题N图编号前缀删除，真实说明放在图下，原始图注与转换记录保留在manifest。

关键校验：原题号1—50连续且唯一；参考答案Word与四份编辑JSON全部一致；每题完整A—D选项；共用情境与Q26/Q40前题数据补全；每题最多四张不同图片；遇到合并表格、缺图、选项不完整或来源格式变化直接停止，不能猜测补齐。

## 独立校验

使用后端已经锁定的Pydantic和Pillow依赖，校验包内路径、图片字节与限制、表格单元格、答案和全部50道题的A08字段。图片路径仅在内存中替换为测试UUID，不上传图片，不连接数据库。

```sh
uv run --project backend python tools/exam_import/verify_package.py --source-root '/Users/zhangbenchley/Desktop/工作文档/期末出卷' --report import-packages/grade5-science-a3-v1/verification.json
```

省略`--source-root`时只核对导入包，不声称已经对照源Word。`--report`指定报告输出位置。

### 原50题版浏览器检查

先在一个终端启动仅服务该包的本机网页：

```sh
python3 -m http.server 8767 --bind 127.0.0.1 --directory import-packages/grade5-science-a3-v1
```

另开终端执行：

```sh
node tools/exam_import/verify_preview.mjs http://127.0.0.1:8767/preview.html artifacts/exam-import-review-v1
```

该检查使用独立无头浏览器，验证50道题、全部图片加载、答案开关、三个桌面尺寸和无写请求，保存逐题截图至忽略的`artifacts/exam-import-review/`。不会使用或切换当前已打开的题库页面。
