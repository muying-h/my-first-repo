"""知识库与切分策略（实验5 · 对应任务书2.3）。

切分规则（报告3.3节）：
1. 以 Markdown 标题（#/##）把每份资料切成"节"，实现"按标题+段落切分"；
2. 节内按空行分段，把段落贪心合并为 300~500 字的片段，硬上限500字；
3. 相邻片段之间保留 50 字重叠（取上一片段末尾），避免关键句被切断；
4. 不足300字的节整节保留为1个片段（不强行凑长度）；
5. 每个片段附元数据 {doc_id, source, title, section, chunk_id, n_chars}。

产物：rag_index/chunks.json；统计信息（总片段数、平均长度等）随运行打印。
资料更新方法：修改 docs_kb/*.md 后重新运行 python rag/build_kb.py。
"""
import glob
import json
import os
import re

OVERLAP = 50      # 相邻片段重叠字符数
MIN_CHUNK = 300   # 目标下限
MAX_CHUNK = 500   # 硬上限


def _read_docs(kb_dir):
    docs = []
    for path in sorted(glob.glob(os.path.join(kb_dir, "*.md"))):
        with open(path, encoding="utf-8") as f:
            docs.append({"path": path, "name": os.path.basename(path),
                         "text": f.read()})
    return docs


def _parse_sections(text):
    """解析 Markdown：返回 (文档标题, [(节标题, 节正文), ...])。"""
    doc_title = ""
    sections = []          # [(title, body_lines)]
    cur_title, cur_body = "", []
    for line in text.splitlines():
        if line.startswith("# ") and not doc_title:
            doc_title = line.lstrip("# ").strip()
            continue
        if line.startswith("## "):
            if cur_body:
                sections.append((cur_title, "\n".join(cur_body).strip()))
            cur_title = line.lstrip("# ").strip()
            cur_body = []
        else:
            cur_body.append(line)
    if cur_body:
        sections.append((cur_title, "\n".join(cur_body).strip()))
    return doc_title, sections


def _pack_section(body):
    """节内贪心打包段落 → 300~500 字片段；超长段落硬切并保留50字重叠。"""
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(p) > MAX_CHUNK:                      # 单段超上限：硬切
            if cur:
                chunks.append(cur)
                cur = ""
            start = 0
            while start < len(p):
                chunks.append(p[start:start + MAX_CHUNK])
                start += MAX_CHUNK - OVERLAP
            continue
        if cur and len(cur) + len(p) + 1 > MAX_CHUNK and len(cur) >= MIN_CHUNK:
            chunks.append(cur)                      # 收尾当前片段
            cur = cur[-OVERLAP:] + "\n" + p         # 下一片段带50字重叠开头
        else:
            cur = (cur + "\n" + p).strip()
    if cur:
        chunks.append(cur)
    return chunks


def split_all(kb_dir, out_dir):
    """切分全部资料并保存 chunks.json。返回 (chunks, 统计dict)。"""
    os.makedirs(out_dir, exist_ok=True)
    all_chunks, per_doc = [], []
    for doc in _read_docs(kb_dir):
        m = re.match(r"(doc\d+)", doc["name"])
        doc_id = m.group(1) if m else os.path.splitext(doc["name"])[0]
        doc_title, sections = _parse_sections(doc["text"])
        n_before = len(all_chunks)
        for sec_title, sec_body in sections:
            if not sec_body:
                continue
            for piece in _pack_section(sec_body):
                all_chunks.append({
                    "doc_id": doc_id,
                    "source": doc["name"],
                    "title": doc_title,
                    "section": sec_title,
                    "text": piece,
                    "n_chars": len(piece),
                })
        per_doc.append((doc["name"], len(all_chunks) - n_before))

    counter = {}
    for c in all_chunks:
        counter[c["doc_id"]] = counter.get(c["doc_id"], 0) + 1
        c["chunk_id"] = f"{c['doc_id']}-c{counter[c['doc_id']]:02d}"

    out_path = os.path.join(out_dir, "chunks.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=1)

    sizes = [c["n_chars"] for c in all_chunks]
    stats = {
        "docs": len(per_doc),
        "chunks": len(all_chunks),
        "avg": round(sum(sizes) / len(sizes), 1) if sizes else 0,
        "min": min(sizes) if sizes else 0,
        "max": max(sizes) if sizes else 0,
        "per_doc": per_doc,
        "out_path": out_path,
    }
    return all_chunks, stats


def print_stats(stats):
    """打印切分统计（对应报告 图5-13）。"""
    print("【切分规则】按标题+段落切分 | 目标300~500字/片段 | 相邻片段重叠50字")
    print(f"【资料文件】{stats['docs']} 份")
    for name, n in stats["per_doc"]:
        print(f"  - {name}: {n} 个片段")
    print(f"【片段总数】{stats['chunks']} 个")
    print(f"【长度统计】平均 {stats['avg']} 字 / 最短 {stats['min']} 字 / "
          f"最长 {stats['max']} 字")
    print(f"【已保存】{stats['out_path']}")


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    here = os.path.dirname(os.path.abspath(__file__))
    backend = os.path.dirname(here)
    chunks, stats = split_all(os.path.join(backend, "docs_kb"),
                              os.path.join(backend, "rag_index"))
    print_stats(stats)
