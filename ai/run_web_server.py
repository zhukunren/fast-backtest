"""[可选基础设施] 启动Web服务器的脚本

警告: 本脚本属于可选的Web基础设施
     核心AI功能可独立运行，无需Web服务器

详见: docs/ai/AI_ARCHITECTURE.md
"""

import os
import sys
from pathlib import Path

# 检查Flask依赖
try:
    import flask
except ImportError:
    print("Flask 未安装，请先安装:")
    print("  pip install flask")
    sys.exit(1)

# 添加项目根目录
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.web_server import app

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("AI Strategy Agent - Web Server")
    print("=" * 70)
    print("\n启动Web服务器...")
    print("打开浏览器访问: http://localhost:5000")
    print("\n按 Ctrl+C 停止服务器\n")
    print("=" * 70 + "\n")

    debug = os.environ.get("WEB_DEBUG", "").strip() == "1"
    use_reloader = os.environ.get("WEB_RELOAD", "").strip() == "1"
    app.run(
        debug=debug,
        use_reloader=use_reloader if debug else False,
        host="0.0.0.0",
        port=5000,
    )
