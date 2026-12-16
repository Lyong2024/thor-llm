# 隐私政策 / Privacy Policy

最后更新：2026-12-15

thor-llm 是部署在本机或局域网设备上的私有化大模型服务，默认不包含遥测、广告或用户画像，
也不会主动向第三方发送数据。登录/注册 Modal 中的「隐私政策」展示同一份说明。

## 我们收集与保存的信息

- **账号信息**：用户名、加盐密码哈希、账号状态与创建时间。密码以不可逆哈希保存，管理员也无法查看明文。
- **登录会话**：随机令牌仅以 SHA-256 形式保存在本机 SQLite，浏览器通过 HttpOnly 会话 Cookie 保持登录。
- **API Key**：仅在创建时显示一次，服务端只保存前缀与 SHA-256 哈希，用于 `/v1` 接口鉴权。
- **对话与设置**：对话标题、消息、思考过程、生成参数与界面偏好保存在部署方服务器的 SQLite 中，用于历史记录与用量统计。
- **访问日志**：接口路径、状态码、耗时、请求用户/Key 与使用量统计，用于控制台使用量展示。

## 数据如何使用与共享

- 模型推理在本机或部署方选定的推理引擎完成，对话内容不会因推理本身发送到外部云服务。
- 仅当用户启用「联网搜索」并配置了第三方搜索/MCP 服务时，查询词才会发送给对应服务提供商。
- 文件附件由浏览器在本地读取解析后并入发送给本地模型的消息，不会单独上传到第三方。
- 除部署方依法审计外，本系统不会向第三方出售或共享数据。

## 数据保留与删除

- 管理员可在控制台管理用户、禁用账号、撤销 API Key、查看用量。
- 对话数据仅对所属用户可见；删除用户会级联删除其会话、设置与 API Key。
- 数据保存在部署方自己的数据库中，备份、导出与销毁由部署方负责。

## 第三方标识

管理员可自定义对话页 Logo/图标，其中内置的 DeepSeek、Qwen、OpenAI、Anthropic、Gemini、
Meta、Mistral、Ollama 等标识仅作为外观选项，其权利归各自权利人所有。

## Contact

请联系部署本系统的管理员 / 运维单位。

---

## English Summary

thor-llm is a private, local/LAN-deployed LLM appliance. By default it contains no telemetry,
ads, or profiling and does not send data to third parties.

- **Account data**: username, salted password hash, status and creation time; passwords are
  one-way hashed and never visible to administrators.
- **Sessions**: random tokens stored as SHA-256 in local SQLite; browsers hold an HttpOnly cookie.
- **API keys**: shown once; only prefix and SHA-256 hash are stored for `/v1` authentication.
- **Conversations & settings**: stored in the deployer's SQLite database for history and usage
  statistics.
- **Inference**: runs against the local engine; messages are not sent to external cloud services
  by inference. Only when web search is enabled and a third-party provider is configured are
  query terms sent to that provider. Attachments are parsed in the browser and sent only with
  the message to the local model.
- **Control**: administrators can disable users, revoke keys and delete users (cascading to
  sessions, settings and keys). Backups and deletion of the deployment database are the
  deployer's responsibility.
- Built-in brand marks (DeepSeek, Qwen, OpenAI, Anthropic, Gemini, Meta, Mistral, Ollama) are
  appearance presets only; trademarks belong to their respective owners.
