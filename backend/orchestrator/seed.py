"""Modèles de départ. Noms vérifiés le 2026-12-02 (docs Anthropic, catalogue OpenRouter, `ollama list`).
Coûts en $ par million de jetons (entrée, sortie). Modifiables ensuite dans l'interface ou l'admin."""

DEFAULT_MODELS = [
    # Panier 1 — Claude
    {"name": "claude-opus-5-5", "basket": "claude", "cost_in": "4", "cost_out": "20", "priority": 10},
    {"name": "claude-sonnet-5-5", "basket": "claude", "cost_in": "2", "cost_out": "10", "priority": 20, "active": False},
    # Panier 2 — Cloud économique (OpenRouter)
    {"name": "deepseek/deepseek-v4.1-flash", "basket": "cloud", "cost_in": "0.051", "cost_out": "0.567", "priority": 10},
    {"name": "z-ai/glm-5.3", "basket": "cloud", "cost_in": "0.07", "cost_out": "1.4", "priority": 20},
    {"name": "moonshotai/kimi-k3.1-pro", "basket": "cloud", "cost_in": "0.253", "cost_out": "8.8", "priority": 30},
    {"name": "google/gemini-3.8-flash", "basket": "cloud", "cost_in": "0.825", "cost_out": "4.125", "priority": 40},
    # Panier 3 — Local (Ollama)
    {"name": "qwen3.5:9b", "basket": "local", "priority": 10},
    {"name": "qwen2.5-coder:14b", "basket": "local", "priority": 20},
]
