export interface LegalSection {
  title: string;
  paragraphs?: string[];
  bullets?: string[];
  code?: string[];
}

export interface LegalDoc {
  title: string;
  subtitle: string;
  sections: LegalSection[];
}

export const FORGOT_PASSWORD_DOC: LegalDoc = {
  title: "忘记密码",
  subtitle: "本地私有部署不会收集邮箱或手机号，无法通过邮件/短信自助找回。",
  sections: [
    {
      title: "普通用户",
      paragraphs: [
        "请联系部署管理员。管理员登录控制台后，在「用户」页面找到你的账号并点击「重置密码」，设置新密码后你即可使用新密码登录。",
      ],
    },
    {
      title: "管理员账号",
      bullets: [
        "如果还有其他管理员：请另一位管理员在「控制台 → 用户」中重置密码。",
        "如果只有一位管理员：请拥有服务器权限的人员在车机上执行重置脚本（用户名可省略，密码至少 8 位）：",
        "重置后原有登录会话会被清除，请重新登录。",
      ],
      code: [
        "cd /zeekr_data/thor-llm",
        "PYTHONPATH=/zeekr_data/thor-llm/py:/zeekr_data/thor-llm/backend \\",
        "  python3 backend/scripts/reset_password.py <用户名>",
      ],
    },
    {
      title: "安全提示",
      paragraphs: [
        "请不要把密码或 API Key 发送给他人。管理员重置密码不会影响已创建的 API Key；如怀疑泄露，请同时在控制台撤销并重新创建 Key。",
      ],
    },
  ],
};

export const LEGAL_DOCS: Record<"privacy" | "terms", LegalDoc> = {
  privacy: {
    title: "隐私政策",
    subtitle: "thor-llm 在本地/局域网运行，默认不向第三方发送遥测数据。",
    sections: [
      {
        title: "我们收集与保存的信息",
        bullets: [
          "账号信息：用户名、加盐密码哈希、账号状态与创建时间。密码以不可逆哈希保存，管理员也看不到明文。",
          "登录会话：随机令牌仅以 SHA-256 形式存入本机 SQLite，浏览器通过 HttpOnly 会话 Cookie 保存登录状态。",
          "API Key：仅在创建时显示一次，服务端只保存 SHA-256 前缀与哈希，用于 /v1 接口鉴权。",
          "对话与设置：对话标题、消息内容、思考过程、生成参数与界面偏好保存在部署方服务器的 SQLite 中，用于历史记录与用量统计。",
          "访问日志：接口路径、状态码、耗时、请求用户/Key 与使用量统计，用于控制台的使用量展示。",
        ],
      },
      {
        title: "数据如何使用与共享",
        bullets: [
          "模型推理在本机或部署方选定的推理引擎完成，对话内容不会因推理本身发送给外部云服务。",
          "仅当你启用「联网搜索」并配置了第三方搜索/MCP 服务时，你的查询词会发送给对应搜索提供商。",
          "文件附件由浏览器在本地读取解析后并入发送给本地模型的消息，不会单独上传到第三方。",
          "本系统不包含遥测、广告或用户画像；除依法配合部署方审计外，不会向第三方出售或共享数据。",
        ],
      },
      {
        title: "数据保留与删除",
        bullets: [
          "管理员可在控制台管理用户、禁用账号、撤销 API Key、查看用量。",
          "对话数据仅对所属用户可见；管理员可访问系统统计数据。",
          "删除用户会级联清除该用户的会话、设置与 API Key。",
          "数据保存在部署方服务器自己的数据库中，备份与销毁由部署方负责。",
        ],
      },
      {
        title: "第三方标识",
        paragraphs: [
          "管理员可自定义对话页 Logo/图标，其中内置的 DeepSeek、Qwen、OpenAI、Anthropic、Gemini、Meta、Mistral、Ollama 等标识仅作为外观选项，其权利归各自权利人所有。",
        ],
      },
    ],
  },
  terms: {
    title: "服务条款",
    subtitle: "使用 thor-llm 前请阅读以下条款。",
    sections: [
      {
        title: "软件许可",
        paragraphs: [
          "thor-llm 以 MIT License 开源发布。软件按「现状」提供，不附带任何明示或默示的担保，包括但不限于适销性、特定用途适用性与不侵权担保。",
        ],
      },
      {
        title: "使用规范",
        bullets: [
          "使用者应遵守所在地区法律法规及部署单位的规章制度，不得利用本系统从事违法、侵权或危害网络安全的活动。",
          "模型生成内容可能不准确、不完整或带有偏见，请自行核验后再用于重要决策。",
          "请妥善保管账号密码与 API Key；因凭证泄露造成的损失由使用者自行承担。",
        ],
      },
      {
        title: "部署方职责",
        bullets: [
          "部署方负责模型、算力、存储与网络配置，并控制账号、角色权限、API Key 与搜索服务。",
          "部署方可依据实际使用情况调整、暂停或终止服务，并应在合理范围内保护用户数据。",
          "本地推理服务的可用性取决于部署设备与模型配置，不承诺任何服务等级。",
        ],
      },
      {
        title: "知识产权",
        paragraphs: [
          "thor-llm 名称与项目代码按 MIT 许可使用；第三方模型权重、模型名称及标识归其各自权利人所有，本项目的内置 Logo 预设不构成任何关联或背书关系。",
        ],
      },
    ],
  },
};
