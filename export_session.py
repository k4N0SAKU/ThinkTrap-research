# -*- coding: utf-8 -*-
"""从 ZCode db.sqlite 导出指定会话: 可读 Markdown + 原始 JSONL"""
import json
import re
import sqlite3
from datetime import datetime

DB = r"C:\Users\27471\.zcode\cli\db\db.sqlite"
SID = "sess_9d68a694-27ca-401b-a08f-0b231643aa25"
MD_OUT = r"C:\Users\27471\Desktop\123\会话记录_理解LLM服务DoS攻击脆弱性研究.md"
RAW_OUT = r"C:\Users\27471\Desktop\123\会话记录_raw_sess_9d68a694.jsonl"

con = sqlite3.connect(DB)
cur = con.cursor()
sess = cur.execute("SELECT id, title, directory, time_created, time_updated FROM session WHERE id=?", (SID,)).fetchone()


def ts(ms):
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


def clean_user_text(t):
    # 去掉包裹的 system-reminder 块(保留用户可见文本), 压缩多余空行
    t = re.sub(r"<system-reminder>.*?</system-reminder>", "[系统提示略]", t, flags=re.S)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def tool_brief(p):
    st = p.get("state") or {}
    inp = st.get("input") or {}
    # 挑最有信息量的参数
    key = None
    for k in ("file_path", "command", "description", "prompt", "url", "query", "skill", "path", "pattern", "old_string"):
        if k in inp:
            key = f"{k}={str(inp[k])[:100]}"
            break
    if key is None and inp:
        key = json.dumps(inp, ensure_ascii=False)[:100]
    out = str(st.get("output") or "").replace("\n", " ")
    status = st.get("status", "?")
    return f"`{p.get('tool')}`({key}) → {status}" + (f" | 输出: {out[:120]}…" if len(out) > 120 else (f" | 输出: {out}" if out else ""))


msgs = cur.execute("SELECT id, data, sequence FROM message WHERE session_id=? ORDER BY sequence", (SID,)).fetchall()
raw_lines = []
md = []
md.append(f"# 会话记录：{sess[1]}\n")
md.append(f"- **会话 ID**：{sess[0]}")
md.append(f"- **工作区**：{sess[2]}")
md.append(f"- **起止时间**：{ts(sess[3])} → {ts(sess[4])}")
md.append(f"- **消息数**：{len(msgs)}（含工具调用与中间步骤）")
md.append("")
md.append("---\n")

for mid, data, seq in msgs:
    d = json.loads(data)
    role = d.get("role", "?")
    parts = [json.loads(r[0]) for r in cur.execute(
        "SELECT data FROM part WHERE message_id=? ORDER BY sequence", (mid,)).fetchall()]
    raw_lines.append(json.dumps({"id": mid, "sequence": seq, "message": d, "parts": parts},
                                ensure_ascii=False))
    t0 = ts((d.get("time") or {}).get("created"))
    if role == "user":
        texts = [p.get("text", "") for p in parts if p.get("type") == "text"]
        body = clean_user_text("\n".join(x for x in texts if x.strip()))
        if not body:
            continue  # 纯系统注入的用户消息
        md.append(f"## 用户  \n*{t0}*\n\n{body}\n")
    elif role == "assistant":
        md.append(f"## 助手  \n*{t0}*\n")
        for p in parts:
            pt = p.get("type")
            if pt == "text":
                tx = (p.get("text") or "").strip()
                if tx:
                    md.append(tx + "\n")
            elif pt == "tool":
                md.append(f"- 🔧 {tool_brief(p)}")
            elif pt == "reasoning":
                # 可读版略去思考过程(原始 JSONL 中保留)
                pass
        md.append("")

md.append("---\n\n*导出自 db.sqlite（message/part 全量部件的文本视图；思考过程与完整工具输出见原始 JSONL）*")

with open(MD_OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(md))
with open(RAW_OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(raw_lines))
print("MD:", MD_OUT, len("\n".join(md)), "chars")
print("RAW:", RAW_OUT, len(raw_lines), "messages")
