//! Multi-provider async LLM clients (OpenAI-compatible, DeepSeek, Anthropic, Gemini).

use std::env;
use std::sync::{Arc, OnceLock};
use std::time::Duration;

use async_trait::async_trait;
use regex::Regex;
use reqwest::Client;
use schemars::gen::SchemaSettings;
use schemars::JsonSchema;
use serde_json::{json, Map, Value};

use crate::api_key_env::get_api_key_env;
use crate::error::{AppError, AppResult};

#[async_trait]
pub trait ChatModel: Send + Sync {
    async fn generate(&self, system_prompt: &str, user_prompt: &str) -> AppResult<String>;

    async fn generate_structured_json(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        schema_name: &str,
        schema: &Value,
    ) -> AppResult<Value> {
        let augmented_user = append_json_schema_instruction(user_prompt, schema_name, schema);
        let text = self.generate(system_prompt, &augmented_user).await?;
        extract_json_value(&text)
    }
}

pub type DynChatModel = Arc<dyn ChatModel>;

#[derive(Debug, Clone, Default)]
pub struct ModelOptions {
    pub thinking_enabled: bool,
    pub reasoning_effort: Option<String>,
}

fn default_provider_base_url(provider: &str) -> Option<&'static str> {
    match provider {
        "openai" => Some("https://api.openai.com/v1"),
        "xai" => Some("https://api.x.ai/v1"),
        "deepseek" => Some("https://api.deepseek.com"),
        "qwen" => Some("https://dashscope-intl.aliyuncs.com/compatible-mode/v1"),
        "qwen-cn" => Some("https://dashscope.aliyuncs.com/compatible-mode/v1"),
        "glm" => Some("https://api.z.ai/api/paas/v4"),
        "glm-cn" => Some("https://open.bigmodel.cn/api/paas/v4"),
        "minimax" => Some("https://api.minimax.io/v1"),
        "minimax-cn" => Some("https://api.minimaxi.com/v1"),
        "openrouter" => Some("https://openrouter.ai/api/v1"),
        "ollama" => Some("http://localhost:11434/v1"),
        _ => None,
    }
}

fn is_openai_compatible(provider: &str) -> bool {
    matches!(
        provider,
        "openai"
            | "xai"
            | "deepseek"
            | "qwen"
            | "qwen-cn"
            | "glm"
            | "glm-cn"
            | "minimax"
            | "minimax-cn"
            | "ollama"
            | "openrouter"
    )
}

fn require_api_key(provider: &str) -> AppResult<String> {
    if provider.eq_ignore_ascii_case("ollama") {
        return Ok("ollama".to_string());
    }
    let Some(env_name) = get_api_key_env(provider) else {
        return Err(AppError::Config(format!(
            "Unsupported LLM provider: {provider}"
        )));
    };
    let key = env::var(env_name).unwrap_or_default().trim().to_string();
    if key.is_empty() {
        return Err(AppError::Config(format!(
            "API key for provider '{provider}' is not set. Please set the {env_name} environment variable."
        )));
    }
    Ok(key)
}

fn resolve_base_url(provider: &str, base_url: Option<&str>) -> Option<String> {
    if let Some(url) = base_url.map(|s| s.trim()).filter(|s| !s.is_empty()) {
        return Some(url.trim_end_matches('/').to_string());
    }
    if provider == "ollama" {
        if let Ok(env_url) = env::var("OLLAMA_BASE_URL") {
            let trimmed = env_url.trim();
            if !trimmed.is_empty() {
                return Some(trimmed.trim_end_matches('/').to_string());
            }
        }
    }
    default_provider_base_url(provider).map(|s| s.trim_end_matches('/').to_string())
}

fn build_http_client() -> AppResult<Client> {
    Client::builder()
        .connect_timeout(Duration::from_secs(15))
        .timeout(Duration::from_secs(300))
        .build()
        .map_err(AppError::from)
}

/// Generate an inlined JSON Schema without root `$schema` metadata or `$ref`/`definitions`.
pub fn schema_for_inline<T: JsonSchema>() -> AppResult<Value> {
    let mut settings = SchemaSettings::draft2019_09();
    settings.inline_subschemas = true;
    settings.meta_schema = None;
    let root = settings.into_generator().into_root_schema_for::<T>();
    let mut value = serde_json::to_value(root)?;
    strip_schema_meta(&mut value);
    Ok(value)
}

fn strip_schema_meta(value: &mut Value) {
    match value {
        Value::Object(map) => {
            map.remove("$schema");
            for v in map.values_mut() {
                strip_schema_meta(v);
            }
        }
        Value::Array(arr) => {
            for v in arr.iter_mut() {
                strip_schema_meta(v);
            }
        }
        _ => {}
    }
}

fn inline_refs(value: &mut Value, defs: &Map<String, Value>, depth: usize) {
    if depth > 16 {
        return;
    }
    match value {
        Value::Object(map) => {
            if let Some(ref_path) = map
                .get("$ref")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
            {
                if let Some(name) = ref_path.strip_prefix("#/definitions/") {
                    if let Some(target) = defs.get(name) {
                        let mut resolved = target.clone();
                        inline_refs(&mut resolved, defs, depth + 1);
                        if let Value::Object(mut target_map) = resolved {
                            for (k, v) in map.iter() {
                                if k != "$ref" {
                                    target_map.entry(k.clone()).or_insert_with(|| v.clone());
                                }
                            }
                            *value = Value::Object(target_map);
                            return;
                        }
                    }
                }
            }
            for v in map.values_mut() {
                inline_refs(v, defs, depth + 1);
            }
        }
        Value::Array(arr) => {
            for v in arr.iter_mut() {
                inline_refs(v, defs, depth + 1);
            }
        }
        _ => {}
    }
}

fn sanitize_schema_for_anthropic(schema: &Value) -> Value {
    let mut cloned = schema.clone();
    if let Value::Object(ref mut map) = cloned {
        let defs = map
            .remove("definitions")
            .and_then(|v| match v {
                Value::Object(m) => Some(m),
                _ => None,
            })
            .unwrap_or_default();
        if !defs.is_empty() {
            inline_refs(&mut cloned, &defs, 0);
        }
    }
    strip_schema_meta(&mut cloned);
    cloned
}

fn think_block_regex() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"(?is)<think>.*?</think>").expect("valid think regex"))
}

fn strip_bom(s: &str) -> &str {
    s.trim_start_matches('\u{feff}')
        .trim()
        .trim_start_matches('\u{feff}')
        .trim()
}

fn scan_balanced_json_object(text: &str) -> Option<Value> {
    let last_close = text.rfind('}')?;
    for (start, ch) in text.char_indices() {
        if start >= last_close {
            break;
        }
        if ch != '{' {
            continue;
        }
        let mut depth = 1usize;
        let mut in_string = false;
        let mut escape = false;
        for (idx, c) in text[start + 1..].char_indices() {
            if in_string {
                if escape {
                    escape = false;
                } else if c == '\\' {
                    escape = true;
                } else if c == '"' {
                    in_string = false;
                }
                continue;
            }
            match c {
                '"' => in_string = true,
                '{' => depth += 1,
                '}' => {
                    depth -= 1;
                    if depth == 0 {
                        let end = start + 1 + idx;
                        let candidate = &text[start..=end];
                        if let Ok(val) = serde_json::from_str::<Value>(candidate) {
                            if val.is_object() {
                                return Some(val);
                            }
                        }
                        break;
                    }
                }
                _ => {}
            }
        }
    }
    None
}

fn extract_fenced_json_object(text: &str) -> Option<Value> {
    let mut cursor = text;
    while let Some(rel_start) = cursor.find("```") {
        let after_fence = &cursor[rel_start + 3..];
        let Some(end_fence) = after_fence.find("```") else {
            break;
        };
        let block = &after_fence[..end_fence];
        let candidate = if let Some(nl_pos) = block.find('\n') {
            block[nl_pos + 1..].trim()
        } else {
            let trimmed_block = block.trim();
            if let Some(brace_pos) = trimmed_block.find('{') {
                let prefix = trimmed_block[..brace_pos].trim();
                if prefix.is_empty()
                    || prefix
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
                {
                    trimmed_block[brace_pos..].trim()
                } else {
                    trimmed_block
                }
            } else {
                trimmed_block
            }
        };
        if let Ok(val) = serde_json::from_str::<Value>(candidate) {
            if val.is_object() {
                return Some(val);
            }
        }
        cursor = &after_fence[end_fence + 3..];
    }
    None
}

pub fn append_json_schema_instruction(
    user_prompt: &str,
    schema_name: &str,
    schema: &Value,
) -> String {
    let schema_str = serde_json::to_string_pretty(schema).unwrap_or_else(|_| "{}".to_string());
    format!(
        "{user_prompt}\n\n\
         Return ONLY a valid JSON object matching the `{schema_name}` JSON Schema below. \
         Do not include Markdown fences, explanations, or extra text outside the JSON object.\n\
         Schema:\n{schema_str}"
    )
}

/// Extract a JSON object from raw LLM text (handles BOM, `<think>` blocks, Markdown fences, and prose).
pub fn extract_json_value(raw: &str) -> AppResult<Value> {
    let stripped_bom = strip_bom(raw);
    let without_think = think_block_regex().replace_all(stripped_bom, "");
    let trimmed = strip_bom(without_think.as_ref());
    if trimmed.is_empty() {
        return Err(AppError::StructuredOutput(
            "LLM returned empty response for JSON".to_string(),
        ));
    }

    if let Ok(val) = serde_json::from_str::<Value>(trimmed) {
        if val.is_object() {
            return Ok(val);
        }
    }

    if let Some(val) = extract_fenced_json_object(trimmed) {
        return Ok(val);
    }

    if let Some(val) = scan_balanced_json_object(trimmed) {
        return Ok(val);
    }

    Err(AppError::StructuredOutput(format!(
        "Failed to parse JSON from LLM output: {}",
        trimmed.chars().take(200).collect::<String>()
    )))
}

pub fn create_chat_model(
    provider: &str,
    model: &str,
    base_url: Option<&str>,
    options: ModelOptions,
) -> AppResult<DynChatModel> {
    let provider_lower = if provider.trim().is_empty() {
        "deepseek".to_string()
    } else {
        provider.trim().to_ascii_lowercase()
    };
    let client = build_http_client()?;

    if provider_lower == "anthropic" {
        let api_key = require_api_key("anthropic")?;
        let base = resolve_base_url("anthropic", base_url)
            .unwrap_or_else(|| "https://api.anthropic.com".to_string());
        return Ok(Arc::new(AnthropicModel {
            client,
            api_key,
            base_url: base,
            model: model.to_string(),
        }));
    }

    if provider_lower == "google" {
        let api_key = require_api_key("google")?;
        let base = resolve_base_url("google", base_url)
            .unwrap_or_else(|| "https://generativelanguage.googleapis.com/v1beta".to_string());
        return Ok(Arc::new(GeminiModel {
            client,
            api_key,
            base_url: base,
            model: model.to_string(),
        }));
    }

    if is_openai_compatible(&provider_lower) {
        let api_key = if provider_lower == "ollama" {
            env::var("OPENAI_API_KEY")
                .ok()
                .filter(|v| !v.trim().is_empty())
                .unwrap_or_else(|| "ollama".to_string())
        } else {
            require_api_key(&provider_lower)?
        };
        let base = resolve_base_url(&provider_lower, base_url)
            .unwrap_or_else(|| "https://api.openai.com/v1".to_string());
        return Ok(Arc::new(OpenAiCompatibleModel {
            client,
            provider: provider_lower,
            api_key,
            base_url: base,
            model: model.to_string(),
            options,
        }));
    }

    Err(AppError::Config(format!(
        "Unsupported LLM provider: {provider}"
    )))
}

enum ChatCallError {
    HttpStatus { status: u16, body: String },
    Other(AppError),
}

impl ChatCallError {
    fn into_app_error(self, provider: &str) -> AppError {
        match self {
            ChatCallError::HttpStatus { status, body } => AppError::Llm(format!(
                "Provider '{provider}' returned HTTP {status}: {}",
                body.chars().take(400).collect::<String>()
            )),
            ChatCallError::Other(err) => err,
        }
    }
}

fn is_response_format_unsupported(status: u16, body: &str) -> bool {
    if !matches!(status, 400 | 422) {
        return false;
    }
    let lower = body.to_ascii_lowercase();
    lower.contains("response_format")
        || lower.contains("json_object")
        || lower.contains("structured")
}

struct OpenAiCompatibleModel {
    client: Client,
    provider: String,
    api_key: String,
    base_url: String,
    model: String,
    options: ModelOptions,
}

impl OpenAiCompatibleModel {
    fn chat_completions_url(&self) -> String {
        let base = self.base_url.trim_end_matches('/');
        if base.ends_with("/chat/completions") {
            base.to_string()
        } else {
            format!("{base}/chat/completions")
        }
    }

    async fn call_chat(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        json_mode: bool,
    ) -> Result<String, ChatCallError> {
        let mut body = json!({
            "model": self.model.trim(),
            "messages": [
                { "role": "system", "content": system_prompt },
                { "role": "user", "content": user_prompt }
            ],
            "stream": false
        });

        if json_mode {
            body["response_format"] = json!({ "type": "json_object" });
        }

        if self.provider == "deepseek" {
            if self.options.thinking_enabled {
                body["thinking"] = json!({ "type": "enabled" });
            }
            if let Some(ref effort) = self.options.reasoning_effort {
                let trimmed = effort.trim();
                if !trimmed.is_empty() {
                    let normalized = match trimmed.to_ascii_lowercase().as_str() {
                        "xhigh" | "max" => "max",
                        _ => "high",
                    };
                    body["reasoning_effort"] = json!(normalized);
                }
            }
        }

        let resp = self
            .client
            .post(self.chat_completions_url())
            .bearer_auth(&self.api_key)
            .json(&body)
            .send()
            .await
            .map_err(|e| ChatCallError::Other(AppError::from(e)))?;

        let status = resp.status();
        let text = resp
            .text()
            .await
            .map_err(|e| ChatCallError::Other(AppError::from(e)))?;
        if !status.is_success() {
            return Err(ChatCallError::HttpStatus {
                status: status.as_u16(),
                body: text,
            });
        }

        let parsed: Value =
            serde_json::from_str(&text).map_err(|e| ChatCallError::Other(AppError::from(e)))?;
        let finish_reason = parsed
            .pointer("/choices/0/finish_reason")
            .and_then(|v| v.as_str())
            .unwrap_or("");
        let content = parsed
            .pointer("/choices/0/message/content")
            .and_then(|v| {
                if let Some(s) = v.as_str() {
                    Some(s.to_string())
                } else if let Some(arr) = v.as_array() {
                    let joined: String = arr
                        .iter()
                        .filter_map(|item| item.get("text").and_then(|t| t.as_str()))
                        .collect::<Vec<_>>()
                        .join("");
                    if joined.is_empty() {
                        None
                    } else {
                        Some(joined)
                    }
                } else {
                    None
                }
            })
            .unwrap_or_default();

        if finish_reason == "length" && content.trim().is_empty() {
            return Err(ChatCallError::Other(AppError::Llm(format!(
                "Provider '{}' exhausted output token budget (finish_reason=length) before emitting content.",
                self.provider
            ))));
        }

        Ok(content)
    }
}

#[async_trait]
impl ChatModel for OpenAiCompatibleModel {
    async fn generate(&self, system_prompt: &str, user_prompt: &str) -> AppResult<String> {
        self.call_chat(system_prompt, user_prompt, false)
            .await
            .map_err(|e| e.into_app_error(&self.provider))
    }

    async fn generate_structured_json(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        schema_name: &str,
        schema: &Value,
    ) -> AppResult<Value> {
        let augmented = append_json_schema_instruction(user_prompt, schema_name, schema);
        let text = match self.call_chat(system_prompt, &augmented, true).await {
            Ok(t) => t,
            Err(ChatCallError::HttpStatus { status, body })
                if is_response_format_unsupported(status, &body) =>
            {
                self.call_chat(system_prompt, &augmented, false)
                    .await
                    .map_err(|e| e.into_app_error(&self.provider))?
            }
            Err(err) => return Err(err.into_app_error(&self.provider)),
        };
        extract_json_value(&text)
    }
}

struct AnthropicModel {
    client: Client,
    api_key: String,
    base_url: String,
    model: String,
}

impl AnthropicModel {
    fn messages_url(&self) -> String {
        let base = self.base_url.trim_end_matches('/');
        if base.ends_with("/v1/messages") {
            base.to_string()
        } else if base.ends_with("/v1") {
            format!("{base}/messages")
        } else {
            format!("{base}/v1/messages")
        }
    }
}

#[async_trait]
impl ChatModel for AnthropicModel {
    async fn generate(&self, system_prompt: &str, user_prompt: &str) -> AppResult<String> {
        let body = json!({
            "model": self.model.trim(),
            "max_tokens": 8192,
            "system": system_prompt,
            "messages": [
                { "role": "user", "content": user_prompt }
            ]
        });

        let resp = self
            .client
            .post(self.messages_url())
            .header("x-api-key", &self.api_key)
            .header("anthropic-version", "2023-06-01")
            .json(&body)
            .send()
            .await?;

        let status = resp.status();
        let text = resp.text().await?;
        if !status.is_success() {
            return Err(AppError::Llm(format!(
                "Anthropic returned HTTP {}: {}",
                status.as_u16(),
                text.chars().take(400).collect::<String>()
            )));
        }

        let parsed: Value = serde_json::from_str(&text)?;
        if parsed.get("stop_reason").and_then(|v| v.as_str()) == Some("max_tokens") {
            return Err(AppError::Llm(
                "Anthropic output truncated (stop_reason=max_tokens). Try reducing target chapter length."
                    .to_string(),
            ));
        }

        let out = parsed
            .get("content")
            .and_then(|v| v.as_array())
            .map(|blocks| {
                blocks
                    .iter()
                    .filter(|b| b.get("type").and_then(|t| t.as_str()) == Some("text"))
                    .filter_map(|b| b.get("text").and_then(|t| t.as_str()))
                    .collect::<Vec<_>>()
                    .join("\n")
            })
            .unwrap_or_default();
        Ok(out)
    }

    async fn generate_structured_json(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        schema_name: &str,
        schema: &Value,
    ) -> AppResult<Value> {
        let tool_name = format!("emit_{}", schema_name.to_ascii_lowercase());
        let input_schema = sanitize_schema_for_anthropic(schema);
        let body = json!({
            "model": self.model.trim(),
            "max_tokens": 8192,
            "system": system_prompt,
            "messages": [
                { "role": "user", "content": user_prompt }
            ],
            "tools": [{
                "name": tool_name,
                "description": format!("Return structured {schema_name} payload."),
                "input_schema": input_schema
            }],
            "tool_choice": { "type": "tool", "name": tool_name }
        });

        let resp = self
            .client
            .post(self.messages_url())
            .header("x-api-key", &self.api_key)
            .header("anthropic-version", "2023-06-01")
            .json(&body)
            .send()
            .await?;

        let status = resp.status();
        let text = resp.text().await?;
        if !status.is_success() {
            return Err(AppError::Llm(format!(
                "Anthropic returned HTTP {}: {}",
                status.as_u16(),
                text.chars().take(400).collect::<String>()
            )));
        }

        let parsed: Value = serde_json::from_str(&text)?;
        if parsed.get("stop_reason").and_then(|v| v.as_str()) == Some("max_tokens") {
            return Err(AppError::Llm(
                "Anthropic structured output truncated (stop_reason=max_tokens).".to_string(),
            ));
        }

        if let Some(blocks) = parsed.get("content").and_then(|v| v.as_array()) {
            for block in blocks {
                if block.get("type").and_then(|t| t.as_str()) == Some("tool_use") {
                    if let Some(input) = block.get("input") {
                        return Ok(input.clone());
                    }
                }
            }
            let fallback_text: String = blocks
                .iter()
                .filter(|b| b.get("type").and_then(|t| t.as_str()) == Some("text"))
                .filter_map(|b| b.get("text").and_then(|t| t.as_str()))
                .collect::<Vec<_>>()
                .join("\n");
            return extract_json_value(&fallback_text);
        }

        Err(AppError::StructuredOutput(
            "Anthropic response contained no structured output".to_string(),
        ))
    }
}

struct GeminiModel {
    client: Client,
    api_key: String,
    base_url: String,
    model: String,
}

impl GeminiModel {
    async fn call_gemini(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        json_mode: bool,
    ) -> AppResult<String> {
        let model = self.model.trim();
        let model = model.strip_prefix("models/").unwrap_or(model);
        let url = format!(
            "{}/models/{}:generateContent",
            self.base_url.trim_end_matches('/'),
            model
        );
        let mut body = json!({
            "system_instruction": {
                "parts": [{ "text": system_prompt }]
            },
            "contents": [{
                "role": "user",
                "parts": [{ "text": user_prompt }]
            }]
        });
        if json_mode {
            body["generationConfig"] = json!({
                "responseMimeType": "application/json"
            });
        }

        let resp = self
            .client
            .post(url)
            .header("x-goog-api-key", &self.api_key)
            .json(&body)
            .send()
            .await?;
        let status = resp.status();
        let text = resp.text().await?;
        if !status.is_success() {
            return Err(AppError::Llm(format!(
                "Gemini returned HTTP {}: {}",
                status.as_u16(),
                text.chars().take(400).collect::<String>()
            )));
        }

        let parsed: Value = serde_json::from_str(&text)?;
        if let Some(block_reason) = parsed
            .pointer("/promptFeedback/blockReason")
            .and_then(|v| v.as_str())
            .filter(|s| !s.is_empty())
        {
            return Err(AppError::Llm(format!(
                "Gemini blocked the prompt (blockReason={block_reason})."
            )));
        }

        let finish_reason = parsed
            .pointer("/candidates/0/finishReason")
            .and_then(|v| v.as_str())
            .unwrap_or("");
        if matches!(
            finish_reason,
            "SAFETY" | "RECITATION" | "PROHIBITED_CONTENT" | "BLOCKLIST" | "SPII"
        ) {
            return Err(AppError::Llm(format!(
                "Gemini blocked the response (finishReason={finish_reason})."
            )));
        }

        let out = parsed
            .pointer("/candidates/0/content/parts")
            .and_then(|v| v.as_array())
            .map(|parts| {
                parts
                    .iter()
                    .filter(|p| p.get("thought").and_then(|v| v.as_bool()) != Some(true))
                    .filter_map(|p| p.get("text").and_then(|t| t.as_str()))
                    .collect::<Vec<_>>()
                    .join("")
            })
            .unwrap_or_default();

        if finish_reason == "MAX_TOKENS" {
            return Err(AppError::Llm(
                "Gemini output truncated (finishReason=MAX_TOKENS).".to_string(),
            ));
        }

        Ok(out)
    }
}

#[async_trait]
impl ChatModel for GeminiModel {
    async fn generate(&self, system_prompt: &str, user_prompt: &str) -> AppResult<String> {
        self.call_gemini(system_prompt, user_prompt, false).await
    }

    async fn generate_structured_json(
        &self,
        system_prompt: &str,
        user_prompt: &str,
        schema_name: &str,
        schema: &Value,
    ) -> AppResult<Value> {
        let augmented = append_json_schema_instruction(user_prompt, schema_name, schema);
        let text = self.call_gemini(system_prompt, &augmented, true).await?;
        extract_json_value(&text)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extracts_json_from_fenced_and_raw_strings() {
        let raw = "Sure, here is the output:\n```json\n{\"title\": \"Fog Harbor\"}\n```";
        let val = extract_json_value(raw).unwrap();
        assert_eq!(val["title"], "Fog Harbor");

        let bare = "prefix {\"verdict\": \"Approve\"} suffix";
        let val2 = extract_json_value(bare).unwrap();
        assert_eq!(val2["verdict"], "Approve");
    }

    #[test]
    fn extracts_json_handles_bom_think_fences_and_prose_braces() {
        let think =
            "\u{feff}<think>Example {\"bad\": true}\n```json\n[\"ignore\"]\n```\n</think>\n\
                     ```json\n{\"title\": \"Real\", \"note\": \"a ``` b {c}\"}\n```";
        let val = extract_json_value(think).unwrap();
        assert_eq!(val["title"], "Real");
        assert_eq!(val["note"], "a ``` b {c}");

        let prose_braces = "Note {StoryPlan}: {\"title\": \"Lantern\"} (end {ok})";
        let val2 = extract_json_value(prose_braces).unwrap();
        assert_eq!(val2["title"], "Lantern");

        let single_line = "```json {\"verdict\": \"Revise\"}```";
        let val3 = extract_json_value(single_line).unwrap();
        assert_eq!(val3["verdict"], "Revise");

        let multi_fence = "```json\n[\"array\"]\n```\n```json\n{\"ok\": true}\n```";
        let val4 = extract_json_value(multi_fence).unwrap();
        assert_eq!(val4["ok"], true);

        let err = extract_json_value("   ").unwrap_err();
        assert!(matches!(err, AppError::StructuredOutput(_)));
    }

    #[test]
    fn anthropic_url_and_schema_sanitization() {
        let client = build_http_client().unwrap();
        let make = |base: &str| AnthropicModel {
            client: client.clone(),
            api_key: "k".to_string(),
            base_url: base.to_string(),
            model: "claude".to_string(),
        };
        assert_eq!(
            make("https://api.anthropic.com").messages_url(),
            "https://api.anthropic.com/v1/messages"
        );
        assert_eq!(
            make("https://proxy.example.com/v1").messages_url(),
            "https://proxy.example.com/v1/messages"
        );
        assert_eq!(
            make("https://proxy.example.com/v1/messages").messages_url(),
            "https://proxy.example.com/v1/messages"
        );

        let schema = json!({
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "properties": {
                "verdict": { "$ref": "#/definitions/ReviewVerdict" }
            },
            "definitions": {
                "ReviewVerdict": { "type": "string", "enum": ["Approve", "Revise"] }
            }
        });
        let sanitized = sanitize_schema_for_anthropic(&schema);
        assert!(sanitized.get("$schema").is_none());
        assert!(sanitized.get("definitions").is_none());
        assert_eq!(sanitized["properties"]["verdict"]["type"], "string");

        let inlined = schema_for_inline::<crate::schemas::ChapterReview>().unwrap();
        assert!(inlined.get("$schema").is_none());
        assert!(inlined.get("definitions").is_none());
        assert!(!inlined.to_string().contains("\"$ref\""));
    }

    #[test]
    fn response_format_retry_predicate_is_narrow() {
        assert!(is_response_format_unsupported(
            400,
            "Invalid parameter: response_format is not supported"
        ));
        assert!(is_response_format_unsupported(
            422,
            "json_object mode unavailable"
        ));
        assert!(!is_response_format_unsupported(401, "response_format"));
        assert!(!is_response_format_unsupported(429, "rate limit"));
        assert!(!is_response_format_unsupported(400, "invalid api key"));
    }

    #[test]
    fn require_api_key_rejects_unknown_providers() {
        assert_eq!(require_api_key("ollama").unwrap(), "ollama");
        assert!(matches!(
            require_api_key("unknown-provider"),
            Err(AppError::Config(_))
        ));
    }
}
