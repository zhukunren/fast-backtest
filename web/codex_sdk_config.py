"""Reviewed SDK launch policy shared by generation and native research."""

SDK_VERSION = "0.160.0"
TOOL_NAMESPACE = "strategy_production"
NATIVE_TOOLS_VERSION = "strategy-tools-v1"


def sdk_config(workspace, home, *, native=False):
    from openai_codex import CodexConfig

    return CodexConfig(
        cwd=str(workspace),
        env={"CODEX_HOME": str(home)},
        config_overrides=(
            'cli_auth_credentials_store="file"',
            'model_provider="openai"',
            "project_doc_max_bytes=0",
            "features.shell_tool=false",
            "features.apply_patch_freeform=false",
            "features.multi_agent=false",
            "features.apps=false",
            'web_search="disabled"',
            "features.plugins=false",
            "features.hooks=false",
            "features.skip_host_skill_discovery=true",
            "features.browser_use=false",
            "features.browser_use_external=false",
            "features.computer_use=false",
            (
                'features.code_mode={enabled=false,direct_only_tool_namespaces=["strategy_production"]}'
                if native
                else "features.code_mode=false"
            ),
            "features.code_mode_host=false",
            "features.unified_exec=false",
            "features.image_generation=false",
            "features.view_image=false",
            "features.skill_search=false",
            "features.workspace_dependencies=false",
            "features.worktrees=false",
        ),
    )
