"""实验7 阶段演示脚本（对应任务书 2.4/2.6）。

依次演示 3 个输入：正常画像（N1）、信息不足（I2）、库外院校（O3），
用于展示主链路、追问分支与拒答分支；结果与错误信息落盘 rag/run_log/。
"""
from advisor import advisor

DEMO = [
    {"score": 350, "target_university": "Z大学",
     "target_major": "计算机科学与技术",
     "background": "计算机本科", "region": "江苏"},
    {"target_university": "Z大学", "target_major": "计算机科学与技术",
     "background": "计算机本科"},
    {"score": 380, "target_university": "北京大学",
     "target_major": "计算机科学与技术"},
]

if __name__ == "__main__":
    for i, p in enumerate(DEMO, 1):
        print("\n" + "#" * 66)
        print("# 演示 %d/%d" % (i, len(DEMO)))
        print("#" * 66)
        advisor.advise_v10(p, verbose=True)
