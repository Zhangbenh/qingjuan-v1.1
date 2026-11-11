# 五年级试卷导入预览构建器

这是针对指定五年级A3图文对齐版的离线整理工具，没有数据库或HTTP写入功能。题干、选项、表格和图片以原Word为准，旧JSON只补充出处、标签和解析。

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

## 浏览器预览检查

先在一个终端启动仅服务该包的本机网页：

```sh
python3 -m http.server 8766 --bind 127.0.0.1 --directory import-packages/grade5-science-a3-v1
```

另开终端执行：

```sh
node tools/exam_import/verify_preview.mjs
```

该检查使用独立无头浏览器，验证50道题、全部图片加载、答案开关、三个桌面尺寸和无写请求，保存逐题截图至忽略的`artifacts/exam-import-review/`。不会使用或切换当前已打开的题库页面。
