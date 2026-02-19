"""AI 模块初始化冒烟测试（历史文件名保留为 test_e2e）。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai import ConstraintParser, IterationEngine, QwenClient
from config import get_config


def test_ai_smoke_initialization() -> None:
    """验证 AI 核心组件初始化与约束解析，不覆盖完整生成-回测闭环。"""
    print("=" * 60)
    print("Smoke Test: AI Strategy Agent Initialization")
    print("=" * 60)

    # 1. 测试配置加载
    print("\n[TEST 1] Config Loading...")
    cfg = get_config(reload=True)
    assert cfg.ai.model, "ai.model should not be empty"
    assert cfg.backtest.start_time and cfg.backtest.end_time, "backtest date range should not be empty"
    print("[OK] Config loaded successfully")
    print(f"  - AI model: {cfg.ai.model}")
    print(f"  - Backtest dates: {cfg.backtest.start_time} ~ {cfg.backtest.end_time}")

    # 2. 测试约束解析
    print("\n[TEST 2] Constraint Parsing...")
    parser = ConstraintParser()
    request = "收益率>50%,回撤<15%"
    constraints = parser.parse(request)
    assert constraints, "constraints should not be empty"
    print("[OK] Constraint parsing successful")
    print(f"  - Request: {request}")
    for c in constraints:
        print(f"  - Constraint: {c.metric} {c.op} {c.value}")

    # 3. 测试Qwen客户端初始化
    print("\n[TEST 3] Qwen Client Initialization...")
    client = QwenClient(
        api_key=cfg.ai.api_key,
        model=cfg.ai.model,
        base_url=cfg.ai.base_url,
        timeout_sec=cfg.ai.timeout_sec,
    )
    assert client.model == cfg.ai.model, "QwenClient model mismatch"
    print("[OK] Qwen client initialized successfully")
    print(f"  - Model: {client.model}")
    print(f"  - Base URL: {client.base_url}")

    # 4. 测试迭代引擎初始化
    print("\n[TEST 4] Iteration Engine Initialization...")
    template_path = Path("strategies") / "templates" / "template.py"
    assert template_path.exists(), f"template missing: {template_path}"
    output_dir = Path(cfg.ai.output_dir)
    engine = IterationEngine(client, template_path, output_dir)
    assert engine is not None
    print("[OK] Iteration engine initialized successfully")
    print(f"  - Template: {template_path}")
    print(f"  - Output dir: {output_dir}")

    # 5. 演示流程说明
    print("\n[INFO] Complete Workflow Description")
    print("""
Iterative Optimization Workflow:
1. User input natural language requirements (e.g., "Dual MA, return>50%")
2. Constraint parser extracts target metrics
3. Strategy generator calls Qwen AI to generate strategy code
4. Validate syntax correctness
5. Backtest executor runs backtests
6. Metrics analyzer calculates backtest metrics
7. Iteration engine checks constraints:
   [OK] Satisfied -> Save strategy and optionally promote to builtin
   [FAIL] Not satisfied -> Feedback to generator, start next iteration

Example command:
  python -m ai.cli --request "Dual MA strategy, return>30%" --name "test" --max-iters 3

Features:
  - Natural language constraint parsing (supports Chinese)
  - Multi-round iterative optimization
  - Complete backtest integration
  - Comprehensive metrics calculation (13+ metrics)
  - Strategy version management and promotion
  - Flexible configuration (environment variable override)
""")

    print("\n" + "=" * 60)
    print("All tests passed! System is ready.")
    print("=" * 60)


if __name__ == "__main__":
    try:
        test_ai_smoke_initialization()
        sys.exit(0)
    except AssertionError as e:
        print(f"[FAIL] {e}")
        sys.exit(1)
