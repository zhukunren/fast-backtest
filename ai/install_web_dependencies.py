"""安装Web服务器依赖"""

import subprocess
import sys

def install_dependencies():
    """安装必要的依赖"""
    dependencies = [
        'flask>=2.0.0',
    ]

    print("安装Web服务器依赖...")
    print("=" * 60)

    for package in dependencies:
        print(f"\n安装: {package}")
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', package])

    print("\n" + "=" * 60)
    print("依赖安装完成！")
    print("\n现在可以运行: python ai/run_web_server.py")
    print("然后在浏览器打开: http://localhost:5000")

if __name__ == "__main__":
    try:
        install_dependencies()
    except Exception as e:
        print(f"安装失败: {e}")
        sys.exit(1)
