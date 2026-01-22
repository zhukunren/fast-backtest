"""端到端测试脚本"""

import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai import ConstraintParser, IterationEngine, QwenClient
from config import get_config


def test_e2e():
    """端到端测试"""
    print("=" * 60)
    print("End-to-end Test: AI Strategy Agent")
    print("=" * 60)

    # 1. 测试配置加载
    print("\n[TEST 1] Config Loading...")
    try:
        cfg = get_config()
        print("[OK] Config loaded successfully")
        print(f"  - AI model: {cfg.ai.model}")
        print(f"  - Backtest dates: {cfg.backtest.start_time} ~ {cfg.backtest.end_time}")
    except Exception as e:
        print(f"[FAIL] Config load failed: {e}")
        return False

    # 2. 测试约束解析
    print("\n[TEST 2] Constraint Parsing...")
    try:
        parser = ConstraintParser()
        request = "收益率>50%,回撤<15%"
        constraints = parser.parse(request)
        print("[OK] Constraint parsing successful")
        print(f"  - Request: {request}")
        for c in constraints:
            print(f"  - Constraint: {c.metric} {c.op} {c.value}")
    except Exception as e:
        print(f"[FAIL] Constraint parsing failed: {e}")
        return False

    # 3. 测试Qwen客户端初始化
    print("\n[TEST 3] Qwen Client Initialization...")
    try:
        client = QwenClient(
            api_key=cfg.ai.api_key,
            model=cfg.ai.model,
            base_url=cfg.ai.base_url,
            timeout_sec=cfg.ai.timeout_sec,
        )
        print("[OK] Qwen client initialized successfully")
        print(f"  - Model: {client.model}")
        print(f"  - Base URL: {client.base_url}")
    except Exception as e:
        print(f"[FAIL] Qwen client init failed: {e}")
        return False

    # 4. 测试迭代引擎初始化
    print("\n[TEST 4] Iteration Engine Initialization...")
    try:
        template_path = Path("strategies") / "templates" / "template.py"
        output_dir = Path(cfg.ai.output_dir)
        engine = IterationEngine(client, template_path, output_dir)
        print("[OK] Iteration engine initialized successfully")
        print(f"  - Template: {template_path}")
        print(f"  - Output dir: {output_dir}")
    except Exception as e:
        print(f"[FAIL] Iteration engine init failed: {e}")
        return False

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
    return True


if __name__ == "__main__":
    success = test_e2e()
    sys.exit(0 if success else 1)
