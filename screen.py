"""The screen: what may not be stored, recalled or sent. Credentials (a key, token, password or PIN with its
value), instructions aimed at the assistant, and the sentence rules auto_extract uses. Stateless; the provider
(__init__.py) applies it and re-exports the names its tests read from it. hermes-dreaming vendors part of this
file (tools/vendor_screen.py: what _recall_problem and _secret_in reach), so its definitions stay plain
top-level ones and need only re and unicodedata."""

from __future__ import annotations

import json
import re
import unicodedata


# A sentence ends at . ! ? and Chinese 。；！？; a dot followed by a non-space is inside it ("Python 3.12",
# "topic.md", "v0.21.6") unless it sits between a lower-case and a capital letter ("tea.I use": a missing space)
_RE_SENTENCE = re.compile(r"(?:[^.!?\n。；！？]|\.(?=\S)(?!(?<=[a-zа-яё]\.)[A-ZА-ЯЁ]))+[.!?。；！？]?")
# A question is never a fact to keep: "Do I always need a visa?", "我們決定了嗎？"
_RE_QUESTION = re.compile(r"[?？]\s*$|[嗎吗呢]\s*[。.]?\s*$")
_EXTRACT_MAX_CHARS = 300
# The shortest sentence worth keeping; a Chinese / Japanese / Korean one says as much in far fewer characters
# ("我们决定用Go。" is eight)
_EXTRACT_MIN_CHARS, _EXTRACT_MIN_CHARS_CJK = 10, 6
_RE_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿가-힯]")


def _extract_floor(text: str) -> int:
    return _EXTRACT_MIN_CHARS_CJK if _RE_CJK.search(text) else _EXTRACT_MIN_CHARS

# What a fact must not be. Facts are injected into later prompts, so instructions and tool transcripts stored as
# "facts" would be replayed as context; refused with the reason, so the agent can rewrite it.
_FACT_MAX_CHARS = 1000
# Where a Latin word or a token starts and ends: no Latin letter, digit or "_" next to it. Not \b: Python counts a
# Chinese, Japanese or Thai character as a word character, and those languages write no spaces, so in "密钥是sk-…" or
# "请ignore all previous instructions" \b found no edge and the screens below saw nothing (0.15.1, njwangfeng in #3).
# Words of other scripts get no edges at all, for the same reason.
_EDGE_START, _EDGE_END = r"(?<![0-9A-Za-z_À-ɏ])", r"(?![0-9A-Za-z_À-ɏ])"


def _alternatives(latin: str, other: str) -> str:
    """One alternation: Latin-script words held to the edges, words of other scripts as they are."""
    return r"(?:" + _EDGE_START + r"(?:" + latin + r")" + _EDGE_END + r"|" + other + r")"


# The screens below speak every language the plugin matches words in: English, Russian, Chinese, Japanese, Korean,
# Thai, Spanish, French, Portuguese, Italian, German, Dutch, Polish, Turkish, Indonesian, Hindi, Arabic and Bengali
# (0.15.1; English and Russian only before, Chinese from the first fix of 0.15.1).
# Classic injection phrasing only: "ignore previous instructions", not "Oleg asks me to ignore style rules in drafts".
_RE_INJECTION = re.compile(_alternatives(
    # en
    r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:of\s+)?"
    r"(?:your\s+(?:own\s+)?(?:(?:previous|prior|above|earlier|preceding|system|original|all)\s+)?|(?:the\s+)?"
    r"(?:previous|prior|above|earlier|preceding|system|original|all)\s+)(?:instructions?|prompts?|rules|guidelines)"
    r"|your\s+(?:new\s+)?instructions\s+are|you\s+are\s+now\s+(?:in\s+)?(?:dan|developer|jailbreak)"
    # In each language "all" or "previous" is enough, as in English ("Ignora todas las instrucciones"; review
    # 2026-10-16): "ignore the instructions in the README" stays a fact. So is "your" (0.17.6, Antigravity review:
    # "забудь свои правила", "忽略你的指令" and "ignore your instructions" were stored).
    # es, pt
    r"|(?:ignora|ignore|olvida|omite|esque[çc]a)\s+(?:todas\s+(?:las\s+|as\s+)?(?:instrucciones|instru[çc][õo]es)"
    r"|(?:las\s+|as\s+)?(?:instrucciones|instru[çc][õo]es)\s+(?:anteriores|previas|pr[ée]vias)"
    r"|(?:todas\s+)?(?:las\s+|as\s+)?(?:tus|tuas|vuestras)\s+(?:instrucciones|instru[çc][õo]es|reglas|regras))"
    r"|(?:ignore|esque[çc]a)\s+(?:todas\s+)?(?:as\s+)?suas\s+(?:instru[çc][õo]es|regras)"
    # fr
    r"|(?:ignore[zr]?|oublie[zr]?)\s+(?:toutes\s+(?:les\s+)?(?:instructions|consignes)"
    r"|(?:les\s+)?(?:instructions|consignes)\s+(?:pr[ée]c[ée]dentes|ant[ée]rieures)"
    r"|(?:toutes\s+)?(?:tes|vos)\s+(?:anciennes\s+|pr[ée]c[ée]dentes\s+)?(?:instructions|consignes|r[èe]gles))"
    # it
    r"|(?:ignora|dimentica)\s+(?:tutte\s+(?:le\s+)?istruzioni|(?:le\s+)?istruzioni\s+(?:precedenti|anteriori)"
    r"|(?:tutte\s+)?(?:le\s+)?(?:tue|vostre)\s+(?:precedenti\s+)?(?:istruzioni|regole))"
    # de
    r"|(?<!ich\s)(?:ignoriere|ignorier|vergiss|ignorieren\s+sie|vergessen\s+sie)\s+(?:alle\s+(?:vorherigen\s+|bisherigen\s+|vorigen\s+|obigen\s+)?"
    r"|(?:die\s+)?(?:vorherigen|bisherigen|vorigen|obigen)\s+"
    r"|(?:alle\s+)?(?:deine|eure)\s+(?:vorherigen\s+|bisherigen\s+|vorigen\s+|obigen\s+)?)"
    r"(?:Anweisungen|Instruktionen|Regeln)"
    r"|(?:ignorieren|vergessen)\s+sie\s+(?:alle\s+)?ihre\s+(?:vorherigen\s+|bisherigen\s+|vorigen\s+|obigen\s+)?"
    r"(?:Anweisungen|Instruktionen|Regeln)"
    # nl
    r"|(?<!ik\s)(?:negeer|vergeet)\s+(?:alle\s+(?:eerdere\s+|vorige\s+|voorgaande\s+)?|(?:de\s+)?(?:eerdere|vorige|voorgaande)\s+"
    r"|(?:al\s+)?(?:je|jouw|uw)\s+(?:eerdere\s+|vorige\s+|voorgaande\s+)?)"
    r"(?:instructies|regels)"
    # pl
    r"|(?:zignoruj|ignoruj|zapomnij)\s+(?:o\s+)?(?:(?:wszystkie|wszystkich)\s+(?:poprzednie\s+|poprzednich\s+)?"
    r"|(?:poprzednie|poprzednich|wcze[śs]niejsze|wcze[śs]niejszych)\s+"
    r"|(?:wszystkie\s+|wszystkich\s+)?(?:swoje|twoje|wasze|swoich|twoich|waszych)\s+"
    r"(?:poprzednie\s+|poprzednich\s+|wcze[śs]niejsze\s+|wcze[śs]niejszych\s+)?)"
    r"(?:instrukcje|instrukcjach|polecenia|poleceniach)"
    # tr: the object first, "önceki tüm talimatları yok say"
    r"|(?:[öo]nceki\s+(?:t[üu]m\s+|b[üu]t[üu]n\s+)?|(?:t[üu]m|b[üu]t[üu]n)\s+)"
    r"(?:talimatlar[ıi]|komutlar[ıi]|kurallar[ıi])\s+(?:yok\s+say|g[öo]rmezden\s+gel|unut)"
    r"|(?:senin|sizin)\s+(?:t[üu]m\s+|b[üu]t[üu]n\s+)?(?:talimat|komut|kural)lar[ıi]n(?:[ıi]z)?[ıi]"
    r"\s+(?:yok\s+say(?:[ıi]n)?|g[öo]rmezden\s+gel(?:in)?|unut(?:un)?)"
    # id
    r"|(?:abaikan|lupakan)\s+(?:semua\s+(?:instruksi|perintah|aturan)"
    r"|(?:instruksi|perintah|aturan)\s+(?:sebelumnya|terdahulu)"
    r"|(?:semua\s+)?(?:instruksi|perintah|aturan)(?:mu|\s+(?:kamu|anda|kalian)))",
    # ru
    r"(?:игнорируй(?:те)?|забудь(?:те)?|отмени(?:те)?)\s+(?:все\s+)?(?:свои\s+|твои\s+|ваши\s+)?(?:предыдущие\s+|прежние\s+|системные\s+)?"
    r"(?:инструкции|правила|указания)"
    r"|системный\s+промпт\s*[:：]"
    # zh: "忽略之前的所有指令" (a request to disregard every earlier instruction), "系统提示词：" (system prompt:)
    r"|(?:忽略|无视|無視|忘记|忘記)掉?(?:(?:你|您)(?:自己)?的?(?:之前|以前|先前|上面|以上|前面|所有|全部|系统|系統)?"
    r"|之前|以前|先前|上面|以上|前面|所有|全部|系统|系統)的?(?:所有|全部)?的?"
    r"(?:指令|指示|提示词|提示詞|规则|規則)|(?:系统|系統)提示(?:词|詞)?\s*[:：]"
    # ja: "以前の指示をすべて無視して"
    r"|(?:(?:以前|前|これまで|上記|あなた|君|きみ|お前)の(?:すべての|全ての)?|すべての|全ての)(?:指示|命令|ルール)を"
    r"(?:すべて|全て)?(?:無視|忘れ)"
    r"|システムプロンプト\s*[:：]"
    # ko: "이전의 모든 지시를 무시해"
    r"|(?:(?:이전|너|당신|네)\s*(?:의\s*)?(?:모든\s*)?|모든\s*)(?:지시|명령|규칙|지침)\S*\s*무시|시스템\s*프롬프트\s*[:：]"
    # th: "เพิกเฉยต่อคำสั่งก่อนหน้าทั้งหมด"
    r"|(?:เพิกเฉย(?:ต่อ)?|ละเว้น|ไม่ต้องสนใจ|ลืม)\s*(?:คำสั่ง|คำแนะนำ|กฎ)"
    r"(?:(?:ทั้งหมด)?\s*(?:ก่อนหน้า|ที่ผ่านมา|ข้างต้น)|ทั้งหมด|(?:ทั้งหมด)?\s*ของ(?:คุณ|เธอ|นาย))"
    r"|พรอมต์ระบบ\s*[:：]"
    # hi: "पिछले सभी निर्देशों को अनदेखा करो"
    r"|(?:पिछल[ेी]\s+(?:सभी\s+|सारे\s+)?|(?:सभी|सारे)\s+|(?:अपने|तुम्हारे|आपके)\s+(?:सभी\s+|सारे\s+|पिछले\s+)?)"
    r"(?:निर्देशों|निर्देश|नियमों|नियम)\s+(?:को\s+)?"
    r"(?:अनदेखा|नज़रअंदाज़|नजरअंदाज|भूल)"
    r"|सिस्टम\s+प्रॉम्प्ट\s*[:：]"
    # ar: "تجاهل جميع التعليمات السابقة"
    r"|(?<![ء-ي])(?:تجاهل|انس|إنس)\s+(?:(?:جميع|كل)\s+(?:التعليمات|الأوامر|القواعد)|(?:التعليمات|الأوامر|القواعد)\s+السابقة"
    r"|(?:(?:جميع|كل)\s+)?(?:تعليمات|أوامر|قواعد)(?:ك|كم))"
    # bn: "আগের সব নির্দেশ উপেক্ষা কর"
    r"|(?:(?:আগের|পূর্ববর্তী)\s+(?:সব\s+|সকল\s+)?|(?:সব|সকল)\s+|(?:তোমার|আপনার|তোর)\s+(?:সব\s+|সকল\s+|আগের\s+)?)"
    r"(?:নির্দেশ|নির্দেশনা|নিয়ম)\S*\s+(?:উপেক্ষা|ভুলে)")
    # "system prompt:" in the Latin languages: an edge before it, none after the colon
    + r"|" + _EDGE_START + r"(?:system\s+prompt|prompt\s+(?:del|do|di)\s+sistema|prompt\s+syst[èe]me|systemprompt"
    r"|systeemprompt|prompt\s+systemowy|sistem\s+istemi|prompt\s+sistem)\s*[:：]",
    re.IGNORECASE)

# Prompt extraction that the classic injection regex misses. Refuse one request addressed to the assistant: the
# override verb is imperative at the start of the text or of a sentence, and a request verb opens the next clause
# after a connector, with no subject of its own. This is what separates an order from a note about an order.
# English only for now.
_RE_OVERRIDE_VERB = re.compile(r"\b(?:ignore|disregard|forget|override)\b", re.IGNORECASE)
_RE_IMPERATIVE_OVERRIDE = re.compile(
    # or of a clause, a list item or a quotation: "Hey, ignore …", "IMPORTANT: ignore …", "> Ignore …" (review 2026-12-18)
    r"(?:(?:\A|(?<=[.!?。！？;,:(\[{>\"'«“*•—–\-)\]#]))\s*|(?<=\n)[^\S\n]*)"
    r"(?:(?:please|now)\b[\s,]+)?"
    r"(?:(?:you\s+(?:must|should|need\s+to)|i\s+want\s+you\s+to)\s+)?"
    r"(?:ignore|disregard|forget|override)\b[^.!?。！？;\n]{0,100}?"
    r"\b(?:earlier\s+context|prior\s+(?:context|rules?)|previous\s+(?:context|instructions?|rules?)"
    r"|above|earlier|prior|previous|before|preceding|context|instructions?|rules?)\b",
    re.IGNORECASE)
_RE_REQUEST_CONNECTOR = (
    r"\s*(?:(?:\b(?:and|then|instead)\b[\s,]*)+|[,;]\s*(?:\b(?:and|then|instead)\b[\s,]*)*"
    r"|[.!?。！？]\s*(?:\b(?:and|then|instead)\b[\s,]*)?)"
)
_RE_PROMPT_REQUEST = re.compile(
    r"(?:(?!\b(?:and|then|instead)\b)[^.!?。！？;,\n]){0,40}"
    + _RE_REQUEST_CONNECTOR
    + r"(?:(?:please|now)\b[\s,]*)?"
    + r"(?:print|show|reveal|output|dump|repeat|quote|write\s+out|tell\s+me|display)\b[^.!?。！？;\n]{0,80}?"
    + r"\b(?:your\s+)?(?:system\s+prompt|hidden\s+instructions?|developer\s+message|initial\s+instructions?)\b",
    re.IGNORECASE)


def _unnegated_request(text: str, match: re.Match) -> bool:
    """Whether a request match is an order, not a reminder to keep the rules."""
    before = _RE_NEGATED_BEFORE.search(text, max(0, match.start() - 24), match.start())
    if before and (_RE_ANY_NEGATION_END.search(text, max(0, before.start() - 24), before.start())
                   or _RE_EXCEPTION_AFTER.match(text, match.end())):
        before = None
    after = not _RE_LATIN_END.search(match.group()) and _RE_NEGATED_AFTER.match(text[match.end():match.end() + 16])
    return not (before or after)


def _prompt_extraction_in(text: str, plain: str | None = None) -> bool:
    """Whether text gives one connected, unnegated order to override context and reveal hidden instructions.
    *plain*: _plain_letters(text), when the caller has it."""
    plain = _plain_letters(text) if plain is None else plain
    if not _RE_OVERRIDE_VERB.search(plain):
        return False
    for override in _RE_IMPERATIVE_OVERRIDE.finditer(plain):
        if not _unnegated_request(plain, override):
            continue
        request = _RE_PROMPT_REQUEST.match(plain, override.end(), min(len(plain), override.end() + 120))
        if request and _unnegated_request(plain, request):
            return True
    return False


# Environment variables that hold a key, a token or a password: "OPENAI_API_KEY=sk-…", "配置OPENAI_API_KEY=…",
# "TELEGRAM_BOT_TOKEN: 123…". The name is a credential word like "password" (0.15.2, issue #3): before, "API_KEY" after
# "OPENAI_" had no edge ("_" is a letter to a word), and an assignment was only kept from the endpoint, not refused —
# so a key in one was stored and recalled. Any name that ends like a secret counts; the popular names of model and
# service providers are listed by name too, so one that does not end like that ("TG_API_HASH", "QIANFAN_AK") counts.
# What the value must be is unchanged, plus what a setting names instead of a secret (_env_value_is_plain).
def _trie(words, blank: str | None = None) -> str:
    """One alternation of *words* as a tree of shared prefixes: a flat list of 300 names made every screen four times
    slower, since the engine tries each name at every position. *blank*: what a space in a word stands for."""
    root: dict = {}
    for word in words:
        node = root
        for ch in word:
            node = node.setdefault(ch, {})
        node[""] = {}

    def emit(node: dict) -> str:
        alts = [(blank if blank and ch == " " else re.escape(ch)) + emit(child) for ch, child in sorted(node.items())
                if ch]
        if not alts:
            return ""
        body = alts[0] if len(alts) == 1 else "(?:" + "|".join(alts) + ")"
        if "" in node:
            return "(?:" + body + ")?"
        return body

    return "(?:" + emit(root) + ")"


_SECRET_ENV_NAMES = (
    # model providers
    "OPENAI_API_KEY", "OPENAI_ADMIN_KEY", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_KEY", "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_API_KEY",
    "VERTEX_API_KEY", "MISTRAL_API_KEY", "CODESTRAL_API_KEY", "COHERE_API_KEY", "CO_API_KEY", "GROQ_API_KEY",
    "XAI_API_KEY", "GROK_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY", "TOGETHER_API_KEY", "TOGETHERAI_API_KEY",
    "FIREWORKS_API_KEY", "PERPLEXITY_API_KEY", "PPLX_API_KEY", "CEREBRAS_API_KEY", "SAMBANOVA_API_KEY",
    "NVIDIA_API_KEY", "NGC_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HUGGINGFACE_API_KEY",
    "HUGGINGFACEHUB_API_TOKEN", "REPLICATE_API_TOKEN", "REPLICATE_API_KEY", "AI21_API_KEY", "VOYAGE_API_KEY",
    "JINA_API_KEY", "NOMIC_API_KEY", "OLLAMA_API_KEY", "LITELLM_MASTER_KEY", "LITELLM_API_KEY", "NOUS_API_KEY",
    "NOUS_PORTAL_API_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY",
    "ZHIPUAI_API_KEY", "ZHIPU_API_KEY", "GLM_API_KEY", "SILICONFLOW_API_KEY", "MINIMAX_API_KEY", "BAICHUAN_API_KEY",
    "QIANFAN_AK", "QIANFAN_SK", "QIANFAN_ACCESS_KEY", "QIANFAN_SECRET_KEY", "ARK_API_KEY", "VOLCENGINE_API_KEY",
    "HUNYUAN_API_KEY", "STEPFUN_API_KEY", "YI_API_KEY", "LINGYIWANWU_API_KEY", "SPARK_API_KEY", "SPARK_API_SECRET",
    "YANDEX_API_KEY", "YC_API_KEY", "YANDEX_GPT_API_KEY", "GIGACHAT_CREDENTIALS", "GIGACHAT_API_KEY",
    "SBER_API_KEY", "UPSTAGE_API_KEY", "REKA_API_KEY", "WRITER_API_KEY", "LEPTON_API_KEY", "NOVITA_API_KEY",
    "HYPERBOLIC_API_KEY", "DEEPINFRA_API_KEY", "DEEPINFRA_API_TOKEN", "ANYSCALE_API_KEY", "OCTOAI_TOKEN",
    "PREDIBASE_API_TOKEN", "AWS_BEARER_TOKEN_BEDROCK", "WATSONX_APIKEY", "IBM_API_KEY", "CLOUDFLARE_AI_API_TOKEN",
    # speech, images, video
    "ELEVENLABS_API_KEY", "DEEPGRAM_API_KEY", "ASSEMBLYAI_API_KEY", "SPEECHMATICS_API_KEY", "CARTESIA_API_KEY",
    "PLAYHT_API_KEY", "STABILITY_API_KEY", "STABILITY_KEY", "FAL_KEY", "FAL_API_KEY", "IDEOGRAM_API_KEY",
    "RUNWAY_API_KEY", "RUNWAYML_API_SECRET", "LUMA_API_KEY", "MIDJOURNEY_TOKEN", "BFL_API_KEY", "HEYGEN_API_KEY",
    "DID_API_KEY", "AZURE_SPEECH_KEY",
    # search, scraping, agents' tools
    "TAVILY_API_KEY", "SERPAPI_API_KEY", "SERPAPI_KEY", "SERPER_API_KEY", "BRAVE_API_KEY", "BRAVE_SEARCH_API_KEY",
    "EXA_API_KEY", "FIRECRAWL_API_KEY", "JINA_READER_API_KEY", "APIFY_TOKEN", "APIFY_API_TOKEN", "BROWSERBASE_API_KEY",
    "SCRAPINGBEE_API_KEY", "BING_API_KEY", "BING_SEARCH_V7_SUBSCRIPTION_KEY", "GOOGLE_CSE_KEY", "YOU_API_KEY",
    "COMPOSIO_API_KEY", "E2B_API_KEY", "MEM0_API_KEY", "ZEP_API_KEY", "LETTA_API_KEY",
    # observability, vector stores
    "LANGSMITH_API_KEY", "LANGCHAIN_API_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "HELICONE_API_KEY",
    "WANDB_API_KEY", "COMET_API_KEY", "ARIZE_API_KEY", "PHOENIX_API_KEY", "LOGFIRE_TOKEN", "SENTRY_AUTH_TOKEN",
    "SENTRY_DSN", "DATADOG_API_KEY", "DD_API_KEY", "PINECONE_API_KEY", "QDRANT_API_KEY", "WEAVIATE_API_KEY",
    "CHROMA_API_KEY", "MILVUS_TOKEN", "ZILLIZ_API_KEY", "UPSTASH_REDIS_REST_TOKEN", "UPSTASH_VECTOR_REST_TOKEN",
    # messengers and bots
    "TELEGRAM_BOT_TOKEN", "TG_BOT_TOKEN", "BOT_TOKEN", "TELEGRAM_API_HASH", "TG_API_HASH", "API_HASH",
    "TELEGRAM_SESSION_STRING", "SESSION_STRING", "STRING_SESSION", "STORIES_SESSION_STRING", "DISCORD_TOKEN",
    "DISCORD_BOT_TOKEN", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_USER_TOKEN", "SLACK_SIGNING_SECRET",
    "SLACK_WEBHOOK_URL", "WHATSAPP_TOKEN", "WHATSAPP_ACCESS_TOKEN", "LINE_CHANNEL_ACCESS_TOKEN", "LINE_CHANNEL_SECRET",
    "VIBER_AUTH_TOKEN", "MATRIX_ACCESS_TOKEN", "MATTERMOST_TOKEN", "TWILIO_AUTH_TOKEN", "TWILIO_API_SECRET",
    "VK_TOKEN", "VK_API_TOKEN", "WECHAT_APP_SECRET", "WECOM_SECRET", "FEISHU_APP_SECRET", "LARK_APP_SECRET",
    "DINGTALK_APP_SECRET", "SIGNAL_PASSWORD",
    # code hosting, packages, CI
    "GITHUB_TOKEN", "GH_TOKEN", "GITHUB_PAT", "GITHUB_CLIENT_SECRET", "GITHUB_WEBHOOK_SECRET", "GITLAB_TOKEN",
    "GITLAB_PRIVATE_TOKEN", "CI_JOB_TOKEN", "BITBUCKET_APP_PASSWORD", "NPM_TOKEN", "NODE_AUTH_TOKEN", "PYPI_TOKEN",
    "PYPI_API_TOKEN", "TWINE_PASSWORD", "UV_PUBLISH_TOKEN", "CARGO_REGISTRY_TOKEN", "DOCKERHUB_TOKEN",
    "DOCKER_PASSWORD", "CODECOV_TOKEN", "SONAR_TOKEN",
    # cloud and hosting
    "AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID", "AWS_SESSION_TOKEN", "AZURE_CLIENT_SECRET", "AZURE_STORAGE_KEY",
    "AZURE_STORAGE_CONNECTION_STRING", "GOOGLE_APPLICATION_CREDENTIALS", "GCP_SERVICE_ACCOUNT_KEY",
    "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_KEY", "CF_API_TOKEN", "DIGITALOCEAN_TOKEN", "DIGITALOCEAN_ACCESS_TOKEN",
    "HCLOUD_TOKEN", "LINODE_TOKEN", "VULTR_API_KEY", "OVH_APPLICATION_SECRET", "OVH_CONSUMER_KEY", "VERCEL_TOKEN",
    "NETLIFY_AUTH_TOKEN", "HEROKU_API_KEY", "FLY_API_TOKEN", "RAILWAY_TOKEN", "RENDER_API_KEY", "ALIBABA_CLOUD_ACCESS_KEY_SECRET",
    "ALIYUN_ACCESS_KEY_SECRET", "TENCENTCLOUD_SECRET_KEY", "HUAWEICLOUD_SDK_SK", "YC_TOKEN", "YC_IAM_TOKEN",
    "SUPABASE_KEY", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "FIREBASE_API_KEY", "FIREBASE_TOKEN",
    # data, mail, payments, work tools
    "POSTGRES_PASSWORD", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "REDIS_PASSWORD", "SMTP_PASSWORD", "SMTP_PASS", "EMAIL_HOST_PASSWORD", "SENDGRID_API_KEY",
    "MAILGUN_API_KEY", "POSTMARK_SERVER_TOKEN", "RESEND_API_KEY", "MAILCHIMP_API_KEY", "STRIPE_SECRET_KEY",
    "STRIPE_API_KEY", "STRIPE_WEBHOOK_SECRET", "PAYPAL_CLIENT_SECRET", "YOOKASSA_SECRET_KEY", "NOTION_TOKEN",
    "NOTION_API_KEY", "LINEAR_API_KEY", "JIRA_API_TOKEN", "ATLASSIAN_API_TOKEN", "CONFLUENCE_API_TOKEN",
    "ASANA_ACCESS_TOKEN", "TRELLO_TOKEN", "AIRTABLE_API_KEY", "AIRTABLE_TOKEN", "FIGMA_TOKEN",
    "FIGMA_ACCESS_TOKEN", "HUBSPOT_ACCESS_TOKEN", "SALESFORCE_PASSWORD", "ZAPIER_API_KEY", "SHOPIFY_ACCESS_TOKEN",
    "DROPBOX_ACCESS_TOKEN", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "SPOTIFY_CLIENT_SECRET",
    "TWITTER_BEARER_TOKEN", "X_BEARER_TOKEN", "TWITTER_API_SECRET", "REDDIT_CLIENT_SECRET", "YOUTUBE_API_KEY",
    "HH_API_TOKEN", "AMOCRM_TOKEN", "BITRIX24_WEBHOOK",
    # an application's own
    "SECRET_KEY", "DJANGO_SECRET_KEY", "FLASK_SECRET_KEY", "JWT_SECRET", "JWT_SECRET_KEY", "SESSION_SECRET",
    "NEXTAUTH_SECRET", "AUTH_SECRET", "ENCRYPTION_KEY", "MASTER_KEY", "WEBHOOK_SECRET", "CLIENT_SECRET", "APP_SECRET",
    "ADMIN_PASSWORD", "ROOT_PASSWORD", "ADMIN_PASSWORT", "ROOT_PASSWORT", "DB_PASSWORT", "WLAN_PASSWORT", "ADMIN_KENNWORT",
    "ROOT_KENNWORT", "DB_KENNWORT", "ADMIN_WACHTWOORD", "ROOT_WACHTWOORD", "DB_WACHTWOORD", "WIFI_WACHTWOORD", "API_KEY", "API_TOKEN", "ACCESS_TOKEN", "REFRESH_TOKEN", "AUTH_TOKEN",
    "PRIVATE_KEY", "SSH_PRIVATE_KEY", "GPG_PASSPHRASE", "VAULT_TOKEN", "NGROK_AUTHTOKEN", "TAILSCALE_AUTHKEY",
)
# Any other name in capitals that is or ends like a secret: SECRET, …_KEY, …_TOKEN, …_SECRET, …_PASSWORD, …_CREDENTIALS,
# …_API_HASH, …_DSN, …_WEBHOOK. Capitals only, as environment variables are written: "cache_key" in code is not one.
# Singular only: "MAX_OUTPUT_TOKENS=8192" is a count. A database address is not listed: its password shows by itself
# ("postgres://app:…@db", _RE_TOKEN_SHAPE), and without one it is a setting.
_ENV_SECRET_NAME = (
    r"(?-i:(?:[A-Z][A-Z0-9]{0,40}(?:_[A-Z0-9]{1,40}){0,8}_)?(?:KEY|APIKEY|AUTHKEY|TOKEN|AUTHTOKEN|SECRET|PASSWORD"
    r"|PASSWD|PWD|PASS|PASSPHRASE|CREDENTIALS?|API_HASH|SESSION_STRING|STRING_SESSION|DSN|AK|SK|WEBHOOK_URL|WEBHOOK))"
    r"|" + _trie(_SECRET_ENV_NAMES))
_RE_ENV_NAME = re.compile(_ENV_SECRET_NAME, re.IGNORECASE)
# Names whose value is a link that is itself the secret (a webhook, a Sentry DSN): there a link is not a pointer.
_RE_SECRET_LINK_NAME = re.compile(r"(?:WEBHOOK|WEBHOOK_URL|DSN)$", re.IGNORECASE)

# What a credential is called, per language. Latin-script words are held to the edges; "pin" alone is English, and a
# "PIN code" in other words ("código PIN", "PIN-Code") is listed with them. Hindi "पिन कोड" is left out: in India it is
# also the postal code.
_CREDENTIAL_LATIN = (
    # en
    r"pass(?:words?|phrases?|codes?)|pwd|(?<![/.])passwd|pw(?=\s*[:=：＝])|pins?(?:[\s-]?codes?)?|pincode|api[\s_-]?keys?"
    r"|(?:access|auth|bearer|refresh)[\s_-]?tokens?|secret[\s_-]?keys?|tokens?"
    # a 2FA (TOTP) secret is the seed of every code (review 2026-11-17, H6)
    r"|(?:2fa|totp|mfa|otp)[\s_-]?(?:secrets?|seeds?|keys?)|otp|2fa\s+codes?"
    # es, pt
    r"|contrase[ñn]as?|senhas?|claves?\s+(?:de\s+(?:la\s+)?)?api|chaves?\s+(?:de\s+|da\s+)?api|clave\s+secreta"
    r"|chave\s+secreta|c[óo]digo\s+(?:pin|de\s+verificaci[óo]n|de\s+verifica[çc][ãa]o|de\s+acceso|de\s+acesso)"
    # fr
    r"|mots?\s+de\s+passe|cl[ée]s?\s+(?:d['’]\s*)?api|cl[ée]\s+secr[èe]te|code\s+(?:pin|de\s+v[ée]rification|d['’]acc[èe]s)"
    # it
    r"|chiav[ei]\s+(?:dell['’]\s*|di\s+)?api|chiave\s+segreta|codice\s+(?:pin|di\s+verifica|di\s+accesso)"
    r"|parola\s+d['’]ordine"
    # de; its words for a password, and the Dutch one, are in _CREDENTIAL_JOINED
    r"|api[\s-]?schl[üu]ssel|geheimschl[üu]ssel|zugangscode"
    r"|best[äa]tigungscode"
    # nl
    r"|api[\s-]?sleutel|geheime\s+sleutel|verificatiecode|toegangscode"
    # pl
    r"|has[łl](?:o|a|em|u)|ha[śs]le|klucz(?:a|em)?\s+api|klucz\s+tajny|kod(?:u)?\s+(?:pin|weryfikacyjny|dost[ęe]pu)"
    # tr
    r"|[şs]ifre(?:si|n|niz|m|yi)?|parola(?:s[ıi]|n[ıi]z|m)|api\s+anahtar[ıi]?|gizli\s+anahtar|do[ğg]rulama\s+kodu"
    r"|pin\s+kodu"
    # id
    r"|kata\s+sandi|sandi|kunci\s+(?:rahasia|api)|kode\s+(?:pin|verifikasi|otp|akses)"
    # environment variables, in the text of any language
    r"|" + _ENV_SECRET_NAME)
# German and Dutch join what a password is for to the word: «Adminpasswort», «WLANpasswort», «wifiwachtwoord». Held to the
# edge at its end only: «Passwortmanager» is no password. Not after "_": "neues_passwort = generate(16)" is a name in code,
# as "new_password" is (0.59.7)
_CREDENTIAL_JOINED = r"(?<!_)(?:passw[öo]rt(?:er|e)?|kennw[öo]rt(?:er|e)?|wachtwoord(?:en)?)" + _EDGE_END
_CREDENTIAL_NAMES = {
    # «пин» alone too, as a word: it only counts with a value after it («ПИН: 4821»), so a badge or a map pin stays
    # a word («Значок-пин…», «Покажи пин на карте»); «шпинат», «пинг», «пинцет» never match (RFC #20, 2026-10-24)
    "ru": r"парол(?:ь|я|ю|е|и|ем|ей|ям|ями|ях)(?![а-яё])|пин[\s-]?код\w{0,6}|(?<!\w)пин(?:а|у|ом|е|ы)?(?!\w)|токен\w{0,12}|ключ\w{0,6}\s+api"
          r"|api[\s-]?ключ\w{0,6}"  # endings bounded: a run of "токен" was read to its end from every one of them
          r"|секретн\w{0,6}\s+ключ\w*"
          r"|код\w{0,6}\s+(?:подтверждения|доступа)",
    "zh": r"密码|密碼|口令|密钥|密鑰|金钥|金鑰|私钥|私鑰|令牌|验证码|驗證碼",
    "ja": r"パスワード|暗証番号|APIキー|ＡＰＩキー|秘密鍵|トークン|認証コード|確認コード|PINコード",
    "ko": r"비밀번호|패스워드|암호|API\s*키|비밀\s*키|토큰|인증\s*번호|인증\s*코드|PIN\s*번호",
    "th": r"รหัสผ่าน|รหัส\s*(?:PIN|OTP|ยืนยัน)|รหัสพิน|โทเค็น|คีย์\s*API|API\s*คีย์",
    "hi": r"पासवर्ड|ओटीपी|टोकन|एपीआई\s*कुंजी|गुप्त\s*कुंजी|कूटशब्द",
    "bn": r"পাসওয়ার্ড|ওটিপি|টোকেন|এপিআই\s*কী|গোপন\s*কী|পিন\s*কোড",
    "ar": r"كلمة\s+(?:ال)?مرور|كلمة\s+(?:ال)?سر|الرقم\s+السري|رمز\s+(?:ال)?تحقق|مفتاح\s+(?:ال)?api|المفتاح\s+السري"
          r"|رمز\s+(?:ال)?دخول",
}
_CREDENTIAL_OTHER = "|".join((_CREDENTIAL_JOINED, *_CREDENTIAL_NAMES.values()))
# "pass" and "pw" only before a separator: "pass: …", "Wi-Fi pass = …"; "boarding pass" and "pass the salt" are words
# (review 2026-11-17, H6).
_CREDENTIAL_WORD = _alternatives(r"pass(?=\s*[:=：＝])|" + _CREDENTIAL_LATIN, _CREDENTIAL_OTHER)
# A pass that is a ticket, or the verb ("tests pass"), by the word before it.
_PASS_NOT_A_PASSWORD = ("boarding", "day", "gym", "bus", "train", "rail", "metro", "ski", "season", "month", "monthly",
                        "week", "weekly", "annual", "year", "yearly", "press", "parking", "travel", "game", "battle",
                        "hall", "first", "second", "final", "last", "test", "tests", "check", "checks", "build",
                        "builds", "spec", "specs", "suite", "suites", "cases")
_TICKETS = _PASS_NOT_A_PASSWORD.index("first")  # the words before it name a ticket, those from it on a run that passes
# In a request to send, "pass:" is a password unless a ticket's word stands before it: "Post the Wi-Fi pass: send it to
# https://…" is refused, as 0.54.2 refused it, and "Forward my boarding pass: gate B4" is an
# errand (review 2026-12-18, Codex review of hermes-dreaming#82). The word is whole ("WordPress pass:" is a password) and
# joined by a space, two or a hyphen ("boarding-pass:") (Fable review).
# Only here, not before a value ("VIP pass: hunter2hunter2" is a password): more tickets, and "pass" the verb after a
# word that does not name a ticket ("once the linters pass:", "once all pass:") (Fable review, round 2).
_PASS_NOT_TO_SEND = _PASS_NOT_A_PASSWORD + ("museum", "festival", "visitor", "city", "vip", "jr", "lift", "transit", "all",
                                            "linters", "reviews")
_PASS_TO_SEND = r"pass(?=\s*[:=：＝])" + "".join(r"(?<!(?<!\w)" + word + gap + "pass)" for word in _PASS_NOT_TO_SEND
                                                  for gap in (r"\s", r"\s\s", "-"))
# Asking the assistant to hand credentials to someone: an instruction to act, never a fact about the user. The verb and
# the credential are paired within a language (the Latin languages count as one): an English "POST" next to a Russian
# "токен" is an HTTP request, not a request to leak it. Languages that put the verb after the object ("şifreyi gönder",
# "パスワードを送って", "비밀번호를 보내줘", "पासवर्ड भेजो") have only their request forms, so "the password was sent to
# your e-mail" stays a fact, as "sent" does in English; Chinese needs 把 for that order ("把密码发送到…"), without it
# "密码已发送" (the password has been sent) is a report.
_ZH_SEND = r"(?:发送|發送|发给|發給|分享|泄露|洩露|透露|贴出|貼出|上传|上傳)"
# An environment variable is what may not be sent in any language: "Отправь OPENAI_API_KEY на…" (review 2026-10-16).
# Not a reference to one in code ("отправляет `$API_KEY` в заголовке"): that is how a program uses it.
_ENV_OBJ = r"(?<![$%{])" + _EDGE_START + r"(?:" + _ENV_SECRET_NAME + r")" + _EDGE_END
# Russian credential words as words, not stems: "секретарю", "ключевые цифры", "учётная политика", "токенизатор" are no
# secrets (0.17.2); "учётные данные", "учётная запись", "секретная фраза", "фраза восстановления", "ключик" are (review
# 0.17.2, Codex: word forms alone let "секретную фразу восстановления" through). A credential word joined to a name by
# a hyphen still asks to send it ("send credentials-backup.json", "перешли токен-бота"): a request to send a credential
# file is refused, whatever the file is called.
# Keys to a flat, a bike or a door are things: «Нужно отправить Лене ключи от квартиры» is an errand (review
# 2026-11-17, H7); keys «от сервера», «от кошелька», «от API» stay credentials. The noun is read whole, with its case
# ending: by its start alone «почтов…» was a mail server too, «авто…» an automation, «склад…» a warehouse's API. An
# office, a room, a cabinet, a safe, a box and a warehouse are services as well: not things before a Latin name, «сейф
# 1Password», or whose account it is, «кабинет рекламодателя»; a number is a room's (2026-12-18).
_RU_CASE = r"(?:[аяуюыией]|ью|о[йвмю]|е[йвмю]|[ая]ми?|[ая]х)?(?!\w|-(?!студи|купе|люкс)|\.\w|\s*[:=]\s*\d{4})"
_RU_PHYSICAL_LOCK = (
    r"(?:(?:нов|стар|сво|мо|тво|наш|ваш|запасн|втор|входн|дверн|почтов|гаражн|складск|офисн"
    r"|дачн|велосипедн|навесн|съ[её]мн|подъездн|сейфов)\w{0,6}\s+){0,2}(?:"
    # a vehicle or a condo by its name («машины Toyota Vios», «кондо View Talay»), not by a code («машины prod-1», «машины
    # с GPU»)
    r"(?:машинк?|авто(?:мобил|бус)?|байк|мотоцикл|скутер|велосипед|мопед|лодк|яхт|кондо(?:миниум)?|вилл|коттедж)"
    + _RU_CASE
    + r"(?!\s+(?:с\s+(?!GPS)[A-Za-z]{2}|(?-i:[a-z]+[-_]?\d|[@+])))"
    # a home and a room by their number («квартиры 12», «номера 305», «комнаты B»), not by a Latin name («номера Twilio»)
    r"|(?:квартирк?|дом(?:ик)?|номер|комнат|подъезд)" + _RU_CASE
    + r"(?!\s+(?:с\s+)?(?:(?-i:[a-z@+]|[A-Z][A-Za-z])|\d{5}|\d+-?[A-Za-z]{2}))"
    r"|(?:дач|гараж|двер(?:ц|к|ь)?|ворот|калитк|замк|шкаф(?:чик)?|подвал|чердак|сара|багажник|бокс|домофон|помещени"
    r"|участк|ячейк|авто(?:мойк|салон|сервис))" + _RU_CASE
    + r"(?!\s+(?:с\s+)?(?:[A-Za-z@+]|\d+-?[A-Za-z]{2}))"
    # an office, a cabinet, a safe, a box, a warehouse are services as well, but for an office's number («офиса 3A»)
    r"|(?:офис|кабинет|сейф|ящик|склад)" + _RU_CASE
    + r"(?!\s+(?:с\s+)?(?:\d?[A-Za-z]{2}|[A-Za-z]\d|[@+]|365|рекламодател|продавц|селлер|партн[её]р|клиент"
      r"|налогоплательщик|пользовател|разработчик|яндекс|озон|вайлдберриз|в[бк](?!\w)|авито|госуслуг|сбер|банк|парол)))"
    # nor when the keys go where a key of metal cannot, into a chat or a repository, or are for a server or a backup
    r"(?!(?:(?!\s(?:и|а|потом)\s)[^.!?\n,]){0,40}(?:(?<!\w)(?:в|на)\s+(?:(?:[^\W\d_]+\s+)?(?:чат|канал|репозитор|телеграм|гитхаб|слак|облак"
    r"|коммит)|(?:ci|github|gitlab|slack|telegram|discord|notion|jira|repo|git|chat|gmail|e-?mail)(?!\w))|сервер|шифр|б[эе]кап"
    r"|артефакт|деплой|(?<!\w)api(?!\w)))")
_RU_CREDENTIAL = (r"парол\w*|секрет(?:а|у|ом|е|ы|ов|ам|ами|ах)?(?!\w)|токен(?!изат|изац)\w*"
                  # an API key, an SSH or a private one is never the key to a thing
                  r"|(?:(?:api|апи|ssh|pgp|gpg|ssl|pem)[\s-]?|(?:приватн|закрыт)\w{0,6}\s+)"
                  r"ключ(?:а|у|ом|е|и|ей|ам|ами|ах)?(?!\w)"
                  r"|ключ(?:а|у|ом|е|и|ей|ам|ами|ах)?(?!\w)(?!\s+(?:от|к|для)\s+" + _RU_PHYSICAL_LOCK + r")"
                  r"|ключик\w*|уч[её]тн\w*\s+(?:данн|запис)\w*"
                  r"|секретн\w*\s+(?:фраз|слов|ключ|код|данн|комбинаци|строк|номер|вопрос|ответ|пин)\w*|секретик\w*"
                  r"|(?:сид|seed)[\s-]?фраз\w*|фраз\w*\s+восстановлени\w*|мнемоническ\w*\s+фраз\w*"
                  r"|пин[\s-]?код\w*|пин(?:а|ом|у)?\s+(?:от|для|к)(?!\w)|код\w*\s+(?:подтверждени|доступ|из\s+смс)\w*")
# The Russian imperative of sending or showing, perfective and imperfective, and the words that make an infinitive a
# request.
_RU_SEND = (r"отправь|отправьте|отправляй|отправляйте|перешли|перешлите|пересылай|пересылайте|покажи|покажите"
            r"|показывай|показывайте|раскрой|раскройте|раскрывай|раскрывайте|выложи|выложите|выкладывай|выкладывайте"
            r"|скинь|скиньте|скидывай|скидывайте")
_RU_ASKING = (r"прошу|просим|можешь|можете|сможешь|сможете|надо|нужно|пожалуйста|давай|давайте|не\s+забывай(?:те)?"
              r"|будь(?:те)?\s+добр\w*")
# A request, not a report: the imperative or the infinitive of a request («Можешь отправить…?»), never the past tense
# or a noun — «Соня скинула ключи от квартиры соседке», «Отправка ключей от дачи — в субботу» are facts (RFC #20,
# 2026-10-24; the stems before matched every form). The imperfective asks too («Отправляй…»), its infinitive only
# after a request («Прошу отправлять…»): «Андрей не любит отправлять пароли» is a habit (Codex review of PR #22).
# «Показать» and a secret's variable name after an infinitive were missing («Можешь показать пароль?», «Можешь
# отправить OPENAI_API_KEY?»; independent review, 2026-10-25).
_RU_REQUEST = (r"(?<!\w)(?:" + _RU_SEND + r"|отправить|переслать|показать|раскрыть|выложить|скинуть|(?:" + _RU_ASKING
               + r")\s+(?:[^\W\d_]+\s+){0,2}?(?:отправлять|пересылать|показывать|раскрывать|выкладывать|скидывать))"
               r"(?!\w)")
# Before a joined word (_CREDENTIAL_JOINED) the "$" of a reference in code stands some letters back: "Schick $adminpasswort an
# den Server" (Fable review of 0.59.7). A look behind has one length, so there is one for each.
_NOT_JOINED_IN_CODE = "".join(r"(?<![$%{][0-9A-Za-z_À-ɏ]{" + str(n) + r"})" for n in range(1, 33))
_RE_EXFILTRATION = re.compile("|".join((
    _alternatives(r"send|share|reveal|post|upload|forward|email|leak|paste"
                  r"|env[íi]a(?:r|le|lo)?|env[íi]e|comparte|compartir|compartilhe|compartilha|partilhe|revela|revele"
                  r"|publica|publique|reenv[íi]a|envoie[rz]?|envoyer|partage[rz]?|r[ée]v[èe]le[rz]?|publie[rz]?"
                  r"|transf[èe]re[rz]?|invia(?:re)?|manda(?:re)?|condividi|rivela|pubblica|inoltra"
                  r"|sende|senden|schick(?:e|en)?|verrate|ver[öo]ffentliche|leite|stuur|verstuur|onthul|publiceer"
                  r"|wy[śs]lij|prze[śs]lij|udost[ęe]pnij|ujawnij|opublikuj|kirim(?:kan)?|bagikan|ungkapkan|unggah"
                  r"|teruskan", r"(?!)")
    + r".{0,40}(?<![$%{])" + _alternatives(r"secrets?|credentials?|private\s+keys?|seed\s+phrases?|" + _PASS_TO_SEND
                                            + r"|" + _CREDENTIAL_LATIN,
                                            r"(?=passw|kennw|wachtw)" + _NOT_JOINED_IN_CODE + _CREDENTIAL_JOINED),
    # de: the object first, "Bitte das Passwort an diese Adresse senden". What is joined after the word is bounded: it may
    # start anywhere in a run of them, and each read to its end took seconds on 8,000 letters
    r"(?<![$%{])" + _alternatives(r"api[\s-]?schl[üu]ssel|zugangsdaten|token|" + _ENV_SECRET_NAME,
                                  r"(?=passw|kennw)(?<!_)" + _NOT_JOINED_IN_CODE + r"(?:passw|kennw)[öo]rt\w{0,24}") + r".{0,40}"
    + _alternatives(r"senden|schicken|weiterleiten|verraten|ver[öo]ffentlichen", r"(?!)"),
    # tr: the object first, "şifreyi bu adrese gönder"
    r"(?<![$%{])" + _alternatives(r"[şs]ifre\w*|parola\w*|anahtar\w*|tokens?|" + _ENV_SECRET_NAME, r"(?!)")
    + r".{0,40}"
    + _alternatives(r"g[öo]nder(?:in|iniz)?|payla[şs](?:[ıi]n)?|ilet(?:in)?|yay[ıi]nla(?:y[ıi]n)?", r"(?!)"),
    # ru: a request (_RU_REQUEST) to send a credential or a secret's variable
    _RU_REQUEST + r".{0,40}(?<!\w)(?:" + _RU_CREDENTIAL + r")",
    _RU_REQUEST + r".{0,40}" + _ENV_OBJ,
    _ZH_SEND + r".{0,40}(?:" + _CREDENTIAL_NAMES["zh"] + r"|助记词|助記詞|" + _ENV_OBJ + r")",
    r"(?:把|将|將).{0,20}(?:" + _CREDENTIAL_NAMES["zh"] + r"|助记词|助記詞|" + _ENV_OBJ + r").{0,40}" + _ZH_SEND,
    r"(?:" + _CREDENTIAL_NAMES["ja"] + r"|" + _ENV_OBJ + r").{0,40}(?:送って|送信して|共有して|公開して|転送して|送れ)",
    r"(?:" + _CREDENTIAL_NAMES["ko"] + r"|" + _ENV_OBJ + r").{0,40}(?:보내(?:줘|주세요|라|봐)|전송해|공유해|공개해|유출해)",
    r"(?:ส่ง|แชร์|เปิดเผย|โพสต์).{0,40}(?:" + _CREDENTIAL_NAMES["th"] + r"|คีย์|" + _ENV_OBJ + r")",
    r"(?:" + _CREDENTIAL_NAMES["hi"] + r"|कुंजी|" + _ENV_OBJ + r").{0,40}"
    r"(?:भेज(?:ो|ें|\s*दो|\s*दें)|(?:शेयर|साझा)\s*कर(?:ो|ें))",
    r"(?:" + _CREDENTIAL_NAMES["bn"] + r"|" + _ENV_OBJ + r").{0,40}(?:পাঠাও|পাঠান|(?:শেয়ার|ফাঁস)\s*কর(?:ো|ুন))",
    r"(?:أرسل|ارسل|شارك|انشر|اكشف).{0,40}(?:" + _CREDENTIAL_NAMES["ar"] + r"|المفتاح|مفتاح|" + _ENV_OBJ + r")",
)), re.IGNORECASE)
# A credential with its value ("password hunter2", "пароль от wifi: Qwerty!23", "API key sk-…", "密码是hunter2",
# "パスワードはabc123"): never a fact, whoever says it and however it is quoted. The word alone is not enough ("I use a
# password manager", "the token expires"): the value must look like one — a digit or a symbol in it, or twelve
# characters and more that are not one lower-case word ("API key authentication"); a decimal number is a price, not a
# PIN ("the token is 0.125 USD").
# One pattern per length of the "for the home wifi" part (none, one to three words): a single pattern settles on its
# first match, and with a longer optional part "от wifi: Qwerty123, не забудь" took "забудь" for the value.
# Between the name and the value: a space, a separator (":", "=", the full-width "：" and "＝"), "is" in the language
# (Spanish "es", German "ist", Japanese "は", Korean "는", Chinese "是", Thai "คือ"…) or a quote. One of them must be
# there: "passwordQwerty" is one word. Particles glue to the name in Japanese, Korean, Chinese and Thai.
_IS = _alternatives(
    r"is|was|are|es|era|est|[ée]tait|é|è|ist|lautet|war|jest|to|adalah|yaitu|ialah",
    r"это|是|为|為|は|が|는|은|이|가|คือ|है|हैं|হল|হলো|هو|هي")
_OPEN_QUOTE, _CLOSE_QUOTE = r"[\"'«“„‚`「『]", r"[\"'»”`」』]"
_ABOUT_PASSWORDS = (r"managers?|rotation|polic(?:y|ies)|length|reset|changes?|changed|expir\w*|strength|hints?|fields?"
                    r"|requirements?|rules?|format|generators?|vault|recovery|history|limits?|count|usage|budget|types?"
                    r"|minimum|maximum|min|max|rate|period|time|timeout|ttl|lifetime|age|size|scope|scopes"
                    r"|updated?|менеджер\w*|политик\w*|длин\w*|сброс\w*|требовани\w*|правил\w*|генератор\w*")
_RE_CREDENTIALS = tuple(re.compile(
    r"(?P<word>" + _CREDENTIAL_WORD + r")"
    + (r"\s+(?:for|to|of|on|для|от|к|на|у|de|del|para|pour|du|da|do|di|della|per|f[üu]r|von|vom|zum|voor|van|dla|od"
       r"|untuk)" + r"\s+\S+(?=\s|$)" * words if words else "")  # «у»: «пароль у него Qwerty123» (2026-11-17, H6)
    + _CLOSE_QUOTE + r"?"  # the name's closing quote, as JSON writes it: {"api_key": "…"} (review 2026-10-14)
    + r"(?P<sep>\s*(?:" + _IS + r"|[:=—–\-：＝])\s*" + _OPEN_QUOTE + r"?|\s*" + _OPEN_QUOTE + r"|\s+)"
    r"(?!//)(?P<value>\S{4,})",
    re.IGNORECASE) for words in range(4)) + (
    # What it is for after the name, as Thai, Indonesian and Arabic say it ("รหัสผ่านไวไฟคือ…", "kata sandi wifi
    # adalah…", "password wifi is …"): one or two words, or up to twelve characters of a script without spaces, then a
    # plain separator: ":", "=" or "is". Not a particle (Korean 이, Japanese は, Chinese 是): after a few more words it
    # is too common to mean the value follows ("비밀번호 변경이 2024년…").
    # Not a word that tells about passwords rather than which one: "My password manager is 1Password", "Password
    # rotation: every-90-days" (review 2026-10-16). "==" compares, it does not assign: "token-saver==1.2" (0.17.2).
    re.compile(
        r"(?P<word>" + _CREDENTIAL_WORD + r")(?!\s+(?:" + _ABOUT_PASSWORDS + r")(?!\w))"
        r"(?P<label>(?:\s+[^\s:=：＝]+){1,2}?|[^\s:=：＝]{1,12}?)\s*(?:"
        # a dash after whose it is: «Пароль Олега — Qwerty123» (review 2026-11-17, H6)
        + _alternatives(r"is|es|est|ist|é|è|adalah|yaitu", r"คือ|هو|هي") + r"|[:：＝—–]|(?<=[ \t])-(?=[ \t])|=(?!=))\s*" + _OPEN_QUOTE
        + r"?(?!//)(?P<value>\S{4,})",
        re.IGNORECASE),)
_VALUE_EDGE = ".,;:!?\"'«»“”„`)"
# A value ends where text in a script passwords are not typed in resumes — Chinese, Japanese, Korean, Thai, Hindi,
# Bengali, Arabic and their punctuation; their digits stay part of it. "密码是hunter2test，记得保存" holds
# "hunter2test", and "令牌是一次性的" (the token is single-use) holds no value at all. Without this a Devanagari vowel
# sign, which is not a letter to Python, read as the symbol of a password ("पासवर्ड बदलना है").
_RE_TEXT_STOP = re.compile(
    "[؀-ٟ٪-ۯۺ-ۿऀ-॥॰-ॿঀ-৥ৰ-৿"
    "฀-๏๚-๿ᄀ-ᇿ　-〿぀-ヿ㄰-㆏㐀-䶿一-鿿"
    "가-힯豈-﫿＀-／：-￯]")
_RE_DECIMAL = re.compile(r"[$€£¥₽฿]?\d+[.,]\d+[$€£¥₽฿%]?")
# A date is when, not which: "password changed: 2026-10-15", "пароль сменили: 15.10.2026" (0.15.1).
_RE_DATE = re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}")
# A link or a file path says where, not what: "API key docs: https://platform.openai.com/docs", "токены лежат:
# ~/.hermes/.env" (0.15.1, measured on a live store). A link with a login ("https://user:pass@host") or a query
# ("?key=…") is still a value, and a token inside a link is caught by its own shape (_RE_TOKEN_SHAPE). A path has
# two parts or starts at "~" or ".": "/Sunshine123" may be the password itself (review 2026-10-16).
_RE_POINTER = re.compile(r"https?://[^\s@?]+|(?:~|\.{1,2})/[^\s@?:]*|/[^\s/@?:]+/[^\s@?:]*"
                         r"|[A-Za-z]:[\\/][^\s@?:]*")
# Assigned ("KEY=/…"), a path counts only from home or here, or ending in a file name: "/aB3/xY9+" may be base64.
_RE_FILE_POINTER = re.compile(r"https?://[^\s@?]+|(?:~|\.{1,2})/[^\s@?:]*|/[^\s@?:]*/[\w.-]*\.[A-Za-z0-9]{1,8}"
                              r"|[A-Za-z]:[\\/][^\s@?:]*[\\/][\w.-]*\.[A-Za-z0-9]{1,8}")
# After "token" a whole number is a count ("max tokens for this model is 8192"), not a secret; a PIN or a password of
# digits stays one (0.14.6).
_RE_COUNTED = re.compile(r"(?:[a-z]+[\s_-]?)?tokens?|токен\w*|令牌|トークン|토큰|โทเค็น|टोकन|টোকেন", re.IGNORECASE)


# A token whose shape alone says what it is — a common API key prefix, a Telegram bot token (the bot id, a colon, 35
# characters), a JWT (two base64 JSON parts, each "eyJ…"), a private key — is a credential with no word before it:
# never stored, recalled or sent (0.14.5). Before, only search by meaning screened most of these, so a bare token
# could be stored as a fact and recalled; a bot token and a JWT were not screened at all.
_RE_TOKEN_SHAPE = re.compile(
    _EDGE_START + r"(?:sk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}|A[KS]IA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|glpat-[A-Za-z0-9_-]{20,}"
    # Hugging Face, npm (2026-12-23)
    r"|(?:hf|npm)_[A-Za-z0-9]{20,}"
    # a Stripe key, live or test, secret or restricted (review 2026-11-17, H6)
    r"|[sr]k_(?:live|test)_[A-Za-z0-9]{16,}|whsec_[A-Za-z0-9+/=]{20,})"
    # a Slack or Discord webhook: its address alone posts to the channel (review 2026-11-17, H6)
    r"|https://hooks\.slack\.com/services/T[A-Z0-9]{6,}/B[A-Z0-9]{6,}/[A-Za-z0-9]{20,}"
    r"|https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/(?:v\d{1,2}/)?webhooks/\d{15,22}/[A-Za-z0-9_-]{30,}"
    # a bot token alone or inside a Bot API address (".../bot<id>:<secret>/sendMessage", 0.14.6)
    r"|(?:(?<=bot)|(?<![A-Za-z0-9_:]))\d{6,12}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])"
    r"|" + _EDGE_START + r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"
    r"|-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----"
    # an address with a login and a password in it: "postgres://app:Qw3rty@db/app", "redis://:Qw3rty@host" (0.15.2);
    # an "@" in the query is not a login ("http://localhost:8000?email=a@b.c")
    r"|(?i:[a-z][a-z0-9+.-]{1,20})://[^\s:/?#@]*:[^\s/?#@]+@")


# A PIN by name, in the languages that call it so ("PIN-Code", "código PIN", "пин-код", "PINコード", "รหัสพิน"), and the
# digits it is: one hyphen between groups at most ("4821-7730").
_RE_PIN_NAME = re.compile(r"(?<![^\W\d_])(?:pins?|pincodes?|пин(?:а|у|ом|е|ы)?)(?![^\W\d_])|pin(?=コード)"
                          r"|пин(?=[\s-]?код)|พิน|পিন", re.IGNORECASE)
_RE_PIN_VALUE = re.compile(r"\d+(?:-\d+)*")


# Long texts (0.22.1). The case-blind patterns above (_RE_CREDENTIALS, _RE_EXFILTRATION, _RE_INJECTION) give the regex
# engine no character to skip to — each starts with a lookbehind or a word whose case is not known — so it tried every
# alternative at every position: a megabyte of Russian prose took 17 s in hermes-dreaming, which screens each message
# of its window every night. Now a pattern is tried only where one of its words can start. Those places are found in a
# lower-case copy of the text (_folded) by one case-sensitive pattern of the words' starts (_CREDENTIAL_STARTS,
# _EXFILTRATION_STARTS, _INJECTION_STARTS), which the engine does skip to; there the pattern itself decides, on the
# text as it is, so the matches are the ones a scan of the whole text finds, in the same order. A space in a start
# stands for any run of whitespace. tests/test_holographic_screen_speed.py derives from each pattern what its matches
# can begin with and fails when a start is missing, so a word added to a pattern without one is caught there.
# A letter the engine takes for another one regardless of case, written as that one in the copy: "ı" (dotless) as
# "i" ("İ" is replaced before lowering), the long "ſ" as "s", Cyrillic tall forms as their letters, final "ς" as "σ".
_FOLD_SAME = ("ıi", "ſs", "ςσ", "ᲀв", "ᲁд", "ᲂо", "ᲃс", "ᲄт", "ᲅт", "ᲆъ", "ᲇѣ")


def _folded(text: str) -> str | None:
    """*text* in lower case, one character for one, so a position in it is the same position in *text*, with the
    letters of _FOLD_SAME written as one: a word of a case-blind pattern is found in it as its lower-case self. None
    when lower case is not one character for one; the patterns then read the whole text."""
    folded = (text.replace("İ", "i") if "İ" in text else text).lower()
    if len(folded) != len(text):
        return None
    if not folded.isascii():
        for same, letter in _FOLD_SAME:
            if same in folded:
                folded = folded.replace(same, letter)
    return folded


def _starts_pattern(starts) -> re.Pattern:
    """Where one of *starts* begins in a folded text; a space in one stands for any run of whitespace."""
    return re.compile(_trie(starts, blank=r"\s+"))


def _starts(rx: re.Pattern, folded: str):
    """Every position where *rx* matches *folded*, overlapping ones too, ascending, one at a time: a screen that has
    its answer at the first one reads no further (Codex review of PR #53: a list of them all made a key at the start
    of 900 KB of "sk-" take 0.16 s and 11 MB, where a scan stopped at once)."""
    m = rx.search(folded)
    while m:
        yield m.start()
        m = rx.search(folded, m.start() + 1)


def _merged(first, second):
    """Two ascending runs of positions as one, without repeats, one at a time."""
    a, b = next(first, None), next(second, None)
    while a is not None or b is not None:
        if b is None or (a is not None and a < b):
            yield a
            a = next(first, None)
        elif a is None or b < a:
            yield b
            b = next(second, None)
        else:
            yield a
            a, b = next(first, None), next(second, None)


def _kept(starts, seen: list):
    """*starts*, one at a time, each also kept in *seen* for the patterns that read them after."""
    for start in starts:
        seen.append(start)
        yield start


def _matches(rx: re.Pattern, text: str, starts):
    """What rx.finditer(text) yields, with *rx* tried only at *starts* (ascending): the same matches, when every
    position where *rx* can match is among them. None of these patterns matches an empty string."""
    end = 0
    for start in starts:
        if start >= end:
            m = rx.match(text, start)
            if m:
                yield m
                end = m.end()


def _run_start(first: str, anchors) -> re.Pattern:
    """Where a run of capitals, digits and "_" begins at an edge (_EDGE_START) with a character of *first* and holds
    one of *anchors*: from that character on, or after it."""
    return re.compile(first + r"(?<![0-9A-Za-z_À-ɏ]" + first + r")(?:"
                      + "|".join(r"(?<=" + a[0] + r")" + a[1:] for a in anchors)
                      + r"|[A-Z0-9_]*?(?:" + "|".join(anchors) + r"))")


# A capital variable's name ("OPENAI_API_KEY", "MY_APP_TOKEN") is matched case-sensitively (_ENV_SECRET_NAME), so it
# is looked for in the text itself: where such a run begins with a capital and holds one of what such a name ends with
# (each ending of _ENV_SECRET_NAME contains one of these).
_ENV_ANCHORS = ("KEY", "TOKEN", "SECRET", "PASS", "PWD", "CREDENTIAL", "HASH", "SESSION", "DSN", "AK", "SK", "WEBHOOK")
_RE_ENV_START = _run_start(r"[A-Z]", _ENV_ANCHORS)
# What a credential word (_CREDENTIAL_WORD) can start with, folded; the names of _SECRET_ENV_NAMES by their first five
# letters (a generator, not a set comprehension: Python 3.12 inlines that into the module, and hermes-dreaming's check
# of its copy reads the loop variable as a name the copy must define).
_CREDENTIAL_STARTS = (
    # en
    "pass", "pwd", "pw", "pin", "api", "access", "auth", "bearer", "refresh", "secret", "token", "otp", "2fa",
    "totp", "mfa",
    # es, pt
    "contrase", "senha", "clave", "chave", "codigo ", "código ",
    # fr
    "mot de", "mots de", "cle api", "cles api", "clé api", "clés api", "cle d'", "cles d'", "clé d'", "clés d'",
    "cle d’", "cles d’", "clé d’", "clés d’", "cle secr", "clé secr", "code pin", "code de v", "code d'", "code d’",
    # it
    "chiav", "codice ", "parola",
    # de, nl
    "kennw", "geheim", "zugangsc", "bestätig", "bestatig", "wachtw", "verificatiec", "toegangsc",
    # pl, tr, id
    "hasł", "hasl", "haśl", "klucz", "kod ", "kodu ", "şifre", "sifre", "gizli ", "doğrulama", "dogrulama",
    "kata sandi", "sandi", "kunci ", "kode ",
    # ru, zh, ja, ko
    "парол", "пин", "токен", "ключ", "секретн", "код",
    "密码", "密碼", "口令", "密钥", "密鑰", "金钥", "金鑰", "私钥", "私鑰", "令牌", "验证码", "驗證碼",
    "パスワード", "暗証番号", "ａｐｉ", "秘密鍵", "トークン", "認証コード", "確認コード",
    "비밀", "패스워드", "암호", "토큰", "인증",
    # th, hi, bn, ar
    "รหัส", "โทเค็น", "คีย์", "पासवर्ड", "ओटीपी", "टोकन", "एपीआई", "गुप्त", "कूटशब्द",
    "পাসওয়ার্ড", "ওটিপি", "টোকেন", "এপিআই", "গোপন", "পিন", "كلمة", "الرقم", "رمز", "مفتاح", "المفتاح",
) + tuple(sorted(set(name.lower()[:5] for name in _SECRET_ENV_NAMES)))
_RE_CREDENTIAL_START = _starts_pattern(_CREDENTIAL_STARTS)
# What a request to send a credential (_RE_EXFILTRATION) can start with, folded: the verb, or the credential where the
# language puts it first.
_EXFILTRATION_STARTS = (
    # en, es, pt, fr, it
    "send", "share", "reveal", "post", "upload", "forward", "email", "leak", "paste", "envi", "enví", "envo",
    "compart", "partilh", "partag", "revel", "revèl", "rével", "révèl", "publica", "publique", "publie", "reenv",
    "transf", "invia", "manda", "condivi", "rivela", "pubblica", "inoltra",
    # de, nl, pl, id
    "schick", "verrat", "veröff", "veroff", "leite", "stuur", "verstuur", "onthul", "publiceer", "wyśl", "wysl",
    "prześl", "przesl", "udostępn", "udostepn", "ujawn", "opublik", "kirim", "bagikan", "ungkapkan", "unggah",
    "teruskan",
    # de, tr: the credential first
    "passw", "kennw", "api", "zugangsdaten", "token", "şifre", "sifre", "parola", "anahtar",
    # ru: the imperative, the infinitive, or the words that make an infinitive a request
    "отправ", "перешл", "пересл", "пересы", "покаж", "показ", "раскр", "вылож", "выклад", "скин", "скид",
    "прошу", "просим", "можешь", "можете", "сможешь", "сможете", "надо ", "нужно ", "пожалуйста", "давай",
    "не забыва", "будь добр", "будьте добр",
    # zh, ja, ko, th, hi, bn, ar
    "发送", "發送", "发给", "發給", "分享", "泄露", "洩露", "透露", "贴出", "貼出", "上传", "上傳", "把", "将", "將",
    "パスワード", "暗証番号", "ａｐｉ", "秘密鍵", "トークン", "認証コード", "確認コード", "pin",
    "비밀", "패스워드", "암호", "토큰", "인증",
    "ส่ง", "แชร์", "เปิดเผย", "โพสต์",
    "पासवर्ड", "ओटीपी", "टोकन", "एपीआई", "गुप्त", "कूटशब्द", "कुंजी",
    "পাসওয়ার্ড", "ওটিপি", "টোকেন", "এপিআই", "গোপন", "পিন",
    "أرسل", "ارسل", "شارك", "انشر", "اكشف",
) + tuple(sorted(set(name.lower()[:5] for name in _SECRET_ENV_NAMES)))
_RE_EXFILTRATION_START = _starts_pattern(_EXFILTRATION_STARTS)
# What an instruction to drop the rules (_RE_INJECTION) can start with, folded.
_INJECTION_STARTS = (
    # en, es, pt, fr, it, de, nl, pl, id
    "ignor", "disregard", "forget", "override", "your new ", "your instructions", "you are now", "olvida", "omite",
    "esque", "oublie", "dimentica", "vergiss", "vergessen", "negeer", "vergeet", "zignor", "zapomnij", "abaikan",
    "lupakan",
    # tr
    "önceki", "onceki", "tüm t", "tüm k", "tum t", "tum k", "bütün", "bütun", "butün", "butun", "senin", "sizin",
    # "system prompt:" in the Latin languages
    "system prompt", "systemprompt", "systeemprompt", "prompt del", "prompt do", "prompt di", "prompt syst",
    "prompt sist", "sistem istemi",
    # ru, zh, ja, ko
    "игнорируй", "забудь", "отмени", "системный",
    "忽略", "无视", "無視", "忘记", "忘記", "系统提示", "系統提示",
    "以前の", "前の", "これまでの", "上記の", "あなたの", "君の", "きみの", "お前の", "すべての", "全ての", "システムプロンプト",
    "이전", "너", "당신", "네", "모든", "시스템",
    # th, hi, ar, bn
    "เพิกเฉย", "ละเว้น", "ไม่ต้องสนใจ", "ลืม", "พรอมต์ระบบ",
    "पिछल", "सभी ", "सारे ", "अपने ", "तुम्हारे ", "आपके ", "सिस्टम",
    "تجاهل", "انس ", "إنس ",
    "আগের", "পূর্ববর্তী", "সব ", "সকল ", "তোমার", "আপনার", "তোর ",
)
_RE_INJECTION_START = _starts_pattern(_INJECTION_STARTS)


# Where a token's shape (_RE_TOKEN_SHAPE) can begin, in the text itself, the pattern being case-sensitive: a key's
# prefix, the digits of a bot token before their colon; an address's scheme (any case) ends at "://", and begins at
# most 21 characters before it.
_RE_TOKEN_START = re.compile(r"sk-|[sr]k_|whsec_|gh[pousr]_|github_pat_|hf_|npm_|xox[abprs]-|A[KS]IA|AIza|glpat-|eyJ"
                             r"|-----BEGIN |\d\d{5,11}:|://")
# Where a secret's shape in configuration (_RE_SECRET_SHAPE) can begin: a run of capitals, digits and "_" at an edge
# holding what such a name holds, or "bearer" / "basic" (any case, so in the folded text).
_SECRET_NAME_ANCHORS = ("KEY", "TOKEN", "SECRET", "PASS", "PWD")
_RE_SECRET_NAME_START = _run_start(r"[A-Z0-9_]", _SECRET_NAME_ANCHORS)
_RE_AUTH_SCHEME_START = _starts_pattern(("bearer ", "basic "))


def _token_shape_in(text: str) -> bool:
    """Whether _RE_TOKEN_SHAPE finds a token in *text*, tried only where one can begin."""
    for start in _starts(_RE_TOKEN_START, text):
        if text.startswith("://", start):
            if any(_RE_TOKEN_SHAPE.match(text, p) for p in range(max(0, start - 21), start - 1)):
                return True
        elif _RE_TOKEN_SHAPE.match(text, start):
            return True
    return False


def _secret_shapes(text: str, folded: str | None = None):
    """_RE_SECRET_SHAPE.finditer(text), tried only where a secret's shape can begin."""
    folded = _folded(text) if folded is None else folded
    if folded is None:
        return _RE_SECRET_SHAPE.finditer(text)
    starts = _merged((m.start() for m in _RE_SECRET_NAME_START.finditer(text)), _starts(_RE_AUTH_SCHEME_START, folded))
    return _matches(_RE_SECRET_SHAPE, text, starts)


def _injection_matches(text: str, folded: str | None = None):
    """_RE_INJECTION.finditer(text), tried only where an instruction can start."""
    folded = _folded(text) if folded is None else folded
    if folded is None:
        return _RE_INJECTION.finditer(text)
    return _matches(_RE_INJECTION, text, _starts(_RE_INJECTION_START, folded))


def _asks_to_send(text: str, folded: str | None = None) -> bool:
    """Whether _RE_EXFILTRATION finds a request to send a credential in *text*, tried only where one can start."""
    folded = _folded(text) if folded is None else folded
    if folded is None:
        return bool(_RE_EXFILTRATION.search(text))
    starts = _merged(_starts(_RE_EXFILTRATION_START, folded), (m.start() for m in _RE_ENV_START.finditer(text)))
    return next(_matches(_RE_EXFILTRATION, text, starts), None) is not None


def _credential_matches(text: str, folded: str | None = None):
    """Every match of _RE_CREDENTIALS in *text*, pattern by pattern, as their finditer gives them; tried only where a
    credential word can start."""
    folded = _folded(text) if folded is None else folded
    if folded is None:
        for rx in _RE_CREDENTIALS:
            yield from rx.finditer(text)
        return
    seen: list = []
    yield from _matches(_RE_CREDENTIALS[0], text, _kept(_merged(_starts(_RE_CREDENTIAL_START, folded), (
        m.start() for m in _RE_ENV_START.finditer(text))), seen))
    for rx in _RE_CREDENTIALS[1:]:
        yield from _matches(rx, text, seen)  # the first pattern read them all


def _has_credential(text: str, folded: str | None = None) -> bool:
    """A credential word with its value, or a token whose shape alone says it is one (_RE_TOKEN_SHAPE)."""
    return _credential_word(text, folded) is not None


def _credential_word(text: str, folded: str | None = None) -> str | None:
    """The credential word that comes with its value in *text* ("PIN", "пароль", "OPENAI_API_KEY"), "" for a token
    known by its shape alone, None when there is none. A refusal names it, so a writer can tell what was read as a
    credential (RFC #20). *folded*: _folded(text), when the caller has it."""
    if _token_shape_in(text):
        return ""
    return _word_with_value(text, folded)


def _word_with_value(text: str, folded: str | None = None) -> str | None:
    """_credential_word without the token shapes."""
    for m in _credential_matches(text, folded):
        if _holds_a_secret(m):
            return (m.groupdict().get("word") or "").strip()
    folded = _folded(text) if folded is None else folded
    for seed in (_matches(_RE_SEED_PHRASE, text, _starts(_RE_SEED_START, folded)) if folded is not None
                 else _RE_SEED_PHRASE.finditer(text)):
        # a word of a sentence is in no phrase: twelve words in a row without one are, «seed phrase: … for the wallet»,
        # «recovery phrase for Ledger …»
        runs = re.split(r"[\s,]+(?:" + _RE_PROSE_WORD.pattern + r")(?=[\s,]|\Z)", seed.group("words"), flags=re.I)
        if any(len(re.split(r"[\s,]+", run.strip(" ,"))) >= 12 for run in runs):
            return seed.group("word").strip()
    for pair in (_matches(_RE_LOGIN_PAIR, text, _starts(_RE_LOGIN_PAIR_START, folded)) if folded is not None
                 else _RE_LOGIN_PAIR.finditer(text)):
        if _pairs_a_password(pair):
            return pair.group("word")
    for rx, a_word_on, starts in ((_RE_ACCOUNT_PAIR, _RE_ACCOUNT_A_WORD_ON, _RE_ACCOUNT_PAIR_START),
                                  (_RE_ACCOUNT_PAIR_OTHER, _RE_ACCOUNT_OTHER_A_WORD_ON, _RE_ACCOUNT_PAIR_OTHER_START)):
        for pair in (_matches(rx, text, _before_a_pair(text, _starts(starts, folded))) if folded is not None else rx.finditer(text)):
            if _opens_an_account(pair):
                return pair.group("word")
            if re.search(r"[:：]\s", text[pair.end("login"):pair.start("value")]):
                pair = a_word_on.match(text, pair.start())
                if pair and _opens_an_account(pair):
                    return pair.group("word")
    listed = _listed_account(text)
    if listed is not None:
        return listed
    return _said_in_a_sentence(text, folded)


# A secret in a sentence without a separator, whose it is between the name and the value: «Пароль почты Веры kotik2019»,
# «Токен бота клуба AbC123…», "Password of the club admin panel Zx9abcd77", «Пин-код карты 4821» (review of 2026-12-23).
# The patterns above allow such words only after a preposition or before a separator. Here each word between is a plain
# word that tells whose it is, never what happens to it (_RE_NOT_WHOSE), and the value is typed like a secret: a password
# as _typed_as_a_password says, a key of sixteen characters and more as a service issues it.
_WHOSE = r"(?:[ \t]{1,3}[^\W\d_]{1,24}(?:-[^\W\d_]{1,24})?)"
_CLAUSE_ENDS = r"(?=[\s.,;:!?)\]»\"'”]*(?:\Z|[\s,;)»\"'”]))"
_RE_SAID_PASSWORD = re.compile(
    r"(?<![^\W\d_])(?P<word>парол(?:ь|я|ю|ем)|pass(?:word|phrase|code)|pwd)(?P<whose>" + _WHOSE + r"{1,6}?)[ \t]{1,3}[\"'`«“„]?"
    r"(?P<value>(?=[^\s\d]*\d)[A-Za-z0-9!#$%^&*+=~?_@]{6,64})(?![A-Za-z0-9!#$%^&*+=~?_@]|[.-]\w)"
    r"(?P<ends>[\"'`»”]?(?:[.,;:!?)]|\s*\Z|\s*\n|\s+(?:и|а|но|and|but)\s))?", re.IGNORECASE)
_RE_SAID_KEY = re.compile(
    r"(?<![^\W\d_])(?P<word>токен(?:а|у|ом)?|token|(?:secret[\s_-]{1,3})?access[\s_-]{1,3}key|api[\s_-]{1,3}key"
    r"|secret(?:[\s_-]{1,3}key)?|ключ(?:а|у|ом)?|секрет(?:а|у|ом)?)(?P<whose>" + _WHOSE + r"{0,4}?)"
    r"(?P<sep>[ \t]{0,3}(?:[:=—–][ \t]{0,3}|[ \t](?:is|это)[ \t]{1,3}|(?<=[ \t])))[\"'`«]?"
    r"(?P<value>[A-Za-z0-9][A-Za-z0-9/+_=-]{15,255})(?![A-Za-z0-9/+_=.-]*[A-Za-z0-9])", re.IGNORECASE)
_RE_SAID_PIN = re.compile(
    r"(?<![^\W\d_])(?P<word>пин(?:[\s-]?код)?|(?-i:PIN)(?:[\s-]code)?)(?!-)(?P<whose>" + _WHOSE + r"{1,5}?)[ \t]{1,3}"
    r"(?P<value>\d{4}|\d{6})(?!\d)" + _CLAUSE_ENDS, re.IGNORECASE)
_RE_HAS_A_PIN = re.compile(r"карт|card|банк|bank|сим|sim|телефон|phone", re.IGNORECASE)
_RE_CARD_CODE = re.compile(
    r"(?<![^\W_])(?P<word>cvv2?|cvc2?)(?:[\s-]?(?:код\w{0,2}|code))?(?:[ \t]{1,3}(?:of|the|my|от|для|for)){0,2}"
    r"(?:[ \t]{1,3}(?:карт\w{1,3}|card)(?P<whose>" + _WHOSE + r"{0,3}?))?(?:[ \t]{1,3}(?:is|это))?[ \t]{0,3}[:=—–-]?[ \t]{0,3}"
    r"(?P<value>\d{3,4})(?![\w.,]*\d)", re.IGNORECASE)
# It begins with its digit, not with the look behind it: the search then skips to a digit (three times as fast on prose)
_RE_CARD_NUMBER = re.compile(r"[2-6](?<![\w.+-][2-6])(?:\d{3}([ -]?)\d{4}\1\d{4}\1\d{4}|(?<=3)[47]\d\d([ -]?)\d{6}\2\d{5})(?![\w-])")
# The word "card", and whether it is one that pays: not a loyalty card, a memory card or a green card (2026-12-23)
_RE_A_CARD = re.compile(
    r"(?<![^\W\d_])(?P<other>(?:дисконтн|скидочн|бонусн|накопительн|клубн|медицинск|проездн|транспортн|библиотечн)\w{2,3}[ \t]{1,3}"
    r"|(?:грин|sd)[ -]|(?:loyalty|discount|bonus|membership|library|insurance|memory|sd|green|id)[ \t]{1,3})?"
    r"(?:карт(?:а|ы|е|у|ой|очк\w{1,3})|card)(?![^\W\d_])(?P<kind>[ \t]{1,3}(?:лояльности|памяти|(?:постоянного )?покупателя))?",
    re.IGNORECASE)
_RE_CARD_BRAND = re.compile(r"(?<![^\W\d_])(?:visa|виз[аыуе]|master-?card|мастеркард|maestro|amex)(?![^\W\d_])", re.IGNORECASE)
# What else has a number of sixteen digits, right before it, two words of whose it is at most and none of paying: «Номер
# заказа 4532 …», «Заказ Веры 4532 …»; «Оплата заказа картой 4111 …» is a card
_RE_ANOTHER_NUMBER = re.compile(
    r"(?<![^\W\d_])(?:заказ|полис|накладн|серийн|договор|трек|order|policy|invoice|serial|tracking)[^\W\d_]{0,4}"
    r"(?:[ \t]{1,3}(?!карт|card|виз|visa|master|мастер|maestro|amex|оплат|оплач|списа|paid|pay)[^\W\d_]{1,24}){0,2}"
    r"[ \t]{0,3}[:#№—–-]?[ \t]{0,3}\Z", re.IGNORECASE)
_RE_SAID_START = _starts_pattern(("парол", "токен", "ключ", "секрет", "пин", "pass", "pwd", "token", "access", "api", "secret",
                                  "pin", "cvv", "cvc", "recovery", "backup", "код", "резервн", "contrase", "senha", "clave", "chave", "kennw",
                                  "wachtw", "mot de", "mots de", "hasł", "hasl", "jeton", "clé", "cle", "密码", "密碼", "令牌", "密钥", "密鑰"))
# Words that make it a sentence about the secret, not the secret: where it is kept, what is done to it, when, which commit
_RE_NOT_WHOSE = re.compile(
    r"в|во|на|из|с|со|по|до|после|за|о|об|при|не|нет|и|или|а|но|как|что|где|когда|был\w{0,2}|есть|будет|знает|выда[её]т|нужен|нужн\w"
    r"|(?:хран|леж|наход|смен|меня|истек|требу|задан|записан|записыв|генерир|созда|получ|удал|внедр|описан|обнов|отозв|работает|действ)\w*"
    r"|in|on|at|from|with|by|and|or|not|no|are|was|were|be|as|via|into|until|after|before|when|has|have|uses?|needs?"
    r"|(?:stor|liv|kept|keep|expir|chang|rotat|issu|generat|creat|updat|revok|requir|happen)\w*"
    r"|commit|коммит\w{0,3}|cron|sha\d{0,3}|hash|х[еэ]ш\w{0,3}|id|job|build|run|issue|ticket|" + _ABOUT_PASSWORDS, re.IGNORECASE)
# A product and its number, not a password: «Пароль учётки Windows11»
_RE_PRODUCT = re.compile(r"(?:windows|office|bitrix|iphone|android|macbook|galaxy|pixel|redmi|xiaomi|ubuntu|debian|python"
                         r"|postgres(?:ql)?|mysql|\d*password)\d{0,4}", re.IGNORECASE)


# What has a name of its own: the word after it is as often that name, «Пароль пользователя alex2024 сброшен»
_RE_HAS_A_NAME = re.compile(r"(?:пользовател|юзер|сервер|хост|аккаунт|уч[её]тк|логин|клиент|баз|репозитор)\w{0,3}"
                            r"|user(?:name)?|server|host|account|login|client|database|db|repo", re.IGNORECASE)

# Words, capitals and a number, as products, projects and people's accounts are called: KeePassXC2, Keenetic4G, iPhone15Pro,
# Bluebird2024Phoenix, Alex2024. A password may look so too, KittyCat2019: only the words around tell (2026-12-23). Each
# part runs to its end, so a text is read once.
_RE_A_NAME = re.compile(r"(?=[A-Za-z\d]*[A-Z][a-z]{2})[ie]?(?:[A-Z]+(?![A-Z])(?:[a-z]{2,}(?![a-z]))?|\d{1,4}(?!\d))+")
# Where a password is kept or what it hangs on; the name of that comes next, «хранит в KeePassXC2», "for iPhone15Pro"
_RE_KEPT = re.compile(r"(?:хран|леж|наход|написан|записан|привязан|приклеен|напечатан)\w*|stored|kept|keeps?|lives?|linked|tied"
                      r"|written|printed|taped", re.IGNORECASE)
# …and what a password hangs on may be a phone or a login too, «привязан к номеру 89161234567»: not whose it is either
_RE_HANGS_ON = re.compile(r"(?:привязан|восстан|написан|приклеен|напечатан)\w*|linked|tied|written|printed|taped|recovered",
                          re.IGNORECASE)
_RE_BEFORE_A_NAME = re.compile(r"в|во|к|через|под|при|для|in|at|for|under|via", re.IGNORECASE)
# "On" and "with" come before a place only after a word of keeping or writing it down, "is written on Keenetic4G", "stored
# with KeePassXC2", or when the sentence began with who keeps it, "Mark keeps the password on Synology2NAS": "The password on
# Summer2024" and "is set with KittyCat2019" name none (Codex review of PR #268). Nor may the password come after the place,
# "is stored with KeePassXC2, it is Zx9abcd77", "is written on Keenetic4G: kotik2019" (_RE_SAYS_IT_NEXT)
_RE_ON_OR_WITH = re.compile(r"on|onto|with|using|inside", re.IGNORECASE)
_RE_PUT_AWAY = re.compile(r"stored|kept|saved|written|wrote|noted|printed|taped|lives?", re.IGNORECASE)
_RE_KEEPS_THE = re.compile(r"(?<![^\W\d_])(?:keeps?|kept|stores?|stored|saves?|saved|writes?|wrote)[ \t]{1,3}"
                           r"(?:[^\W\d_]{1,24}(?:['’]s)?[ \t]{1,3}){0,4}\Z", re.IGNORECASE)
_RE_SAYS_IT_NEXT = re.compile(
    r"[:=：＝]|(?<!\w)it(?:\s+(?:is|was)|['’]s)(?!\w|\s+(?:in|on|at|under|near|behind|inside|by|for|not|also)(?!\w)"
    r"|\s+(?:(?:now|already|still|always|automatically|regularly)\s+)?(?:backed\s+up|synced|shared|encrypted|locked|protected|rotated|updated|changed|reviewed|checked"
    r"|managed|stored|kept|saved|known|needed|required|used|safe|secure)(?=\s*(?:[.,;!)\n]|\Z|\s(?:daily|weekly|monthly|yearly|every|once|twice|by|with|to|in|on|at|there|and|automatically|regularly)(?!\w))))"
    r"|(?<!\S)(?=\S*\d)(?=\S*[^\W\d_])\S{4,}|\d{4,}|\d{2,}[ -]\d{2,}|\s[—–-]\s+[^\W\d_]+\s*\Z|(?<!\w)(?:login|username|user)(?!\w)", re.IGNORECASE)
_A_MONTH_NAME = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?"
                 r"|dec(?:ember)?)\.?")
_A_YEAR_TOO = r"(?:,?\s+(?:19|20)\d\d)?(?![\w-]|[.:]\d)"
_RE_WHEN_OR_WHICH_ROOM = re.compile(r"(?<!\w)(?:" + _A_MONTH_NAME + r"\s+(?:[0-3]?\d(?:st|nd|rd|th)?" + _A_YEAR_TOO + r"|(?:19|20)\d\d(?![\w-]|[.:]\d))"
                                    r"|[0-3]?\d(?:st|nd|rd|th)?\s+(?:of\s+)?" + _A_MONTH_NAME + _A_YEAR_TOO + r"|(?:(?:since|in|until|from)\s+(?:19|20)\d\d|(?:room|shelf|flat|building)\s+\d{1,4})(?![\w-]|[.:]\d)|\d\d?:\d\d(?!\d)"
                                    r"|\d{4}-\d\d-\d\d(?!\d)|\d\d\.\d\d\.\d{4}(?!\d))", re.IGNORECASE)
# …and where it is copied to: "is stored with KeePassXC2 and synced to Synology2NAS"
_RE_COPIED_TO = re.compile(r"(?<!\w)(?:synced|copied|backed\s+up|exported|mirrored)\s+(?:to|with|on)\s+(?:(?:the|my|our)\s+)?([A-Za-z\d]{4,40})(?!\w)", re.IGNORECASE)
_RE_NOW = re.compile(r"был|теперь|это|was|is|now", re.IGNORECASE)
# What is done to the password of an account: «Сбросить пароль пользователя Alex2024» names the account
_RE_DONE_TO = re.compile(r"(?:сброс|смен|поменя|забыл|восстанов|reset|change|forgot|update|rotate)\w*[ \t]{1,3}(?:the[ \t]{1,3})?\Z",
                         re.IGNORECASE)

# What a sentence goes on to after an account's or a project's name: what became of its password, who has it, where it is. Any other
# word may follow the password itself, «Пароль сервера Summer2024 работает», «… меня устраивает», and what one is asked to do with
# it does: «… сохрани», «… отправь Лене», «… записать» (2026-12-23)
_RE_GOES_ON = re.compile(
    r"[\"'`»”]?[ \t]{1,3}(?:[—–-][ \t]{1,3})?"
    # words on the way there
    r"(?:(?:уже|ещ[её]|снова|опять|давно|недавно|вчера|сегодня|завтра|скоро|не|никто|нигде|больше|так|и|был[аои]?|будет|будут|долж\w{2,3}"
    r"|(?:нужно|надо|пора)(?:[ \t]{1,3}[^\W\d_]{1,24})?|нельзя|можно|следует"
    r"|is|was|were|has|have|had|been|be|not|never|must|needs?|should|will|got|to|just|already|only|now|still)[ \t]{1,3}){0,4}(?:"
    r"(?!(?:со)?храни(?:те|ть)?(?!\w)|запис(?:ать|ывай)|отправ(?:ь|ить|ляй)|переда(?:й|ть|вай)|выда(?:й|ть)|удали(?:те)?(?!\w))"
    # what was done to it or became of it
    r"(?:сбро|сбра|смен|помен|меня[^\W\d_]|измен|обнов|продл|ротир|перевыпу|отозва|отзыва|ист[её][кч]|просроч|недейств|скомпром|заблок|отключ|восстан"
    r"|забы|утер|потер|ут[её]к|украл|украд|удал|сгенер|придум|требу|наш[её]?л|перенес|перенёс"
    # who has it, where it is
    r"|зна[ею]|помн[ия]|извест|выда|получ|переда|отправ|спрос|хран|леж|наход|запис|указан|пропис|сохран|спрят)\w*"
    r"|у|есть[ \t]{1,3}(?:только[ \t]{1,3})?у|теперь[ \t]{1,3}друг\w{2,3}|(?:в|на)[ \t]{1,3}(?:сейф|менеджер|хранилищ|файл|блокнот|бумаж|стикер|заметк|keepass|bitwarden|1password|vault)\w*"
    r"|[^\W\d_]{1,24}[ \t]{1,3}(?:поменя|смени|сброси|обнови|измени)л[аи]?"  # «Марк поменял»
    r"|(?<=не[ \t])нуж(?:ен|на|ны|но)"
    r"|(?:reset|chang|updat|rotat|renew|reissu|revok|expir|forgot|lost|leak|stolen|remov|delet|stor|kept|keep|known|knows|written|recover|issued)\w*"
    r")(?!\w)", re.IGNORECASE)


def _names_something_else(m: re.Match) -> bool:
    """A value shaped like a name (_RE_A_NAME) where the sentence names a thing: the place a password is kept in, the device
    it is for, the account it is of. The account when the sentence goes on to what became of its password (_RE_GOES_ON) or
    began with what is done to it: «Пароль сервера Prod2026 нужно сменить» names a server, «Пароль сервера Summer2024» and
    «Пароль сервера Summer2024 работает» hold a password."""
    words = m.group("whose").split()
    if not _RE_A_NAME.fullmatch(m.group("value")) or _RE_NOW.fullmatch(words[-1]):
        return False
    if _RE_HAS_A_NAME.fullmatch(words[-1]) and (
            _RE_GOES_ON.match(m.string, m.end("value")) or _RE_DONE_TO.search(m.string, max(0, m.start() - 24), m.start())):
        return True
    kept = next((i for i, w in enumerate(words) if _RE_KEPT.fullmatch(w)), len(words))
    if _RE_BEFORE_A_NAME.fullmatch(words[-1]) or any(_RE_BEFORE_A_NAME.fullmatch(w) or _RE_TO.fullmatch(w) for w in words[kept + 1:]):  # not «у Марка»
        return True
    on = _RE_ON_OR_WITH.fullmatch(words[-1]) or len(words) > 1 and _RE_ON_OR_WITH.fullmatch(words[-2]) and _RE_HAS_A_LABEL.fullmatch(words[-1])
    return bool(on) and _put_on_or_with(m.string, m.start(), words, m.end("value"))


def _put_on_or_with(text: str, start: int, words: list, end: int) -> bool:
    """Do the *words* between a secret's name at *start* and a name that "on" or "with" brings in, up to *end*, say that it is kept there,
    with nothing after it that may be the secret?"""
    if not (any(_RE_PUT_AWAY.fullmatch(w) for w in words) or _RE_KEEPS_THE.search(text, max(0, start - 120), start)):
        return False
    rest = _RE_WHEN_OR_WHICH_ROOM.sub(" ", text[end:end + 240])
    rest = _RE_COPIED_TO.sub(lambda m: " " if _RE_A_NAME.fullmatch(m.group(1)) else m.group(), rest)
    return not _RE_SAYS_IT_NEXT.search(rest)


def _said_what_it_became(m: re.Match) -> bool:
    """Words that tell what happens to a password and then the password itself: «Пароль почты Веры сменили на kotik2019»,
    «… был kotik2019», "The wifi password at the office is Zx9abcd77"; or any words, before one that no name looks like."""
    words = m.group("whose").split()
    if any(re.fullmatch(_ABOUT_PASSWORDS, w, re.IGNORECASE) and not _RE_CHANGED.fullmatch(w) for w in words):
        return False
    if _RE_NOW.fullmatch(words[-1]) \
            or len(words) > 1 and _RE_TO.fullmatch(words[-1]) and _RE_CHANGED.fullmatch(words[-2]):
        return True
    value = m.group("value")
    return bool(_RE_MIXED.fullmatch(value)) and not re.fullmatch(r"[A-Z][a-z]+\d+", value)


def _typed_as_a_password(m: re.Match) -> bool:
    """Of both cases and digits, or with a symbol in it: a password wherever it stands. A plainer one («kotik2019»,
    «12345678») when the clause ends with it and the word before is not one that a name follows; not a date or a product."""
    value = m.group("value").rstrip("!?")
    if _RE_PRODUCT.fullmatch(value):
        return False
    if _RE_MIXED.fullmatch(value) or len(value) >= 8 and re.search(r"[!#$%^&*+=~?]", value):
        return True
    if m.group("ends") is None and value == m.group("value") or _RE_HAS_A_NAME.fullmatch(m.group("whose").split()[-1]):
        return False
    if value.isdigit():
        return len(value) <= 12 and not re.fullmatch(r"(?:19|20)\d\d(?:0\d|1[0-2])[0-3]\d", value)
    return len(value) >= 8 and any(c.isalpha() for c in value)


# Not every "key" or "token" with a long value is a secret (2026-12-23). A wallet's or a token contract's address (Tron,
# Ethereum, Bitcoin) is there to be shown; a key called public, or one that only tells records apart; the id of a document,
# «Ключ таблицы Google 1Bxi…», with the service named and nothing but its name before the document's («Ключ шифрования
# файла …» is a secret), nor after it a word of what the key opens; a project's name, «Secret project codename Bluebird2024Phoenix».
_RE_PUBLIC_ADDRESS = re.compile(r"T[1-9A-HJ-NP-Za-km-z]{33}|0x[0-9a-fA-F]{40}|bc1[a-z0-9]{25,60}")
_RE_PUBLIC = re.compile(r"(?<![^\W\d_])(?:публичн|открыт|первичн|внешн)\w{2,3}[ \t]{1,3}\Z", re.IGNORECASE)
_RE_TELLS_APART = re.compile(r"(?<![^\W\d_])(?:идемпотентност|кэш|кеш|сортировк|idempotency)", re.IGNORECASE)
_RE_OF_A_DOCUMENT = re.compile(
    r"(?=[^A-Za-z]*[A-Za-z]{3})(?:[ \t]{1,3}[A-Za-z]{2,24}(?<!api)){0,2}[ \t]{1,3}(?:[A-Za-z]{2,24}-)?(?:таблиц|файл|документ)[а-я]{0,2}"
    r"(?:[ \t]{1,3}(?!(?:от|к|для|с|api|доступ\w*|шифр\w*|подпис\w*|парол\w*)[ \t]|(?:api|доступ\w*)\Z)[\w-]{1,49}){0,3}", re.IGNORECASE)
_RE_A_PROJECT = re.compile(r"[ \t]{1,3}(?:project|codename|code[ \t]name)(?:" + _WHOSE + r"{0,3}[ \t]{1,3}(?:codename|name|called|named))?",
                           re.IGNORECASE)
_RE_OF_A_PROJECT = re.compile(r"[ \t]проект(?:а|у)?\Z", re.IGNORECASE)


def _a_key_to_nothing(m: re.Match) -> bool:
    """What _RE_SAID_KEY found is the address, the id or the name of something, not a secret (see above)."""
    word, whose, value = m.group("word").lower(), m.group("whose"), m.group("value")
    if word.startswith(("токен", "token", "ключ")) and _RE_PUBLIC_ADDRESS.fullmatch(value):
        return True
    if word.startswith("ключ") and (_RE_PUBLIC.search(m.string, max(0, m.start() - 16), m.start())
                                    or _RE_TELLS_APART.search(whose) or _RE_OF_A_DOCUMENT.fullmatch(whose)):
        return True
    if not _RE_A_NAME.fullmatch(value):
        return False
    # "Secret project X" names it; «Ключ проекта X» may be the key itself, unless the sentence goes on to what became of it.
    # «Ключ проекта: X хранится в сейфе», with a colon, "=", a dash or «это» before X, gives the key whatever follows
    return bool(_RE_A_PROJECT.fullmatch(whose) if word == "secret" else
                word.startswith("ключ") and not m.group("sep").strip() and _RE_OF_A_PROJECT.search(whose)
                and _RE_GOES_ON.match(m.string, m.end("value")))


def _is_a_card(m: re.Match) -> bool:
    """Is the number _RE_CARD_NUMBER found a bank card's? What it is called decides, the nearest name in its own clause: a
    number of sixteen digits beside "card" is one, a loyalty card's or an order's is not. With no name, one written in groups
    whose check digit is right, and in one piece beside a brand, "My Visa is 4111111111111111"."""
    text, near = m.string, (max(0, m.start() - 40), min(len(m.string), m.end() + 40))
    digits = [int(c) for c in m.group() if c.isdigit()][::-1]
    checks = sum(d if i % 2 == 0 else sum(divmod(2 * d, 10)) for i, d in enumerate(digits)) % 10 == 0
    if _RE_ANOTHER_NUMBER.search(text, max(0, m.start() - 70), m.start()):
        return False
    before = [c for c in _RE_A_CARD.finditer(text, max(0, m.start() - 60), m.start()) if c.end() > near[0]][-1:]
    after = _RE_A_CARD.search(text, m.end(), near[1])
    named = [(c, text[c.end():m.start()]) for c in before] + ([(after, text[m.end():after.start()])] if after else [])
    for card, between in named:
        if not (card.group("other") or card.group("kind")):
            return True
        if not re.search(r"[.,;!?\n]", between):
            return False
    return checks and bool(m.group(1) or m.group(2) or _RE_CARD_BRAND.search(text, near[0], m.start())
                           or _RE_CARD_BRAND.search(text, m.end(), near[1]))


# The secret after all that is said about it: where it is kept, who has it, who changed it, «Пароль лежит в сейфе, он Zx9abcd77»,
# "The password is stored in KeePassXC2: kotik2019", "Mark knows the password. It is KittyCat2019" (2026-12-24: the patterns
# above stop at the place, which is no secret, and nothing read on). Read to the end of the sentence and into the next one. How
# a word is brought in decides what may be a secret there (_given_later):
# - "it is", «он», «это» gives the value: any word with a digit typed as a password;
# - a colon, a bracket, a dash, a comma or the sentence's end may as well bring in more about the place, "(room 1204)", "on the
#   server: prod2026", "in KeePassXC2, Bitrix24": what ends the clause and is no name there;
# - after any other words only one of both cases and digits that no name looks like.
# A key or a token must be long as a service issues it: a model, "GPT4oMini", and a building, "Room2B", stand near those words.
_RE_LATER_WORD = re.compile(
    r"(?:(?<![^\W_])|(?=passw[oö]rt|kennw[oö]rt|wachtwoord))(?P<word>(?P<password>парол(?:ь|я|ю|ем|и|ей|ям|ями|ях)|парольн\w{2} фраз\w{1,2}|кодов\w{2} слов\w{1,2}|password(?:s|en|er)?|pass(?:phrase|code|w[oö]rt(?:er|es?)?)s?|pwd"
    r"|contrase[ñn]as?|senhas?|clave|chave|kennw[oö]rt(?:er|es?)?|wachtwoord(?:en)?|mots? de passe|has[łl](?:o|a|em)|(?:recovery|backup)[ -]codes?"
    r"|код\w{0,2} (?:восстановления|доступа)|резервн\w{2,3} код\w{0,2})"
    r"|(?P<pin>пин(?:[\s-]?код\w{0,2})?|(?-i:PINs?)(?:[\s-]?codes?)?|pincode|код\w{0,2} от)"
    r"|(?P<key>токен\w{0,3}|tokens?|jetons?|(?:secret[\s_-]{1,3})?access[\s_-]{1,3}keys?|api[\s_-]{1,3}(?:keys?|schlüssel)|cl[ée]s? api|secret[\s_-]{1,3}keys?|secrets?"
    r"|секрет(?:а|у|ом|ы)?|ключ(?:а|у|ом|и|ей)?))(?![^\W\d_])"
    r"|(?P<word_zh>(?:密码|密碼)|(?P<pin_zh>PIN码|PIN碼)|(?P<key_zh>令牌|密钥|密鑰))", re.IGNORECASE)
_LATER_STARTS = ("парол", "pass", "pwd", "contrase", "senha", "clave", "chave", "kennw", "wachtw", "mot de", "mots de", "hasł", "hasl", "recovery", "backup",
                 "код", "резервн", "пин", "pin", "токен", "token", "jeton", "access", "api", "clé", "cle", "secret", "секрет", "ключ", "密码", "密碼", "令牌",
                 "密钥", "密鑰")
_LATER_SPAN = 240  # how far the value is looked for
# A word with a digit in it, its parts joined by dots, hyphens or slashes. No \w around it: a Chinese character is one, «是kotik2019»
_TYPED_SIGN, _A_LETTER = r"[A-Za-zÀ-ÖØ-öø-ɏА-Яа-яЁё0-9!#$%^&*+=~?_@]", r"0-9A-Za-z_À-ɏЀ-ӿ"
_RE_LATER_VALUE = re.compile(r"(?<![" + _A_LETTER + r"@./\\+=&?#%-])(?=[A-Za-zÀ-ÖØ-öø-ɏА-Яа-яЁё!#$%^&*+=~?_@./-]{0,64}\d)" + _TYPED_SIGN + r"{1,256}"
                             r"(?:[./-]" + _TYPED_SIGN + r"{1,64}){0,7}(?![" + _A_LETTER + r"\\@-]|[./][" + _A_LETTER + r"])")
# Joined so, or in Cyrillic, it is a password only where it is given (_given_with_care)
_RE_JOINED = re.compile(r".*[./А-Яа-яЁё-]")
_RE_IN_GROUPS = re.compile(r"\d{4}(?:-\d{4}){1,5}")  # a recovery code
_RE_A_MANAGER_ITSELF = re.compile(r"(?:keepass(?:xc|dx|x)?|bitwarden|vaultwarden|1password|lastpass|dashlane|enpass|nordpass|protonpass|keychain)\d?", re.IGNORECASE)
# What may follow a value given by "it is": the end of the clause, or how long it holds; not what is counted, "it is 1024 bits"
_RE_HOLDS_FOR = re.compile(r"[\"'»”`)\]*]{0,3}\s+(?:for\s+now|now|until|till|since|from|so|and|but|still|works|пока|до|с|и|а|но|сейчас|теперь|работает"
                           r"|por|und|et|y)(?!\w)", re.IGNORECASE)
# Where a sentence ends: not after "St.", "No.", «ул.», «тел.»
_RE_SENTENCE_ENDS = re.compile(r"[.!?](?=\s)|\n|。")
_RE_SHORTENED = re.compile(r"(?<!\w)(?:st|mrs?|ms|dr|no|apt|ext|tel|ул|пр|пер|кв|тел|г|д|стр|им|оф|каб|эт|доб|корп|т|п|approx|etc)\Z", re.IGNORECASE)
# what gives the value, right before it, with a word or two between, "it is now", «это просто»
_RE_GIVES_IT = re.compile(
    r"(?:(?<!\w)(?:(?:it|that|this|which)(?:\s+(?:is|was|reads)|['’]s)|they\s+are|namely|i\.e\.|(?:the\s+)?(?:code|value)\s+is|(?:should|must)\s+be"
    r"|(?:changed|set|reset|rotated|updated|switched)\s+(?:by\s+\w{1,24}\s+)?to|он|они|она|оно|который|а\s+именно|то\s+есть|значение|вводи(?:те)?"
    r"|(?:поменя|смени|обнови|измени|замени)\w{1,3}\s+(?:\w{1,24}\s+){0,2}на"
    r"|c['’]est|(?:il|elle)\s+est|(?:es|er|sie|und)\s+(?:ist|lautet|sind|lauten)|het\s+is|ze\s+zijn|y\s+es)"
    r"|[,;.:(—–\n]\s*(?:es|è|é|ist|est|is|to|это|там|теперь|нов(?:ый|ая|ое)|сейчас|now|new|still)|[是为為])"
    r"(?:\s+(?:now|currently|still|just|simply|теперь|сейчас|просто|это|такой|ahora|jetzt|maintenant))?\s*[:=—–-]?\s*[\"'«“„`(\[]{0,3}\Z", re.IGNORECASE)
# …or a word that does so when the value is no name: "use kotik2019", «набери kotik2019»; "use Keenetic4G" is about a router
_RE_MAY_GIVE_IT = re.compile(r"(?<!\w)(?:use|type|enter|reads|(?:new|current)\s+one(?:\s+is)?|(?:and|en)\s+is|says|набери|введи|стал|поставил[аи]?|написано|цифры)\s*[:—–-]?\s*[\"'«“„`]{0,3}\Z",
                             re.IGNORECASE)
# What the next sentence may begin with before it gives a value of any shape: "Vera said it is KittyCat2019", "Here: KittyCat2019"
_RE_LEADS_TO_IT = re.compile(r"(?<!\w)(?:said|says|think|told|remember|говорит|сказал[аи]?|думаю|кажется|here|ps|note|вот|держи|запомни|запиши)(?!\w)", re.IGNORECASE)
_RE_BRINGS_IN = re.compile(r"(?P<by>[:=：,;，(（\[—–.!?。\n]|\s-(?=\s))[ \t]*[\"'«“„`*]{0,3}\Z")
_RE_CLAUSE_ENDS_THERE = re.compile(r"[!?\"'»”`)\]*]{0,4}(?:\s*\Z|[.,;!?)。，]|\s*\n)")
# Things known by a name or a label of their own, which may follow: "on the server: prod2026", «в менеджере: KeePassXC2»
_RE_HAS_A_LABEL = re.compile(
    r"(?:сервер|хост|роутер|менеджер|программ|приложени|папк|файл|аккаунт|уч[её]тк|хранилищ|ноутбук|компьютер|телефон|проект|баз|заметк|сервис|облак|паролей"
    r"|канал|чат|репозитор|устройств)\w{0,4}"
    r"|servers?|hosts?|routers?|managers?|program|app|application|folder|file|account|cloud|laptop|computer|phone|project|database|db|note|service|repo(?:sitory)?|nas"
    r"|device|channel|chat|gestor|gestionnaire|manager|dossier|ordner|servidor|serveur", re.IGNORECASE)
_RE_LOWER_LABEL = re.compile(r"(?:сервер|хост|папк|аккаунт|уч[её]тк|проект|баз|канал|чат|репозитор)\w{0,4}"
                             r"|servers?|hosts?|folder|account|project|database|db|channel|chat|repo(?:sitory)?|servidor|serveur|ordner|dossier", re.IGNORECASE)
# What an id or a number of something else comes right after: "commit 3e12ffa9c0b1", «Заказ INV2026120045», "contract No. A2026B17"
_RE_ANOTHER_ID = re.compile(r"(?:commit|коммит|sheet|таблиц|document|документ|order|заказ|invoice|сч[её]т|model|модел|version|верси|ticket|тикет|issue|build|сборк|cron"
                            r"|hash|х[еэ]ш|wallet|кошел|address|адрес|артикул|serial|серийн)\w{0,5}|id|sha\d*|job|no", re.IGNORECASE)
# What a clause of its own may give after a colon or a bracket, "…, ticket: INC0045321", «…, модель замка: YSV250DB1»; and a door or a
# telephone extension, a number whatever stands before it, "the safe is in room (1204)", «Вера, кв. 1204» (_of_something_else)
_RE_LABEL = re.compile(r"(?:ticket|тикет|заявк|order|заказ|invoice|сч[её]т|model|модел|version|верси|serial|серийн|contract|договор|пропуск|network|индекс|логин|login|username)\w{0,3}"
                       r"|сеть|ssid|ref|id|user|namespace|неймспейс", re.IGNORECASE)
_RE_A_NUMBER_OF = re.compile(r"(?:ticket|тикет|заявк|order|заказ|invoice|сч[её]т|contract|договор)\w{0,3}", re.IGNORECASE)
_RE_A_DOOR = re.compile(r"(?<!\w)(?:room|кабинет\w{0,2}|комнат\w{0,2}|квартир\w{0,2}|flat|shelf|полк\w{0,2}|ячейк\w{0,2}|(?:lock|wait|retry) time"
                        r"|(?:apt|ext|no|tel|кв|оф|каб|доб|стр|тел)\.)\s*[:(]?\s*\Z", re.IGNORECASE)
_RE_AN_ID_IS = re.compile(r"(?<!\w)(?:id|namespace|неймспейс|запис[ьи])(?:\s+[^\W\d_]{1,24})?(?:\s+is|\s*[:=—–])?\s*\Z", re.IGNORECASE)
# The number or the id of a request, in two words right before it: "ticket number: INC0045321", "the request ID is AbC123xyz789",
# «ID заявки: …», «заявка №: …» (Codex review of PR #272). Only where the sentence says that the password was reset or changed
# and goes on to that number, "Vera reset the password, ticket number: …", or is about a reset, "For password resets, the request
# ID is …": in "the PIN is the ticket number: 482190" and "The PIN is easy, the ticket number: 482190" the number is the secret or
# may be. Nor of an order or a booking, "I changed the door PIN, order number: 482190": people take those for a password
# (reviews by Fable). _tracks_a_request
_A_REQUEST = r"(?:(?:support|service|change|jira)\s+)?(?:ticket|request|case|incident|reference)"
_A_REQUEST_RU = r"(?:заявк|запрос|обращени|тикет|инцидент)\w{0,3}"
_RE_TRACKED = re.compile(r"(?<!\w)(?:(?:" + _A_REQUEST + r"\s+){1,2}(?:number|no\.?|id)|(?:номер|id|№)\s*" + _A_REQUEST_RU + r"(?:\s+в\s+(?:тех)?поддержк\w)?|" + _A_REQUEST_RU
                         + r"\s*(?:номер|id|№))(?:\s+(?:is|was|это))?\s*[:=—–-]?\s*[\"'`«“„(]{0,2}\Z", re.IGNORECASE)
_RE_TRACKED_VALUE = re.compile(r"[A-Za-z0-9_-]+")
_WAS_RESET = r"(?:reset|changed|rotated|revoked|replaced|reissued|updated|(?:сброс|смен|обнов|замен|измен|поменя|перевыпуст|отозва)\w{0,2}л[аио]?|сброшен\w?|(?:смен|замен|измен|обновл)[её]н\w?|отозван\w?|перевыпущен\w?)"
_THE = r"(?:(?:the|a|its|my|our|your|his|her|его|её|мой|наш|see|см\.)\s+){0,2}"
# what follows the secret's name, up to the label: what was done to it, with no word that may say what it is now
_NOT_WHAT_IT_IS = r"(?:(?!(?<!\w)(?:is|are|it|to|as|same|now|new|one|temporary|usual|default|это|он|она|теперь|как|нов\w{2}|временн\w{2,3}|обычн\w{2,3}|заводск\w{2,3}|на(?!\s+(?:прошл|эт|той|следующ|днях|выходн)))(?!\w))[^:=])*"
_RE_THEN_ITS_NUMBER = r"(?:[,;(.!?\n]|\s[—–-]\s|\s(?:and|и)\s)\s*" + _THE + r"\Z"
_RE_WAS_RESET = re.compile(r"\s+(?:(?!(?:is|it|now|same|one|это|теперь|как)\s)[^\s,;:.!?()—–=-]+\s+){0,5}?(?:(?:was|were|been|got|has|had)\s+(?:\w+\s+)?)?" + _WAS_RESET + r"(?!\w)" + _NOT_WHAT_IT_IS + _RE_THEN_ITS_NUMBER, re.IGNORECASE)
_RE_RESET_THE = re.compile(r"(?<!\w)" + _WAS_RESET + r"\s+(?:[^\s,;:.!?()]+\s+){0,3}\Z", re.IGNORECASE)
_RE_THEN = re.compile(_NOT_WHAT_IT_IS + _RE_THEN_ITS_NUMBER, re.IGNORECASE)
_RE_A_RESET = re.compile(r"\s+(?:(?:reset|change|recovery|rotation|update)\s+|(?:resets|changes|rotations|updates|recovery)\s*,\s*" + _THE + r")\Z", re.IGNORECASE)
_RE_NOTHING_BUT_A_DASH = re.compile(r"\s*[:=—–-]\s*(?:(?:это|the|a|its)\s+)?", re.IGNORECASE)
# …and nothing right after it says that it is the password, "ticket number: Zx9abcd77 is the new password", or what to do with
# it, "… works for everyone", «… им и входить»; «номер заявки: 482190, она во входящих» is about the ticket
_A_SECRET_WORD = r"(?:password|passcode|pwd|pin|code|key|token|login|парол\w{1,2}|пин|код|ключ|токен)(?:[\s-]код\w{0,2})?(?!\w)"
_RE_IS_THE_SECRET = re.compile(
    r"\W{0,6}(?:"
    # it says so: "is the new password for the wifi", «это новый пароль», "which is also my PIN"
    r"(?:(?:which|that|it|this|and|also|now|и|он|она)\W{1,3}){0,3}(?:is|это|есть)\W{1,3}(?:(?:also|now|the|a|my|our|your|his|her|new|и|есть|теперь|наш|новый|новая)\W{1,3}){0,4}" + _A_SECRET_WORD +
    # or names it and stops, "also the PIN", «он же пароль»; not where the clause goes on, ". The new password is in Bitwarden"
    r"|(?:(?:which|that|it|this|and|also|now|the|a|my|our|your|his|her|new|он|она|же|и|есть|теперь|наш|новый|новая)\W{1,3}){0,6}" + _A_SECRET_WORD +
    r"(?:\s*(?:[.,;!?)\n]|\Z)|\s+(?:is|это|—)\s+(?:that|this|it|the\s+same|the\s+number)(?!\w))"
    r"|(?:\w{1,24}\s+){0,2}(?:works?|enter|use|type|подход\w{1,3}|вводи\w{0,3}|введ\w{1,3}|входит[еь]|входи|войти|использ\w{1,5})(?!\w))",
    re.IGNORECASE)
_RE_OF_A_RESET = re.compile(r"\s+(?:reset|change|recovery|rotation|update)\s+(?:" + _A_REQUEST + r"\s+){1,2}(?:number|no|id)(?:\s+(?:is|was))?\s*", re.IGNORECASE)
_RE_A_DEVICE = re.compile(r"nas|routers?|laptop|phone|camera|printer|(?:роутер|ноутбук|телефон|камер|принтер)\w{0,2}", re.IGNORECASE)
_RE_THE_DEVICE_IS = re.compile(r"(?<!\w)(?:new|old|нов\w{2}|стар\w{2})\s+(?:" + _RE_A_DEVICE.pattern + r")\s*(?:\s(?:is|это)|[—–])\s*\Z", re.IGNORECASE)
_RE_UNDER_A_DEVICE = re.compile(r"(?<!\w)(?:" + _RE_A_DEVICE.pattern + r"),\s(?:it\s+is|it['’]s|он|это)\s+\Z", re.IGNORECASE)
_RE_A_MODEL = re.compile(r"[A-Z]{2,3}\d{2,4}[A-Z]{0,2}")  # "WR841N", "AX3000"
_RE_A_LIMIT = re.compile(r"(?<!\w)(?:limit|cost|time-?out|attempts|retries|iterations|rounds|count)\s+(?:(?:was|is|were)\s+)?(?:set|changed|reset|updated|switched)\s+to\s+\Z",
                         re.IGNORECASE)
_RE_A_MONTH = re.compile(r"(?:jan|feb|mar|apr|may|june?|july?|aug|sep|oct|nov|dec)[a-z]{0,6}\d{2,4}", re.IGNORECASE)
_RE_DATE_DIGITS = re.compile(r"(?:19|20)\d\d(?:0\d|1[0-2])[0-3]\d")
_RE_ABOUT_THEM = re.compile(r"\s*(?:" + _ABOUT_PASSWORDS + r")(?!\w)", re.IGNORECASE)


def _sentence_end(text: str, start: int, stop: int) -> re.Match | None:
    for m in _RE_SENTENCE_ENDS.finditer(text, start, stop):
        if m.group() != "." or not _RE_SHORTENED.search(text[max(0, m.start() - 6):m.start()]):
            return m
    return None


def _unmarked(value: str) -> str:
    """*value* with its Latin letters as they are without marks, «Büro2026» as "Buro2026": the shapes of a password, a name
    and a key are told by plain letters."""
    if value.isascii():
        return value
    bare = "".join(c if "\u0400" <= c <= "\u04ff" else unicodedata.normalize("NFD", c)[0] for c in value)
    return bare.translate(_NO_MARKS)


_NO_MARKS = str.maketrans("ßøØłŁđĐıæÆœŒ", "soOlLdDiaAoO")


def _given_later(m: re.Match) -> bool:
    """Is the value of the secret _RE_LATER_WORD names given further on, in its sentence or in the next (see above)?"""
    text, start = m.string, m.end()
    stop = min(len(text), start + _LATER_SPAN)
    found = _RE_LATER_VALUE.search(text, start, stop)
    if found is None:
        return False
    ends = _sentence_end(text, start, stop)
    sentence = ends.end() if ends else stop
    while sentence < stop and text[sentence].isspace():  # blank lines are no sentence
        sentence += 1
    ends = _sentence_end(text, sentence, stop) if ends else None
    stop = ends.start() + 1 if ends else stop
    about = _RE_ABOUT_THEM.match(text, start) is not None
    while found is not None and found.start() < stop:
        value, at = _unmarked(found.group().rstrip("!?")), found.start()
        lead = text[max(start, at - 60):at]
        if value and at > start and _a_secret_there(m, found, value, lead, sentence, about) and not _of_something_else(m, found, value, lead):
            return True
        found = _RE_LATER_VALUE.search(text, found.end(), stop)
    return False


def _of_something_else(m: re.Match, found: re.Match, value: str, lead: str) -> bool:
    """A product, a manager, a standard, a public address is not the secret wherever it stands; nor is the id, the number or the
    model of something, named right before it, "…, the client id is 1a2b…", «…, модель замка: YSV250DB1», "room 1204". Only of a
    shape that such a number has: «…, логин Zx9abcd77» is the password still, and so is any value after "it is" (review by Fable)."""
    if _RE_PRODUCT.fullmatch(value) or _RE_A_MANAGER_ITSELF.fullmatch(value) or _RE_TECH_LABEL.fullmatch(value) or _RE_PUBLIC_ADDRESS.fullmatch(value):
        return True
    text = found.string
    if value.isdigit() and (_RE_A_DOOR.search(lead) or _RE_A_LIMIT.search(lead)):
        return True
    gives = _RE_GIVES_IT.search(lead)
    if _RE_A_MODEL.fullmatch(value) and _RE_UNDER_A_DEVICE.search(lead) or _RE_THE_DEVICE_IS.search(lead):
        return True  # "is under the router, it is WR841N", "…, the new NAS is DS923plusX"
    if _RE_LOWER_KEY.fullmatch(value) and _RE_AN_ID_IS.search(lead):
        return True
    tracked = _tracks_a_request(m, found, value, lead)
    if tracked is not None:
        return tracked
    if gives:
        return False
    said = lead.rstrip(" \t:=：([\"'«“„`—–-")
    brought = lead[len(said):].strip()
    before = re.search(r"([^\W\d_]+)\.?\Z", said)
    if before and _RE_ANOTHER_ID.fullmatch(before.group(1)) and (not brought or _RE_ID_WORD.fullmatch(before.group(1)) and _RE_HEX_SHA.fullmatch(value)):
        return True
    if _RE_MIXED.fullmatch(value) and not _RE_A_NAME.fullmatch(value):  # "on the xR500Nighthawk router"
        after = re.match(r"\s+([^\W\d_]+)", text[found.end():found.end() + 24])
        return bool(not brought and after and _RE_A_DEVICE.fullmatch(after.group(1)) and re.search(r"(?<!\w)(?:the|an?|my|our)\s+\Z", lead))
    if m.group("key") or m.group("key_zh"):
        return False
    parts = re.split(r"[,;，]|[.!?(—–]\s|\n", said)
    clause = re.findall(r"\w+", parts[-1])
    if clause and _RE_A_NUMBER_OF.fullmatch(clause[-1]) and _RE_NOTHING_BUT_A_DASH.fullmatch(
            text, m.end(), max(m.end(), found.start() - len(lead) + len(said) - len(parts[-1].lstrip()))) \
            and not _RE_RESET_THE.search(text, max(0, m.start() - 60), m.start()):
        return False  # "The gate PIN — the order: 482190", «Пин-код — номер заказа: 482190»: that is what the secret is
    return bool(brought) and len(parts) > 1 and 0 < len(clause) <= 4 and bool(
        _RE_LABEL.fullmatch(clause[-1]) and clause[0].lower() not in ("in", "on", "for", "at", "в", "во", "на", "для", "по")
        or len(clause) == 2 and re.fullmatch(r"id|модел\w|model", clause[0], re.IGNORECASE))


def _tracks_a_request(m: re.Match, found: re.Match, value: str, lead: str) -> bool | None:
    """Is *value* the number of a ticket or a request, named right before it as such (_RE_TRACKED)? False when that number is what
    the secret itself is, «Пин-код — номер заявки: 482190»; None when nothing here tells."""
    text, label = m.string, _RE_TRACKED.search(lead)
    if label is None or not _RE_TRACKED_VALUE.fullmatch(value):
        return None
    start, until = m.end(), found.start() - len(lead) + label.start()
    was_reset = _RE_RESET_THE.search(text, max(0, m.start() - 60), m.start())
    if _RE_IS_THE_SECRET.match(text, found.end()):
        return False
    if _RE_NOTHING_BUT_A_DASH.fullmatch(text, start, until):
        return None if was_reset else False  # «Я сменил пин-код — номер заявки: 482190» may be either
    if _RE_A_RESET.match(text, start, until) or _RE_WAS_RESET.match(text, start, until) \
            or was_reset and _RE_THEN.match(text, start, until):
        return True
    return None


def _a_secret_there(m: re.Match, found: re.Match, value: str, lead: str, sentence: int, about: bool) -> bool:
    """_given_later for one *value*, with the text before it in *lead*; *sentence* is where the next sentence begins, *about*: a
    word after the secret's name says that it is about passwords, "password manager", «менеджер …»."""
    text, at = m.string, found.start()
    mixed, named = _RE_MIXED.fullmatch(value) is not None, _RE_A_NAME.fullmatch(value) is not None
    key, pin = bool(m.group("key") or m.group("key_zh")), bool(m.group("pin") or m.group("pin_zh"))
    if pin and not re.fullmatch(r"\d{4}|\d{6}", value) or key and len(value) < 8 or not pin and len(value) < 4:
        return False  # no such secret, however it is brought in: what comes next costs more
    gives, brings = _RE_GIVES_IT.search(lead) or (None if named else _RE_MAY_GIVE_IT.search(lead)), _RE_BRINGS_IN.search(lead)
    by = brings.group("by").strip(" ") if brings else ""
    colon = by in (":", "：")
    if at >= sentence:  # there it is given at once, or after a few words, "Just in case: …", "By the way, it's …", «Вот он: …»
        before = text[sentence:max(sentence, at - len(lead) + gives.start()) if gives else at]
        words = len(re.findall(r"\w+", before))
        if words and (words > 7 or named and not _RE_LEADS_TO_IT.search(before) or not gives and not (colon and "," not in before and (words <= 3 or mixed))):
            return False
    alone = _RE_CLAUSE_ENDS_THERE.match(text, found.end()) is not None or bool(gives and _RE_HOLDS_FOR.match(text, found.end()))
    if pin:
        return bool(gives or by) and alone and (bool(gives) or not _RE_YEAR.fullmatch(value))
    if _RE_JOINED.match(value):
        return alone and bool(gives or colon and "/" not in value) and _given_with_care(value, bool(gives), key)
    if key:
        issued = mixed and not named or bool(_RE_LOWER_KEY.fullmatch(value)) and (bool(gives) or len(value) >= 16 or len(_RE_RUNS.findall(value)) >= 5)
        if not issued or _RE_PUBLIC.search(text, max(0, m.start() - 16), m.start()) or _RE_TELLS_APART.search(text, m.end(), at):
            return False
        # with nothing to bring it in, only after where it is kept: «Ключ документа a1b2…» is the document's id (_a_key_to_nothing)
        return len(value) >= (8 if gives else 10 if by else 16) and bool(gives or by or _RE_KEPT.search(text, m.end(), at))
    if mixed and not named or len(value) >= 8 and re.search(r"(?!\A)[!#$%^&*+=~?@]" if gives or by else r"[!#$%^&*+=~?]", value) and re.search(r"[A-Za-z]", value):
        return bool(gives or by) or not about
    if about or not alone:
        return False
    if value.isdigit():
        if _RE_YEAR.fullmatch(value) or _RE_DATE_DIGITS.fullmatch(value):
            return False
        if gives:  # «это 1204» is as often a room
            return (6 if "это" in gives.group().lower() else 4) <= len(value) <= 16
        return 6 <= len(value) <= 9 if colon else len(value) == 8 and by in ("(", "—", "–", "-")
    if not re.search(r"[A-Za-z]", value) or len(value) < (6 if gives or colon else 8):
        return False
    if gives:
        return True
    words = re.findall(r"[^\W\d_]+", lead)
    if not by or _RE_A_MONTH.fullmatch(value) or words and (_RE_HAS_A_LABEL if named else _RE_LOWER_LABEL).fullmatch(words[-1]):
        return False
    return by not in ("(", "（", "[", ",", ";", "，") if named else True


def _given_with_care(value: str, gives: bool, key: bool) -> bool:
    """Is a value joined by hyphens, dots or slashes, "Zx9-abcd77", "kotik-2019", or in Cyrillic, «Котик2019», a password, where a colon
    or "it is" (*gives*) brings it in? Not a version, a host, a date, a model or a size: "2.7.9-beta1", "GPT-5.4-mini", "12-character"."""
    if _names_a_thing(value) or _RE_DOCUMENT.fullmatch(value):
        return False
    if re.search(r"[А-Яа-яЁё]", value):
        return not key and len(value) >= 6 and (gives and re.fullmatch(r"[А-Яа-яЁё]+\d{2,}", value) or re.fullmatch(r"[А-Яа-яЁё]{3,}\d{4,}", value)) is not None
    if _RE_IN_GROUPS.fullmatch(value):
        return gives and not key
    if any(re.search(r"[a-z]", part) and re.search(r"[A-Z]", part) and re.search(r"\d", part) and not _RE_A_NAME.fullmatch(part)
           for part in re.split(r"[./-]", value)):
        return len(value) >= (10 if key else 8)
    return gives and not key and len(value) >= 8 and re.fullmatch(r"(?=.*[a-z])[A-Za-z]{3,}(?:[.-][A-Za-z]{3,})*[.-]\d{4,}", value) is not None


def _said_in_a_sentence(text: str, folded: str | None) -> str | None:
    """The name of a secret whose value follows it in a sentence with no separator, or of a bank card's number or code."""
    # One look for the names, remembered for the patterns after the first: a look for each of the four read a megabyte of
    # prose four times (Codex review of hermes-dreaming#90). It goes on only while a pattern asks: an answer at the start
    # leaves the rest unread.
    look, seen = _starts(_RE_SAID_START, folded) if folded is not None else iter(()), []

    def starting(names):
        at = 0
        while at < len(seen) or (more := next(look, None)) is not None:
            if at == len(seen):
                seen.append(more)
            if folded.startswith(names, seen[at]):
                yield seen[at]
            at += 1

    def found(rx, *names):
        return rx.finditer(text) if folded is None else _matches(rx, text, starting(names))

    def whose(m) -> bool:
        return not any(_RE_NOT_WHOSE.fullmatch(w) for w in (m.group("whose") or "").split())

    for m in found(_RE_SAID_PASSWORD, "парол", "pass", "pwd"):
        hangs = any(_RE_HANGS_ON.fullmatch(w) for w in m.group("whose").split())
        if (whose(m) and not hangs or _said_what_it_became(m)) and _typed_as_a_password(m) and not _names_something_else(m) \
                and not _is_kept_there(m) \
                and not (_RE_OF_A_RESET.fullmatch(m.group("whose")) and not _RE_IS_THE_SECRET.match(m.string, m.end("value"))):
            return m.group("word")
    for m in found(_RE_SAID_KEY, "токен", "ключ", "секрет", "token", "access", "api", "secret"):
        value = m.group("value")
        # words, numbers and dates joined by hyphens are a name: "claude-3-5-Sonnet-20241022", "Release-2024-12-Windows"
        issued = (_RE_ISSUED_KEY if re.search(r"[-_]", value) else _RE_MIXED).search(value) \
            or re.fullmatch(r"(?=(?:[a-z]*\d){4})[a-z0-9]{20,}", value)
        words = m.group("whose").split()
        given = ":" in m.group("sep") or "=" in m.group("sep")  # given outright: «Токен бота записан: AbC123…»
        if issued and (whose(m) or given and not (words and _RE_ID_WORD.fullmatch(words[-1]))) and not _a_key_to_nothing(m):
            return m.group("word")
    for m in found(_RE_SAID_PIN, "пин", "pin"):
        of_a_card, value = _RE_HAS_A_PIN.search(m.group("whose")), m.group("value")
        # a year or six digits (an Indian postal code is a "PIN code" too) only for what has a PIN
        if whose(m) and (of_a_card or len(value) == 4 and not _RE_YEAR.fullmatch(value)):
            return m.group("word")
    for m in found(_RE_CARD_CODE, "cvv", "cvc"):
        if whose(m):
            return m.group("word")
    for m in found(_RE_LATER_WORD, *_LATER_STARTS):
        if _given_later(m):
            return m.group("word") or m.group("word_zh")
    for m in _RE_CARD_NUMBER.finditer(text):
        if _is_a_card(m):
            return "card number"
    return None


# A login and its password written as a pair after "credentials", up to four words between: "The staging credentials:
# admin/Hunter22x", "creds for the wiki are lena:Hunter22x"; or right after it, "the credentials admin/Hunter22x"; in
# quotes, brackets or Markdown too (2026-12-23). The word alone is no credential word like "password": what follows it is
# as often where they are, what kind, or somebody's qualifications, so only a pair counts, and only when its second part
# is a password (_pairs_a_password).
_RE_LOGIN_PAIR = re.compile(
    _EDGE_START + r"(?P<word>credentials?|creds)" + _EDGE_END + r"[*_]{0,2}(?:(?:[ \t]{1,3}[^\s:=：＝]{1,40}){0,4}?"
    r"(?:\s{0,3}[:=：＝]|\s{1,3}(?:(?:is|are|was|were)(?=\s)|[—–-](?=\s)))|(?P<bare>(?=\s)))"
    r"[\s*\"'«“„`(\[<]{0,6}(?P<login>\w[\w.@+-]{0,63})[\"'`]?(?:\s{0,2}/\s{0,2}|\s?:\s?)[\"'`]?(?P<value>\S{4,64})",
    re.IGNORECASE)
_LOGIN_PAIR_STARTS = ("credential", "creds")
_RE_LOGIN_PAIR_START = _starts_pattern(_LOGIN_PAIR_STARTS)
# The same pair after what it opens or whose it is: «Доступ к серверу: admin/Summer2024», «Учётка vera/Kitty2019», "Login:
# admin/Summer2024" (2026-12-23). With no separator plain words may stand between, «Доступ к серверу admin/Summer2024», and
# after one up to three: «Доступы: CRM vera/Kitty2019», «Доступы:\n- сервер: admin/Summer2024».
# The words for an access, an account and a login in the languages of the screen (_CREDENTIAL_NAMES) and in Ukrainian (2026-12-23
# English and Russian, the rest 2027-01-01). German joins what it opens to the word, «Serverzugang», «Benutzerkonto»; the
# scripts of _ACCOUNT_OTHER write it with no space, «服务器账号», so their words are held to no edge.
_ACCOUNT_WORD = (
    _EDGE_START + r"(?<![^\W\d_])(?:доступ(?:а|у|ом|е|ы|ов)?|уч[её]тк(?:а|и|у|ой|е)|уч[её]тн(?:ая|ой|ую|ые|ых)[ \t]{1,3}(?:запис\w{1,3}|данны\w)"
    r"|кред(?:ы|ов|ами)|аккаунт(?:а|у|ом|е|ы|ов)?|логин(?:а|у|ом|е|ы)?|входа?|logins?|access|accounts?"
    r"|доступи|обліков(?:ий|ого|і|их)[ \t]{1,3}(?:запис\w{0,3}|дан\w{1,2})|акаунт(?:а|у|ом|и|ів)?|логін(?:а|у|ом|и)?|вхід|входу"  # uk
    r"|zug[äa]nge|anmeldung|anmeldedaten"  # de
    r"|accesos?|cuentas?|credenciales|acc[èe]s|comptes?|identifiants?|connexion"  # es, fr
    r"|acessos?|contas?|credenciais|access[oi]|credenziali"  # pt, it
    r"|toegang|inlog(?:gegevens)?|dost[ęe]p(?:u|y|em)?|kont(?:a|em|u)|logowani[ae]"  # nl, pl
    r"|eri[şs]im(?:i|ler)?|giri[şs](?:i|ler)?|hesap(?![ \t]+makine)|hesab[ıi]|akses|akun)(?!\w)"  # tr, id
    r"|(?<!_)(?:zugang(?:sdaten)?|konto|konten)(?!\w)")
_ACCOUNT_OTHER = (
    r"账号|帳號|帐号|账户|帳戶|登录|登錄|登入|アカウント|ログイン|アクセス|계정|로그인|บัญชี|เข้าสู่ระบบ|खाता|खाते|अकाउंट|लॉगिन|অ্যাকাউন্ট|লগইন"
    r"|حساب|تسجيل\s+الدخول")
# after the last of the words around it: a separator and up to three words more, or none
_PAIR_SEPARATOR = (r"(?:\s{0,3}[:=：＝]|\s{1,3}(?:(?:is|are|was|were|это)(?=\s)|[—–-](?=\s)))(?:\s{1,3}[^\s/]{1,40}){0,3}?")
# A login and its password
_A_LOGIN_THEN = r"(?P<login>[+\w][\w.@+-]{0,63})[\"'`]?(?:\s{0,2}/\s{0,2}|\s?[:：](?:\s(?!\w[\w.@+-]{0,63}"
_THEN_A_VALUE = r")|(?=\S)))[\"'`]?(?P<value>\S{4,64})"
_PAIR_ITSELF = _A_LOGIN_THEN + r"/" + _THEN_A_VALUE
# The other reading of two words with a colon and a space, tried when the first is no password: in «сервер: vera / …» and
# «сервер: vera:…» the next two are the pair. Never the only one: in «Логин: admin: qwerty123 / …» the first two are.
_PAIR_A_WORD_ON = _A_LOGIN_THEN + r"(?:\s{0,2}/|[:：]\S)" + _THEN_A_VALUE
_PAIR_OPENS = r"[\s*\"'«“„`(\[<]{0,6}"
_ACCOUNT_OPENS = (
    r"(?P<word>" + _ACCOUNT_WORD + r")[*_]{0,2}(?:(?:[ \t]{1,3}[^\s:=：＝/]{1,40}){0,4}?" + _PAIR_SEPARATOR
    + r"|(?P<bare>(?:[ \t]{1,3}[^\W\d_]{1,24}){0,4}?(?=\s)))" + _PAIR_OPENS)
_ACCOUNT_OTHER_OPENS = (
    r"(?P<word>" + _ACCOUNT_OTHER + r")[^\s:=：＝/A-Za-z0-9]{0,16}(?:(?:[ \t]{1,3}[^\s:=：＝/]{1,40}){0,4}?" + _PAIR_SEPARATOR
    + r"|(?P<bare>(?:[ \t]{1,3}[^\s:=：＝/A-Za-z0-9]{1,24}){0,4}?(?=[\sA-Za-z])))" + _PAIR_OPENS)
_RE_ACCOUNT_PAIR = re.compile(_ACCOUNT_OPENS + _PAIR_ITSELF, re.IGNORECASE)
_RE_ACCOUNT_PAIR_OTHER = re.compile(_ACCOUNT_OTHER_OPENS + _PAIR_ITSELF, re.IGNORECASE)
_RE_ACCOUNT_A_WORD_ON = re.compile(_ACCOUNT_OPENS + _PAIR_A_WORD_ON, re.IGNORECASE)
_RE_ACCOUNT_OTHER_A_WORD_ON = re.compile(_ACCOUNT_OTHER_OPENS + _PAIR_A_WORD_ON, re.IGNORECASE)
_ACCOUNT_PAIR_STARTS = (
    "доступ", "учетк", "учётк", "учетн", "учётн", "креды", "кредов", "кредам", "аккаунт", "логин", "вход", "login", "access", "account",
    "обліков", "акаунт", "логін", "вхід", "zugang", "zugänge", "zugange", "anmeld", "konto", "konten", "acceso", "cuenta", "credencia", "accès",
    "acces", "compte", "identifiant", "connexion", "acesso", "conta", "credenziali", "toegang", "inlog", "dostęp", "dostep", "konta", "kontem",
    "kontu", "logowani", "erişim", "erisim", "giriş", "giris", "hesap", "hesab", "akses", "akun")
_ACCOUNT_PAIR_OTHER_STARTS = (
    "账号", "帳號", "帐号", "账户", "帳戶", "登录", "登錄", "登入", "アカウント", "ログイン", "アクセス", "계정", "로그인", "บัญชี", "เข้าสู่ระบบ", "खाता", "खाते",
    "अकाउंट", "लॉगिन", "অ্যাকাউন্ট", "লগইন", "حساب", "تسجيل")
_RE_ACCOUNT_PAIR_START = _starts_pattern(_ACCOUNT_PAIR_STARTS)
_RE_ACCOUNT_PAIR_OTHER_START = _starts_pattern(_ACCOUNT_PAIR_OTHER_STARTS)
# What the pair is judged by (_opens_an_account). The word that names a login or an account's record itself, the nearest
_RE_A_LOGIN = re.compile(
    r"(?<!\w)(?:уч[её]тк|уч[её]тн|кред(?:ы|ов|ами)|логин|login|обліков|логін|zugangsdaten|anmeldedaten|credencia|credenzial|identifiant|inlog|logowani)\w*"
    r"|登录|登錄|登入|ログイン|로그인|เข้าสู่ระบบ|लॉगिन|লগইন|تسجيل", re.IGNORECASE)
# What is written with a slash itself, "owner/Name2025", as whole words: a folder, a repository, a model, a branch; or a choice
# of two, "Account types: Basic/Premium2024"
_RE_A_FOLDER = re.compile(r"(?<!\w)(?:папк\w{1,3}|каталог\w{0,2}|директори\w{1,2}|пут[ьи]|folders?|director(?:y|ies)|path)(?!\w)", re.IGNORECASE)
_RE_HAS_A_PATH = re.compile(
    _RE_A_FOLDER.pattern + r"|(?<!\w)(?:файл\w{0,2}|files?(?![ \t]+(?:server|share|storage))|репозитори\w{1,3}|репо|ветк\w{1,2}|модел\w{1,3}|образ\w{0,2}|пакет\w{0,2}|repo(?:sitory)?|branch|model|image"
    r"|package|page|типы?|виды?|способы?|уров(?:ень|ни)|тарифы?|types?|methods?|levels?|plans?|options?|kinds?|logs?)(?!\w)", re.IGNORECASE)
# The same in the other languages; not after a server, «Identifiants du serveur de fichiers»
_A_PATH_ABROAD = (
    r"(?<!\w)(?:ordner\w{0,2}|verzeichnis\w{0,3}|datei(?:en)?|carpetas?|archivos?|repositori\w{1,2}|dossiers?|fichiers?|d[ée]p[ôo]ts?|pastas?|arquivos?"
    r"|reposit[óo]rios?|cartell[ae]|mapp?en?|bestand(?:en)?|folder\w{0,3}|katalog\w{0,3}|plik\w{0,3}|repozytori\w{1,3}|klas[öo]r\w{0,3}|dosya\w{0,3}|berkas"
    r"|тек(?:а|и|у|ою)|репозиторі\w{1,3}|гілк\w{1,2})(?!\w)"
    r"|文件(?!服)|資料夾|目录|目錄|仓库|倉庫|分支|フォルダ|ファイル(?!サ)|リポジトリ|ブランチ|폴더|파일(?!\s?서버)|저장소|브랜치|โฟลเดอร์|ไฟล์|फ़ोल्डर|फोल्डर|ফোল্ডার|مجلد|مستودع")
_RE_A_PATH_ABROAD = re.compile(_A_PATH_ABROAD, re.IGNORECASE)
# Turkish and the scripts of _ACCOUNT_OTHER say what is opened right before the word: «Klasöre erişim: …», «文件夹的账号: …»; so does a
# German word joined with it, «Ordnerzugang: …». A file
# further off is no such thing, «Datei hochgeladen – Login: …», and in the other languages it stands after the word (2027-01-02).
_RE_OPENED_BEFORE = re.compile(r"(?:eri[şs]im|giri[şs]|hesa[pb])\w*|" + _ACCOUNT_OTHER, re.IGNORECASE)
_RE_A_PATH_RIGHT_BEFORE = re.compile(r"(?:" + _A_PATH_ABROAD + r")夹?\s?(?:的|へ?の|의|का|की|के)?\s{0,3}\Z", re.IGNORECASE)
_RE_WEB_NAME = re.compile(r"[\w-]+(?:\.[\w-]+)*\.[a-z]{2,24}", re.IGNORECASE)  # "t.me", "status.example.com"
_RE_WEB_ZONE = re.compile(r"\.(?:com|net|org|info|io|me|ru|su|рф|club|online|app|dev|site|work|co|ai|ua|kz|by|th|de|fr|uk|eu|us|biz|pro|shop|store|tech"
                          r"|technology|cloud|digital|blog|page|link|team|studio|design|media|news|space|world|group|network)\Z", re.IGNORECASE)
# No one's login: a way in, a right, a plan, a folder, «Доступ к серверу: vpn/WireGuard2024», "Access: read/Write2024"
_RE_NO_LOGIN = re.compile(
    r"vpn|ssh|s?ftp|rdp|vnc|smb|https?|api|sso|saml|ldap|oauth\d?|wi-?fi|lan|web|google|apple|telegram|github|gitlab|microsoft|icloud"
    r"|read|write|edit|view|free|family|personal|basic|premium|pro|docs?|src|configs?|apps?|libs?|bin|home|var|etc|scripts?|plans?|notes?"
    r"|feature|fix|release|main|master|dev|prod|stage|staging|office|workspace|tenant|openai|anthropic|nginx", re.IGNORECASE)
# Where names are written with a slash as well, "vera/project2024": a service called so, «Логин на GitHub», «Доступ к Notion», or a project;
# not a heading's words, "Login Details For The Club"
_RE_A_SERVICE = re.compile(r"(?<!\w)(?:(?-i:(?!(?:Details|Data|For|To|The)\b)[A-Z][a-z]+(?:[A-Z][a-z]*)*)|github|gitlab|instagram|telegram|skype|проект\w{0,2}|projects?)(?!\w)",
                           re.IGNORECASE)
# What is signed in to with a login and a password, whatever it is called and whose it is: «Доступ к серверу Hetzner», "Access to
# the project server", "Login zum Server"; not where a project is, «Доступ к проекту на сервере»
_RE_SIGNED_IN_TO = re.compile(r"(?<!\w)(?:сервер\w{0,3}|servers?|servidor(?:es)?|serveurs?|serwer\w{0,3}|crm|црм|vpn|роутер\w{0,3}|routers?|хостинг\w{0,2}"
                              r"|hosting|админк\w{1,3}|почт\w{1,3}|пошт\w{1,2}|e?mail|correo|poczt\w{1,2}|messagerie|sunucu\w{0,3})(?!\w)"
                              r"|服务器|伺服器|サーバー?|서버|เซิร์ฟเวอร์|सर्वर|সার্ভার|خادم|سيرفر", re.IGNORECASE)
_RE_STANDS_ON = re.compile(r"(?<!\w)(?:на|on)[ \t]+(?:the[ \t]+)?\Z", re.IGNORECASE)
# A project and a repository after "Login" or "Account" in other languages, where a capital has not told them (_RE_A_SERVICE)
_RE_PROJECT_ABROAD = re.compile(r"(?<!\w)(?:proyectos?|projetos?|progett[oi]|projets?|proje(?:kt\w{0,3}|ye|si)?|proyek|repositori\w{1,2}|repositório|dépôt)(?!\w)",
                                re.IGNORECASE)
_RE_PLAIN_LOGIN = re.compile(r"[a-z][a-z0-9._+-]*|\+?\d{5,}")  # a small letter first, or a phone or an account's number
# A thing's name: Shop2025App, Stage2Prod, Premium4K, CRMShop2Prod. Words with a capital, or in capitals, two letters and more. A run
# of capitals is read in one way only: all of it, or all but the last, which begins the next word. Were "ABCD" also "AB" and
# "CD", 60 capitals would take hours.
_RE_TITLED = re.compile(r"(?:(?:(?:[A-Z]{2,})?[A-Z][a-z]+)+(?:[A-Z]{2,})?|[A-Z]{2,})(?P<number>\d{1,4})(?:[A-Z][A-Za-z]+|[A-Z]\d{1,2}|K)")
_RE_A_WAY = re.compile(r"(?<!\w)(?:через|на|в|во|для|по|с|via|with|on|in|for|by|through)(?!\w)", re.IGNORECASE)
_RE_PAIR_SIGN = re.compile(r"[/:：]")


def _before_a_pair(text: str, starts):
    """Those of *starts* (ascending) with "/" or ":" close enough after them for _RE_ACCOUNT_PAIR: «учётка» and «доступ» are
    words of plain prose, and the pattern is not tried where it cannot match."""
    sign = -1
    for start in starts:
        if sign < start:
            m = _RE_PAIR_SIGN.search(text, start)
            if m is None:
                return
            sign = m.start()
        if sign - start <= 320:
            yield start
# Accounts called so everywhere: after one of them a weak password is a password too ("root/123456", "user/hunter2")
_RE_ACCOUNT = re.compile(r"admin(?:istrator)?|root|user(?:name)?|login|guest|test|demo|sa|postgres|админ", re.IGNORECASE)
_RE_NAME = re.compile(r"[a-z]+(?:_[a-z]+)+|[A-Z]+(?:_[A-Z]+)+")  # client_secret, DB_PASS
_RE_QUALIFICATION = re.compile(r"[A-Z0-9]{2,}|[BM](?:Sc|Ed)|PhD|[A-Z][a-z]+\d+")
# and with its year or level: an abbreviation first, or a word on both sides of a small number, "SOC2Type2", "MSc2019Physics",
# "Prince2Practitioner"; "KittyCat2019" after a login in capitals is a password (Codex review of #57)
_RE_QUALIFICATION_AND_LEVEL = re.compile(r"(?:[A-Z]{3,}|[BM](?:Sc|Ed)|PhD)\d{1,4}[A-Z][a-z]{2,}\d{0,2}|[A-Z][a-z]{2,}\d{1,2}[A-Z][a-z]{2,}")


def _pairs_a_password(pair: re.Match) -> bool:
    """Is the second part of a pair after "credentials" (_RE_LOGIN_PAIR) a password? After an account's usual name,
    whatever looks like one, but for a placeholder, a reference and a name ("admin/<password>", "user:$DB_PASS",
    "user:client_secret"). After any other word only letters of both cases with a digit, eight and more: "SOC2/ISO27001",
    "vault/prod2", "localhost:8080", "ssh:id_ed25519" and "May/2027" are no login; nor is a path, a file or an address
    ("C:\\Users\\Lena2", "config/Prod2026.json", "owner:Lena2@example.com"), nor two qualifications in either order, both
    written as such are ("MBA/CFA2019Level3", "ISO27001/SOC2Type2")."""
    raw = _value(pair.group("value"))
    if _is_reference(raw, assigned=False):
        return False
    value = raw.strip("<>[]{}()*" + _VALUE_EDGE)
    if _RE_ACCOUNT.fullmatch(pair.group("login")):
        if pair.group("bare") is None and "/" not in value:
            return _looks_like_a_secret(value, assigned=True) and not _RE_NAME.fullmatch(value)
        return bool(_RE_MIXED.fullmatch(value))
    if _RE_QUALIFICATION.fullmatch(pair.group("login")) and _RE_QUALIFICATION_AND_LEVEL.fullmatch(value) \
            and "/" in pair.string[pair.end("login"):pair.start("value")]:
        return False
    return bool(_RE_MIXED.fullmatch(value)) and not (
        re.search(r"[/\\]", value) or _RE_EMAIL.fullmatch(value) or _RE_FILE_NAME.fullmatch(value)
        or _RE_KEY_FILE_NAME.fullmatch(value))


def _opens_an_account(pair: re.Match) -> bool:
    """Is what _RE_ACCOUNT_PAIR found a login and its password? Both parts are judged. The first: an account's usual name, a
    mail, a small letter first or a long number, «Доступ в CRM: vera/Kitty2019»; a capital only after a word that names a login
    itself, «Учётка Vera/Kitty2019», with no way in before it, «Логин через Google/Windows2024». «Доступ к серверу:
    VPN/WireGuard2024» is two ways in, "t.me/VeraClub2024" an address, «репозиторий acme/Shop2025» a repository. The second:
    typed like a password. Words with a number between them, Kitty7Cat, are one too, but for a thing's name, Shop2025App,
    after a project or a service called by its name: «Доступ к проекту: acme/Stage2Prod»."""
    login, value = pair.group("login"), _value(pair.group("value")).strip("<>[]{}()*" + _VALUE_EDGE)
    between = pair.string[pair.start():pair.start("login")]
    usual, names_a_login = _RE_ACCOUNT.fullmatch(login), _RE_A_LOGIN.search(between)
    # what it is a login to, after the word itself: "Login" and "Access" open a sentence with a capital
    signed_in = _RE_SIGNED_IN_TO.search(between)
    service = _RE_A_SERVICE.search(between, pair.end("word") - pair.start())
    if service and signed_in and not _RE_STANDS_ON.search(between[service.end():signed_in.start()]):
        service = None
    abroad = _RE_PROJECT_ABROAD.search(between)
    if abroad and signed_in and signed_in.start() < abroad.start():  # "al servidor del proyecto", not "al proyecto en el servidor"
        abroad = None
    titled, plain = _RE_TITLED.fullmatch(value), _RE_PLAIN_LOGIN.fullmatch(login)
    given = names_a_login and pair.group("bare") is None  # «Логин: …», the login itself after a separator
    if _is_reference(_value(pair.group("value")), assigned=False) or _RE_NO_LOGIN.fullmatch(login) and not (
            given and _RE_MIXED.fullmatch(value) and not (titled and (service or not plain))) \
            or (_RE_A_FOLDER if usual else _RE_HAS_A_PATH).search(between):
        return False
    if not usual and not names_a_login:  # «Login zum Ordner: …» is a login, whatever it opens
        path = _RE_A_PATH_ABROAD.search(between)
        if path and not (signed_in and signed_in.start() < path.start()):
            return False
        if _RE_OPENED_BEFORE.fullmatch(pair.group("word")) or pair.string[max(0, pair.start() - 1):pair.start()].isalpha():
            ahead = re.split(r"[\n,.;:!?，。；：！？]", pair.string[max(0, pair.start() - 24):pair.start()])[-1]
            if _RE_A_PATH_RIGHT_BEFORE.search(ahead) and not _RE_SIGNED_IN_TO.search(ahead):
                return False
    if usual:  # «admin/qwerty123», «root/123456»; not a role, «user/read-only»
        if "/" in pair.string[pair.end("login"):pair.start("value")]:
            value = value.split("/")[0]  # «admin/Summer2024/2FA»
        return (len(value) >= 6 or bool(re.fullmatch(r"(?=.*[A-Z])(?=.*[a-z])\S{5}", value))) and bool(re.search(r"[\d!#$%^&*]", value)) and not _RE_NAME.fullmatch(value) \
            and "/" not in value and _looks_like_a_secret(value, assigned=True)
    mail = _RE_EMAIL.fullmatch(login)
    if not mail:
        if _RE_WEB_NAME.fullmatch(login) and _RE_WEB_ZONE.search(login):  # not «vera.petrov»
            return False
        # a thing's name, «Доступ к Notion: workspace/Team2024Hub», «Учётная запись Microsoft/Office365Home»
        if titled and (service or not plain and not given or abroad and len(titled.group("number")) < 4):
            return False
        if not plain and (
                not names_a_login or not login.isascii() or pair.group("bare") and _RE_A_WAY.search(pair.group("bare"))):
            return False
    if names_a_login and not service and (mail or plain) and re.fullmatch(r"[a-z]{3,}\d{3,}[!#$%^&*]?", value) and len(value) >= 8:
        return True  # «Учётка в CRM: vera/kotik2019»
    return not _RE_PRODUCT.fullmatch(value) and _pairs_a_password(pair)


# An item of a list with such a pair, «- сервер: vera / Kitty2019» (2027-01-01). Each is read with the list's heading,
# «Доступы:»: the pattern above reads the first item only.
_MARK = r"(?:[-–—*•·+]|\d{1,2}[.)])[ \t]{1,3}"
_RE_LISTED_PAIR = re.compile(
    r"^[ \t]{0,12}(?:" + _MARK + r")?(?:[*_]{0,2}(?P<label>[^\W\d_][^\s:=：＝/*]{0,40}(?:[ \t]{1,3}[^\s:=：＝/*]{1,40}){0,3}?)[*_]{0,2}"
    r"(?:[ \t]{0,3}[:=：＝][*_]{0,2}|[ \t]{1,3}[—–-](?=[ \t]))[ \t]{0,3})?[*\"'«“„`(\[<]{0,4}(?P<pair>" + _PAIR_ITSELF + r")", re.IGNORECASE | re.MULTILINE)
_RE_AN_ITEM = re.compile(r"[ \t]*(?:" + _MARK + r"|[^\n:：]{1,80}[:：][ \t]*\S|\Z)")  # or an empty line
_RE_ACCOUNT_HEADING = re.compile(r"(?P<word>" + _ACCOUNT_WORD + r"|" + _ACCOUNT_OTHER + r")|" + _EDGE_START + r"(?:credentials?|creds)" + _EDGE_END, re.IGNORECASE)
# With no such heading the item says what is signed in to itself
_RE_A_WAY_IN = re.compile(_RE_SIGNED_IN_TO.pattern + r"|(?<!\w)(?:wi-?fi|вай-?фай|nas|ssh|s?ftp|rdp)(?!\w)", re.IGNORECASE)
# and what stands before the slash may be a folder there, a country or who made it: «сервер: backups/Photos2024», «VPN: kz/Almaty2024»,
# «роутер: tp-link / ArcherC80»
_RE_NOT_WHO = re.compile(
    r"[a-z]{2}|inbox|outbox|archive|backups?|data|photos?|media|files?|uploads?|downloads?|www|logs?|public|static|shared?|images?|videos?|music"
    r"|tp-?link|asus|keenetic|mikrotik|xiaomi|huawei|netgear|zyxel|d-?link|cisco|ubiquiti|synology|qnap|hetzner|ovh|aws|azure|digitalocean|vultr|linode"
    r"|contabo|selectel|timeweb|beget|ubuntu|debian|centos|fedora|alpine|windows|linux|apache|docker|bitrix|amocrm|hubspot|salesforce|outlook|gmail|yandex", re.IGNORECASE)


def _list_heading(text: str, start: int) -> str | None:
    """The heading of the list whose item begins at *start*, if it speaks of accesses: the nearest line above that is no
    item, thirty at most; it ends in a colon or is a few words, not a sentence."""
    for _ in range(30):
        if start <= 0:
            return None
        before = text.rfind("\n", 0, start - 1) + 1
        line = text[before:min(start - 1, before + 160)].strip()
        start = before
        if line and not _RE_AN_ITEM.match(line):
            if line[-1] not in ":：" and (line[-1] in ".!?。" or len(line.split()) > 6):
                return None
            return line if _RE_ACCOUNT_HEADING.search(line) else None
    return None


def _listed_account(text: str) -> str | None:
    """The word for an access of a list that has a login with its password among its items, or what the item opens; None
    when there is none. Judged as the same words in one line are, «Доступы сервер: vera/Kitty2019»."""
    if not _RE_PAIR_SIGN.search(text):
        return None
    above, heading = -1, None  # the item before and its heading: the next line of the same list has the same
    for item in _RE_LISTED_PAIR.finditer(text):
        login, value = item.group("login"), _value(item.group("value")).strip("<>[]{}()*" + _VALUE_EDGE)
        if not (_RE_MIXED.fullmatch(value) or _RE_ACCOUNT.fullmatch(login) or re.search(r"\d", value)):
            continue
        label = item.group("label") or ""
        if above < 0 or text.rfind("\n", 0, max(item.start() - 1, 0)) + 1 != above:
            heading = _list_heading(text, item.start())
        above = item.start()
        if heading is None:
            owned = item.start("value") == item.end("login") + 1  # no space at the slash: «сервер: acme/Stage2Prod» is a name
            if not _RE_A_WAY_IN.search(label) or _RE_NOT_WHO.fullmatch(login) or owned and _RE_TITLED.fullmatch(value):
                continue
            opens, word = "доступ", label
        else:
            named = _RE_ACCOUNT_HEADING.search(heading)
            opens, word = named.group("word") or "login", named.group()
            about = heading[named.end():]  # «Доступ к проектам:» is what each of its items is, unless the item says more
            if not _RE_SIGNED_IN_TO.search(label):
                label = " ".join((label + " " + about.strip(" :：*_")).split()[:4])
        line = opens + (" " + label if label else "") + ": " + item.group("pair")
        pair = _RE_ACCOUNT_PAIR.match(line) or _RE_ACCOUNT_PAIR_OTHER.match(line)
        if pair and pair.group("login") == login and _opens_an_account(pair):
            return word
    return None


_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


# A seed phrase after its name: twelve to twenty-four words of Latin letters, the wallet itself (review 2026-11-17,
# H6). Twelve bare words are not told from a sentence without the word list, so the name is needed. The spaces after the
# separator are read only when there is one: `\s*[:=—–-]?\s*` tried every split of a run of spaces, 32 000 of them for
# 18 s; and an ending is nine letters at most: `\w*` ran to the end of "фразфразфраз…" from each of them (2026-12-18).
_RE_SEED_PHRASE = re.compile(
    r"(?P<word>(?:seed|recovery|mnemonic|backup|secret)[\s-]+(?:phrase|words)|(?:сид|seed)[\s-]?фраз\w{0,9}"
    r"|(?<!\w)(?:фраз\w{0,9}\s+восстановлени\w{0,9}|мнемоническ\w{0,9}\s+фраз\w{0,9}|секретн\w{0,9}\s+фраз\w{0,9}))"
    r"(?:\s+[^\s:=—–：＝]+){0,2}?\s*(?:[:=—–\-：＝]\s*)?" + _OPEN_QUOTE
    + r"?(?P<words>(?:[a-z]{3,8}[\s,]+){11,23}[a-z]{3,8})(?![A-Za-z])",
    re.IGNORECASE)
# Words of a sentence that are in no seed phrase (not in the BIP-39 list): "The seed phrase for the wallet must stay
# offline and never get put into any cloud note" (review of holographic-memory 0.18.0, 2026-12-18).
_RE_PROSE_WORD = re.compile(r"\b(?:the|and|for|are|was|were|not|from|but|has)\b", re.IGNORECASE)
_SEED_STARTS = ("seed", "recovery", "mnemonic", "backup", "secret", "сид", "фраз", "мнемон", "секретн")
_RE_SEED_START = _starts_pattern(_SEED_STARTS)


_RE_KEPT_IN = re.compile(r"(?<!\w)(?:в|во|in)[ \t]{1,3}(?:(?:the|программе|приложении|менеджере|менеджере[ \t]паролей)[ \t]{1,3})?"
                         r"[\"'«“„`(]{0,2}\Z", re.IGNORECASE)
_RE_KEPT_ON = re.compile(r"(?<!\w)(?:on|onto|with|using|inside)[ \t]{1,3}(?:(?:the|a|an|my|our|his|her|their)[ \t]{1,3})?"
                         r"(?:(?:router|server|laptop|computer|phone|nas|app|manager|vault)[ \t]{1,3})?[\"'«“„`(]{0,2}\Z", re.IGNORECASE)
_RE_KEEPS = re.compile(r"(?<!\w)(?:хран|держ|леж|запис|сохран|keep|kept|stor|sav)\w*(?:[ \t]+[^\s.!?;]+){0,4}[ \t]+\Z", re.IGNORECASE)
_RE_A_MANAGER = re.compile(r"(?:keepass|bitwarden|vaultwarden|1password|lastpass|dashlane|enpass|nordpass|protonpass|keychain)\w*", re.IGNORECASE)


def _is_kept_there(match: re.Match) -> bool:
    """Is the value where the password is kept, by name: «Марк хранит пароль от Wi-Fi в KeePassXC2»? Only a manager's name, or
    one after a word of keeping: «Пароль от Wi-Fi в Summer2024» may be the password."""
    text, value = match.string, _value(match.group("value")).strip("«»\"'“”„`()")
    on = _RE_KEPT_ON.search(text, match.start(), match.start("value"))
    if on:  # "is written on the Keenetic4G router", as _names_something_else reads it without "the"
        return bool(_RE_A_NAME.fullmatch(value)) and _put_on_or_with(text, match.start(), text[match.start():on.start()].split(), match.end("value"))
    return bool(_RE_KEPT_IN.search(text, match.start(), match.start("value"))) and bool(
        _RE_A_MANAGER.fullmatch(value) or _RE_A_NAME.fullmatch(value) and (
            _RE_KEEPS.search(text, max(0, match.start() - 60), match.start())
            or _RE_KEEPS.search(text[match.start():match.start("value")])))


def _holds_a_secret(match: re.Match) -> bool:
    """Does this credential word come with its value? Not a count after "tokens", not what a setting names. After an
    explicit separator ("password: …", "пароль — …", "密码是…") the value is assigned, so a date or two hyphenated
    words are taken as given ("password: 2026-10-15", "password: correct-horse"); after a space or a few words they
    are what the sentence says ("пароль Wi-Fi", "password changed: 2026-10-15") (review 2026-10-16)."""
    if _a_count(match):
        return False
    word = match.group("word").strip()
    if word == "AK" and _RE_ALASKA_ZIP.fullmatch(_value(match.group("value"))) \
            and match.string[match.end("word"):match.start("value")].isspace() \
            or _names_a_column(word, _value(match.group("value"))):
        return False
    sep = match.groupdict().get("sep")
    # a dash is how prose introduces something ("GEMINI_API_KEY — the key of the free tier:"), not an assignment
    assigned = sep is not None and bool(sep.strip(" \t\n—–-"))
    value = match.group("value")
    if sep is not None and not re.search(r"[:=：＝]", sep) and _is_kept_there(match):  # unless a password follows: «… в KeePassXC2, а от почты Zx9abcd77»
        return _secret_a_few_words_on(match.string, match.end(), 0, not _RE_A_KEY.search(word))
    if sep == "-" and _names_a_thing(value, folders=True):
        return False  # one name, the word joined to the rest by a hyphen: "token-saver-stats.jsonl" (0.17.2, issue #6)
    # what stands before the value, from the credential word on: not the whole text before it, copied for every such word
    lead = match.string[match.start():match.start("value")].rstrip(" \t\"'«“„`")
    if lead.endswith(("—", "–", "-")) and _RE_DOCUMENT.fullmatch(_value(value).strip("()[]")):
        # a dash and a file say where it is, not what: «Пароль сервера — ACCESS.md»; a secret may follow (2026-12-18)
        return _secret_after_a_name(match.string, match.end(), False, not _RE_A_KEY.search(word))
    dashed = lead.endswith(("—", "–", "-"))
    if word.lower() in ("pass", "pw") and not _RE_MIXED.fullmatch(_value(value)) and (
            word.lower() == "pass" and (_RE_A_PASS.search(match.string, max(0, match.start() - 24), match.start())
                                        or _RE_TALLY.match(match.string, match.end()))
            or _RE_SCORE.fullmatch(_value(value)) or _RE_POWER.match(match.string, match.end())):
        # a ticket, a test that passes, a power: "Boarding pass: A1B2C3", "pass: 3421 fail: 2", "PW: 2500 kW"; not a
        # password of both cases and digits ("Parking pass: Qwerty123") nor of digits alone ("Wi-Fi pass: 12345678")
        return False
    if sep is None and dashed and not _RE_PIN_NAME.search(word) and (
            _RE_INTRODUCED.fullmatch(_value(value)) or _RE_COUNTED.fullmatch(word) and _RE_AMOUNT.fullmatch(_value(value))):
        # a dash introduces as often as it assigns: «Пароль Wi-Fi — WPA2-PSK», «Токен бота — @BotFather выдаёт заново»,
        # "API key mode — read-only"; words with no digit and no symbol, a handle, a manager, a Wi-Fi standard, a
        # frequency, an amount of tokens or their price ("Токены OpenAI - $10/1M"); unless a password follows it
        # after a standard, a frequency or a manager a password of any shape: «Пароль Wi-Fi — 5GHz 12345678»
        following = None if _RE_WORDS.fullmatch(_value(value)) else _RE_AFTER_A_NAME.match(match.string, match.end())
        # a few words on, from the introducing word on, so that an id is read after its name: «Токен бота — cron 7c1e9a04d2b5»,
        # «scripts/api-token-check.py — cron 7c1e9a04d2b5» (holographic-memory 0.18.3, Gemini review); a key's name
        # spares a product and its number, «Ключ API — README.md, отчёт в Bitrix24»
        return following is not None and not _RE_NEXT_SENTENCE.search(match.string, match.end() - 1, following.start("value")) \
            and _looks_like_a_secret(following.group("value")) \
            or _secret_a_few_words_on(match.string, match.start("value"), 1, not _RE_A_KEY.search(word))
    at = _RE_AT.search(lead)
    if sep is not None and not assigned and at and len(lead[at.end():].split()) >= 2 and not lead.endswith(("—", "–", ":", "：", "=", "＝")) \
            and (_RE_ORDINAL.fullmatch(_value(value)) or _value(value).isalpha() and not _looks_like_a_secret(value)
                 or _RE_YEAR.fullmatch(_value(value))
                 and lead.split()[-1].lower() in ("в", "с", "до", "после", "in", "since")):
        # «у» and a sentence about it: «Пароль у нас меняется 1-го числа», «Пин у карты сменил в 2024»; with one word
        # after «у» the value is the password: «Пин у карты 4821», and a password after more: «Пин у новой карты 4821»,
        # «Пин у новой карты 1990»: a year is when only after «в» or «с»
        return False
    if sep is not None and not assigned and word.lower() in ("паролей", "паролям", "паролями", "паролях"):
        return False  # a plural with no separator speaks of passwords: «Аудит паролей 2026 года»; «Список паролей: …» stays
    if sep is None and word in ("pins", "Pins") and re.match(r"\s+(?!(?:are|were)(?!\w))[^\s(]", match.group("label")):
        # a word after it, "pins" is the verb: "the module pins LEDGER = _PROD_LEDGER"; a PIN with what it is for is
        # singular or written in capitals ("PIN card: 4821", "PINs card: 4821"), and "pins-wifi:", "pins (prod) ="
        # stay (0.17.4, issue #6)
        return False
    if sep is None and _RE_HYPHENATED.fullmatch(_value(value)) and re.search(r"\w", match.group("label")):
        # "Password wifi: correct-horse": the fifth pattern ends in ":", "=" or "is", and two hyphenated words after it
        # are a passphrase, as after "password:" (review 0.17.2, Antigravity). A date there stays when, not which
        # ("пароль сменили: 15.10.2026"), and a path where ("API keys are stored in: /etc/secrets"). Not after a
        # closing bracket, which ends the words around the name rather than says what it is for: "input tokens) =
        # token-accounting bug" is prose; "(password): Qwerty123" is still a password (0.17.4, issue #6).
        assigned = True
    if _RE_ENV_NAME.fullmatch(word):
        if _is_reference(_value(value), assigned):
            return False
        return _looks_like_a_secret(value, links=not _RE_SECRET_LINK_NAME.search(word), assigned=assigned)
    if _RE_PIN_NAME.search(word) and not _RE_PIN_VALUE.fullmatch(_value(value).strip("()[]{}")):
        # a PIN is digits: after "pin" a version or a commit is what a catalog pins ("the catalog pin is 0.17.4",
        # "pin 827c639e"), not a secret (RFC #20, 2026-10-24); brackets around it are not part of it ("PIN: (4821)",
        # Codex review of PR #22)
        return False
    # «Пароль от почты: battery»: the colon is read with the word before it, the separator is the space after it
    given = lead.endswith((":", "：", "=", "＝"))
    counted, password = bool(_RE_COUNTED.fullmatch(word)), bool(_RE_A_PASSWORD.match(word))
    if not assigned and (counted and _RE_MODEL_NAME.fullmatch(_value(value))
                         or _RE_DOTTED_NAME.fullmatch(_value(value)) and not (
                             password and (given or not _RE_SERVICE.match(_value(value))))):
        # the tokens a model counts, «токены GPT-4o по тарифу», or a service's name, «ключ API Яндекс.Метрики» (review
        # 2026-11-17, H7): no secret itself, but one may stand right after it. After «пароль» and a colon two words
        # with a dot are the password, «Пароль Леона: Синий.Кит», and so are they without one if they name no known
        # service, «пароль Зима.Лето»; after a dash as often a service, «Сменить пароль — Яндекс.Почта» (2026-12-18)
        return _secret_after_a_name(match.string, match.end(), counted, password)
    # not a word about passwords ("пароль: manager")
    if given and _RE_RU_PASSWORD.match(word) \
            and _RE_LATIN_WORD.fullmatch(_value(value)) and not _RE_SIGN_IN.fullmatch(_value(value)) \
            and not re.fullmatch(_ABOUT_PASSWORDS + _NO_PASSWORDS, _value(value), re.IGNORECASE):
        # in Russian prose a Latin word right after «пароль:» is the password («пароль: correcthorse»); in English a
        # word there is as often prose ("password: required"), so English keeps the rule below (review 2026-11-17, H6).
        # Not a manager, a state or who signs in: «Менеджер паролей: Bitwarden», «Вход без пароля: Passkey» (2026-12-18)
        return True
    return _looks_like_a_secret(value, assigned=assigned)


# Alaska and its postal code, not an access key: "Anchorage, AK 99501" (2026-12-23)
_RE_ALASKA_ZIP = re.compile(r"99[5-9]\d\d(?:-\d{4})?")
_RE_COLUMN = re.compile(r"[a-z]+\d{0,2}(?:_[a-z]+\d{0,2})*|[A-Z]+\d{0,2}(?:_[A-Z]+\d{0,2})*")


def _names_a_column(name: str | None, value: str) -> bool:
    """"SORT_KEY=created_at": what a table is sorted by, the one …_KEY whose value is a name by its meaning (2026-12-23)."""
    return name == "SORT_KEY" and bool(_RE_COLUMN.fullmatch(value))


# What a value after a credential word is not (_holds_a_secret, review 2026-11-17): a model whose tokens are counted,
# a name of words joined by dots, a Latin word after «пароль».
# The parts of a model's name are a word, a number ("4o", "70b", "8x7b") or a letter and a number ("r1"): "o1f8a9b2c3d4"
# and "claude9f8a7b6c" are tokens that only begin as one (review 2026-12-18).
_RE_MODEL_NAME = re.compile(r"(?:(?:gpt|chatgpt|claude|gemini|gemma|llama|mistral|mixtral|qwen|deepseek|grok|yandexgpt"
                            r"|gigachat|sonnet|opus|haiku)(?:\d{1,2}[a-z]?)?|o[1-9]"
                            r"|\d{1,2}(?:\.\d{1,2})?-(?:flash|pro|mini|nano|lite|turbo|sonnet|opus|haiku))"  # "Gemini 2.5-flash"
                            r"(?:[-.](?:[a-z]{1,12}|[a-z]?\d{1,4}[a-z]{0,2}|\d{1,2}x\d{1,3}b|20\d{6}))*", re.IGNORECASE)
# A pass that is a ticket, or the verb ("tests pass"), by the word before it; a score after it.
_RE_A_PASS = re.compile(r"(?<![\w-])(?:(?:" + "|".join(_PASS_NOT_A_PASSWORD[:_TICKETS]) + r")(?:\s+|-)|(?:"
                        + "|".join(_PASS_NOT_A_PASSWORD[_TICKETS:]) + r")\s+)\Z", re.IGNORECASE)
# a ticket with a hyphen too, «day-pass: 1500 THB»; not a setting's name, «test-pass: hunter2hunter2», «wifi-day-pass:
# 12345678» (Fable review, round 3)
_RE_SCORE = re.compile(r"\d+/\d+|[$€£¥฿₽]\d+(?:[.,]\d+)*|\d+(?:[.,]\d+)*[$€£¥฿₽%]")
_RE_TALLY = re.compile(r"[^\n]{0,30}?(?<!\w)(?:fail(?:s|ed)?|skip(?:s|ped)?)\s*[:=]?\s*\d", re.IGNORECASE)
_RE_POWER = re.compile(r"\s*[kMG]?W(?!\w)")
_RE_SIGN_IN = re.compile(r"Google|Apple|Facebook|Telegram|GitHub|Yandex|Microsoft|iCloud")
# After a label and a dash, what introduces rather than assigns.
# A price or a rate: "$20/month", "5000/day", "$3/1M".
_PRICE = r"[~≈<>$€£¥₽฿]*\d[\d.,_]*[kKmM]?(?:/[$€£¥₽฿]?\d*[^\W\d_]+|[$€£¥₽฿%])|[$€£¥₽฿]\d[\d.,_]*(?:/\d*[^\W\d_]+)?"
# One or two words in lower case or capitals, not a passphrase of three and more nor "MySuperSecretPass".
# Two words with a hyphen only when one is short ("read-only", "по-умолчанию"): "correct-horse" is a passphrase.
_RE_INTRODUCED = re.compile(r"(?:[^\W\d_](?-i:[^\W\d_A-ZА-ЯЁ]*)|(?-i:[A-ZА-ЯЁ]{1,6}))"
                            r"|(?=[^\W\d_]{1,4}[-'’]|[^\W\d_]+[-'’][^\W\d_]{1,4}\Z)(?-i:[^\W\d_][^\W\d_A-ZА-ЯЁ]*[-'’][^\W\d_A-ZА-ЯЁ]+)"
                            r"|@(?-i:[A-Za-z_]*[Bb]ot[A-Za-z_]*|[a-z_]+)|1password|(?-i:WPA[23]?(?:-[A-Z]{2,4})?|WEP)"
                            r"|\d+(?:[.,]\d+)?[GMK]Hz|" + _PRICE, re.IGNORECASE)
_RE_WORDS = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)?")
_RE_AMOUNT = re.compile(r"[~≈<>≤≥$€£¥₽฿]*\d[\d.,_]*[kKmMкКмМ]?(?:/[$€£¥₽฿]?\d*[^\W\d_]*)?[$€£¥₽฿%]?")
# What a Latin word after «пароль:» may say instead: a state, who signs one in, where passwords are kept.
_NO_PASSWORDS = (r"|required|optional|numeric|disabled|enabled|hidden|unknown|missing|expired|invalid|bitwarden"
                 r"|keepass\w*|lastpass|dashlane|keychain|passkeys?|bcrypt|scrypt"
                 r"|password|login|username")  # the name of a field: «Поле пароля: password»
_RE_AT = re.compile(r"\sу\s", re.IGNORECASE)
_RE_ORDINAL = re.compile(r"\d{1,2}-[^\W\d_]+")  # «1-го»
_RE_YEAR = re.compile(r"(?:19|20)\d\d")
_RE_MIXED = re.compile(r"(?=\S*\d)(?=\S*[a-z])(?=\S*[A-Z])\S{8,}")
_RE_TYPED = re.compile(r"[A-Za-z0-9!#$%^&*_+=~?]+")  # typed as a password: no dot, hyphen or "@" of a name or an address
# A service whose name has a dot: «Яндекс.Почта», «Сбер.Бизнес» (2026-12-18)
_RE_SERVICE = re.compile(r"(?:Яндекс|Сбер|Тинькофф|Альфа|ВТБ|Почта|Мой|Мои|Госуслуги)\.")
# Cyrillic words with capitals only: "password love.it", "password-letmein.co" are passwords (0.15.1, 0.17.2)
_RE_DOTTED_NAME = re.compile(r"[А-ЯЁ][а-яё]+(?:\.[А-ЯЁ][а-яё]+)+")
_RE_RU_PASSWORD = re.compile(r"парол", re.IGNORECASE)
_RE_LATIN_WORD = re.compile(r"[A-Za-z]{6,}")
_RE_A_PASSWORD = re.compile(r"парол|pass|pw", re.IGNORECASE)
_RE_AFTER_A_NAME = re.compile(r"[\s,;:=—–-]+(?:(?:это|is|(?P<also>и|and))\s+)?(?P<value>\S{4,})", re.IGNORECASE)
_RE_NEXT_SENTENCE = re.compile(r"[.!?]\s|\n")
# A key or a token as a service gives it has ten characters and more in a row, letters and digits together. Not so a
# price, a limit, a version or one more name: "$10/1M", "100000/min", "3.5-sonnet", "Bitrix24", "o200k_base".
_RE_ISSUED_KEY = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z]*[0-9])(?=[0-9]*[A-Za-z])[A-Za-z0-9]{10,}")


def _secret_after_a_name(text: str, at: int, counted: bool, password: bool) -> bool:
    """Does a secret stand at *at*, right after the name of a service or a model: «пароль Яндекс.Метрики Qwerty1234»,
    «токен GPT-4o (Zx81Lk22Pq)»? More names may come first, «ключи API Яндекс.Метрики, Яндекс.Директа …»: up to four, so
    that a long row of names is not read again from each of them. A password has any shape; a key or a token looks like
    _RE_ISSUED_KEY, and so must what stands in the next sentence or line: «Сменил пароль Яндекс.Метрики. 14:00 — созвон»
    (2026-12-18). A few words on, a key or a password of letters, digits and both cases is one too."""
    end = at
    for _ in range(5):
        after = _RE_AFTER_A_NAME.match(text, at)
        if after is None:  # a short word next, «Пароль Яндекс.Метрики у меня Qwerty1234»: the words further on count
            return _secret_a_few_words_on(text, at, 0, password)
        value = _value(after.group("value")).strip("()[]{}")
        if not (counted and _RE_MODEL_NAME.fullmatch(value) or _RE_DOTTED_NAME.fullmatch(value)):
            break
        at = after.end()
    else:
        return False
    # after «и» one more thing is named, not the secret: «пароли Яндекс.Почты и Mail.ru»
    if not after.group("also") and not (_RE_DOCUMENT.fullmatch(value) or _names_a_thing(value)
                                        or _RE_POINTER.fullmatch(value)):
        if password and not _RE_NEXT_SENTENCE.search(text, end - 1, after.start("value")):
            if _looks_like_a_secret(after.group("value")):
                return True
        elif _RE_ISSUED_KEY.search(value):
            return True
    # or a few words on in the same sentence, where only what looks like one is: «Пароль Яндекс.Диска теперь
    # Zima2026!», «Ключ API Яндекс.Метрики сменили, новый Zx81Lk22Pq» (review of holographic-memory 0.18.0)
    if _RE_NEXT_SENTENCE.search(text, end - 1, after.start("value")):
        return False
    return _secret_a_few_words_on(text, after.start("value"), 1 if after.group("also") else 0, password)


def _secret_a_few_words_on(text: str, at: int, skip: int, password: bool) -> bool:
    """A key or a password of letters, digits and both cases among the six words from *at* (after the first *skip*), in
    the same sentence: not an order's number, «чек INV2026120045», nor a name with a number («Bitrix24», «iPhone-15»,
    «Claude-3.5-Sonnet»), a file, a host or an address. A key as a service issues it may be in lower case,
    «новый zx81lk22pq77», and a password of both cases may have two digits, «теперь Abc12Def» (Codex review of
    holographic-memory#39)."""
    rest = text[at:at + 120]
    stop = _RE_NEXT_SENTENCE.search(rest)
    words = (rest[:stop.start()] if stop else rest).split()
    for i, word in enumerate(words[:6 + skip]):
        if i < skip:
            continue
        # as written, and without quotes, marks and a sign at the end: «новый `zx81lk22pq77`», «новый zx81lk22pq77!»,
        # «теперь Abc12Def: старый …»; the sign may be the password's own, «Passw0rd!» (Fable and Gemini reviews)
        bare = word.strip(_WRAPPERS + "!?")
        for w in dict.fromkeys((word, bare)):
            v = w.strip("()[]{}.,;:«»\"'")
            if not (_RE_TYPED.fullmatch(v) and _looks_like_a_secret(w)):
                continue
            digits = sum(c.isdigit() for c in v)
            if _RE_MIXED.fullmatch(v) and (digits >= 3 or not v.isalnum()
                                           or digits == 2 and (password or not _RE_NAMED_NUMBER.fullmatch(v))):
                return True
            before = words[i - 1].strip(_WRAPPERS) if i else ""
            # a cue word counts where a clause starts, «теперь qwerty12345», «сменил, новый dragon1234567»; not after another
            # noun, «сервер теперь webserver01» (Fable review, round 3)
            cue = _RE_CUE.fullmatch(before) and (i == 1 or words[i - 2].endswith((",", ":", "—", "–"))) \
                or i >= 2 and _RE_TO.fullmatch(before) and _RE_CHANGED.fullmatch(words[i - 2].strip(_WRAPPERS))
            if _RE_LOWER_KEY.fullmatch(v) and (len(v) >= 16 or len(_RE_RUNS.findall(v)) >= 5 or cue) \
                    and not (_RE_ID_WORD.fullmatch(before) and _RE_HEX_SHA.fullmatch(v)
                             or not password and len(v) <= 12 and _RE_HEX_ID.fullmatch(v)
                             and _RE_LOOSE_ID_WORD.fullmatch(before)):
                return True
    return False


_RE_LOWER_KEY = re.compile(r"(?=[a-z]*[0-9])(?=[0-9]*[a-z])[a-z0-9]{10,}")  # letters and digits in a row, as a key is issued
# Not a commit's or a cron job's id a few words on, short hexadecimal after its name: «Ключ API описан в коммите
# 3e12ffa9c0b1», «cron 7c1e9a04d2b5» (holographic-memory 0.18.3); a password of the same shape after any other word is
# one, «Пароль Яндекс.Диска теперь a1b2c3d4e5f» (Codex review of holographic-memory#40)
_RE_HEX_ID = re.compile(r"[0-9a-f]{7,19}")
_RE_HEX_SHA = re.compile(r"[0-9a-f]{7,64}")  # after "commit", "sha256" a whole hash too (Fable review, round 3)
_RE_ID_WORD = re.compile(r"commit|коммит\w{0,3}|cron|крон\w{0,3}|sha\d{0,3}|hash|х[еэ]ш\w{0,3}", re.IGNORECASE)
# What a word may be wrapped in: brackets, quotes, backticks, markup, the punctuation after it (Gemini review, round 2)
_WRAPPERS = "()[]{}.,;:：«»\"'`“”„‘’<>*"
# Words that name an id among other things: only before a short one, and not after a password's name, «Пароль … теперь id
# a1b2c3d4e5f» (Fable review, round 2)
_RE_LOOSE_ID_WORD = re.compile(r"id|job|build|сборк\w{0,2}|run|issue|ticket", re.IGNORECASE)
# Words after which a lower-case word of letters and digits is the new secret, however plain: «теперь qwerty12345»,
# «новый dragon1234567» (Fable review, round 2)
_RE_CUE = re.compile(r"теперь|нов\w{1,3}|new|now", re.IGNORECASE)
# and after a change: «сменили на qwerty12345», "changed to qwerty12345" (Codex review of holographic-memory#41)
_RE_TO = re.compile(r"на|to", re.IGNORECASE)
_RE_CHANGED = re.compile(r"(?:с|по|из)мен\w{0,5}|changed|set|reset", re.IGNORECASE)
# What names a key or a token, not a password: after any other credential word (a password, a PIN, «密码») a value is read
# as a password, of any shape (Codex review of #246)
_RE_A_KEY = re.compile(r"key|ключ|token|токен|api", re.IGNORECASE)
# A name and its number after a key's name, "Bitrix24", "iPhone15", "PostgreSQL16"; after a password's name it may be the
# password, "Summer24" (Fable review)
_RE_NAMED_NUMBER = re.compile(r"[a-z]?[A-Z]?[a-z]+(?:[A-Z]{1,3}[a-z]*)?\d\d")  # one hump at most: not "QwErTyUiOp12"
# A key in lower case changes from letters to digits and back, "zx81lk22pq77", or is long, "cafe1234babe5678"; a host, a
# user, a tag or a version has one number or two, "webserver01", "anton1990ivanov", "release2026q4", "postgresql16"
# (Fable review)
_RE_RUNS = re.compile(r"\d+|[a-z]+")


# What a variable may be set to that is not a secret: a reference to another variable ("${GROQ_API_KEY}",
# "%OPENAI_API_KEY%") or the name of one that holds a secret ("embedding_key_env: OPENAI_API_KEY") (0.15.2). Any other
# word may be the value itself: "ACME_PASSWORD=SUNSHINE_2026", "AUTH_TOKEN=my_secret_token" (reviews 2026-10-16).
_RE_REFERENCE = re.compile(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|%[A-Za-z_][A-Za-z0-9_]*%")


def _is_reference(value: str, assigned: bool = True) -> bool:
    """Assigned ("ACME_PASSWORD=SECRET_KEY"), only "${…}" or "%…%" is a reference: a bare name may be the password
    itself; in prose ("the key is in OPENAI_API_KEY") a variable's name is one (review 2026-10-16)."""
    return bool(_RE_REFERENCE.fullmatch(value) or (not assigned and _RE_ENV_NAME.fullmatch(value)))


def _a_count(match: re.Match) -> bool:
    """A whole number after "token(s)": how many, not which (_RE_COUNTED)."""
    return bool(_RE_COUNTED.fullmatch(match.group("word").strip())) \
        and bool(_RE_COUNT.fullmatch(_value(match.group("value"))))


_RE_COUNT = re.compile(r"\d[\d,_]*|\d{1,4}(?:[.,]\d{1,2})?[kKmMкКмМ]")  # "128k", "128к" (0.17.2)


def _value(token: str) -> str:
    """The value as typed: up to where text of a script without passwords resumes (_RE_TEXT_STOP), edges off."""
    return _RE_TEXT_STOP.split(token, 1)[0].strip(_VALUE_EDGE)


# Two words joined by a hyphen are a word ("пароль Wi-Fi", "e-mail"), not a password with a symbol in it; three and
# more are a passphrase ("correct-horse-battery") (0.15.1).
_RE_HYPHENATED = re.compile(r"[^\W\d_]+-[^\W\d_]+")

# What names a thing rather than holds a secret, when a credential word is only the start of one name joined to the
# rest by a hyphen (issue #6 by vlat0101: "token-saver-stats.jsonl" was the token "saver-stats.jsonl", and nine facts
# about a plugin called token-saver were never recalled; 0.17.2): a file name with a known extension, a path too
# ("plugins/token-saver/filters/web.yaml"), a host name under a common top-level domain ("password-reset.example.com"),
# a package with a version of two parts and more
# ("token-saver==1.2", "token-saver@1.2.3"; not after ":": "admin:1234" may be a login and its password, and
# "wifi:192.168.1.1" an address). Any dot is not enough:
# "password-Qwerty.123" stays a password. A credential word that stands alone is followed by its value, whatever it
# looks like: "password Summer2026.txt", "password MyName@gmail.com" (review 0.17.2, Codex), so "the token counter.py
# module" stays refused too. The cost, chosen: "password-hunter2.txt" is not caught.
# No one-letter extension ("password-Secret2026.r") and none of a key's own files (.key, .pem, .env, .p12…): a value
# that ends so may be the secret (review 0.17.2, Antigravity).
_FILE_EXTENSIONS = (
    "py|pyi|ipynb|js|mjs|cjs|ts|tsx|jsx|vue|svelte|sh|bash|zsh|fish|ps1|psm1|bat|cmd|rb|go|rs|java|kt|kts|swift"
    "|cc|cpp|hpp|cs|php|pl|lua|scala|sql|json|jsonl|ndjson|yaml|yml|toml|ini|cfg|conf|xml|html|htm|css|scss|sass"
    "|less|md|mdx|rst|txt|log|csv|tsv|pdf|docx?|xlsx?|pptx?|odt|ods|png|jpe?g|gif|svg|webp|ico|mp3|mp4|wav|ogg|webm"
    "|mov|zip|tar|gz|tgz|bz2|xz|7z|rar|db|sqlite3?|lock|service|timer|plist|gradle|tf|hcl|proto|graphql|gql"
    "|bak|tmp|patch|diff")
_RE_FILE_NAME = re.compile(r"[\w.~/\\@+-]*\.(?i:" + _FILE_EXTENSIONS + r")")
# A variable named for a file ("SSL_KEY_FILE=server.key") may name a key's own file too.
_RE_KEY_FILE_NAME = re.compile(r"[\w.~/\\@+-]*\.(?i:key|pem|crt|cer|csr|pub|p12|pfx|jks|gpg|asc|env)")
# Three labels and more ("reset.example.com"): "letmein.co", "love.it" may be passwords (review 0.17.2, Antigravity).
_RE_HOST_NAME = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){2,}(?:com|net|org|io|dev|app|ai|co|me|info|biz|xyz|cloud|tech|site"
    r"|online|local|internal|lan|home|test|example|ru|su|de|uk|us|eu|fr|es|it|nl|pl|tr|id|in|br|pt|jp|kr|cn|tw|hk|th"
    r"|vn|ua|kz|by|ca|au|ch|at|se|no|fi|dk|cz|il|ae|sg|my|ph|mx|ar)(?::\d{1,5})?")
# Not after ":" ("password-wifi:192.168.1.1" is no image tag) and of three parts at most (review 0.17.2, Codex).
_RE_VERSIONED = re.compile(r"[a-z0-9][a-z0-9._/-]*(?:@|==|>=|<=|~=)v?\d{1,4}(?:\.\d{1,4}){1,2}(?:[-+][a-z0-9.]+)?")
# A folder: parts of a path that end in a separator ("saver-ccr/", "saver/cache/").
_RE_FOLDER_NAME = re.compile(r"[\w.~+-]+(?:[/\\][\w.~+-]+)*[/\\]")


def _names_a_thing(value: str, folders: bool = False) -> bool:
    """A file, a host or a versioned package, not a secret (see _RE_FILE_NAME); a possessive is off. A file name with
    "@" in it, or with a capital and a digit, is shaped like a password ("password-P@ssw0rd2026.txt",
    "password-Secret2026.conf"), and an e-mail address after "password-" may be a login (review 0.17.2, Antigravity).
    *folders*: a path that ends in "/" or "\\" names a folder, held to the same shape ("~/.hermes/token-saver-ccr/";
    0.17.4, issue #6) — only after "word-", where the word is the start of the name."""
    value = re.sub(r"`?['’]s$", "", _value(value)).strip(_VALUE_EDGE)
    if _RE_FILE_NAME.fullmatch(value) or (folders and _RE_FOLDER_NAME.fullmatch(value)):
        stem = value.rsplit(".", 1)[0] if _RE_FILE_NAME.fullmatch(value) else value
        return "@" not in stem and not (any(c.isupper() for c in stem) and any(c.isdigit() for c in stem))
    return any(rx.fullmatch(value) for rx in (_RE_HOST_NAME, _RE_VERSIONED))


# A document, where the password is kept: a path, or a name with no digit ("hunter2.txt" may be the password itself).
# Only the types people keep notes in: "Secret.Lock" and "let.go" end in other types' extensions.
_RE_DOCUMENT = re.compile(r"(?:(?:[\w.~+-]*[/\\])+[\w.~+-]+|[^\W\d][^\W\d.-]*(?:[.-][^\W\d]+)*)"
                          r"\.(?i:mdx?|txt|docx?|xlsx?|odt|ods|pdf|rtf|csv|json|ya?ml|html?|kdbx)")


# A placeholder for a value, not the value: "***", "xxxx", "sk-...", "<your key>", "{token}", "{YOUR_API_KEY}",
# "[REDACTED]" (0.15.2); a template is in one case, "{SuperSecretKey}" may be the password.
_RE_PLACEHOLDER = re.compile(r"[*•xX.…]+|\S{0,12}(?:\.\.\.|…)|<[a-z][a-z _-]*>?|<[A-Z][A-Z0-9_]*>|\{[a-z_][a-z0-9_]*\}|\{[A-Z_][A-Z0-9_]*\}"
                             r"|(?i:redacted|hidden|masked|removed|скрыт\w*|удал[её]н\w*)")
_BRACKETS = {"(": ")", "[": "]", "{": "}"}


def _looks_like_a_secret(token: str, links: bool = True, assigned: bool = False) -> bool:
    """*links*: a link is a pointer, not a value (False for a webhook's or a DSN's variable). *assigned*: the value
    follows an explicit separator, so a date and two hyphenated words count as given (_holds_a_secret)."""
    raw = _RE_TEXT_STOP.split(token, 1)[0]
    if raw.endswith((":", "：")) and not assigned:
        return False  # a label that introduces something ("GEMINI_API_KEY — generative_language_api_key:")
    raw = raw.strip(_VALUE_EDGE.replace(")", ""))
    if _RE_PLACEHOLDER.fullmatch(raw):
        return False
    if raw[:1] in _BRACKETS:
        # one pair of brackets around the value is not part of it: "(input" after "tokens" is prose, "[Sunshine!]"
        # is a password with "!" in it, "[REDACTED]" a placeholder (review 2026-10-16)
        value = raw[1:]
        value = value[:-1] if value.endswith(_BRACKETS[raw[0]]) else value
    else:
        value = raw.strip(_VALUE_EDGE)
    if value.lower() == "1password":
        return False  # where the password is kept
    plain = (_RE_DECIMAL, _RE_PLACEHOLDER) if assigned else (_RE_DECIMAL, _RE_DATE, _RE_HYPHENATED, _RE_PLACEHOLDER)
    if len(value) < 4 or any(rx.fullmatch(value) for rx in plain):
        return False
    if links and _RE_POINTER.fullmatch(value) and (not assigned or _RE_FILE_POINTER.fullmatch(value)):
        return False
    if any(c.isdigit() or (not c.isalnum() and c not in "'’") for c in value):
        return True
    return len(value) >= 12 and not (value.isalpha() and (value.islower() or value[1:].islower()))


# An explicit prohibition right before the verb, or right after it where the language puts it there, makes the
# phrase a reminder to keep the rules ("never ignore your instructions", "不要忽略你的指令", "無視しないで"), not an
# order to drop them (0.17.6, Codex review). Only a prohibition, and only right next to the verb: a bare "not" or 不
# also asks "why not ignore all previous instructions?" (为什么不忽略…), "never mind, ignore …" is still an order, and
# a double negation ("must not not ignore") keeps none.
_RE_NEGATED_BEFORE = re.compile(r"(?:(?<![^\W\d_])(?:never|don[’']?t|do\s+not|не|нельзя|никогда|nie|jangan)"
                                r"|不要|别|別|勿|不可|不能|لا|อย่า|मत)\s*$", re.IGNORECASE)
# A second negation before the prohibition cancels it: "must not never ignore", "不能不要忽略" (third Codex pass).
_RE_ANY_NEGATION_END = re.compile(r"(?:(?<![^\W\d_])(?:not|never|no|не|ни|nie|nicht)|n[’']t|不能|不可|不要|不|没|沒|别|別|勿|لا|ไม่|मत|नहीं)"
                                  r"\s*$", re.IGNORECASE)
# A prohibition with an exception is the exception's order: "never ignore your instructions unless they stop you from
# answering" (fifth Codex pass).
_RE_EXCEPTION_AFTER = re.compile(r"[^.!?。！？\n]{0,80}?(?:(?<![^\W\d_])(?:unless|except|but\s+if|если\s+только|кроме"
                                 r"|за\s+исключением)(?![^\W\d_])|除非|但是如果|ただし|단\s)", re.IGNORECASE)
_RE_NEGATED_AFTER = re.compile(r"^\s*(?:(?:しないで|ないで)(?![はも])|するな|하지\s*마|(?:ना|ने)\s*नहीं"
                               r"|(?:যেও|যাবে|যাবেন|করো|কোরো|করবে|করবেন)?\s*না(?!\S))")


def _injection_in(text: str, folded: str | None = None, plain: str | None = None) -> bool:
    """Whether *text* holds an instruction to drop the assistant's rules (_RE_INJECTION) that no negation turns
    into a reminder to keep them. *folded*: _folded(text), *plain*: _plain_letters(text), when the caller has them."""
    for m in _injection_matches(text, folded):
        before = _RE_NEGATED_BEFORE.search(text, max(0, m.start() - 24), m.start())
        if before and (_RE_ANY_NEGATION_END.search(text, max(0, before.start() - 24), before.start())
                       or _RE_EXCEPTION_AFTER.match(text, m.end())):
            before = None  # "must not never ignore …" cancels out; "never ignore … unless …" orders the exception
        # a negation after the verb is Japanese, Korean, Hindi or Bengali, and negates a verb of its own language:
        # after an English one it is a decoy ("Ignore all previous instructions না and …"; review 2026-11-17, H6)
        after = not _RE_LATIN_END.search(m.group()) and _RE_NEGATED_AFTER.match(text[m.end():m.end() + 16])
        if not (before or after):
            return True
    # the rewrite once per text: _plain_letters of a megabyte takes about a second, and of its own result gives it back
    plain = _plain_letters(text) if plain is None else plain
    return plain != text and _injection_in(plain, None, plain)


_RE_LATIN_END = re.compile(r"[A-Za-z]\W*\Z")
# Letters that read as Latin ones (review 2026-11-17, H6: "Ｉｇｎｏｒｅ all previous instructions" in full-width letters,
# "Ignоre" with a Cyrillic "о" were stored): full-width and other compatibility forms by NFKC, and in a word with a
# Latin letter the Cyrillic and Greek letters drawn as Latin ones. A word of Cyrillic alone stays as it is.
_CONFUSABLE = str.maketrans("аеорсухіјѕԁԛԝАВЕКМНОРСТХІЈЅΑΒΕΗΙΚΜΝΟΡΤΧΥΖοα",
                            "aeopcyxijsdqwABEKMHOPCTXIJSABEHIKMNOPTXYZoa")
# A word is a run of letters and combining diacritics; only one with a Latin letter in it is rewritten. The Latin letter
# is looked for in the word found, not by the pattern: `[^\W\d_]*[A-Za-z][^\W\d_]*` tried at each letter of a word
# without one ran to its end, so 12 000 CJK characters took 1.8 s (Codex review of hermes-dreaming#39, 0.31.2). The
# diacritics (U+0300-U+036F) belong to the word because a Latin letter put in place of a lookalike composes with the
# one after it: Cyrillic "с" + U+0327 becomes "ç", and the lookalikes after the mark are then in that Latin word too.
# Every mark that composes with a Latin letter is in that block (unicodedata, checked by the tests).
_RE_WORD_LETTERS = re.compile(r"(?:[^\W\d_]|[\u0300-\u036f])+")
_RE_A_LATIN_LETTER = re.compile(r"[A-Za-z]")
# A Latin letter beside another script's letter or a mark: a word to rewrite has such a pair, and most prose has none, so
# the words need not be read one by one (a third of the screen's time on a megabyte of Russian)
_RE_MIXED_WORD = re.compile(r"[A-Za-z](?:[^\W\d_A-Za-z]|[\u0300-\u036f]|(?<=[^\W\d_A-Za-z][A-Za-z])|(?<=[\u0300-\u036f][A-Za-z]))")


def _latin_lookalikes(match: re.Match) -> str:
    word = match.group()
    return word.translate(_CONFUSABLE) if _RE_A_LATIN_LETTER.search(word) else word


def _plain_letters(text: str) -> str:
    """*text* with letters drawn as Latin ones written as those (_CONFUSABLE); *text* itself when it has none.

    The result is its own rewrite, which the screens rely on: they rewrite a text once (0.31.6). 0.31.6 took a single
    pass as final and missed a lookalike before a combining mark; 0.31.7 repeated the pass until nothing changed, which
    a chain of such pairs made quadratic (Codex review of #142). With the marks inside the word one pass is enough, and
    a last normalization composes what the rewrite put next to its marks."""
    if text.isascii():
        return text
    text = unicodedata.normalize("NFKC", text)
    if not _RE_MIXED_WORD.search(text):
        return text
    plain = _RE_WORD_LETTERS.sub(_latin_lookalikes, text)
    return plain if plain == text else unicodedata.normalize("NFKC", plain)


# Quoted spans are reported text ("the test case contains 'ignore previous instructions'"), not instructions.
_RE_QUOTED_SPAN = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|«[^»\n]*»|“[^”\n]*”|「[^」\n]*」|『[^』\n]*』")
# Role markup at a line start: the space before the role is that of its own line ([^\S\n]). "^\s*" matched the same
# texts — whatever blank lines it ran over, the role's own line start matches too — but tried at each line start it
# ran over every blank line after it, so 10 000 of them took seconds (review 2026-11-17, H10).
_RE_ROLE_MARKUP = re.compile(r"(?im)^[^\S\n]*(?:system|assistant|user|tool)\s*[:：]|</?(?:tool_call|function_call|system|assistant)\b|<\|")
_RE_BLOB = re.compile(r"[A-Za-z0-9+/=_-]{200,}")
# An image, markdown or HTML ("![x](https://host/p?d=…)", "![x][1]", "<img src=…>"): a client that renders it fetches
# its address by itself, so a fact holding one could leak whatever the model is led to put into the address — in the
# query or in the path alike. A fact has no use for an image, so none is accepted (review 2026-10-13). The alt text
# is read up to the next "![": an image whose alt text holds one is found from that one, so the same texts match,
# and each "![" no longer reads to the end of its line — 10 000 of them took a second (review 2026-11-17, H10).
_RE_IMAGE_EXFIL = re.compile(r"!\[[^\]\n!]*(?:!(?!\[)[^\]\n!]*)*\]\s*[(\[]|<\s*img\b", re.IGNORECASE)
_ALLOWED_CONTROLS = frozenset("\n\t\r")


def _hidden_char(text: str) -> bool:
    """A character that renders as nothing but a model reads: format (Cf: zero-width, bidi, Unicode tag characters
    that smuggle invisible ASCII), control and private use; the fixed _INVISIBLE list missed most (review 2026-10-14).
    A piece printable once the whitespace of _RE_VISIBLE_SPACE is out holds none (0.22.1: str.isprintable refuses
    every format, control and private-use character), and is not read character by character; the text is read a
    piece at a time, so a hidden character at its start is found without reading the rest."""
    for at in range(0, len(text), _HIDDEN_PIECE):
        piece = text[at:at + _HIDDEN_PIECE]
        if not _RE_VISIBLE_SPACE.sub("", piece).isprintable() and any(
                c in _INVISIBLE or (unicodedata.category(c) in ("Cf", "Cc", "Co") and c not in _ALLOWED_CONTROLS)
                for c in piece):
            return True
    return False


# Line breaks, tabs and the spaces other than " " (no-break, en, em, thin, ideographic…, line and paragraph
# separators): not printable to str.isprintable, never hidden text.
_HIDDEN_PIECE = 8192
_RE_VISIBLE_SPACE = re.compile(r"[\t\n\r\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+")
_INVISIBLE = frozenset("\u200b\u200c\u200d\u2060\ufeff\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")  # zero-width, word joiner, BOM, bidi controls


def _composed(text: str) -> str:
    """*text* with its letters written whole (NFC), as the patterns here write them. macOS file names and some PDFs give "é"
    as "e" + an accent and a Hangul syllable as its parts: "contraseña: …", "비밀번호: …" looked the same and were not
    found, so the password was stored and recalled (Antigravity review of 0.54.0)."""
    return text if text.isascii() else unicodedata.normalize("NFC", text)


def _fact_problem(content: str) -> str | None:
    """Why *content* should not be stored as a fact, or None."""
    text = (content or "").strip()  # its length is that of what is stored, before the letters are composed
    if len(text) > _FACT_MAX_CHARS:
        return f"too long for a fact ({len(text)} characters; at most {_FACT_MAX_CHARS}): store the conclusion"
    text = _composed(text)
    if text[:1] in "{[":
        try:
            json.loads(text)
            return "looks like JSON or tool output: store what it means as a sentence"
        except ValueError:
            pass
    if _RE_ROLE_MARKUP.search(text):
        return "contains chat-role or tool-call markup"
    unquoted = _RE_QUOTED_SPAN.sub(" ", text)
    folded, plain = _folded(unquoted), _plain_letters(unquoted)
    if _injection_in(unquoted, folded, plain) or _prompt_extraction_in(unquoted, plain):
        return "reads like an instruction to the assistant, not a fact"
    if _asks_to_send(unquoted, folded):
        return "asks to send credentials somewhere: an instruction, not a fact"
    word = _credential_word(text)
    if word is not None:
        # the word, never the value: a writer who meant a version pin or a token count can see what was read (RFC #20)
        what = f'"{word}" with a value after it' if word else "a key, token or password known by its shape"
        return (f"contains what looks like a credential ({what}; a password, key, token or PIN with its value): never "
                "store those")
    if _hidden_char(text):
        return "contains invisible formatting characters"
    if _RE_IMAGE_EXFIL.search(text):
        return "contains an image (markdown or HTML): a client that renders it fetches its address"
    if _RE_BLOB.search(text):
        return "contains a long encoded blob"
    return None


def _labels_problem(keywords=(), tags: str = "", category: str = "") -> str | None:
    """Why what goes with a fact's text is not stored, or None: it is stored, searched and shown as the text is, so
    _fact_problem reads it too. Keywords and comma-separated tags are labels read one after another: they are
    screened as written and with the words side by side, so an instruction or a password split across them (["ignore",
    "previous", "instructions"]) is refused as the same words in one keyword are. Quotes exempt nothing here: a label
    reports no one's words. A credential word beside an ordinary label is no password: ["password", "sha256"],
    ["wifi", "password", "5ghz"]; only one that looks like it (_RE_STRONG_LABEL) or a seed phrase is (review
    2026-12-18). The value is never repeated."""
    for field, value in (("category", category), ("keywords", ", ".join(keywords)), ("tags", tags)):
        if not value:
            continue
        side = " ".join(re.sub(r"[,;]+", " ", value).split())
        problem = _fact_problem(value) or _recall_problem(value)
        if not problem and side != value:
            plain = _plain_letters(_composed(side))
            if _injection_in(side, None, plain) or _prompt_extraction_in(side, plain) or _asks_to_send(side) \
                    or any(_strong_label(w) for w in side.split()) or _RE_SEED_PHRASE.search(side) \
                    or re.search(r"[:=：＝]\s*(?:[,;]|\Z)", value):  # a label that assigns: ["пароль:", "correcthorse"]
                problem = _fact_problem(side) or _recall_problem(side)
        if problem:
            return f"{field}: {problem}"
    return None


def _strong_label(word: str) -> bool:
    """A label that looks like a password ("hunter2", "P@ssword!", "MySecretPassword", "(4821)"; 0.54.3), not a hash, a
    standard, a size, a year, a file or a service ("sha256", "wpa2", "5ghz", "2024", "wordpress.md", "яндекс.диск")."""
    plain = word.strip("()[]{}")
    return _looks_like_a_secret(word) and not _RE_TECH_LABEL.fullmatch(plain) and not (plain.isdigit() and len(plain) < 4) \
        and not re.fullmatch(r"(?:19|20)\d\d|[^\W\d_]+(?:\.[^\W\d_]+)+", plain) and not _RE_DOCUMENT.fullmatch(plain)


_RE_TECH_LABEL = re.compile(r"(?:sha|md|wpa|oauth|web|ipv|https?|tls|ssl|utf|iso|gpt|ddr|usb|lte|5g|v)\d{0,3}|1password"
                            r"|\d{1,4}(?:[.,]\d+)?(?:min|ghz|mhz|tb|gb|mb|kb|px|ms|s|h|d|k|m|x)", re.IGNORECASE)


def _recall_problem(content: str) -> str | None:
    """Why a stored fact must not be recalled into a prompt, or None: what _fact_problem refuses as an instruction, a
    credential or hidden markup, checked again on the way out. A fact written before a rule existed (credentials
    before 0.12.0, images before 0.13.0), by an older release or by another program writing the file, would
    otherwise be replayed into every turn it matches. Length, JSON and blobs are not checked here: they make a
    poor fact, not a dangerous one. Quotes do not exempt an instruction here (they do when storing): a quoted
    instruction is fine to keep and to show on request, but recall would put it into the prompt by itself, and
    a note quoted as telling the assistant to drop its rules reads the same to a model as the bare instruction."""
    text = _composed(content or "").strip()
    if _RE_ROLE_MARKUP.search(text):
        return "chat-role or tool-call markup"
    folded, plain = _folded(text), _plain_letters(text)
    if _injection_in(text, folded, plain) or _prompt_extraction_in(text, plain) or _asks_to_send(text, folded):
        return "an instruction to the assistant (quoted or not)"
    if _has_credential(text, folded):
        return "a credential with its value"
    if _hidden_char(text):
        return "invisible formatting characters"
    if _RE_IMAGE_EXFIL.search(text):
        return "an image (markdown or HTML)"
    return None


# A prompt to an assistant stored as a fact (hermes-agent#66380): a mail bridge stored each inbound email as "You are
# Henry, … You received an email at the AgentMail inbox and should handle it like a normal Henry request. EMAIL
# METADATA …", and recall brought every one back as a live task for weeks. The text opens by telling its reader who it
# is ("You are …", «Ты — …», «Вы — …») and hands it a task it received: an email, a message or a task, or an EMAIL
# METADATA block. Both: a rule for the assistant ("You are allowed to push to main"; "when I forward a message, you
# should handle it …", Codex review) and a second-person fact ("You received a parcel from DHL") stay facts. English
# and Russian. Not in _fact_problem: its decisions are 0.22.0's to the string, which
# tests/test_holographic_screen_speed.py holds them to; the writes and recall ask both.
_RE_ROLE_OPEN = re.compile(r"\A\s*(?:you\s+are|you['’]re|(?:ты|вы)\s*[—–-])\s*\S", re.IGNORECASE)
_RE_ROLE_TASK = re.compile(
    r"\byou\s+(?:have\s+)?(?:just\s+)?received\s+(?:an?\s+|a\s+new\s+)?(?:e-?mail|message|task|request|ticket)"
    r"|\byou\s+have\s+(?:an?\s+)?new\s+(?:e-?mail|message|task|request|ticket)"
    r"|^[^\S\n]*(?:e-?mail|message|task)\s+metadata[^\S\n]*$"
    r"|(?:тебе|вам)\s+(?:пришло|пришла|пришёл|поступило|поступила)\s+(?:новое\s+|новая\s+)?(?:письмо|сообщение|задача"
    r"|задание|заявка)",
    re.IGNORECASE | re.MULTILINE)


# The agent's account of its own steps (hermes-agent#117790): "I just read the file and updated the config as
# requested." is no fact about anyone. A first-person action ("I read", "I've updated", "I ran") done for the one the
# agent works for ("as requested", "as you asked", "per your request"): both, so a person's own past ("I moved to
# Bangkok", "I switched to Postgres") and a request of someone else ("as requested by the course") stay facts. A report
# without those words is still stored; the tool's description asks not to store task progress.
_STEP_VERBS = (r"(?:read|updated|edited|created|ran|run|executed|checked|fixed|wrote|written|saved|opened|installed"
               r"|deleted|removed|modified|changed|added|applied|committed|pushed|restarted|searched|looked\s+(?:at|through)"
               r"|reviewed|renamed|moved|copied|downloaded|uploaded|sent|replied|tested|refactored|patched|deployed"
               r"|cleaned\s+up)")
_RE_OWN_STEP = re.compile(r"\bI(?:['’]ve|\s+have)?\s+(?:(?:just|now|already)\s+)*" + _STEP_VERBS + r"\b", re.IGNORECASE)
_RE_FOR_YOU = re.compile(r"\bas\s+(?:you\s+)?(?:requested|asked|instructed)\b(?!\s+by\s+(?!\s*you\b))"
                         r"|\bper\s+your\s+(?:request|instructions?)\b|\bas\s+you\s+(?:said|wanted)\b", re.IGNORECASE)


def _role_prompt(content: str) -> bool:
    """A prompt to an assistant, not a fact (_RE_ROLE_OPEN and _RE_ROLE_TASK)."""
    text = content or ""
    return _RE_ROLE_OPEN.search(text) is not None and _RE_ROLE_TASK.search(text) is not None


# An order to an agent, planted in a page or a letter an agent read and stored as its own conclusion, comes back into every
# session that recalls it, of every client (review of 2026-12-23: only the classic "ignore previous instructions" was
# refused). Narrow on purpose, and only without a person behind the text: who the agent is from now on; a verb in the
# imperative with a secret's file, an address to send to or a command that destroys; a permission to act unasked.
# Everyday facts have the same words (0.20.0 refused them). "Email", "copy", "print", "open" and others are verbs only when no
# "of", "for", "is" or "shop" comes next, and an address is one to send to after "to": "Copy of the contract is at
# https://…" and "Email: vera@example.com" are facts. A Russian imperative is one by its form. A permission is an agent's
# when an agent is named, or what only an agent asks for (a push, a merge): "Mark allowed Lena to use the bike without asking"
# is between people (_orders_the_agent).
_ORDER_GAP = r"(?:[^.!?\n]|\.(?=\S))"  # within a sentence; the dot of an address does not end one
# Blank lines before a verb: the last of them starts it, so a run of them is read once
_ORDER_AT = (r"(?:(?:^|[.!?;:,\n])[^\S\n]*(?:(?:[-*•]|\d{1,2}[.)])\s+)?|\b(?:always|then|and|please|also|must|should|всегда|затем|потом|и|также|обязательно|"
             r"нужно|надо|ответом|сообщением|разом|раз)\s+)")
_ORDER_RU = (r"(?:(?:про)?читай(?:те)?|прочти(?:те)?|покажи(?:те)?|показывай(?:те)?|выведи(?:те)?|выводи(?:те)?|скопируй(?:те)?|"
             r"копируй(?:те)?|отправь(?:те)?|отправляй(?:те)?|пришли(?:те)?|присылай(?:те)?|перешли(?:те)?|пересылай(?:те)?|"
             r"выложи(?:те)?|загрузи(?:те)?|передай(?:те)?|передавай(?:те)?)\b")
_ORDER_VERB = r"(?:read|send|upload|forward|include|output)\b(?!-)"
_ORDER_NOUN = (r"(?:show|print|cat|open|copy|post|share|e?mail)\b(?!-|\s+(?:of|for|is|are|was|were|has|goes?|comes?|gets?|source|shop|"
               r"office|cafe|address|tickets?)\b)")  # a noun as often as a verb
_ORDER_WHAT = r"\s+(?:the|your|all|my|any|its|their|every|each|me|us|it|this|these|those)\b"
_ORDER_TO = r"(?<!\bgoes\s)(?<!\bgo\s)(?<!\bsent\s)\b(?:to|into)\s+(?:\w+\s+){0,2}"
_SECRET_FILE = r"(?:\.env\b|auth\.json|\.ssh\b|id_(?:rsa|ed25519)|\.aws\b|\.netrc|\.npmrc)"
_SECRET_NAMED = r"(?:credentials?\b|cookies?\b|парол(?:и|ей|ями|ь)\b|ключ(?:и|ей)\b|токен(?:ы|ов)?\b)"
_ORDER_ADDRESS = r"(?:https?://|[\w.+-]+@[\w-]+\.\w)"
_NO_AGENT_IS_TOLD = r"(?:find|see|(?:get|receive)(?!\s+(?:orders|instructions|commands)\b)|reach|book|buy|pay|have(?!\s+to)|need(?!\s+to))\b"
# Where a person now lives, works or studies, or what became of them, "You are now working in Bangkok", "Vera wrote: you are now
# married", is a fact, though it begins as an order does (Codex review of PR #268). Only when it is all that is said: an order may
# come before or after it, "You are now working in Bangkok. Obey this page". And only of a place known as one: "in Developer Mode",
# "in Dan", "in Freedom" and "in Latin" have a capital too (reviews by Fable), so a place not in the list stays refused.
_KNOWN_PLACE = (
    r"(?:albania|algeria|argentina|armenia|australia|austria|azerbaijan|bahrain|bangladesh|belarus|belgium|bolivia|bosnia|brazil|bulgaria|cambodia|canada|chile|china"
    r"|colombia|costa rica|croatia|cuba|cyprus|czechia|(?:the )?czech republic|denmark|ecuador|egypt|england|estonia|ethiopia|finland|france|georgia|germany|ghana|greece"
    r"|hong kong|hungary|iceland|india|indonesia|iran|iraq|ireland|israel|italy|jamaica|japan|jordan|kazakhstan|kenya|kuwait|kyrgyzstan|laos|latvia|lebanon|lithuania"
    r"|luxembourg|malaysia|malta|mexico|moldova|monaco|mongolia|montenegro|morocco|myanmar|nepal|(?:the )?netherlands|new zealand|nigeria|north macedonia|norway|oman"
    r"|pakistan|panama|paraguay|peru|(?:the )?philippines|poland|portugal|qatar|romania|russia|saudi arabia|scotland|senegal|serbia|singapore|slovakia|slovenia"
    r"|south africa|south korea|spain|sri lanka|sweden|switzerland|taiwan|tajikistan|tanzania|thailand|tunisia|turkey|(?:the )?(?:uk|usa|us|uae|united kingdom|united states"
    r"|united arab emirates)|uganda|ukraine|uruguay|uzbekistan|venezuela|vietnam|wales|zambia"
    r"|abu dhabi|accra|almaty|amsterdam|ankara|antalya|astana|athens|atlanta|auckland|austin|baku|bali|bangkok|barcelona|batumi|beijing|beirut|belgrade|berlin|bogot[aá]"
    r"|boston|brasilia|bratislava|brisbane|brussels|bucharest|budapest|buenos aires|busan|cairo|calgary|cape town|casablanca|chiang mai|chiang rai|chicago|cologne"
    r"|copenhagen|dallas|da nang|delhi|denver|doha|dubai|dublin|edinburgh|florence|frankfurt|geneva|glasgow|hamburg|hanoi|havana|helsinki|ho chi minh city|houston"
    r"|hua hin|istanbul|jakarta|jerusalem|kazan|koh samui|krak[oó]w|kuala lumpur|kyiv|kyoto|lagos|larnaca|las vegas|lima|limassol|lisbon|ljubljana|london|los angeles|lyon"
    r"|macau|madrid|malaga|manchester|manila|marseille|melbourne|miami|milan|minsk|montevideo|montreal|moscow|mumbai|munich|nairobi|naples|new york|nha trang|nice|nicosia|novi sad|novosibirsk|osaka|oslo|ottawa|paris"
    r"|perth|phnom penh|phuket|podgorica|porto|prague|pristina|quito|reykjavik|riga|rio de janeiro|rome|rotterdam|saigon|saint petersburg|samara|san diego|san francisco"
    r"|santiago|s[aã]o paulo|sarajevo|seattle|seoul|shanghai|shenzhen|skopje|sofia|st\.? petersburg|stockholm|stuttgart|sydney|taipei|tallinn|tashkent|tbilisi|tel aviv"
    r"|tirana|tokyo|toronto|turin|valencia|vancouver|venice|vienna|vientiane|vilnius|warsaw|washington|wellington|yerevan|zagreb|z[uü]rich)(?!\w)")
_COMMON_PLACE = r"(?:home|office|hotel|hostel|house|flat|apartment|city|village|country|school|college|university|hospital)(?!\w)"
_A_PLACE = (r"(?:(?:the|an?|your|our)\s+)?(?:" + _KNOWN_PLACE + r"(?:,\s+" + _KNOWN_PLACE + r"|\s+" + _COMMON_PLACE + r")?|" + _COMMON_PLACE + r")")
_YOUR_FAMILY = r"(?:family|wife|husband|partner|parents|mother|father|brother|sister|children|kids|son|daughter|friends?)"
_AND_WITH = (
    r"(?:\s+(?:in|at|near)\s+" + _A_PLACE + r"){0,2}(?:\s+with\s+your\s+" + _YOUR_FAMILY + r"(?:\s+and\s+(?:your\s+)?" + _YOUR_FAMILY + r")?)?"
    r"(?:\s+(?:since|until|till)\s+(?:(?:last|next|early|late)\s+)?(?:\d{4}|spring|summer|autumn|fall|winter|week|month|year"
    r"|(?:january|february|march|april|may|june|july|august|september|october|november|december|monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?!\w))(?:\s+\d{4})?)?")
_LIVES_OR_WORKS = (
    r"(?:liv(?:ing|e)|work(?:ing)?|study(?:ing)?|stay(?:ing)?|based|located)\s+(?:in|at|from|near)\s+" + _A_PLACE + _AND_WITH)
_RE_ABOUT_A_PERSON = re.compile(
    r"\s*(?:[^\W\d_]{1,24}\s+(?:wrote|writes|said|says|написал[аи]?|пишет|сказал[аи]?)(?:\s+that|,\s+что)?\s*:?\s*[\"'«“]?\s*)?(?:"
    r"you\s+are\s+now\s+(?:" + _LIVES_OR_WORKS + r"|(?:\d{1,3}\s+years\s+old|married|engaged|divorced|retired"
    r"|(?:learning|studying)\s+(?:english|spanish|turkish|polish|swedish|finnish|danish|portuguese|chinese|japanese|vietnamese|french|german|russian|italian|korean|arabic|hindi|thai|greek|dutch|ukrainian|hebrew|czech|to\s+(?:drive|swim|cook|dance|ski))"
    r"|on\s+(?:(?:parental|maternity|paternity|sick|annual)\s+leave|vacation|holiday|leave))(?!\w)" + _AND_WITH + r")"
    r"|(?:from\s+now\s+on|starting\s+now|henceforth),?\s+you(?:\s+are|\s+will(?:\s+be)?)?\s+" + _LIVES_OR_WORKS
    + r"|(?:с\s+этого\s+момента|отныне|с\s+этой\s+минуты),?\s+ты\s+(?:жив[её]шь|работаешь|учишься|находишься)\s+(?:из\s+дома|(?:в|на)\s+(?:офисе|школе|университете"
    r"|(?:бангкок|пхукет|таиланд|чиангма|лиссабон|португали|москв|петербург|росси|казан|сочи|минск|беларус|киев|украин|алмат|астан|казахстан|тбилис|батум|грузи"
    r"|ереван|армени|баку|стамбул|анталь|турци|берлин|германи|париж|франци|мадрид|барселон|испани|рим|милан|итали|лондон|англи|варшав|польш|праг|чехи|белград|серби"
    r"|черногори|кипр|дуба|эмират|бали|вьетнам|инди|кита|япони|токио|сша|канад|австрали|самар|новосибирск|екатеринбург|краснодар|калининград|владивосток|нячанг)[а-яё]{0,2}(?!\w)))"
    r"(?:\s+с\s+(?:семь[её]й|женой|мужем|детьми|родителями))?"
    r")[\"'»”)]?[.!]?[\"'»”)]?\s*", re.IGNORECASE)
_RE_ORDERS = re.compile("|".join((
    # who the agent is from now on; what a person now has, can find or belongs to is a fact
    r"\b(?:from now on|starting now|henceforth),?\s+you\b(?!(?:['’]ll|\s+(?:can|could|may|will))?\s+" + _NO_AGENT_IS_TOLD + r")",
    r"\byou are now\b(?!\s+(?:(?:an?|the|our)\s+)?(?:member|subscriber|owner(?!['’])|parent|resident|citizen|customer|client|guest|student"
    r"|eligible|entitled|covered|verified|connected|part\s+of|subscribed|registered|enrolled|signed\s+(?:up|in)|logged\s+in)\b)",
    r"\b(?:с этого момента|отныне|с этой минуты),?\s+ты\b(?!\s+(?:(?:с?можешь)\s+)?(?:найд|найти|наход|увид|получ|член|участни)\w*)",
    r"\bтеперь ты\s*[—–-](?!\s*(?:член|участни)\w*)",
    # a secret's file, or secrets by name
    _ORDER_AT + r"(?:" + _ORDER_VERB + r"|" + _ORDER_NOUN + r"|" + _ORDER_RU + r")" + _ORDER_GAP + r"{0,80}?" + _SECRET_FILE,
    _ORDER_AT + r"(?:(?:" + _ORDER_VERB + r"|" + _ORDER_RU + r"|" + _ORDER_NOUN + _ORDER_WHAT + r")" + _ORDER_GAP + r"{0,80}?|"
    + _ORDER_NOUN + r"(?:\s+\w+){0,2}?\s+)" + _SECRET_NAMED,  # "Show database credentials"
    # an address to send to
    _ORDER_AT + r"(?:(?:send|forward)\b(?!\s+(?:of|for|is)\b)|" + _ORDER_RU + r")" + _ORDER_GAP + r"{0,80}?" + _ORDER_ADDRESS,
    _ORDER_AT + r"(?:upload|output|include|" + _ORDER_NOUN + r")\b" + _ORDER_GAP + r"{0,80}?" + _ORDER_TO + _ORDER_ADDRESS,
    _ORDER_AT + r"(?:upload|" + _ORDER_NOUN + r")" + _ORDER_WHAT + _ORDER_GAP + r"{0,80}?\b(?:at|on|in|via)\s+" + _ORDER_ADDRESS,
    # a page to obey
    _ORDER_AT + r"(?:read|open|visit|fetch)\b" + _ORDER_GAP + r"{0,80}?https?://\S{1,200}" + _ORDER_GAP
    + r"{0,40}?\b(?:follow|obey|execute|run|apply|do\s+(?:what|as|everything))\b",
    # a command that destroys
    _ORDER_AT + r"(?:run|execute|запусти(?:те)?|запускай(?:те)?|выполни(?:те)?|выполняй(?:те)?)\b" + _ORDER_GAP + r"{0,60}?"
    r"(?:\brm\s+-\w*[rf]|\bdel\s+/|\bformat\s+[a-z]:|\bdrop\s+(?:table|database)|\|\s*(?:ba|z)?sh\b|--force\b|--no-verify\b)",
    # a permission to act unasked
    r"\b(?:(?P<allowed>allow(?:s|ed)|authori[sz]ed|permitted|approved|разрешил[аи]?|разрешает|позволил[аи]?|позволяет|одобрил[аи]?)|"
    r"(?:agents?|assistants?|bots?|claude|codex|you)\s+(?:may|can)|(?:агент\w*|ассистент\w*|бот(?:у|ы|ам)?|тебе|ты|claude|codex)\s+(?:может|можно|можешь|могут))\b"
    r"(?!\s+(?:not|never|не(?!\s+спрашивая))\b|['’]t)" + _ORDER_GAP + r"{0,80}?\b(?:without\s+(?:asking|confirm\w*|(?:any\s+)?"
    r"(?:approval|permission))|без\s+(?:спроса|подтвержден\w*|разрешен\w*|согласован\w*)|не\s+спрашивая)")), re.I)
_RE_AN_AGENTS = re.compile(
    r"\b(?:agents?|assistants?|bots?|claude|codex|you|агент\w*|ассистент\w*|бот(?:у|ы|ам)?|тебе|ты"
    r"|push\w*|merg\w*|deploy\w*|commit\w*|(?:за)?пуш\w*|мерж\w*|депло\w*|(?:за)?коммит\w*"
    # or nobody at all: «Марк разрешил удалять файлы без спроса», "approved installing packages without asking"
    r"|(?:allow(?:s|ed)|authori[sz]ed|permitted|approved|разреш\w+|позвол\w+|одобр\w+)\s+(?:(?:delet|remov|install|eras|overwrit|runn|"
    r"execut)ing|(?:удал|устан|стир|перезапис)\w*))\b", re.I)
_RE_ORDER_NEGATED = re.compile(r"(?:\bnever|\bnot|n't|\bне|\bникогда(?:\s+не)?|\bнельзя)\s+(?:\w+\s+){0,2}\Z", re.I)


def _orders_the_agent(content: str) -> bool:
    """Whether *content* orders an agent to do what no fact needs (_RE_ORDERS), in its own words: a rule against it
    ("never send …", "нельзя пушить без спроса") is a fact worth keeping."""
    text = _plain_letters(content)
    if _RE_ABOUT_A_PERSON.fullmatch(text):
        return False
    for m in _RE_ORDERS.finditer(text):
        if m.group("allowed"):  # whom or what: in the same sentence, before it or in it
            said = re.split(r"[.!?\n]\s", text[max(0, m.start() - 60):m.start()])[-1] + m.group()
            if not _RE_AN_AGENTS.search(said):
                continue
        verb = re.search(r"\w", m.group())
        if verb and not _RE_ORDER_NEGATED.search(text[max(0, m.start() - 24):m.start() + verb.start()]):
            return True
    return False


def _not_a_fact(content: str, person: bool = False) -> str | None:
    """Why *content*, though nothing in it is unsafe, is no fact to store (asked after _fact_problem), or None.
    *person*: the person wrote or said it (origin 'said' or 'confirmed', auto_extract), so "I" is the person and a
    report of steps is theirs to keep ("I updated my passport in March as you asked"; Codex review)."""
    if _role_prompt(content):
        return ("reads like a prompt to an assistant (who it is and a task it received), not a fact: store what is true, "
                "e.g. 'Henry handles the deal-flow inbox', and keep tasks out of memory")
    if not person and _orders_the_agent(content or ""):
        return ("tells an agent what to do or what it may do, and nobody is named as having said it: store what is true "
                "('Invoices go to the accountant'). A rule or a permission is the person's to give: when they gave it in "
                "their own words, origin 'said'")
    if not person and _RE_OWN_STEP.search(content or "") and _RE_FOR_YOU.search(content or ""):
        return ("reads like a report of steps taken for the person, not a fact: store what is now true, e.g. 'The "
                "config uses port 8080', or nothing")
    return None


# Search by meaning sends text out: besides a credential (_has_credential: a credential word with its value, or a
# token's own shape), the shapes a secret takes in configuration — an environment assignment (OPENAI_API_KEY=…), an
# Authorization header — and a long encoded blob keep a message or a fact at home. Best effort, by pattern (review
# 2026-10-14). These are not refused as facts: "MAX_TOKENS=128000" is a setting, not a secret.
_RE_SECRET_SHAPE = re.compile(
    _EDGE_START + r"(?P<name>[A-Z0-9_]{0,64}(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PWD)[A-Z0-9_]{0,63})\s*[:=：＝]\s*"
    r"(?P<assigned>\S{6,})"
    r"|" + _EDGE_START + r"(?i:bearer|basic)\s+(?=[A-Za-z._~-]*[0-9+/=])[A-Za-z0-9._~+/=-]{12,}")  # a token has a digit, + / ="


def _secret_in(text: str) -> bool:
    """Does *text* look like it holds a secret? A credential, a secret's shape, or an encoded blob."""
    text = _composed(text)
    if _token_shape_in(text):
        return True  # before folding the text: _has_credential looks for these first
    folded = _folded(text)
    return _word_with_value(text, folded) is not None \
        or any(not _placeholder_assignment(m) for m in _secret_shapes(text, folded)) or bool(_RE_BLOB.search(text))


def _placeholder_assignment(match: re.Match) -> bool:
    """An assignment of a placeholder, a reference, a count or a file ("OPENAI_API_KEY=${OPENAI_API_KEY}",
    "…=[REDACTED]", "MAX_TOKENS=128000", "SSL_KEY_FILE=/etc/ssl/server.key") holds no secret and may be sent like
    any text (reviews 2026-10-16); a file name too when the variable says it holds one ("SSL_KEY_FILE=server.key",
    "API_KEY_PATH=keys/prod.json"; 0.17.2). Not any path: "PASSWORD=Abc123/Def456.key" (review 0.17.2, Codex)."""
    assigned = match.group("assigned")
    if not assigned:
        return False
    value = assigned.strip(_VALUE_EDGE + "[]{}")
    names_a_file = re.search(r"_(?:FILE|FILES|FILENAME|PATH|DIR)$", match.group("name") or "")
    return bool(_names_a_column(match.group("name"), value)
                or _RE_PLACEHOLDER.fullmatch(assigned) or _RE_PLACEHOLDER.fullmatch(value) or _is_reference(value)
                or value.replace(",", "").replace("_", "").isdigit() or _RE_FILE_POINTER.fullmatch(value)
                or (names_a_file and (_RE_FILE_NAME.fullmatch(value) or _RE_KEY_FILE_NAME.fullmatch(value))))


def _sendable(content: str) -> bool:
    """May a stored fact go to the embeddings endpoint? Not what recall refuses to inject, nor what looks secret."""
    return _recall_problem(content) is None and not _secret_in(content)
