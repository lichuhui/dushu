export type CloudAuthMethod = "login" | "api_key";

export interface CloudModelOption {
  id: string;
  label: string;
}

export interface CloudProviderOption {
  id: string;
  label: string;
  models: CloudModelOption[];
  authMethods: CloudAuthMethod[];
}

export const CLOUD_AUTH_METHODS: { id: CloudAuthMethod; label: string; hint: string }[] = [
  { id: "api_key", label: "API_KEY", hint: "填写模型商控制台创建的 API Key" },
  { id: "login", label: "登录", hint: "使用模型商账号与密码登录" },
];

export const CUSTOM_PROVIDER_ID = "__custom__";
export const CUSTOM_MODEL_ID = "__custom_model__";

const BOTH_AUTH: CloudAuthMethod[] = ["api_key", "login"];

const model = (id: string, label?: string): CloudModelOption => ({ id, label: label ?? id });

/** Built-in cloud vendors and their commonly available model identifiers. */
export const CLOUD_PROVIDERS: CloudProviderOption[] = [
  {
    id: "openai",
    label: "OpenAI",
    authMethods: BOTH_AUTH,
    models: [
      model("gpt-5.1", "GPT-5.1"),
      model("gpt-5", "GPT-5"),
      model("gpt-5-mini", "GPT-5 mini"),
      model("gpt-5-nano", "GPT-5 nano"),
      model("gpt-4.1", "GPT-4.1"),
      model("gpt-4.1-mini", "GPT-4.1 mini"),
      model("gpt-4.1-nano", "GPT-4.1 nano"),
      model("gpt-4o", "GPT-4o"),
      model("gpt-4o-mini", "GPT-4o mini"),
      model("o3", "o3"),
      model("o3-mini", "o3-mini"),
      model("o4-mini", "o4-mini"),
      model("o1", "o1"),
      model("o1-mini", "o1-mini"),
      model("codex-mini-latest", "Codex mini"),
      model("gpt-oss-120b", "gpt-oss-120b"),
      model("gpt-oss-20b", "gpt-oss-20b"),
    ],
  },
  {
    id: "anthropic",
    label: "Anthropic",
    authMethods: BOTH_AUTH,
    models: [
      model("claude-opus-4-5-20251101", "Claude Opus 4.5"),
      model("claude-sonnet-4-5-20250929", "Claude Sonnet 4.5"),
      model("claude-haiku-4-5-20251001", "Claude Haiku 4.5"),
      model("claude-opus-4-1-20250805", "Claude Opus 4.1"),
      model("claude-opus-4-20250514", "Claude Opus 4"),
      model("claude-sonnet-4-20250514", "Claude Sonnet 4"),
      model("claude-3-7-sonnet-20250219", "Claude 3.7 Sonnet"),
      model("claude-3-5-sonnet-20241022", "Claude 3.5 Sonnet"),
      model("claude-3-5-haiku-20241022", "Claude 3.5 Haiku"),
    ],
  },
  {
    id: "google",
    label: "Google Gemini",
    authMethods: BOTH_AUTH,
    models: [
      model("gemini-3-pro-preview", "Gemini 3 Pro Preview"),
      model("gemini-2.5-pro", "Gemini 2.5 Pro"),
      model("gemini-2.5-flash", "Gemini 2.5 Flash"),
      model("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite"),
      model("gemini-2.0-flash", "Gemini 2.0 Flash"),
      model("gemini-2.0-flash-lite", "Gemini 2.0 Flash-Lite"),
      model("gemini-1.5-pro", "Gemini 1.5 Pro"),
      model("gemini-1.5-flash", "Gemini 1.5 Flash"),
    ],
  },
  {
    id: "xai",
    label: "xAI Grok",
    authMethods: BOTH_AUTH,
    models: [
      model("grok-4", "Grok 4"),
      model("grok-4-fast-reasoning", "Grok 4 Fast Reasoning"),
      model("grok-4-fast-non-reasoning", "Grok 4 Fast"),
      model("grok-3", "Grok 3"),
      model("grok-3-mini", "Grok 3 mini"),
      model("grok-2-latest", "Grok 2"),
      model("grok-beta", "Grok Beta"),
    ],
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    authMethods: BOTH_AUTH,
    models: [
      model("deepseek-chat", "DeepSeek Chat"),
      model("deepseek-reasoner", "DeepSeek Reasoner"),
      model("deepseek-coder", "DeepSeek Coder"),
    ],
  },
  {
    id: "qwen",
    label: "通义千问（阿里云百炼）",
    authMethods: BOTH_AUTH,
    models: [
      model("qwen3-max", "Qwen3 Max"),
      model("qwen3-coder-plus", "Qwen3 Coder Plus"),
      model("qwen3-coder-flash", "Qwen3 Coder Flash"),
      model("qwen-plus", "Qwen Plus"),
      model("qwen-max", "Qwen Max"),
      model("qwen-turbo", "Qwen Turbo"),
      model("qwen-flash", "Qwen Flash"),
      model("qwen3-235b-a22b", "Qwen3 235B A22B"),
      model("qwen3-32b", "Qwen3 32B"),
      model("qwen2.5-72b-instruct", "Qwen2.5 72B Instruct"),
      model("qwq-plus", "QwQ Plus"),
      model("qvq-max", "QVQ Max"),
    ],
  },
  {
    id: "zhipu",
    label: "智谱 AI",
    authMethods: BOTH_AUTH,
    models: [
      model("glm-4.6", "GLM-4.6"),
      model("glm-4.5", "GLM-4.5"),
      model("glm-4.5-air", "GLM-4.5 Air"),
      model("glm-4.5-flash", "GLM-4.5 Flash"),
      model("glm-4-plus", "GLM-4 Plus"),
      model("glm-4-air", "GLM-4 Air"),
      model("glm-4-flash", "GLM-4 Flash"),
      model("glm-z1-air", "GLM-Z1 Air"),
      model("glm-z1-flash", "GLM-Z1 Flash"),
      model("codegeex-4", "CodeGeeX 4"),
    ],
  },
  {
    id: "moonshot",
    label: "月之暗面 Kimi",
    authMethods: BOTH_AUTH,
    models: [
      model("kimi-k2-thinking", "Kimi K2 Thinking"),
      model("kimi-k2-turbo-preview", "Kimi K2 Turbo"),
      model("kimi-k2-0905-preview", "Kimi K2 0905"),
      model("kimi-latest", "Kimi Latest"),
      model("moonshot-v1-8k", "Moonshot v1 8K"),
      model("moonshot-v1-32k", "Moonshot v1 32K"),
      model("moonshot-v1-128k", "Moonshot v1 128K"),
      model("moonshot-v1-auto", "Moonshot v1 Auto"),
    ],
  },
  {
    id: "doubao",
    label: "豆包（火山方舟）",
    authMethods: BOTH_AUTH,
    models: [
      model("doubao-seed-1-6-250615", "Doubao Seed 1.6"),
      model("doubao-seed-1-6-thinking-250715", "Doubao Seed 1.6 Thinking"),
      model("doubao-seed-code-preview-251028", "Doubao Seed Code"),
      model("doubao-1-5-pro-32k-250115", "Doubao 1.5 Pro 32K"),
      model("doubao-1-5-lite-32k-250115", "Doubao 1.5 Lite 32K"),
      model("doubao-1-5-thinking-pro-250415", "Doubao 1.5 Thinking Pro"),
      model("doubao-1-5-vision-pro-32k-250115", "Doubao 1.5 Vision Pro"),
    ],
  },
  {
    id: "baidu",
    label: "百度文心（千帆）",
    authMethods: BOTH_AUTH,
    models: [
      model("ernie-4.5-turbo-128k", "ERNIE 4.5 Turbo 128K"),
      model("ernie-4.5-turbo-32k", "ERNIE 4.5 Turbo 32K"),
      model("ernie-4.5-8k-preview", "ERNIE 4.5 8K Preview"),
      model("ernie-x1-turbo-32k", "ERNIE X1 Turbo 32K"),
      model("ernie-4.0-8k", "ERNIE 4.0 8K"),
      model("ernie-3.5-8k", "ERNIE 3.5 8K"),
    ],
  },
  {
    id: "hunyuan",
    label: "腾讯混元",
    authMethods: BOTH_AUTH,
    models: [
      model("hunyuan-turbos-latest", "Hunyuan TurboS"),
      model("hunyuan-t1-latest", "Hunyuan T1"),
      model("hunyuan-large", "Hunyuan Large"),
      model("hunyuan-standard", "Hunyuan Standard"),
      model("hunyuan-lite", "Hunyuan Lite"),
      model("hunyuan-vision", "Hunyuan Vision"),
    ],
  },
  {
    id: "minimax",
    label: "MiniMax",
    authMethods: BOTH_AUTH,
    models: [
      model("MiniMax-M2", "MiniMax M2"),
      model("MiniMax-M1", "MiniMax M1"),
      model("abab6.5s-chat", "abab6.5s"),
      model("abab6.5g-chat", "abab6.5g"),
      model("abab6.5t-chat", "abab6.5t"),
      model("abab5.5-chat", "abab5.5"),
    ],
  },
  {
    id: "mistral",
    label: "Mistral AI",
    authMethods: BOTH_AUTH,
    models: [
      model("mistral-large-latest", "Mistral Large"),
      model("mistral-medium-latest", "Mistral Medium"),
      model("mistral-small-latest", "Mistral Small"),
      model("pixtral-large-latest", "Pixtral Large"),
      model("codestral-latest", "Codestral"),
      model("ministral-8b-latest", "Ministral 8B"),
      model("ministral-3b-latest", "Ministral 3B"),
    ],
  },
  {
    id: "cohere",
    label: "Cohere",
    authMethods: BOTH_AUTH,
    models: [
      model("command-a-03-2025", "Command A"),
      model("command-r-plus-08-2024", "Command R+"),
      model("command-r-08-2024", "Command R"),
      model("command-r7b-12-2024", "Command R7B"),
    ],
  },
  {
    id: "openrouter",
    label: "OpenRouter",
    authMethods: BOTH_AUTH,
    models: [
      model("openai/gpt-5.1", "GPT-5.1"),
      model("anthropic/claude-sonnet-4.5", "Claude Sonnet 4.5"),
      model("google/gemini-3-pro-preview", "Gemini 3 Pro Preview"),
      model("deepseek/deepseek-chat", "DeepSeek Chat"),
      model("x-ai/grok-4", "Grok 4"),
      model("qwen/qwen3-max", "Qwen3 Max"),
      model("z-ai/glm-4.6", "GLM-4.6"),
      model("moonshotai/kimi-k2", "Kimi K2"),
    ],
  },
  {
    id: "siliconflow",
    label: "硅基流动 SiliconFlow",
    authMethods: BOTH_AUTH,
    models: [
      model("deepseek-ai/DeepSeek-V3.1", "DeepSeek V3.1"),
      model("deepseek-ai/DeepSeek-R1", "DeepSeek R1"),
      model("Qwen/Qwen3-235B-A22B-Instruct-2507", "Qwen3 235B A22B"),
      model("moonshotai/Kimi-K2-Instruct-0905", "Kimi K2 Instruct"),
      model("zai-org/GLM-4.6", "GLM-4.6"),
      model("THUDM/GLM-4-9B-0414", "GLM-4 9B"),
    ],
  },
  {
    id: CUSTOM_PROVIDER_ID,
    label: "自定义模型商…",
    authMethods: BOTH_AUTH,
    models: [],
  },
];

export const DEFAULT_CLOUD_PROVIDER = "openai";
export const DEFAULT_CLOUD_MODEL = "gpt-4.1";
export const DEFAULT_CLOUD_AUTH_METHOD: CloudAuthMethod = "api_key";

export function isKnownProvider(providerId?: string | null): boolean {
  return Boolean(providerId && CLOUD_PROVIDERS.some((item) => item.id === providerId));
}

export function resolveProvider(providerId?: string | null): CloudProviderOption {
  const known = CLOUD_PROVIDERS.find((item) => item.id === providerId);
  if (known) return known;
  if (providerId) {
    return {
      id: providerId,
      label: providerId,
      models: [],
      authMethods: BOTH_AUTH,
    };
  }
  return CLOUD_PROVIDERS.find((item) => item.id === DEFAULT_CLOUD_PROVIDER) ?? CLOUD_PROVIDERS[0];
}

export function providerById(providerId?: string | null): CloudProviderOption {
  return resolveProvider(providerId);
}

export function defaultModelFor(providerId?: string | null): string {
  if (!providerId || providerId === CUSTOM_PROVIDER_ID) return "";
  return resolveProvider(providerId).models[0]?.id ?? "";
}

export function providerLabel(providerId?: string | null): string {
  if (!providerId) return "未选择";
  if (providerId === CUSTOM_PROVIDER_ID) return "自定义模型商";
  return resolveProvider(providerId).label;
}

export function modelLabel(providerId?: string | null, modelId?: string | null): string {
  if (!modelId) return "未选择";
  const provider = resolveProvider(providerId);
  return provider.models.find((item) => item.id === modelId)?.label ?? modelId;
}

export function authMethodLabel(method?: string | null): string {
  return CLOUD_AUTH_METHODS.find((item) => item.id === method)?.label ?? "API_KEY";
}