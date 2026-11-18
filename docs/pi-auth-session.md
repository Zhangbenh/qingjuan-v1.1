# 独立 Pi 学生客户端认证契约

Pi 客户端是独立构建与独立入口，复用现有学生答题、题图、保存、交卷和回执服务。
原 `frontend/` 源码、产物与网页 A01—A66 契约保持不变。

## 入口与请求

本文路径相对 `/api/v1`。当前子路径部署的完整接口基址为 `/qingjuan/api/v1`；
Pi 静态页面的资源基址与此不同，客户端须显式配置接口基址，不能从静态资源目录推导。

| 编号 | 方法与路径 | 请求与结果 |
| --- | --- | --- |
| P03 | `GET /pi/me` | 引导独立匿名 CSRF，或读取当前学生身份并续浏览器 Cookie；不接收请求体 |
| P01 | `POST /pi/auth/login` | 严格 JSON `{loginName, password}`；必须有 Pi CSRF 和合法 Origin；只有有效学生可登录 |
| P02 | `POST /pi/auth/logout` | 无请求体；有效会话必须验证 Pi CSRF 与 Origin；撤销本条会话并清 Pi Cookie；重复退出成功 |

Pi 认证路径固定选择 Pi Cookie，`X-Qingjuan-Client: pi` 可统一随所有 Pi 请求发送。
没有此标识的共享业务请求只使用原网页 Cookie；不得因原 Cookie 不存在而改用 Pi Cookie。
标识是凭据选择信息，不授予权限。未知值、重复标识均返回 `422 VALIDATION_ERROR`。

共享业务请求必须携带唯一的 `X-Qingjuan-Client: pi`：

- A49—A54：`/student/tasks` 及任务读取、开始、逐题答案、交卷、回执。
- A12：`/media/{mediaId}/content`。Pi 客户端使用带标识的 `fetch` 获取 Blob 后显示；
  普通 `img src` 不会携带自定义请求头。

Pi 通道不开放教师、原网页 `/me`、账户改密等其他入口，返回 `403 FORBIDDEN`。
请求使用 `credentials: "same-origin"`；保存和交卷继续携带 Pi `X-CSRF-Token`。
错误、版本冲突、未知保存/提交结果与原业务接口相同，不自动重发写请求。

## 独立响应与 Cookie

P01、P03 返回与网页相同的顶层字段：`authenticated/user/session/csrfToken/serverTime`。
匿名时 `authenticated=false`、`user=null`、`session=null`，仍提供当前 Pi 匿名 CSRF。
已登录时 `user` 沿用原用户投影且 `role` 固定为 `student`，`session` 为：

```json
{
  "policy": "pi_remembered",
  "authenticatedAt": "2026-11-13T08:00:00.000000Z",
  "lastSeenAt": "2026-11-13T08:00:00.000000Z",
  "idleExpiresAt": null,
  "absoluteExpiresAt": null
}
```

P02 返回 `{"authenticated":false}`。错误沿用 `ErrorResponse`，包含 `traceId` 和公开错误码。
错误密码、未知/停用账号以及教师账号统一为 `401 INVALID_CREDENTIALS`；认证过程共享网页
同一个 `AuthService.limiter`，不能切换入口绕过账户或 IP 预算。

正式 Pi Cookie 为 `__Host-qj_pi_session`；本机 loopback HTTP 验证为 `qj_pi_session`。
均使用 `HttpOnly; SameSite=Lax; Path=/`，正式环境另有 `Secure`，不设置 Domain。
Pi 账号凭据不会放进 JSON、JS 存储、URL 或启动脚本。登录成功和有效 P03 使用相同随机
Cookie 续 `Max-Age=31536000`（365 天）；共享答题请求不设置 Cookie。原网页 Cookie 独立。

客户端在开机/重新进入时调用 P03；持续开启时可基于实际操作，在低频限流后再次调用 P03，
保持浏览器期限。不得通过刷新整页续期，以免丢失未确认输入。有效业务请求更新服务器
`last_seen_at`，不把它误当成每次必须重发 Cookie。

服务端也强制执行连续 365 天未使用到期：仅当
`now < last_seen_at + 365 days` 才允许认证，恰好到达边界即过期。有效 P03 和已授权的
学生/题图请求更新 `last_seen_at`，延长服务端的空闲期限；没有固定的登录年龄上限。
必须先判定未过期，再更新最后使用时间。共享请求对过期凭据返回 `SESSION_EXPIRED`，
P03 对过期凭据返回新匿名状态；手动重放旧 Cookie 不能复活会话。

Pi 不采用原网页 30 分钟空闲/12 小时登录年龄限制。浏览器 Cookie 与服务端空闲期限均
为 365 天；连续一年未成功使用或删除专用 profile 后，需要正常登录一次。服务端不会凭
姓名、设备名称或客户端标识重新授予身份。改密、退出和停用等可在这之前撤销会话。

## 数据、兼容与撤销

增量迁移 `008_pi_sessions.sql` 为 `auth.sessions` 增加 `policy`，默认 `web`：

| policy | 身份与到期 |
| --- | --- |
| `web` | 原匿名/登录行为，有限日期，30 分钟空闲/12 小时绝对上限不变 |
| `pi_anonymous` | 必须匿名，固定 15 分钟，不能访问业务 |
| `pi_remembered` | 必须已认证且为有效学生；两个物理到期字段为空，服务端从 `last_seen_at` 计算 365 天空闲期限 |

只有 Pi 专属响应返回空到期字段；原网页 AuthState 的日期仍为非空字符串。
008 已进入迁移账本，其字节和校验值保持不变。历史 SQL COMMENT 中的
`without server idle/age expiry` 不作为现行认证依据：空字段仅表示不存储物理截止列，
不表示凭据永不过期；现行运行时仍强制执行上述 365 天计算期限，无需新迁移。
数据库仅保存随机凭据摘要。凭据即使被放到另一 Cookie 名称，仍必须通过会话 policy
匹配，不能跨通道使用或撤销另一个通道的有效记录。

退出撤销本条 Pi 会话。本人改密、教师重置密码、停用继续通过原有用户会话撤销逻辑
覆盖所有通道。若认证发现 Pi 记住会话的用户不再是学生，将持久撤销该会话（`replaced`）
后返回 `SESSION_REVOKED`。当前数据库本身仍保留用户角色不可变约束。

中间件预检、学生路由、图片路由共用一个凭据选择器；错误响应只清所选通道 Cookie。
P03 对已撤销会话返回新的匿名状态；客户端必须将此与网络/503故障分开，不能把未确认
网络结果伪造成匿名成功。所有 JSON 保持 `no-store`，受保护题图保持 `private, no-store`。

## 升级与回退边界

先备份，再将 008 迁移与支持 Pi policy 的后端一起发布；迁移默认保留所有已有网页行。
禁止将修改过的 001—007 迁移替代现有迁移。回退旧后端前先撤销新 Pi 会话，并保留
增量字段，不覆盖回退期间新增的题目、名单或作答。Pi 静态入口与原网页独立发布。

验证只创建 `qingjuan_verify_*` 隔离数据库。专项覆盖独立三操作、旧 66 项契约、双 Cookie、
CSRF/Origin/通道校验、共享题图与作答、续期、撤销、迁移兼容和限流共享。
