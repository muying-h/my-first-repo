"""接口层：POST/GET /api/rag-answer（实验5 · 对应任务书2.6）。

输入：{"question": "..."}（GET 演示用 ?question=...，便于浏览器直接访问）
输出：{"degraded", "answer", "sources", "sufficient"}
失败返回（呼应实验3 NFR7 降级设计）：
- 缺少 question        → 400 {"error": ...}
- 模型超时/连接失败     → 503 {"degraded": true, "notice": ...}（降级返回检索片段）
- 知识库未构建          → 503 {"degraded": true, "detail": ...}
"""
import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from rag.answer import ask


def _sources_view(result):
    """把内部 sources 转成对外输出结构（不泄露片段全文，只给出处定位）。"""
    return [{"no": s["no"], "chunk_id": s["chunk_id"],
             "title": s["title"], "source": s["source"]}
            for s in result.get("sources", [])]


@csrf_exempt
@require_http_methods(["GET", "POST"])
def rag_answer(request):
    """RAG 问答接口：问题 → 检索 → 生成 → 带出处回答。"""
    if request.method == "GET":
        q = (request.GET.get("question") or "").strip()
    else:
        try:
            body = json.loads(request.body or b"{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "请求体不是合法 JSON"}, status=400)
        q = (body.get("question") or "").strip()
    if not q:
        return JsonResponse({"error": "缺少 question 参数"}, status=400)

    result = ask(q, verbose=False)
    if not result.get("ok", True):
        return JsonResponse(
            {"degraded": True,
             "notice": "AI服务暂不可用，已降级返回检索片段，请稍后重试",
             "answer": "",
             "sources": result.get("sources", []),
             "detail": result.get("error", "")},
            status=503, json_dumps_params={"ensure_ascii": False})

    return JsonResponse(
        {"degraded": False,
         "answer": result["answer"],
         "sources": _sources_view(result),
         "sufficient": result.get("sufficient", True)},
        json_dumps_params={"ensure_ascii": False})
