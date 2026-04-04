"""日志查看和管理工具"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from core.runtime_layout import get_ai_log_root


DEFAULT_LOG_DIR = get_ai_log_root()


class LogViewer:
    """日志查看器"""

    def __init__(self, log_dir: Path = DEFAULT_LOG_DIR):
        self.log_dir = log_dir

    def _sorted_log_file_names(self) -> List[str]:
        return sorted((f.name for f in self.log_dir.glob("*.log")), key=str.casefold)

    def list_log_files(self) -> List[str]:
        """列出所有日志文件"""
        if not self.log_dir.exists():
            return []
        return self._sorted_log_file_names()

    def read_log_file(self, filename: str, lines: int = 100) -> str:
        """读取日志文件（最后N行）"""
        log_file = self.log_dir / filename
        if not log_file.exists():
            return f"日志文件不存在: {filename}"

        content = log_file.read_text(encoding='utf-8')
        lines_list = content.splitlines()

        if len(lines_list) > lines:
            lines_list = lines_list[-lines:]
            return "...\n" + "\n".join(lines_list)
        return content

    def read_json_logs(self, filename: str = "ai_strategy_structured.jsonl") -> List[dict]:
        """读取结构化JSON日志"""
        json_file = self.log_dir / filename
        if not json_file.exists():
            return []

        logs = []
        for line in json_file.read_text(encoding='utf-8').splitlines():
            if line.strip():
                try:
                    logs.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return logs

    def filter_logs_by_level(self, level: str, lines: int = 50) -> str:
        """按日志级别筛选（从主日志文件）"""
        log_file = self.log_dir / "ai_strategy.log"
        if not log_file.exists():
            return "日志文件不存在"

        content = log_file.read_text(encoding='utf-8')
        filtered = [
            line for line in content.splitlines()
            if f"[{level}" in line or f"[{level.upper()}" in line
        ]

        if len(filtered) > lines:
            filtered = filtered[-lines:]
            return "...\n" + "\n".join(filtered)
        return "\n".join(filtered)

    def filter_logs_by_time(self, start_time: str, end_time: str) -> str:
        """按时间范围筛选日志"""
        log_file = self.log_dir / "ai_strategy.log"
        if not log_file.exists():
            return "日志文件不存在"

        try:
            start = datetime.fromisoformat(start_time)
            end = datetime.fromisoformat(end_time)
        except ValueError:
            return "时间格式错误，使用 ISO 格式: YYYY-MM-DD HH:MM:SS"

        filtered = []
        for line in log_file.read_text(encoding='utf-8').splitlines():
            # 从日志行中提取时间戳
            if "] [" in line:
                try:
                    time_str = line.split("] [")[0][1:]
                    log_time = datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S")
                    if start <= log_time <= end:
                        filtered.append(line)
                except (ValueError, IndexError):
                    pass

        return "\n".join(filtered) if filtered else "指定时间范围内没有日志"

    def get_log_statistics(self) -> dict:
        """获取日志统计信息"""
        log_file = self.log_dir / "ai_strategy.log"
        if not log_file.exists():
            return {}

        stats = {
            'DEBUG': 0,
            'INFO': 0,
            'WARNING': 0,
            'ERROR': 0,
            'CRITICAL': 0,
            'total_lines': 0,
        }

        for line in log_file.read_text(encoding='utf-8').splitlines():
            stats['total_lines'] += 1
            for level in ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']:
                if f"[{level}" in line:
                    stats[level] += 1

        # 获取文件大小
        stats['file_size_mb'] = log_file.stat().st_size / (1024 * 1024)

        return stats

    def export_logs(self, output_file: Path, format: str = "txt"):
        """导出日志为指定格式"""
        log_file = self.log_dir / "ai_strategy.log"
        if not log_file.exists():
            print("日志文件不存在")
            return

        if format == "txt":
            output_file.write_text(log_file.read_text(encoding='utf-8'), encoding='utf-8')
        elif format == "json":
            json_logs = self.read_json_logs()
            output_file.write_text(
                json.dumps(json_logs, ensure_ascii=False, indent=2),
                encoding='utf-8'
            )
        else:
            print(f"不支持的格式: {format}")
            return

        print(f"日志已导出: {output_file}")

    def print_summary(self):
        """打印日志摘要"""
        stats = self.get_log_statistics()

        print("\n" + "="*70)
        print("日志系统统计")
        print("="*70)
        print(f"日志目录: {self.log_dir}")
        print(f"总行数: {stats.get('total_lines', 0):,}")
        print(f"文件大小: {stats.get('file_size_mb', 0):.2f} MB")
        print("\n日志级别分布:")
        for level in ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']:
            count = stats.get(level, 0)
            if count > 0:
                print(f"  {level}: {count:,}")
        print("="*70 + "\n")


class CommandLineLogViewer:
    """命令行日志查看工具"""

    @staticmethod
    def main():
        """命令行主程序"""
        import argparse

        parser = argparse.ArgumentParser(description="AI策略Agent日志查看工具")
        parser.add_argument('--list', action='store_true', help='列出所有日志文件')
        parser.add_argument('--read', metavar='FILE', help='读取日志文件')
        parser.add_argument('--lines', type=int, default=100, help='读取的行数 (默认100)')
        parser.add_argument('--level', metavar='LEVEL', help='按级别筛选 (DEBUG/INFO/WARNING/ERROR)')
        parser.add_argument('--start', metavar='TIME', help='开始时间 (YYYY-MM-DD HH:MM:SS)')
        parser.add_argument('--end', metavar='TIME', help='结束时间 (YYYY-MM-DD HH:MM:SS)')
        parser.add_argument('--stats', action='store_true', help='显示日志统计')
        parser.add_argument('--export', metavar='FILE', help='导出日志到文件')
        parser.add_argument('--format', choices=['txt', 'json'], default='txt', help='导出格式')
        parser.add_argument('--dir', default=str(DEFAULT_LOG_DIR), help='日志目录')

        args = parser.parse_args()

        viewer = LogViewer(Path(args.dir))

        if args.list:
            files = viewer.list_log_files()
            print(f"\n日志文件列表 ({len(files)} 个):\n")
            for f in files:
                log_file = Path(args.dir) / f
                size_mb = log_file.stat().st_size / (1024 * 1024)
                print(f"  {f} ({size_mb:.2f} MB)")
            print()

        elif args.read:
            print(f"\n{'='*70}")
            print(f"日志文件: {args.read}")
            print(f"{'='*70}\n")
            print(viewer.read_log_file(args.read, args.lines))

        elif args.level:
            print(f"\n{'='*70}")
            print(f"日志级别: {args.level}")
            print(f"{'='*70}\n")
            print(viewer.filter_logs_by_level(args.level, args.lines))

        elif args.start and args.end:
            print(f"\n{'='*70}")
            print(f"时间范围: {args.start} 至 {args.end}")
            print(f"{'='*70}\n")
            print(viewer.filter_logs_by_time(args.start, args.end))

        elif args.stats:
            viewer.print_summary()

        elif args.export:
            viewer.export_logs(Path(args.export), args.format)

        else:
            parser.print_help()


if __name__ == "__main__":
    CommandLineLogViewer.main()
