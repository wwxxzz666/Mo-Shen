//! Canonical provider -> API-key environment variable mapping.

/// Return the env var name for `provider`'s API key, or `None` if not applicable.
///
/// Unknown providers also return `None` — callers should treat that as
/// "no key check possible" rather than as "no key required".
pub fn get_api_key_env(provider: &str) -> Option<&'static str> {
    match provider.trim().to_ascii_lowercase().as_str() {
        "openai" => Some("OPENAI_API_KEY"),
        "anthropic" => Some("ANTHROPIC_API_KEY"),
        "google" => Some("GOOGLE_API_KEY"),
        "azure" => Some("AZURE_OPENAI_API_KEY"),
        "xai" => Some("XAI_API_KEY"),
        "deepseek" => Some("DEEPSEEK_API_KEY"),
        "qwen" => Some("DASHSCOPE_API_KEY"),
        "qwen-cn" => Some("DASHSCOPE_CN_API_KEY"),
        "glm" => Some("ZHIPU_API_KEY"),
        "glm-cn" => Some("ZHIPU_CN_API_KEY"),
        "minimax" => Some("MINIMAX_API_KEY"),
        "minimax-cn" => Some("MINIMAX_CN_API_KEY"),
        "openrouter" => Some("OPENROUTER_API_KEY"),
        "ollama" => None,
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_known_providers() {
        assert_eq!(get_api_key_env("deepseek"), Some("DEEPSEEK_API_KEY"));
        assert_eq!(get_api_key_env("OpenAI"), Some("OPENAI_API_KEY"));
        assert_eq!(get_api_key_env("qwen-cn"), Some("DASHSCOPE_CN_API_KEY"));
        assert_eq!(get_api_key_env("ollama"), None);
        assert_eq!(get_api_key_env("unknown"), None);
    }
}
