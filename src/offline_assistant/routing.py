from __future__ import annotations

from .models import AppConfig, InstalledModel, RoutedModel


ROLE_HINTS = {
    "coding": ["coder", "code", "qwen", "deepseek", "llama", "starcoder", "phi", "devstral"],
    "summary": ["mini", "small", "phi", "mistral", "llama"],
    "reasoning": ["r1", "reason", "deepseek", "qwen", "llama"],
    "general": ["llama", "qwen", "mistral", "gemma", "phi"],
    "vision": ["vision", "llava", "moondream"],
}


def _contains_any(text: str, keywords: list[str]) -> bool:
    return any(keyword.lower() in text for keyword in keywords)


def _pick_by_hints(models: list[InstalledModel], hints: list[str]) -> str | None:
    for hint in hints:
        for model in models:
            if hint in model.name.lower():
                return model.name
    return models[0].name if models else None


def _select_role(question: str, config: AppConfig) -> tuple[str, str]:
    lowered = question.lower()
    rules = config.routing_rules

    if _contains_any(lowered, rules.get("coding_keywords", [])):
        return "coding", "matched coding keywords"
    if _contains_any(lowered, rules.get("summary_keywords", [])):
        return "summary", "matched summary keywords"
    if _contains_any(lowered, rules.get("document_keywords", [])):
        return "document", "matched document keywords"
    if _contains_any(lowered, rules.get("reasoning_keywords", [])):
        return "reasoning", "matched reasoning keywords"
    return config.model_selection.default_role, "used default role"


def choose_model(question: str, config: AppConfig, installed_models: list[InstalledModel]) -> RoutedModel:
    if not installed_models:
        raise RuntimeError("No installed Ollama models were discovered.")

    mode = config.model_selection.mode.lower()
    configured_model = (
        config.model_selection.active_model.strip()
        or config.models.get("general", "").strip()
    )

    if mode == "fixed":
        if configured_model:
            installed_names = {model.name for model in installed_models}
            if configured_model not in installed_names:
                raise RuntimeError(
                    f"Configured model '{configured_model}' was not found in installed Ollama models."
                )
            return RoutedModel(
                role=config.model_selection.default_role,
                model_name=configured_model,
                reason="fixed model from JSON config",
            )
        return RoutedModel(
            role=config.model_selection.default_role,
            model_name=installed_models[0].name,
            reason="fixed mode without configured model; using first installed model",
        )

    if mode == "single":
        role = config.model_selection.default_role
        preferred = config.models.get(role) or installed_models[0].name
        return RoutedModel(role=role, model_name=preferred, reason="single-model mode")

    role, reason = _select_role(question, config)
    explicit = config.models.get(role)
    if explicit:
        return RoutedModel(role=role, model_name=explicit, reason=f"{reason}; explicit config model")

    if role == "document":
        role = "summary"

    selected = _pick_by_hints(installed_models, ROLE_HINTS.get(role, ROLE_HINTS["general"]))
    if selected:
        return RoutedModel(role=role, model_name=selected, reason=f"{reason}; matched installed model hints")

    return RoutedModel(role="general", model_name=installed_models[0].name, reason="fallback to first installed model")


def candidate_model_names(question: str, config: AppConfig, installed_models: list[InstalledModel]) -> list[str]:
    primary = choose_model(question, config, installed_models)
    if config.model_selection.mode.lower() == "fixed":
        return [primary.model_name]
    names = [primary.model_name]
    if not config.model_selection.allow_multi_model_fallback:
        return names

    preferred_hints = ROLE_HINTS.get(primary.role, ROLE_HINTS["general"])
    for model in installed_models:
        lowered = model.name.lower()
        if model.name in names:
            continue
        if any(hint in lowered for hint in preferred_hints):
            names.append(model.name)

    for model in installed_models:
        if model.name not in names:
            names.append(model.name)
    return names
