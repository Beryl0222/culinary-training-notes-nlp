"""地方风味实训的能力核对与补练排课。

管线：loader 读取交接资料 → extract 把笔记原文拆成带来源的事件 →
assess 按课程标准核对每位学员的能力 → schedule 为同一堂补练联合排课 →
report 生成老师核对单、学员补练单和复核影响分析。
"""

__all__ = ["loader", "extract", "assess", "schedule", "report"]
