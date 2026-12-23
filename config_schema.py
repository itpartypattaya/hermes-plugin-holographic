"""Hermes Desktop fields, loaded by path before the provider itself is loaded."""

from plugins.memory.config_schema import (
    KIND_NUMBER, KIND_SELECT, STORAGE_PROVIDER,
    ProviderConfigSchema, ProviderField, ProviderFieldOption,
)


_ON_OFF = (ProviderFieldOption("off", "Off"), ProviderFieldOption("on", "On"))
_BASIC = "Embeddings"
_ADVANCED = "Advanced embeddings"

CONFIG_SCHEMA = ProviderConfigSchema(
    name="holographic",
    label="Holographic",
    storage=STORAGE_PROVIDER,
    docs_url="https://github.com/itpartypattaya/hermes-plugin-holographic#search-by-meaning-optional-online",
    fields=(
        ProviderField(
            "embeddings", "Search by meaning", kind=KIND_SELECT, default="off", options=_ON_OFF, group=_BASIC,
            description="Sends fact texts, messages, and search queries to the configured embeddings endpoint.",
        ),
        ProviderField(
            "embedding_url", "Embeddings API URL", default="https://api.openai.com/v1", group=_BASIC,
            description="OpenAI-compatible endpoint. Use HTTPS for a public host.",
        ),
        ProviderField(
            "embedding_model", "Embedding model", default="text-embedding-3-small", group=_BASIC,
            description="Changing models rebuilds the stored vectors.",
        ),
        ProviderField(
            "embedding_key_env", "API key environment variable", group=_BASIC, placeholder="OPENAI_API_KEY",
            description="Enter the name of the variable that holds the API key. Set its value in the profile's environment. "
                        "Blank: OPENAI_API_KEY for OpenAI's own address, no key for any other.",
        ),
        ProviderField(
            "embedding_fallback_url", "Spare embeddings API URL", group=_ADVANCED,
            description="Asked while the first endpoint cannot answer. It must serve the same model: its vectors are "
                        "stored with the first endpoint's.",
        ),
        ProviderField(
            "embedding_fallback_model", "Spare endpoint's model name", group=_ADVANCED,
            description="The same model under the spare endpoint's name (openai/text-embedding-3-small on OpenRouter). "
                        "Blank: the first endpoint's name.",
        ),
        ProviderField(
            "embedding_fallback_key_env", "Spare endpoint's key variable", group=_ADVANCED,
            description="The name of the variable that holds the spare endpoint's key. Blank: the first endpoint's, but "
                        "OpenAI's key goes to OpenAI only.",
        ),
        ProviderField(
            "embedding_reserve_url", "Reserve model's API URL", group=_ADVANCED,
            description="Another model, asked while neither endpoint of the first one can answer. Its fact vectors are "
                        "kept apart and made after turns too.",
        ),
        ProviderField(
            "embedding_reserve_model", "Reserve model's name", group=_ADVANCED,
            description="The reserve model (text-embedding-3-small on OpenAI). Blank: text-embedding-3-small.",
        ),
        ProviderField(
            "embedding_reserve_key_env", "Reserve model's key variable", group=_ADVANCED,
            description="The name of the variable that holds the reserve endpoint's key. Blank: OPENAI_API_KEY for "
                        "OpenAI's own address, no key for any other.",
        ),
        ProviderField(
            "embedding_dimensions", "Vector dimensions", kind=KIND_NUMBER, group=_ADVANCED,
            description="1–65536. Leave blank unless the endpoint supports a requested vector size.",
        ),
        ProviderField(
            "embedding_timeout", "Request timeout (seconds)", kind=KIND_NUMBER, default="3.0", group=_ADVANCED,
            description="0.5–6 seconds per embeddings request.",
        ),
        ProviderField(
            "embedding_min_score", "Minimum similarity", kind=KIND_NUMBER, group=_ADVANCED,
            description="Optional cosine floor from −1 to 1. Leave blank to disable the floor.",
        ),
        ProviderField(
            "embedding_floor_admits", "Use the similarity floor alone", kind=KIND_SELECT, default="off",
            options=_ON_OFF, group=_ADVANCED,
            description="When a minimum similarity is set, recall by meaning can use that floor alone.",
        ),
        ProviderField(
            "embedding_prefetch_facts", "Facts recalled by meaning alone", kind=KIND_SELECT, default="1",
            options=tuple(ProviderFieldOption(str(count), str(count)) for count in range(4)), group=_ADVANCED,
            description="Maximum facts recalled by meaning alone before a reply. At 0, meaning can still affect ranking.",
        ),
        ProviderField(
            "embedding_long_messages", "Search long messages sentence by sentence", kind=KIND_SELECT, default="off",
            options=_ON_OFF, group=_ADVANCED,
            description="A message over 500 characters is compared by meaning sentence by sentence before a reply; up to "
                        "4000 characters of it are sent. Up to three facts replace the usual list.",
        ),
        ProviderField(
            "embedding_weight", "Weight of semantic similarity", kind=KIND_NUMBER, default="0.3", group=_ADVANCED,
            description="0–0.8. Controls how much semantic similarity contributes to ranking.",
        ),
        ProviderField(
            "embedding_space", "Vector space label", group=_ADVANCED,
            description="Change this label to rebuild vectors if the endpoint serves a new model under the same name.",
        ),
        ProviderField(
            "embedding_catch_up_seconds", "After-turn vector budget (seconds)", kind=KIND_NUMBER,
            placeholder="8", group=_ADVANCED, description="2–60 seconds. Leave blank to use the built-in budget.",
        ),
    ),
)
