# 来源、依赖与复用边界

记录日期：2026-11-06。本文件记录实际采用方式，不将设计参考称为代码移植。

## 1. 参考项目

| 项目                                                                          | 本地版本基线                                                                | 采用方式                                                                              |
| ----------------------------------------------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| [Online-Testing-Platform](https://github.com/chachae/Online-Testing-Platform) | `2fa912e3defa69b472b2e397bc6e49019c1e5b5d`                                  | 参考教师侧栏、顶栏、中央工作区，题库／试卷列表与筛选安排；新代码自行用 Vue 实现       |
| [Moodle](https://github.com/moodle/moodle)                                    | `0580991669815767026aea115a2053e2040378af`，本地 `6.0dev (Build: 20261030)` | 参考作业分栏阅卷、测验待阅队列、保存并继续、题号状态、提交检查、成绩明细定位          |
| [Moodle Design System](https://github.com/moodlehq/design-system)             | 本地 Moodle 锁定 `5.3.0`                                                    | 参考组件状态、字体层次、间距等设计规范；不安装其 React 组件，不复制整套样式或变量文件 |
| [AdminLTE](https://github.com/ColorlibHQ/AdminLTE)                            | OES 使用 `3.0.2`                                                            | 识别 OES 外壳来源；本工程不安装其运行脚本或整套样式                                   |

检查时两个参考仓库的跟踪文件均无本轮修改。新工程位于独立 `frontend` 目录，同级演示环境也未作为本工程后台使用。

### 对照的源码位置

- OES：`oes-core/src/main/resources/templates/teacher/main/index.html` 的顶栏／侧栏／内容区组织，`teacher/include/sider.html` 的功能导航；`static/js/OesUtil.js` 的旧式 HTML 替换未采用。
- Moodle：`public/mod/assign/templates/grading_app.mustache` 的答案与评分分栏；`public/mod/assign/templates/grading_actions.mustache` 的保存动作；`public/mod/quiz/report/grading/report.php` 的待阅筛选和下一批规则。
- Moodle：`public/mod/quiz/report/overview/overview_table.php` 对待阅、缺失、数值评分的区分；`public/mod/quiz/classes/output/navigation_panel_base.php` 与相关 renderer 的题号状态。
- Moodle 设计系统是 React 控件，Boost 外壳依赖 Moodle 模板、PHP 和自身 JavaScript 运行环境，均不作为可直接插入 Vue 的组件使用。

原参考项目的 PHP／Mustache、Beetl、jQuery 插件、Bootstrap 全局样式、示例头像及品牌图未搬入新工程。界面主色、布局样式和公共业务组件在本工程自行实现。ECharts 从独立上游包安装，未复制 OES 的压缩文件或 `wonderland.js` 主题。

## 2. 已安装的直接依赖

以下实际版本来自当前 `package-lock.json` 的包条目，并以 `npm ls --depth=0` 核对；许可证为这些包的 SPDX 声明。重新安装使用 `npm ci`，不要仅根据 `package.json` 的版本范围推断实际版本。

| 依赖                    | 实际版本 | 许可       | 用途                               |
| ----------------------- | -------- | ---------- | ---------------------------------- |
| vue                     | 3.5.45   | MIT        | Vue 组件与响应式机制               |
| vue-router              | 4.6.4    | MIT        | 页面、工作位置和入口限制           |
| pinia                   | 3.0.4    | MIT        | 演示身份与少量公共状态             |
| element-plus            | 2.14.8   | MIT        | 唯一基础控件库、中文配置、统一主题 |
| @element-plus/icons-vue | 2.3.2    | MIT        | 界面图标                           |
| echarts                 | 6.1.0    | Apache-2.0 | 单次分析图表                       |
| vite                    | 7.3.7    | MIT        | 本地开发与构建                     |
| @vitejs/plugin-vue      | 6.0.10   | MIT        | Vue 编译支持                       |
| typescript              | 5.9.3    | Apache-2.0 | 前端类型约束                       |
| vue-tsc                 | 3.3.14   | MIT        | Vue 类型检查                       |
| vitest                  | 4.1.12   | MIT        | 流程与数据规则单元测试             |
| fake-indexeddb          | 6.2.7    | Apache-2.0 | Node 测试中的浏览器存储实现        |
| @playwright/test        | 1.65.0   | Apache-2.0 | 浏览器操作与布局验收               |
| @types/node             | 24.19.2  | MIT        | 开发工具类型声明                   |

安装目录保留各包原有 LICENSE；传递依赖以锁文件及对应包许可证为准。本表不是替代各包 NOTICE／LICENSE 的完整法律文本。

## 3. 许可事实与本次处理

- AdminLTE 3.0.2 上游为 [MIT](https://github.com/ColorlibHQ/AdminLTE/blob/v3.0.2/LICENSE)。本次参考其布局，不安装或复制旧外壳代码。
- Moodle 主体为 GPL v3 或以后版本；本地 Moodle Design System 的锁文件声明 `GPL-3.0-only`。本次仅借鉴结构与交互规范，不引入其业务代码或样式文件。
- OES 仓库的 LICENSE 标注 Apache-2.0，但其 README 同时写有“不得用于商业用途”。本次未拷贝它的业务源码，后续若调整复用方式应重新核对，而不能把仓库中所有资源统一当成上游基础库许可。
- ECharts 为 [Apache-2.0](https://github.com/apache/echarts/blob/master/LICENSE)，Vue、Element Plus 等依赖按各自安装包附带许可使用。

## 4. 后续维护来源清单

增加依赖或实际复制资源时，同时更新锁文件和本清单，记录具体资源、版本、上游地址、采用范围及许可。不要添加来源未核实的头像、题目图片、字体文件或现成后台主题。本地题干图片由演示操作选择，仅存入浏览器，不作为仓库素材提交。
