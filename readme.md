organizational_ai/
│
├── app/
│   ├── main.py                       # FastAPI entrypoint (orchestrator startup)
│   ├── config/
│   │   ├── settings.yaml             # Global configs (dynamic; can be changed via admin UI)
│   │   ├── agents/                   # Agent-level dynamic configs (loaded via YAML/JSON)
│   │   │   ├── jira_agent.yaml
│   │   │   ├── confluence_agent.yaml
│   │   │   ├── outlook_agent.yaml
│   │   │   ├── pinecone_agent.yaml
│   │   │   └── reporter_agent.yaml
│   │   ├── prompts/                  # System prompts (dynamic, hot-reloadable)
│   │   │   ├── orchestrator_prompt.yaml
│   │   │   ├── agentmaster_prompt.yaml
│   │   │   ├── reporter_prompt.yaml
│   │   │   └── templator_prompt.yaml
│   │   └── templates/                # Dynamic templates for user communication
│   │       ├── jira/
│   │       │   ├── create_issue.md
│   │       │   ├── update_issue.md
│   │       │   ├── sprint_summary.md
│   │       │   └── confirm_delete.md
│   │       └── confluence/
│   │           ├── create_page.md
│   │           ├── summary_page.md
│   │           └── update_page.md
│   │
│   ├── core/
│   │   ├── orchestrator.py           # Main planner/router (decides which AgentMaster to use)
│   │   ├── planner.py                # Query analyzer (intent extraction, step planning)
│   │   ├── context_manager.py        # Handles short-term & long-term memory (Redis/Postgres)
│   │   ├── state_manager.py          # Session context + concurrency-safe tracking
│   │   └── executor.py               # Executes agent actions sequentially or in parallel
│   │
│   ├── agentmasters/
│   │   ├── __init__.py
│   │   ├── jira_master.py            # Manages Jira agents (create/update/delete/sprint)
│   │   ├── confluence_master.py
│   │   ├── outlook_master.py
│   │   ├── pinecone_master.py        # Handles retrieval & hybrid search orchestration
│   │   └── templator_master.py       # Template generator agent master
│   │
│   ├── agents/
│   │   ├── base_agent.py             # Base abstract agent (shared logic for all agents)
│   │   ├── jira/
│   │   │   ├── create_agent.py
│   │   │   ├── update_agent.py
│   │   │   ├── delete_agent.py
│   │   │   └── sprint_agent.py
│   │   ├── confluence/
│   │   │   ├── create_agent.py
│   │   │   ├── update_agent.py
│   │   │   └── fetch_agent.py
│   │   ├── outlook/
│   │   │   ├── mail_fetch_agent.py
│   │   │   ├── calendar_agent.py
│   │   │   └── meeting_agent.py
│   │   ├── pinecone/
│   │   │   ├── query_agent.py
│   │   │   └── sync_agent.py
│   │   └── reporter/
│   │       ├── reporter_agent.py     # Validates completeness, missing data, confirmation step
│   │       └── audit_logger.py       # Logs issues or validation failures
│   │
│   ├── tools/
│   │   ├── jira_tools.py             # Jira API wrapper functions
│   │   ├── confluence_tools.py
│   │   ├── outlook_tools.py
│   │   ├── pinecone_tools.py
│   │   ├── memory_tools.py           # Redis/Postgres connectors for memory context
│   │   └── validation_tools.py       # Reporter validation utils
│   │
│   ├── adapters/
│   │   ├── __init__.py
│   │   ├── jira_adapter.py           # Auth, token refresh, API key mgmt
│   │   ├── confluence_adapter.py
│   │   ├── outlook_adapter.py
│   │   ├── pinecone_adapter.py
│   │   └── base_adapter.py           # Shared adapter logic (OAuth2, JWT, secrets rotation)
│   │
│   ├── database/
│   │   ├── models.py                 # ORM models (User, Memory, AuditLogs, Configs)
│   │   ├── schemas.py
│   │   ├── session.py                # DB session creation & async handling
│   │   └── vector_sync.py            # Handles Pinecone sync (webhook receiver)
│   │
│   ├── services/
│   │   ├── webhook_service.py        # Jira/Confluence webhook ingestion & upsert to Pinecone
│   │   ├── sync_service.py           # Periodic sync jobs
│   │   ├── memory_service.py         # Unified memory CRUD operations
│   │   └── monitoring_service.py     # Health checks, latency, retry logic
│   │
│   ├── api/
│   │   ├── routes/
│   │   │   ├── query_router.py       # /query endpoint (user query entrypoint)
│   │   │   ├── webhook_router.py     # /webhook endpoint for Jira/Confluence
│   │   │   ├── config_router.py      # Manage YAML config updates via admin UI
│   │   │   └── memory_router.py
│   │   ├── middlewares/
│   │   │   ├── logging_middleware.py
│   │   │   ├── auth_middleware.py
│   │   │   └── request_tracer.py
│   │   └── dependencies.py
│   │
│   ├── utils/
│   │   ├── logger.py
│   │   ├── error_handler.py
│   │   ├── async_utils.py
│   │   ├── config_loader.py          # Hot reload YAML/JSON configs dynamically
│   │   └── response_formatter.py
│   │
│   └── tests/
│       ├── test_agents/
│       ├── test_agentmasters/
│       ├── test_api/
│       ├── test_concurrency/
│       └── test_memory/
│
├── scripts/
│   ├── init_db.py
│   ├── load_configs.py
│   └── reindex_pinecone.py
│
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── README.md
└── .env