# 安全审计与 HTTPS / 认证配置

最后检查:2026-12-16。范围:80 端口 FastAPI 后端、会话/Cookie、登录/注册/初始化/改密、
API Key、`/v1`、`/docs`、`/test` 与车机部署配置。

## 1. 结论摘要

| 项目 | 状态 | 说明 |
|---|---|---|
| 密码哈希 | 已加固 | `scrypt(N=2^14,r=8,p=1)`、随机 16 字节盐、常量时间比较;登录/初始化/注册/改密均限制 8-256 字符;未知用户登录执行等时 scrypt(dummy verify) |
| 会话令牌 | 已加固 | 32 字节随机令牌,服务端只存 SHA-256;14 天过期;过期会话自动删除;登录时轮换旧 Cookie 会话;改密/重置密码清除其他/全部会话 |
| Cookie 属性 | 已加固 | `HttpOnly` + `SameSite=Lax` + `Path=/`;HTTPS(或受信代理 `X-Forwarded-Proto: https`)下自动加 `Secure`;登出时按相同属性清除 |
| CSRF | 已加固 | Cookie 认证的 `/api/ui/*` 写方法校验 `Origin`/`Referer`/`Sec-Fetch-Site`,跨站返回 403;`/v1/*` 仍使用 Bearer API Key |
| 登录暴力破解 | 已加固 | 单 IP + 用户名 5 分钟 10 次失败限制、单 IP 30 次失败限制,429 带 `Retry-After`;改密失败与注册也有滑动窗口限流 |
| 安全响应头 | 已加固 | 全局 `CSP`(应用严格 `script-src 'self'`,删除了模板内联脚本)、`X-Content-Type-Options:nosniff`、`X-Frame-Options:DENY`、`Referrer-Policy:no-referrer`、`Permissions-Policy`、HTTPS 下 `Strict-Transport-Security`;`/api/ui/*` 默认 `Cache-Control:no-store` |
| HTTPS | **未在车机启用(需证书)** | 车机当前 `http://192.168.50.88:80` 明文;已提供可选 TLS 启动、Cookie Secure、HSTS 与文档步骤,详见 §3 |
| 默认管理入口 | 安全 | 无默认密码,首次启动必须初始化管理员;setup/register 事务内防止重复初始化 |
| API Key | 安全 | `sk-thor-` 高熵随机值,只显示一次,服务端仅存 SHA-256;`/v1` 通过后剥离 Authorization 再转发到回环引擎 |
| 搜索/MCP 密钥 | 已加固 | Fernet 加密存储;`GET /api/ui/search` 仅向已登录的所属用户返回其自己的密钥用于掩码输入框与眼睛显示,响应默认 `Cache-Control:no-store`,不向其他用户或错误日志输出 |
| 权限边界 | 安全 | 后端 `_permission` 逐路由校验 RBAC;普通用户访问管理 API 返回 403;对话按 user_id 校验归属 |
| Caddy / 多余端口 | 安全 | 已移除 Caddy 与 8092;仅 `0.0.0.0:80` 对外,引擎 `127.0.0.1:8091` 仅回环 |

## 2. 本次修复的认证问题

1. **Cookie `secure=False` 写死**:改为 `secure=security.is_https(request)`,HTTPS 下自动 Secure,
   HTTP 下保持可用;登出清除 Cookie 同步使用相同属性。
2. **缺少 CSRF 防护**:新增 `backend/security.py:csrf_allowed`,拒绝跨站 `Origin`、`Referer`、
   `Sec-Fetch-Site: cross-site/same-site`;同源与无浏览器头的 CLI/测试请求放行。
3. **认证端点无限流**:`LOGIN_LIMITER` / `LOGIN_IP_LIMITER` / `PASSWORD_LIMITER` /
   `SIGNUP_LIMITER` 滑动窗口限流(单进程 Uvicorn;多实例部署需换共享存储)。
4. **密码策略不一致**:首次初始化原先只检查非空,现与注册/改密/重置统一为 8-256 字符;
   scrypt 计算移到数据库锁外,避免慢哈希阻塞全局 DB。
5. **用户名枚举时序**:不存在的用户名也执行一次 scrypt 校对(`auth.dummy_verify`)。
6. **会话卫生**:新会话写入前清理过期会话;过期判断改用 ISO 解析;登录轮换旧会话;
   `verify_password` 限制超长输入(防止 scrypt DoS)。
7. **安全头与 CSP**:新增严格 CSP 并移除 `chat.html`/`index.html` 内联脚本(Service Worker
   改由 `frontend/src/core/pwa.ts` 在模块中注册);PDF.js 改为浏览器动态 `import()`,不再使用
   `new Function`(无需 `unsafe-eval`);Swagger `/docs` 单独允许 jsDelivr CDN 与内联初始化脚本。
8. **敏感响应缓存**:`/api/ui/*` 未显式声明缓存时默认 `Cache-Control:no-store`。
9. **HTTPS 就绪**:`backend/serve.py` 根据环境变量加载证书;unit 增加
   `EnvironmentFile=-/etc/thor-llm/backend.env`,无需改 unit 即可开启 TLS。

## 3. HTTPS 状态与启用方式

**现状**:车机没有受信任证书,仍以 `http://192.168.50.88/` 明文监听 80;TLS 443 未监听。
在局域网内这意味着登录密码、Cookie、API Key 与对话内容可被同网段嗅探。因为设备地址是私有
IP(`192.168.50.88`),公网 CA(Let's Encrypt)无法直接签发 IP 证书;需要以下任一方式:

- 内网域名(如 `thor-llm.lan`)解析到该 IP,用内部 CA 或 DNS-01 证书签发;
- 自签证书/内部 CA 证书并让客户端信任(浏览器未信任时会警告,若用户忽略则仍有 MITM 风险)。

启用步骤(以 443 + 内网证书为例):

```bash
sudo mkdir -p /etc/thor-llm/tls /etc/thor-llm
# 将证书与私钥放到 /etc/thor-llm/tls/,私钥 chmod 600 / chown root:root
sudo tee /etc/thor-llm/backend.env >/dev/null <<'EOF'
THOR_HOST=0.0.0.0
THOR_PORT=443
THOR_SSL_CERTFILE=/etc/thor-llm/tls/server.crt
THOR_SSL_KEYFILE=/etc/thor-llm/tls/server.key
EOF
sudo chmod 600 /etc/thor-llm/backend.env
sudo systemctl restart thor-llm
```

- 服务端检测到 HTTPS 后会自动给 `thor_session` 加 `Secure`,并返回
  `Strict-Transport-Security: max-age=31536000; includeSubDomains`。
- 如果必须继续"仅 80 端口",也可把 `THOR_PORT=80` 与证书一起使用,但 URL 必须写
  `https://192.168.50.88:80`(浏览器默认 https 访问 443),且原有 `http://` 链接会失效;
  需要在"仅 80 端口"与"标准 HTTPS 443"之间取舍。
- 若在 TLS 反向代理后运行,可设置 `THOR_TRUST_PROXY=1` 信任 `X-Forwarded-Proto`/`X-Forwarded-For`,
  同时只让代理访问后端回环地址。
- 自签测试:

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
  -subj "/CN=192.168.50.88" \
  -addext "subjectAltName=IP:192.168.50.88" \
  -keyout server.key -out server.crt
```

## 4. 引擎参数配置安全

- 引擎参数通过 `GET/PUT /api/ui/engine/config`(需 `users.write`)修改,由
  `backend/engine_config.py` 按固定字段白名单校验类型/范围/枚举/别名正则,未知字段拒绝。
- 生成文件 `/zeekr_data/thor-llm/config/engine.env` 仅含严格校验后的数值/枚举/别名,原子写入
  (`os.replace`),由 `thor-engine.service` 的 `EnvironmentFile=-` 与 `serve.sh` 读取;目录归
  `nvidia` 所有,引擎进程以 root 读取。
- 保存后仅通过受限 sudoers 规则重启 `thor-engine`;冷启动备份包含 `thor-llm/config`。
- 旧值不合法的字段在读取时回退默认值;`ubatch_size > batch_size` 在 API 与前端双重拒绝。

## 5. 其他建议

- 车机后台默认 `docs/test/api` 全部开启;生产环境可在 控制台 -> 设置 -> 站点与功能开关
  关闭不需要的 `docs`/`test`/`api`。
- `server` 响应头会暴露 `uvicorn`;可在证书/代理层隐藏,不影响功能。
- `/test/` 仍保留原 pico 页面与遥测接口,不与认证系统共享 Cookie 数据;如果不需要请在后台关闭。
- 管理员应使用强密码并妥善保管 `bootstrap.txt`、`secret.key`、`state.sqlite`、备份文件。
- 认证限流是每进程内存计数;如未来改为多 worker/多实例,应迁移到共享限流存储。
