# 图片识题归档验收记录

日期为2026-11-17。当前题目录入使用手工维护和标准ZIP导入，图片识题A62—A66已归档。

## 功能核对

- A62—A66通过既有会话、教师权限、来源和CSRF校验后，统一返回503及RECOGNITION_ARCHIVED。请求在读取上传体前拒绝。
- 默认启动不读取AI私有配置，不启动识题执行器。遗留启用变量和失效AI参数不能解除归档。
- 原识题地址跳转草稿列表，题库不显示图片识题入口。编辑页不挂载识题上下文、识别建议、质量面板或原图裁图弹窗。
- 原识题草稿通过普通题库接口读取、手工编辑和完整校验后确认。旧质量记录保留，归档期间不写入AI核对结果。
- A55 ZIP图文导入、重放核对、题库分页、五种题型编辑、普通配图和A61草稿删除继续可用。

## 已执行的检查

| 检查 | 实际结果 |
|---|---|
| 前端单元测试 | 51个文件、572项通过 |
| 前端类型检查 | 通过 |
| 前端生产构建 | 通过，识题页面与上下文组件未进入生产包 |
| 隔离浏览器归档场景 | 2项通过 |
| 隔离浏览器ZIP导入 | 4项通过，含图文、重放、错误恢复与三个桌面尺寸 |
| 隔离浏览器题库维护 | 6项通过，含配图、权限、保存异常与三个桌面尺寸 |
| 隔离浏览器分页 | 1项通过 |
| 后端全量回归 | 最终911项通过，1项依赖弃用提示 |
| 后端归档、普通草稿及ZIP专项 | 64项通过 |
| 显式隔离设置下保留的识题实现 | 108项通过，供应商使用虚构响应 |
| 历史部署配置测试 | 32项通过 |
| OpenAPI与文档契约 | 68个保留编号、63项可用、5项归档、138个正反例和24个JSON代码块通过 |

浏览器各组分别使用新的临时数据库、临时图片目录及默认归档应用。首次把四组放在同一个临时库运行时，分页断言受到前一组新增题目影响；按各组独立数据库重跑后13项全部通过，未修改分页实现。

后端全量首轮的两个历史识题URL用例仍要求识题上下文，已让这两个用例显式使用历史隔离设置。整份部署配置测试32项复测通过；其余默认测试继续验证实际归档状态。修复后重新执行完整后端回归，911项全部通过（195.07秒），有1项既有Starlette依赖弃用提示。

## 本机生效与数据核对

- 已重启本机127.0.0.1:8000服务，存活和就绪检查均返回200。127.0.0.1:5173使用更新后的前端。
- 对主库public模式14张表、455条记录做只读聚合指纹比较，归档前后一致。
- 64个本机媒体与识题私有文件的摘要一致，已有数据库迁移文件摘要一致。
- 本次修改没有向主库写入演示题目，也没有调用外部识题模型。原识题数据、原图、建议与历史题目保留。
- 工作文件快照、实际执行日志与保存核对记录位于本机私有目录.local-imports/archive-recognition-20261117/。

本次运行验收覆盖本机版本。正式服务器部署状态另行记录。

## 复查命令

```sh
backend/.venv/bin/python docs/tools/check_api_contract.py
backend/.venv/bin/python -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
backend/.venv/bin/python backend/tests/run_live_e2e.py recognition.spec.ts
backend/.venv/bin/python backend/tests/run_live_e2e.py question-import.spec.ts
backend/.venv/bin/python backend/tests/run_live_e2e.py questions.spec.ts
backend/.venv/bin/python backend/tests/run_live_e2e.py question-pagination.spec.ts
```
